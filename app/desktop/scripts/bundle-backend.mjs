import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, copyFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

const desktop = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const root = path.resolve(desktop, "../..");
const windows = process.platform === "win32";
const venv = path.join(root, windows ? ".venv/Scripts/python.exe" : ".venv/bin/python");
const python = process.env.PYTEXMD_PYTHON || (existsSync(venv) ? venv : windows ? "python" : "python3");
const rustInfo = execFileSync("rustc", ["-vV"], { encoding: "utf8" });
const host = rustInfo.match(/^host: (.+)$/m)?.[1]?.trim();
const target = process.env.TAURI_ENV_TARGET_TRIPLE || host;
if (!target || target !== host) throw new Error("Build the Python sidecar on the target platform/architecture; cross-compilation is not supported.");
const suffix = windows ? ".exe" : "";
const output = path.join(desktop, "build", "python-dist");
execFileSync(python, ["-m", "PyInstaller", "--noconfirm", "--clean",
  "--distpath", output, "--workpath", path.join(desktop, "build", "pyinstaller"),
  path.join(desktop, "packaging", "backend.spec")], { cwd: root, stdio: "inherit" });
const destination = path.join(desktop, "src-tauri", "binaries", `pytexmd-backend-${target}${suffix}`);
mkdirSync(path.dirname(destination), { recursive: true });
copyFileSync(path.join(output, `pytexmd-backend${suffix}`), destination);
console.log(`Bundled Python backend: ${destination}`);
