"""JSON-lines sidecar. Stdout is reserved for protocol messages, never logs."""

from __future__ import annotations

import io
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from http import HTTPStatus
from pathlib import Path
from urllib.parse import urlsplit

from app.PytexmdConverter.file_detection import detect_project_files
from app.PytexmdEditor.editor import EditorRequestHandler, EditorServer, SphinxProject
from .assistant import Assistant


def worker_command():
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker"]
    return [sys.executable, "-m", "app.PytexmdDesktop.backend", "--worker"]


class Worker:
    """Run builds in a fresh process, with streaming logs and cancellation."""

    def __init__(self, emit):
        self.emit = emit
        self.process = None
        self.lock = threading.Lock()

    def run(self, operation, params):
        with self.lock:
            if self.process is not None:
                raise RuntimeError("Another build is already running.")
            options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
            environment = os.environ.copy()
            environment["PYTHONIOENCODING"] = "utf-8"
            environment["PYTHONUNBUFFERED"] = "1"
            self.process = process = subprocess.Popen(
                worker_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                env=environment, **options,
            )
        self.emit("busy", {"busy": True})
        log = []
        result = None
        failure = None
        try:
            process.stdin.write(json.dumps({"operation": operation, "params": params}) + "\n")
            process.stdin.close()
            for line in process.stdout:
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    message = {"event": "log", "data": line}
                if message.get("event") == "log":
                    text = str(message["data"])
                    log.append(text)
                    self.emit("log", {"text": text})
                elif "result" in message:
                    result = message["result"]
                elif "error" in message:
                    failure = str(message["error"])
            process.wait()
            if failure:
                raise RuntimeError(failure)
            if process.returncode != 0 or result is None:
                raise RuntimeError("Build cancelled or worker exited unexpectedly. See the build log.")
            return {"result": result, "log": "".join(log)}
        finally:
            process.stdout.close()
            if process.poll() is None:
                self.cancel()
            with self.lock:
                self.process = None
            self.emit("busy", {"busy": False})

    def cancel(self):
        with self.lock:
            process = self.process
            if process is None or process.poll() is not None:
                return {"cancelled": False}
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            process.wait(timeout=10)
            return {"cancelled": True}


class DesktopProject(SphinxProject):
    def __init__(self, path, worker):
        super().__init__(path)
        self.worker = worker

    def build(self):
        with self._lock:
            return self.worker.run("build", {"project": str(self.root)})["log"]


class DesktopHandler(EditorRequestHandler):
    """Keep the existing editor API behind an unguessable per-session URL."""

    def _authorize(self):
        prefix = self.server.session_prefix
        parsed = urlsplit(self.path)
        if not parsed.path.startswith(prefix + "/"):
            self.send_error(HTTPStatus.NOT_FOUND)
            return False
        origin = self.headers.get("Origin")
        expected = f"http://127.0.0.1:{self.server.server_port}"
        if origin and origin != expected:
            self.send_error(HTTPStatus.FORBIDDEN)
            return False
        self.path = self.path[len(prefix):]
        return True

    def do_GET(self):
        if self._authorize():
            if urlsplit(self.path).path == "/api/assistant/status":
                self._json(self.server.assistant.status())
                return
            super().do_GET()

    def do_POST(self):
        if self._authorize():
            if urlsplit(self.path).path == "/api/assistant/propose":
                try:
                    if not 0 < int(self.headers.get("Content-Length", 0)) <= 1_000_000:
                        raise ValueError("Chat request is too large.")
                    body = self._body()
                    # Restrict context to an existing project page; no disk writes.
                    self.server.project.read_page(body["path"])
                    result = self.server.assistant.propose(body.get("prompt"), body["path"], body.get("markdown"), body.get("history"))
                    self._json(result)
                except (ValueError, KeyError, TypeError) as error:
                    self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                return
            super().do_POST()

    def _json(self, value, status=HTTPStatus.OK):
        def rewrite(item):
            if isinstance(item, dict):
                return {key: rewrite(val) for key, val in item.items()}
            if isinstance(item, list):
                return [rewrite(val) for val in item]
            if isinstance(item, str) and item.startswith("/preview/"):
                return self.server.session_prefix + item
            return item
        super()._json(rewrite(value), status)

    def _file(self, path, content_type=None):
        if path.name == "index.html" and path.parent.name == "editor_assets":
            prefix = self.server.session_prefix
            text = path.read_text(encoding="utf-8").replace('"/assets/', '"' + prefix + '/assets/')
            text = text.replace("<head>", "<head><script>window.PYTEXMD_API_BASE=" + json.dumps(prefix) + ";</script>")
            payload = text.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        else:
            super()._file(path, content_type)


