# PyTeXmd Desktop

A single Tauri 2 application for importing LaTeX, generating a Sphinx site, and
editing its MyST pages. The existing converter and browser editor remain usable
independently. The desktop shell reuses their Python logic and editor assets.

## Installers

The **Desktop installers** GitHub Actions workflow builds on Windows and Ubuntu.
Run it manually from Actions, or push a `v*` tag. Download the platform artifact:

- Windows: run the NSIS `.exe` installer. It installs for the current user and
  installs WebView2 if needed (the WebView2 bootstrapper needs internet access).
- Debian/Ubuntu: install the `.deb` with `sudo apt install ./PyTeXmd*.deb`.
- Other Linux distributions: make the `.AppImage` executable and run it. A
  compatible desktop Linux environment and AppImage/FUSE support are required;
  `--appimage-extract-and-run` is an alternative where FUSE is unavailable.

Python, Sphinx, Furo, conversion filters, and editor assets are bundled. End users
do not need Python, Node, Rust, or a terminal to use the application. Linux binary
compatibility is based on the Ubuntu 22.04 build environment; older systems may
need a native build. Installers are unsigned until signing is configured by the
distributor.

TikZ rendering additionally uses external TeX and image conversion tools. Install
a suitable TeX distribution and PDF-to-SVG or Ghostscript tools, then configure
their executable folders in **Tools & settings**. Without these tools, text and
MathJax equations still work, and unavailable diagrams retain the existing
source fallback. MathJax uses the generated site's configuration and may require
internet access to load its JavaScript.

## Develop

Install Node.js 24+, Rust with the platform compiler toolchain, and Python 3.11+.
Windows needs Microsoft C++ Build Tools and WebView2. On Ubuntu 22.04:

```sh
sudo apt install build-essential libwebkit2gtk-4.1-dev libssl-dev \
  librsvg2-dev libayatana-appindicator3-dev patchelf
```

From the repository root, create a virtual environment and install the project:

```sh
python -m venv .venv
# Linux: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[desktop-build]"
cd app/desktop
npm ci
npm run desktop:dev
```

Development uses the repository's virtual environment. Set `PYTEXMD_PYTHON` to an
absolute interpreter path to use a different environment. The development Tauri
configuration disables sidecar bundling, so a frozen backend is not required.

## Bundle

Build on each target operating system; a Python sidecar cannot be cross-compiled.
With the Python environment activated:

```sh
cd app/desktop
npm ci
npm run desktop:build
```

This freezes the Python backend with PyInstaller, builds the TypeScript frontend,
compiles the Rust shell, and creates the installer. Output locations:

- Windows: `src-tauri/target/release/bundle/nsis/`
- Linux: `src-tauri/target/release/bundle/deb/` and
  `src-tauri/target/release/bundle/appimage/`

Do not distribute the Tauri executable alone: it needs the bundled Python sidecar.
Use the installer or AppImage. Commit both npm and Cargo lockfiles when changing
dependencies. Keep the Tauri Rust crate and JavaScript API on matching minor
versions.

To test the actual frozen backend from the repository root:

```sh
# Windows
python app/desktop/scripts/smoke_backend.py app/desktop/src-tauri/binaries/pytexmd-backend-x86_64-pc-windows-msvc.exe
# Linux x86_64
python app/desktop/scripts/smoke_backend.py app/desktop/src-tauri/binaries/pytexmd-backend-x86_64-unknown-linux-gnu
```

The smoke test converts a real document, builds HTML using the frozen Sphinx
installation, serves editor assets, saves an edit, and checks clean shutdown.

On Windows, the actual desktop window can also be tested through WebView2's
temporary debugging endpoint:

```sh
node app/desktop/scripts/smoke_windows.mjs app/desktop/src-tauri/target/release/pytexmd-desktop.exe
```

Run this command from the repository root after building. It uses a temporary
project/settings directory, checks native IPC and editor/preview loading, and
closes the test application. Debugging is enabled only for that test process.

