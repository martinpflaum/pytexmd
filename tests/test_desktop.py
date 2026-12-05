import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from app.PytexmdDesktop.backend import DesktopService, Worker


class DesktopServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.path_before = os.environ.get("PATH", "")
        self.service = DesktopService(data_dir=self.root / "settings")
        self.addCleanup(self.temporary.cleanup)
        self.addCleanup(lambda: os.environ.__setitem__("PATH", self.path_before))
        self.addCleanup(self.service.close)

    def project(self):
        project = self.root / "project"
        (project / "source").mkdir(parents=True)
        (project / "build/html").mkdir(parents=True)
        (project / "source/conf.py").write_text("extensions=['myst_parser']\n", encoding="utf-8")
        (project / "source/index.md").write_text("# Hello\n\nOriginal.\n", encoding="utf-8")
        (project / "build/html/index.html").write_text("<html><body>Hello</body></html>", encoding="utf-8")
        return project

    def test_editor_is_integrated_and_session_scoped(self):
        project = self.project()
        result = self.service.dispatch("open", {"path": str(project)})
        base = result["editor_url"].rstrip("/")
        html = urlopen(base + "/").read().decode()
        self.assertIn("PYTEXMD_API_BASE", html)
        self.assertIn("/session/", html)
        data = json.load(urlopen(base + "/api/project"))
        self.assertTrue(data["pages"][0]["preview"].startswith("/session/"))
        preview = urlopen("http://127.0.0.1:" + str(self.service.server.server_port) + data["pages"][0]["preview"]).read().decode()
        self.assertIn("pytexmd-ready", preview)
        request = Request(base + "/api/save", json.dumps({"path":"index.md", "markdown":"# Edited\n", "rebuild":False}).encode(), {"Content-Type":"application/json"})
        self.assertTrue(json.load(urlopen(request))["ok"])
        self.assertEqual((project / "source/index.md").read_text(), "# Edited\n")
        self.assertTrue(list((project / ".pytexmd-editor/backups").rglob("index.md")))
        for address in (self.service.server.editor_url + "api/project", base + "/preview/../../source/conf.py"):
            with self.assertRaises(HTTPError):
                urlopen(address)
        with self.assertRaises(HTTPError) as denied:
            urlopen(Request(base + "/api/project", headers={"Origin":"https://unrelated.example"}))
        self.assertEqual(denied.exception.code, 403)

    def test_settings_and_recent_projects_persist(self):
        result = self.service.dispatch("open", {"path": str(self.project())})
        self.service.dispatch("settings", {"tool_directories":[str(self.root)]})
        another = DesktopService(data_dir=self.root / "settings")
        self.addCleanup(another.close)
        self.assertEqual(another.info()["recent"], [result["root"]])
        self.assertEqual(another.info()["tool_directories"], [str(self.root)])

    def test_conversion_refuses_to_overwrite_existing_files(self):
        folder = self.root / "output"
        folder.mkdir()
        file = folder / "keep.txt"
        file.write_text("Keep this")
        with self.assertRaisesRegex(ValueError, "empty output"):
            self.service.dispatch("convert", {"input_file":"missing.tex", "output_folder":str(folder)})
        self.assertEqual(file.read_text(), "Keep this")

    def test_worker_builds_in_a_separate_process(self):
        events = []
        worker = Worker(lambda event, data: events.append((event, data)))
        result = worker.run("build", {"project":str(self.project())})
        self.assertIn("build succeeded", result["log"])
        self.assertTrue(any(event == "log" for event, _ in events))
        self.assertIsNone(worker.process)
        self.assertFalse(worker.cancel()["cancelled"])

    def test_json_protocol_starts_and_shuts_down_on_eof(self):
        environment = os.environ.copy()
        environment["PYTEXMD_APP_DATA"] = str(self.root / "protocol-settings")
        result = subprocess.run([sys.executable, "-m", "app.PytexmdDesktop.backend"],
                                input=json.dumps({"id":1, "method":"info", "params":{}}) + "\n",
                                capture_output=True, text=True, env=environment, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        messages = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(messages[0]["event"], "ready")
        self.assertIn("tools", next(message["result"] for message in messages if message.get("id") == 1))

    def test_cancellation_stops_a_running_build(self):
        project = self.project()
        (project / "source/conf.py").write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
        started = threading.Event()
        worker = Worker(lambda event, data: started.set() if event == "busy" and data["busy"] else None)
        errors = []
        def build():
            try:
                worker.run("build", {"project": str(project)})
            except RuntimeError as error:
                errors.append(str(error))
        thread = threading.Thread(target=build, daemon=True)
        thread.start()
        self.assertTrue(started.wait(10))
        try:
            self.assertTrue(worker.cancel()["cancelled"])
        finally:
            thread.join(10)
        self.assertFalse(thread.is_alive())
        self.assertTrue(errors)
        self.assertIsNone(worker.process)


if __name__ == "__main__":
    unittest.main()
