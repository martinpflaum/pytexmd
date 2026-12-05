import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWindow } from "@tauri-apps/api/window";
import { open, confirm } from "@tauri-apps/plugin-dialog";
import "./style.css";
import { setupAssistant } from "./assistant";

type Info = { recent: string[]; tool_directories: string[]; tools: Record<string, string | null> };
type Project = { root: string; editor_url: string; built: boolean };
type Detection = { files: {path: string; category: string}[]; missing_inputs: string[]; warnings: string[]; collisions: string[] };
type BackendEvent = { event: string; data: {text?: string; busy?: boolean} };
const element = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const input = (id: string) => element<HTMLInputElement>(id);
const frame = element<HTMLIFrameElement>("editorFrame");
let project: Project | null = null;
let dirty = false;
let busy = false;
let connected = false;
let info: Info | null = null;
let detecting = 0;

async function request<T>(method: string, params: Record<string, unknown> = {}): Promise<T> {
  return invoke<T>("backend_request", { method, params });
}
function status(message: string) { element("status").textContent = message; }
function showLog() { element("logPanel").hidden = false; }
function appendLog(text: string) {
  const log = element("log");
  log.textContent = ((log.textContent || "") + text).replace(/\x1b\[[0-?]*[ -/]*[@-~]/g, "").slice(-300_000);
  log.scrollTop = log.scrollHeight;
}
function failure(error: unknown) {
  const message = error instanceof Error ? error.message : String(error);
  status(message); appendLog("\n" + message + "\n"); showLog();
}
function setBusy(value: boolean) {
  busy = value;
  element<HTMLButtonElement>("convertButton").disabled = value || !connected;
  element<HTMLButtonElement>("openProject").disabled = value || !connected;
  element<HTMLButtonElement>("rebuildProject").disabled = value;
  element("cancelJob").hidden = !value;
  element("jobStatus").textContent = value ? "Building your project…" : "Build log";
  if (value) showLog();
}
function tab(name: "import" | "editor" | "settings") {
  for (const key of ["import", "editor", "settings"]) {
    element(key + "View").hidden = key !== name;
    element(key + "Tab").classList.toggle("active", key === name);
  }
}
async function maySwitch() {
  if (busy) { status("Wait for the current build or cancel it first."); return false; }
  return !dirty || await confirm("This project has unsaved edits. Discard them and switch projects?", { title: "Unsaved changes", kind: "warning" });
}
async function showProject(selected: Project) {
  project = selected; dirty = false;
  frame.src = selected.editor_url;
  element("currentProject").textContent = selected.root;
  element<HTMLButtonElement>("editorTab").disabled = false;
  element("rebuildProject").hidden = selected.built;
  tab("editor"); status(selected.built ? "Project ready" : "Project opened. Build its preview to begin visual editing.");
  info = await request<Info>("info"); renderInfo(info);
}
async function openProject(path?: string) {
  if (!await maySwitch()) return;
  const selected = path || await open({ directory: true, multiple: false, title: "Open a generated PyTeXmd project" });
  if (typeof selected !== "string") return;
  await showProject(await request<Project>("open", { path: selected }));
}
function renderInfo(value: Info) {
  const recent = element("recent"); recent.replaceChildren();
  if (value.recent.length) {
    const heading = document.createElement("h3"); heading.textContent = "Recent projects"; recent.append(heading);
    for (const path of value.recent) {
      const button = document.createElement("button");
      const name = document.createElement("span"); name.textContent = path.split(/[\\/]/).pop() || path;
      const detail = document.createElement("small"); detail.textContent = path;
      button.append(name, detail); button.onclick = () => void openProject(path).catch(failure); recent.append(button);
    }
  }
  const tools = element("toolStatus"); tools.replaceChildren();
  for (const [name, path] of Object.entries(value.tools)) {
    const row = document.createElement("div"); row.className = "tool" + (path ? "" : " missing");
    const title = document.createElement("strong"); title.textContent = name;
    const detail = document.createElement("code"); detail.textContent = path || "Not installed";
    row.append(title, detail); tools.append(row);
  }
  element<HTMLTextAreaElement>("toolDirectories").value = value.tool_directories.join("\n");
}
async function detect() {
  const path = input("inputFile").value.trim();
  if (!path) return;
  const sequence = ++detecting;
  const result = await request<Detection>("detect", { input_file: path });
  if (sequence !== detecting) return;
  element("fileCount").textContent = `(${result.files.length})`;
  const content = element("detection"); content.replaceChildren();
  for (const warning of [...result.warnings, ...result.missing_inputs, ...result.collisions]) {
    const row = document.createElement("div"); row.className = "warning"; row.textContent = warning; content.append(row);
  }
  for (const file of result.files) {
    const row = document.createElement("div"); row.textContent = `${file.category} · ${file.path}`; content.append(row);
  }
}

element("home").onclick = event => { event.preventDefault(); tab("import"); };
element("importTab").onclick = () => tab("import");
element("editorTab").onclick = () => tab("editor");
element("settingsTab").onclick = () => tab("settings");
element("openProject").onclick = () => void openProject().catch(failure);
element("showLog").onclick = showLog;
element("hideLog").onclick = () => { element("logPanel").hidden = true; };
element("chooseInput").onclick = () => void (async () => {
  const selected = await open({ multiple: false, filters: [{ name: "LaTeX", extensions: ["tex"] }] });
  if (typeof selected === "string") {
    input("inputFile").value = selected;
    input("projectName").value = selected.split(/[\\/]/).at(-2) || "My Project";
    await detect();
  }
})().catch(failure);
input("inputFile").onchange = () => void detect().catch(failure);
element("chooseOutput").onclick = () => void (async () => {
  const selected = await open({ directory: true, multiple: false, title: "Choose a new or empty output folder" });
  if (typeof selected === "string") input("outputFolder").value = selected;
})().catch(failure);
element("convertForm").onsubmit = event => {
  event.preventDefault();
  void (async () => {
    if (!await maySwitch()) return;
    const text = element<HTMLTextAreaElement>("macros").value.trim();
    const macros: unknown = text ? JSON.parse(text) : null;
    if (macros !== null && (typeof macros !== "object" || Array.isArray(macros))) throw new Error("MathJax macros must be a JSON object.");
    element("log").textContent = ""; setBusy(true); status("Converting LaTeX and building your preview…");
    try {
      await showProject(await request<Project>("convert", {
        input_file: input("inputFile").value.trim(), output_folder: input("outputFolder").value.trim(),
        project_name: input("projectName").value.trim(), author: input("author").value.trim(),
        version: input("version").value.trim(), depth: Number(input("depth").value), mathjax_macros: macros,
      }));
      element("logPanel").hidden = true;
    } finally { setBusy(false); }
  })().catch(failure);
};
element("cancelJob").onclick = () => void request("cancel").then(() => status("Build cancelled. Saved source files remain available.")).catch(failure);
element("rebuildProject").onclick = () => void (async () => {
  if (!project) return;
  await request("build");
  frame.src = project.editor_url; element("rebuildProject").hidden = true;
})().catch(failure);
element("addToolDirectory").onclick = () => void (async () => {
  const selected = await open({ directory: true, multiple: false, title: "Choose an executable directory" });
  if (typeof selected === "string") {
    const field = element<HTMLTextAreaElement>("toolDirectories"); field.value = [field.value.trim(), selected].filter(Boolean).join("\n");
  }
})().catch(failure);
element("saveSettings").onclick = () => void (async () => {
  info = await request<Info>("settings", { tool_directories: element<HTMLTextAreaElement>("toolDirectories").value.split("\n").map(path => path.trim()).filter(Boolean) });
  renderInfo(info); status("Tool settings saved. They will be used for the next build.");
})().catch(failure);
window.addEventListener("message", event => {
  if (!project || event.source !== frame.contentWindow || event.origin !== new URL(project.editor_url).origin) return;
  if (event.data?.type === "pytexmd-desktop-dirty") dirty = Boolean(event.data.dirty);
  if (event.data?.type === "pytexmd-open-settings") tab("settings");
  if (event.data?.type === "pytexmd-build-log" && typeof event.data.log === "string") {
    element("log").textContent = "";
    appendLog(event.data.log);
    status("Build finished. Open Build log for details.");
  }
});

async function boot() {
  await listen<BackendEvent>("backend-event", ({ payload }) => {
    if (payload.event === "log") appendLog(payload.data.text || "");
    if (payload.event === "busy") setBusy(Boolean(payload.data.busy));
    if (payload.event === "stopped") {
      connected = false; setBusy(false); element("connection").textContent = "Backend stopped";
      failure("The Python backend stopped. Close and reopen PyTeXmd to restart it.");
    }
  });
  await getCurrentWindow().onCloseRequested(async event => {
    event.preventDefault();
    if ((dirty || busy) && !await confirm(busy ? "A build is running. Cancel it and close PyTeXmd?" : "Discard unsaved edits and close PyTeXmd?", { title: "Close PyTeXmd", kind: "warning" })) return;
    await invoke("quit_app");
  });
  info = await request<Info>("info"); connected = true; setBusy(false); renderInfo(info);
  setupAssistant(request);
  element("connection").textContent = "● Python connected"; element("connection").classList.add("ready"); status("Ready to open or import a project");
}
void boot().catch(failure);
