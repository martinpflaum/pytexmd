"""Optional LaTeX numbering for trusted manuscripts."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import warnings

from .external_refs import load_pdf_labels

MODES = ("off", "auto", "strict")


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _compile(tex, paths, output):
    executable = shutil.which("latexmk")
    if not executable:
        raise RuntimeError("latexmk is unavailable")
    env = os.environ.copy()
    for name in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS"):
        env[name] = os.pathsep.join([".", *(p.as_posix() + "//" for p in paths),
                                     env.get(name, ""), ""])
    with TemporaryDirectory() as folder:
        work = Path(folder).resolve()
        for root, children, _ in os.walk(tex.parent):
            children[:] = [name for name in children if name != ".git" and
                           (Path(root) / name).resolve() not in (output, work)]
            (work / Path(root).relative_to(tex.parent)).mkdir(parents=True, exist_ok=True)
        cmd = [executable, "-norc", "-pdf", "-recorder", "-no-shell-escape",
               "-interaction=nonstopmode", "-halt-on-error", "-outdir=" + work.as_posix(),
               "./" + tex.name]
        log = output / "latexmk.log"
        with log.open("wb") as stream:
            result = subprocess.run(cmd, cwd=tex.parent, env=env, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=600)
        aux = work / (tex.stem + ".aux")
        if result.returncode or not aux.is_file():
            raise RuntimeError(f"latexmk failed (exit {result.returncode}), see {log}")
        inputs = set()
        recorder = aux.with_suffix(".fls")
        if recorder.exists():
            for line in recorder.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("INPUT "):
                    path = (tex.parent / line[6:]).resolve()
                    if path.is_file() and not path.is_relative_to(work):
                        inputs.add(path)
        # Keep the complete include tree for inspection with the existing reader.
        for file in work.rglob("*.aux"):
            dest = output / file.relative_to(work)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, dest)
        return load_pdf_labels(aux), inputs, tex in inputs


def resolve_numbers(tex, output, paths, mode, audit):
    """Reuse only labels from a successful build with unchanged inputs."""
    tex = Path(tex).resolve()
    paths = [Path(p).resolve() for p in paths]
    output = Path(output).resolve()
    cache = output / ".pytexmd-aux"
    cache.mkdir(parents=True, exist_ok=True)
    metadata = cache / "inputs.json"
    context = [str(tex), shutil.which("latexmk"), list(map(str, paths)),
               {key: os.environ.get(key, "") for key in ("TEXINPUTS", "BIBINPUTS", "BSTINPUTS")}]
    try:
        try:
            old = json.loads(metadata.read_text(encoding="utf8"))
            if (old["context"] == context and old["inputs"] and
                    all(_digest(Path(p)) == value for p, value in old["inputs"].items()) and
                    old["labels"] == load_pdf_labels(cache / (tex.stem + ".aux"))):
                audit["status"] = "cached"
                return old["labels"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
        metadata.unlink(missing_ok=True)
        labels, inputs, reusable = _compile(tex, paths, cache)
        audit["status"] = "compiled"
        if reusable:
            data = {"context": context, "inputs": {str(p): _digest(p) for p in inputs},
                    "labels": labels}
            metadata.write_text(json.dumps(data, sort_keys=True), encoding="utf8")
        return labels
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        audit.update(status="unverified", error=str(exc))
        message = f"LaTeX numbering unverified for {tex}: {exc}"
        if mode == "strict":
            raise RuntimeError(message) from exc
        warnings.warn(message + ". Using PyTeXmd counters.", stacklevel=2)
        return None