class DesktopService:
    def __init__(self, emit=lambda event, data: None, data_dir=None):
        self.emit = emit
        self.worker = Worker(emit)
        self.server = None
        self.server_thread = None
        self.data_dir = Path(data_dir or os.environ.get("PYTEXMD_APP_DATA", Path.home() / ".pytexmd"))
        self.settings = {"recent": [], "tool_directories": []}
        try:
            loaded = json.loads((self.data_dir / "settings.json").read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.settings.update(loaded)
        except (OSError, ValueError):
            pass
        self.base_path = os.environ.get("PATH", "")
        self.assistant = Assistant(self.settings.get("assistant", {}))
        self.apply_tool_path()

    def apply_tool_path(self):
        paths = self.settings.get("tool_directories", [])
        os.environ["PATH"] = os.pathsep.join([str(path) for path in paths] + [self.base_path])

    def save_settings(self):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        temporary = self.data_dir / "settings.tmp"
        temporary.write_text(json.dumps(self.settings, indent=2), encoding="utf-8")
        temporary.replace(self.data_dir / "settings.json")

    def info(self):
        names = ("pdflatex", "latex", "pdf2svg", "gswin64c", "gs", "mgs", "pdftoppm", "pnmtopng")
        return {"version": "1.1.0", "recent": self.settings["recent"],
                "tool_directories": self.settings["tool_directories"],
                "tools": {name: shutil.which(name) for name in names}}

    def open_project(self, path):
        if self.worker.process is not None:
            raise RuntimeError("Wait for the current build or cancel it before switching projects.")
        project = DesktopProject(path, self.worker)
        server = EditorServer(("127.0.0.1", 0), project)
        server.session_prefix = "/session/" + secrets.token_urlsafe(32)
        server.assistant = self.assistant
        server.RequestHandlerClass = DesktopHandler
        old = self.server
        self.server = server
        self.server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        self.server_thread.start()
        if old is not None:
            old.shutdown()
            old.server_close()
        root = str(project.root)
        self.settings["recent"] = [root] + [item for item in self.settings["recent"] if item != root][:11]
        self.save_settings()
        return {"root": root, "editor_url": server.editor_url.rstrip("/") + server.session_prefix + "/",
                "built": (project.html / "index.html").is_file()}

    def dispatch(self, method, params):
        if method == "assistant_status":
            return {**self.assistant.status(), "config": self.assistant.config}
        if method == "assistant_configure":
            result = self.assistant.configure(params)
            self.settings["assistant"] = self.assistant.config
            self.save_settings()
            return result
        if method == "assistant_login":
            return self.assistant.start()
        if method == "assistant_poll":
            return self.assistant.poll(params["flow"])
        if method == "assistant_open_login":
            return self.assistant.open_login(params["flow"])
        if method == "assistant_logout":
            return self.assistant.logout()
        if method == "info":
            return self.info()
        if method == "detect":
            report = detect_project_files(params["input_file"])
            return json.loads(json.dumps(asdict(report), default=str))
        if method == "open":
            return self.open_project(params["path"])
        if method == "convert":
            output = Path(params["output_folder"]).expanduser().resolve()
            if output.exists() and (not output.is_dir() or any(output.iterdir())):
                raise ValueError("Choose a new or empty output folder to preserve existing project files.")
            input_file = Path(params["input_file"]).expanduser().resolve()
            if output == input_file.parent or output in input_file.parents:
                raise ValueError("The output folder must be separate from the source folder.")
            depth = params.get("depth", 3)
            if not isinstance(depth, int) or not 0 <= depth <= 6:
                raise ValueError("Section depth must be between 0 and 6.")
            macros = params.get("mathjax_macros")
            if macros is not None and not isinstance(macros, dict):
                raise ValueError("MathJax macros must be a JSON object.")
            self.worker.run("convert", params)
            return self.open_project(output)
        if method == "cancel":
            return self.worker.cancel()
        if method == "build":
            if self.server is None:
                raise ValueError("Open a project first.")
            return {"log": self.server.project.build()}
        if method == "settings":
            paths = params.get("tool_directories", [])
            if not isinstance(paths, list) or any(not isinstance(path, str) or not Path(path).is_dir() for path in paths):
                raise ValueError("Tool directories must be existing folders.")
            self.settings["tool_directories"] = paths
            self.apply_tool_path()
            self.save_settings()
            return self.info()
        raise ValueError(f"Unknown desktop method: {method}")

    def close(self):
        self.assistant.logout()
        self.worker.cancel()
        if self.server is not None:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


def run_worker():
    # Do not let PyInstaller's private libraries shadow system TeX executables.
    if getattr(sys, "frozen", False):
        if sys.platform.startswith("linux"):
            original = os.environ.get("LD_LIBRARY_PATH_ORIG")
            if original:
                os.environ["LD_LIBRARY_PATH"] = original
            else:
                os.environ.pop("LD_LIBRARY_PATH", None)
        elif os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
    protocol = sys.stdout
    def send(message):
        protocol.write(json.dumps(message, ensure_ascii=False) + "\n")
        protocol.flush()
    class Log(io.TextIOBase):
        def write(self, text):
            if text:
                send({"event": "log", "data": text})
            return len(text)
        def flush(self):
            protocol.flush()
    try:
        request = json.loads(sys.stdin.readline())
        with redirect_stdout(Log()), redirect_stderr(Log()):
            if request["operation"] == "convert":
                from app.PytexmdConverter.cli import generate_html
                result = str(generate_html(**request["params"]))
            elif request["operation"] == "build":
                from pytexmd.sphinx_doc import make_html
                result = str(make_html(request["params"]["project"], raise_on_error=True))
            else:
                raise ValueError("Unknown build operation")
        send({"result": result})
    except Exception as exc:
        send({"error": str(exc), "traceback": traceback.format_exc()})
        return 1
    return 0


def main():
    if "--worker" in sys.argv:
        return run_worker()
    output = sys.stdout
    lock = threading.Lock()
    def send(value):
        with lock:
            output.write(json.dumps(value, ensure_ascii=False) + "\n")
            output.flush()
    def emit(event, data):
        send({"event": event, "data": data})
    service = DesktopService(emit)
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="desktop")
    def handle(request):
        try:
            # Legacy routines print progress; keep it off the protocol channel.
            result = service.dispatch(request["method"], request.get("params", {}))
            send({"id": request["id"], "result": result})
        except Exception as exc:
            send({"id": request.get("id"), "error": str(exc)})
    send({"event": "ready", "data": {"version": "1.1.0"}})
    try:
        for line in sys.stdin:
            try:
                request = json.loads(line)
                if not isinstance(request, dict) or not isinstance(request.get("id"), int):
                    raise ValueError("Requests require an integer id")
                if request.get("method") in ("cancel", "info"):
                    handle(request)
                else:
                    executor.submit(handle, request)
            except (ValueError, TypeError) as exc:
                send({"id": None, "error": str(exc)})
    finally:
        service.close()
        executor.shutdown(wait=True, cancel_futures=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
