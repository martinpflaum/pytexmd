#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use serde_json::{json, Value};
use std::{
    collections::HashMap,
    io::{BufRead, BufReader, Write},
    path::PathBuf,
    process::{Child, ChildStdin, Command, Stdio},
    sync::{
        atomic::{AtomicU64, Ordering},
        Arc, Mutex,
    },
    time::{Duration, Instant},
};
use tauri::{Emitter, Manager, State};
use tokio::sync::oneshot;

type Pending = Arc<Mutex<HashMap<u64, oneshot::Sender<Result<Value, String>>>>>;

struct Backend {
    child: Mutex<Child>,
    stdin: Mutex<Option<ChildStdin>>,
    pending: Pending,
    sequence: AtomicU64,
}

impl Backend {
    fn start(app: &tauri::AppHandle) -> Result<Self, Box<dyn std::error::Error>> {
        let mut command;
        if cfg!(debug_assertions) {
            let repository = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
                .join("../../..")
                .canonicalize()?;
            let python = std::env::var_os("PYTEXMD_PYTHON")
                .map(PathBuf::from)
                .unwrap_or_else(|| {
                    let venv = repository.join(if cfg!(windows) {
                        ".venv/Scripts/python.exe"
                    } else {
                        ".venv/bin/python"
                    });
                    if venv.is_file() {
                        venv
                    } else {
                        PathBuf::from(if cfg!(windows) { "python" } else { "python3" })
                    }
                });
            command = Command::new(python);
            command
                .args(["-m", "app.PytexmdDesktop.backend"])
                .current_dir(repository);
        } else {
            let executable = std::env::current_exe()?;
            let directory = executable
                .parent()
                .ok_or("Cannot locate the application directory")?;
            command = Command::new(directory.join(if cfg!(windows) {
                "pytexmd-backend.exe"
            } else {
                "pytexmd-backend"
            }));
        }
        let data = match std::env::var_os("PYTEXMD_APP_DATA") {
            Some(path) => PathBuf::from(path),
            None => app.path().app_data_dir()?,
        };
        std::fs::create_dir_all(&data)?;
        command
            .env("PYTEXMD_APP_DATA", data)
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        let mut child = command.spawn()?;
        let stdin = child.stdin.take().ok_or("Backend stdin unavailable")?;
        let stdout = child.stdout.take().ok_or("Backend stdout unavailable")?;
        let stderr = child.stderr.take().ok_or("Backend stderr unavailable")?;
        let pending: Pending = Arc::new(Mutex::new(HashMap::new()));
        let reader_pending = pending.clone();
        let handle = app.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines() {
                let Ok(line) = line else { break };
                let Ok(message) = serde_json::from_str::<Value>(&line) else {
                    let _ = handle.emit(
                        "backend-event",
                        json!({"event":"log","data":{"text":line + "\n"}}),
                    );
                    continue;
                };
                if let Some(id) = message.get("id").and_then(Value::as_u64) {
                    if let Some(sender) = reader_pending.lock().unwrap().remove(&id) {
                        let result =
                            if let Some(error) = message.get("error").and_then(Value::as_str) {
                                Err(error.to_owned())
                            } else {
                                Ok(message.get("result").cloned().unwrap_or(Value::Null))
                            };
                        let _ = sender.send(result);
                    }
                } else if message.get("event").is_some() {
                    let _ = handle.emit("backend-event", message);
                }
            }
            for (_, sender) in reader_pending.lock().unwrap().drain() {
                let _ = sender.send(Err("The Python backend stopped unexpectedly".into()));
            }
            let _ = handle.emit("backend-event", json!({"event":"stopped","data":{}}));
        });
        let handle = app.clone();
        std::thread::spawn(move || {
            for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                let _ = handle.emit(
                    "backend-event",
                    json!({"event":"log","data":{"text":line + "\n"}}),
                );
            }
        });
        Ok(Self {
            child: Mutex::new(child),
            stdin: Mutex::new(Some(stdin)),
            pending,
            sequence: AtomicU64::new(1),
        })
    }

    fn stop(&self) {
        // Closing stdin asks Python to cancel its worker and stop the local server.
        self.stdin.lock().unwrap().take();
        let mut child = self.child.lock().unwrap();
        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            if child.try_wait().ok().flatten().is_some() {
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

#[tauri::command]
async fn backend_request(
    backend: State<'_, Backend>,
    method: String,
    params: Value,
) -> Result<Value, String> {
    let id = backend.sequence.fetch_add(1, Ordering::Relaxed);
    let (sender, receiver) = oneshot::channel();
    backend.pending.lock().unwrap().insert(id, sender);
    let payload = json!({"id":id,"method":method,"params":params}).to_string() + "\n";
    let written = {
        let mut input = backend.stdin.lock().unwrap();
        match input.as_mut() {
            Some(stdin) => stdin
                .write_all(payload.as_bytes())
                .and_then(|_| stdin.flush())
                .map_err(|error| error.to_string()),
            None => Err("Backend is shutting down".to_owned()),
        }
    };
    if let Err(error) = written {
        backend.pending.lock().unwrap().remove(&id);
        return Err(error);
    }
    match tokio::time::timeout(Duration::from_secs(3600), receiver).await {
        Ok(Ok(result)) => result,
        Ok(Err(_)) => Err("Backend response channel closed".into()),
        Err(_) => {
            backend.pending.lock().unwrap().remove(&id);
            Err("Backend request timed out".into())
        }
    }
}

#[tauri::command]
fn quit_app(app: tauri::AppHandle) {
    app.exit(0);
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            app.manage(Backend::start(app.handle())?);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![backend_request, quit_app])
        .build(tauri::generate_context!())
        .expect("Could not start PyTeXmd Desktop");
    app.run(|handle, event| {
        if let tauri::RunEvent::Exit = event {
            if let Some(backend) = handle.try_state::<Backend>() {
                backend.stop();
            }
        }
    });
}
