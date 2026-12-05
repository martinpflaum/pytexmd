"""Exercise the actual bundled backend, including Sphinx and packaged assets."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen


def main():
    executable = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = root / "input"
        source.mkdir()
        (source / "main.tex").write_text(
            r"\documentclass{article}\begin{document}\chapter{Hello}"
            r"A \textbf{bundled} project with $x^2$.\end{document}", encoding="utf-8")
        environment = os.environ.copy()
        environment["PYTEXMD_APP_DATA"] = str(root / "settings")
        environment["PYTHONIOENCODING"] = "utf-8"
        process = subprocess.Popen([str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf-8", env=environment)
        try:
            ready = json.loads(process.stdout.readline())
            assert ready.get("event") == "ready", ready
            request = {"id":1, "method":"convert", "params":{
                "input_file":str(source / "main.tex"), "output_folder":str(root / "output"),
                "project_name":"Bundled smoke test", "author":"Test", "version":"1.0", "depth":3,
            }}
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            while True:
                line = process.stdout.readline()
                if not line:
                    raise RuntimeError("Bundled backend exited: " + process.stderr.read())
                message = json.loads(line)
                if message.get("event") == "log":
                    print(message["data"]["text"], end="")
                if message.get("id") == 1:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    break
            result = message["result"]
            base = result["editor_url"].rstrip("/")
            editor = urlopen(base + "/").read().decode()
            assert "PYTEXMD_API_BASE" in editor and "editor.js" in editor
            assert (root / "output/build/html/index.html").is_file()
            urlopen(base + "/assets/editor.js").read()
            page = json.load(urlopen(base + "/api/page?path=hello.md"))
            assert "bundled" in page["markdown"]
            save = Request(base + "/api/save", json.dumps({"path":"hello.md", "markdown":page["markdown"] + "\nSaved from bundled app.\n", "rebuild":False}).encode(), {"Content-Type":"application/json"})
            assert json.load(urlopen(save))["ok"]
            process.stdin.close()
            process.wait(timeout=20)
            assert process.returncode == 0
            print("\nBundled backend conversion, preview assets, editing and shutdown passed.")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
            process.stderr.close()


if __name__ == "__main__":
    main()
