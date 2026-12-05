import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.PytexmdDesktop.assistant import Assistant, parse_proposal, validate_config
from app.PytexmdDesktop.backend import DesktopService


CONFIG = {"name":"Test provider", "client_id":"public-client", "device_endpoint":"https://identity.example/device",
          "token_endpoint":"https://identity.example/token", "scope":"models offline_access",
          "chat_endpoint":"https://models.example/v1/chat/completions", "model":"test-model"}


class AssistantTests(unittest.TestCase):
    def setUp(self):
        self.now = 100
        self.calls = []
        self.responses = []
        def transport(url, payload, **kwargs):
            self.calls.append((url,payload,kwargs))
            return self.responses.pop(0)
        self.assistant = Assistant(CONFIG.copy(), transport, lambda:self.now)

    def start(self):
        self.responses.append({"device_code":"private-device-code", "user_code":"ABCD-EFGH", "verification_uri":"https://identity.example/activate", "expires_in":60, "interval":5})
        return self.assistant.start()

    def test_device_login_obeys_interval_slowdown_and_hides_secrets(self):
        flow = self.start()
        self.assertNotIn("private-device-code", json.dumps(flow))
        self.assertTrue(self.assistant.poll(flow["flow"])["pending"])
        self.assertEqual(len(self.calls),1)
        self.now += 5
        self.responses.append({"error":"slow_down"})
        self.assertEqual(self.assistant.poll(flow["flow"])["interval"],10)
        self.now += 5
        self.assistant.poll(flow["flow"])
        self.assertEqual(len(self.calls),2)
        self.now += 5
        self.responses.append({"access_token":"secret-access", "refresh_token":"secret-refresh", "expires_in":3600, "token_type":"Bearer"})
        self.assertTrue(self.assistant.poll(flow["flow"])["connected"])
        public = json.dumps({"status":self.assistant.status(),"config":self.assistant.config})
        self.assertNotIn("secret-access",public)
        self.assertNotIn("secret-refresh",public)
        self.assistant.logout()
        self.assertIsNone(self.assistant.token)
        self.assertIsNone(self.assistant.refresh_token)

    def test_cancelled_expired_and_denied_flows_stop(self):
        flow = self.start()
        self.assistant.logout()
        with self.assertRaisesRegex(ValueError,"cancelled"):
            self.assistant.poll(flow["flow"])
        flow = self.start()
        self.now += 61
        with self.assertRaisesRegex(ValueError,"expired"):
            self.assistant.poll(flow["flow"])
        flow = self.start()
        self.now += 5
        self.responses.append({"error":"access_denied"})
        with self.assertRaisesRegex(ValueError,"declined"):
            self.assistant.poll(flow["flow"])
        self.assertIsNone(self.assistant.flow)

    def test_login_browser_url_comes_from_validated_flow(self):
        flow = self.start()
        with patch("app.PytexmdDesktop.assistant.webbrowser.open") as browser:
            self.assistant.open_login(flow["flow"])
            browser.assert_called_once_with("https://identity.example/activate")
        with self.assertRaises(ValueError):
            self.assistant.open_login("wrong-flow")

    def test_refresh_and_proposal_have_no_project_write_capability(self):
        self.assistant.token = "expired"
        self.assistant.refresh_token = "refresh-secret"
        self.assistant.expires = self.now
        self.responses.extend([{"access_token":"new-secret", "expires_in":3600}, {"choices":[{"message":{"content":json.dumps({"message":"Suggested edit", "changes":[{"before":"Original.","after":"Improved.","reason":"Clarity"}]})}}]}])
        proposal = self.assistant.propose("Improve", "index.md", "# Page\n\nOriginal.\n")
        self.assertEqual(proposal["changes"][0]["after"],"Improved.")
        self.assertEqual(self.calls[0][1]["grant_type"],"refresh_token")
        self.assertEqual(self.calls[1][2]["token"],"new-secret")
        self.assertNotIn("new-secret",json.dumps(proposal))
        self.assertIn("Original.",self.calls[1][1]["messages"][-1]["content"])

    def test_proposals_reject_ambiguous_overlapping_and_invalid_edits(self):
        for changes, text in [([{"before":"x","after":"y","reason":"r"}],"x x"),
                              ([{"before":"abc","after":"z","reason":"r"},{"before":"bc","after":"q","reason":"r"}],"abc"),
                              ([{"before":"missing","after":"y","reason":"r"}],"abc"),
                              ([{"before":"","after":"y","reason":"r"}],"abc"),
                              ([{"before":"abc","after":"abc","reason":"r"}],"abc")]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                parse_proposal(json.dumps({"message":"Edit","changes":changes}),text)
        answer = parse_proposal('{"message":"An answer", "changes":[]}',"abc")
        self.assertEqual(answer["changes"],[])

    def test_configuration_rejects_plaintext_credentials_redirect_fragments(self):
        for url in ("http://identity.example/token", "https://user:password@identity.example/token", "https://identity.example/token#secret"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_config({**CONFIG,"token_endpoint":url})
        clean = validate_config({**CONFIG,"access_token":"must-never-save"})
        self.assertNotIn("access_token",clean)

    def test_unauthed_and_oversized_requests_fail_before_network(self):
        with self.assertRaisesRegex(ValueError,"Sign in"):
            self.assistant.propose("Improve","index.md","Page")
        with self.assertRaisesRegex(ValueError,"too large"):
            self.assistant.propose("Improve","index.md","x"*200001)
        self.assertEqual(self.calls,[])


class AssistantIntegrationTests(unittest.TestCase):
    def test_session_api_proposes_without_writing_or_exposing_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root/"source").mkdir()
            (root/"source/conf.py").write_text("",encoding="utf-8")
            path = root/"source/index.md"
            path.write_text("# Page\n\nOriginal.\n",encoding="utf-8")
            service = DesktopService(data_dir=root/"settings")
            try:
                service.dispatch("assistant_configure",CONFIG)
                self.assertNotIn("access_token",(root/"settings/settings.json").read_text())
                service.assistant.token = "private-token"
                service.assistant.expires = service.assistant.clock()+3600
                service.assistant.transport = lambda *a,**kw: {"choices":[{"message":{"content":'{"message":"Edit", "changes":[{"before":"Original.","after":"Better.","reason":"Clarity"}]}'}}]}
                base = service.open_project(str(root))["editor_url"].rstrip("/")
                body = json.dumps({"path":"index.md","markdown":path.read_text(),"prompt":"Improve"}).encode()
                result = json.load(urlopen(Request(base+"/api/assistant/propose",body,{"Content-Type":"application/json"})))
                self.assertEqual(result["changes"][0]["after"],"Better.")
                self.assertIn("Original.",path.read_text())
                self.assertFalse((root/".pytexmd-editor/backups").exists())
                status = urlopen(base+"/api/assistant/status").read().decode()
                self.assertNotIn("private-token",status)
                with self.assertRaises(HTTPError) as denied:
                    urlopen(Request(base+"/api/assistant/propose",body,{"Content-Type":"application/json","Origin":"https://foreign.example"}))
                self.assertEqual(denied.exception.code,403)
                with self.assertRaises(HTTPError):
                    invalid = json.dumps({"path":"../secrets.md","markdown":"x","prompt":"Improve"}).encode()
                    urlopen(Request(base+"/api/assistant/propose",invalid,{"Content-Type":"application/json"}))
            finally:
                service.close()
