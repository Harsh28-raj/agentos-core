//! End-to-end supervisor tests against a fake backend (a small Python script speaking the SPEC-P1.3 protocol:
//! handshake line, `/health`, exit when stdin closes). Skipped when no Python is on PATH.

use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use std::time::Duration;

use super::*;

const FAKE_BACKEND: &str = r#"
import http.server, json, sys, threading
port = int(sys.argv[sys.argv.index("--port") + 1])
mode = sys.argv[1]
if mode == "crash":
    sys.exit(3)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.path == "/health" else 404); self.end_headers(); self.wfile.write(b"ok")
    def log_message(self, *a): pass
server = http.server.ThreadingHTTPServer(("127.0.0.1", port), H)
print(json.dumps({"event": "handshake", "port": port, "token": "test-token"}), flush=True)
def watch_parent():
    sys.stdin.buffer.read()
    server.shutdown()
threading.Thread(target=watch_parent, daemon=True).start()
server.serve_forever()
"#;

fn python() -> Option<PathBuf> {
    ["python", "python3"].into_iter().map(PathBuf::from).find(|p| {
        std::process::Command::new(p).arg("--version").output().is_ok_and(|o| o.status.success())
    })
}

fn launcher(mode: &str) -> Option<Launcher> {
    let python = python()?;
    let dir = std::env::temp_dir().join(format!("sidecar-test-{}", std::process::id()));
    std::fs::create_dir_all(&dir).ok()?;
    let script = dir.join("fake_backend.py");
    std::fs::write(&script, FAKE_BACKEND).ok()?;
    Some(Launcher { program: python, prefix_args: vec![script.display().to_string(), mode.to_string()], cwd: None })
}

fn recording_supervisor(launcher: Launcher) -> (Supervisor, Arc<Mutex<Vec<State>>>) {
    let states = Arc::new(Mutex::new(Vec::new()));
    let seen = states.clone();
    let sink: StatusSink = Arc::new(move |s: &BackendStatus| seen.lock().expect("lock").push(s.state));
    (Supervisor::with_launcher(launcher, sink), states)
}

async fn wait_for(supervisor: &Supervisor, state: State, within: Duration) -> bool {
    let deadline = Instant::now() + within;
    while Instant::now() < deadline {
        if supervisor.status().state == state {
            return true;
        }
        sleep(Duration::from_millis(50)).await;
    }
    false
}

#[test]
fn starts_reports_ready_and_stops() {
    let Some(launcher) = launcher("ok") else { return };
    tauri::async_runtime::block_on(async {
        let (supervisor, states) = recording_supervisor(launcher);
        supervisor.start().await;
        assert!(wait_for(&supervisor, State::Ready, Duration::from_secs(20)).await, "{:?}", supervisor.status());
        let ready = supervisor.status();
        assert_eq!(ready.token.as_deref(), Some("test-token"));
        let base_url = ready.base_url.expect("base url");
        let port: u16 = base_url.rsplit(':').next().expect("port").parse().expect("number");
        assert!(net::health_ok(port).await);

        supervisor.stop().await;
        assert_eq!(supervisor.status().state, State::Stopped);
        assert!(!net::health_ok(port).await, "backend still answering after stop");
        assert_eq!(states.lock().expect("lock").first(), Some(&State::Starting));
    });
}

#[test]
fn a_backend_that_keeps_crashing_ends_in_failed_with_a_reason() {
    let Some(launcher) = launcher("crash") else { return };
    tauri::async_runtime::block_on(async {
        let (supervisor, states) = recording_supervisor(launcher);
        supervisor.start().await;
        // 5 failures with 1 + 2 + 4 + 8 s of back-off in between
        assert!(wait_for(&supervisor, State::Failed, Duration::from_secs(40)).await, "{:?}", supervisor.status());
        let failed = supervisor.status();
        assert!(failed.reason.expect("reason").contains("exited"));
        assert!(states.lock().expect("lock").contains(&State::Restarting));
        assert!(failed.token.is_none() && failed.base_url.is_none());
    });
}