## Chat assistants and review

Open **Tools & settings → Chatbot connection** and enter your provider's public
OAuth client ID, device authorization and token endpoints, scopes, full chat
completions endpoint, and model/deployment name. The provider must support the
OAuth device authorization grant (RFC 8628) and the standard chat-completions
request/response format. Save the connection, choose **Sign in with OAuth**, open
the displayed HTTPS sign-in page in your system browser, and enter the code.
No client secret is embedded in the application. Access/refresh tokens remain in
the Python process's memory and are cleared on sign-out or application exit;
public connection settings persist locally. Sign-out disconnects this application;
use your provider's account settings if you also want to revoke authorization.

For an Entra-backed Azure OpenAI deployment, register a public client with device
flow enabled, grant the relevant API permissions and Azure resource role, and use
your tenant's `/oauth2/v2.0/devicecode` and `/oauth2/v2.0/token` endpoints. The chat
endpoint can be `https://YOUR-RESOURCE.openai.azure.com/openai/v1/chat/completions`.
Use the scopes required by your resource, for example
`https://ai.azure.com/.default offline_access`, and your deployment name as model.
See [Microsoft's device flow documentation](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-device-code)
and [Entra authentication for Azure OpenAI](https://learn.microsoft.com/en-us/azure/ai-foundry/openai/how-to/managed-identity?view=foundry-classic).
No default client registration or paid model account is included.

In the editor, choose **Assistant**. Send transmits the active page's current
draft and that page's recent conversation to the configured endpoint. Requests
have no file-system or command-execution tools. Each proposed replacement has a
before/after preview and independent **Accept change** and **Decline** buttons.
Acceptance stages an unsaved change with the editor's undo/redo support; **Save**
writes it with the existing backup behavior. Declining never changes the page.
If the page changes while a proposal is pending, acceptance is blocked and a
fresh proposal is required. Rebuild refreshes the rendered document after accepted
source changes. Chat history is session-only and isolated by page.

OAuth lifecycle and proposal validation are tested with a mocked provider, and
the packaged WebView2 test exercises preview, decline, accept, undo, and stale
proposal rejection. Live provider sign-in requires your own registered client
and model entitlement and is not exercised by the offline test suite.

## Desktop internals

The editor uses a document-only preview with light/dark themes and zoom controls.
Hide either side panel to give the document more room. These appearance changes
apply only inside the editor; the published Sphinx website keeps its own theme.

Use Ctrl+Z to undo and Ctrl+Y or Ctrl+Shift+Z to redo. Text fields retain native
typing history while editing; applied changes and preview edits use draft history.
Save writes the draft to disk, and Rebuild refreshes generated math, diagrams,
and structural changes in the preview.

- `src/`: the trusted local TypeScript shell, import form, native dialogs, recent
  projects, tool configuration, build logs, and cancellation controls.
- `src-tauri/`: starts one Python backend, forwards JSON requests and events,
  controls native app lifetime, and configures platform installers.
- `../PytexmdDesktop/backend.py`: Python service, JSON-lines protocol, isolated
  conversion/build workers, and a session-scoped editor server.
- `../PytexmdEditor/editor_assets/`: the shared visual editor, embedded in an
  iframe. Its HTTP API stays on the editor's own loopback origin.

The Python sidecar communicates with Rust over stdin/stdout; stdout is reserved
for JSON messages. Builds run in separate processes and stream logs. Cancelling
stops the build process tree. Closing the application closes stdin, stops the
server, and cancels an active build.

The editor server binds only to `127.0.0.1`, uses a random per-session URL, and
rejects foreign HTTP origins. Remote editor/preview frames receive no Tauri
capabilities. Project configuration is executable Python, so open projects from
sources you trust, just as when running Sphinx directly.

Imports require a new or empty output folder to avoid overwriting existing work.
Saved edits retain the editor's automatic backups. Unsaved edits trigger a prompt
before switching projects or closing the desktop window. Recent projects and tool
directories are stored in the operating system's application data directory.
