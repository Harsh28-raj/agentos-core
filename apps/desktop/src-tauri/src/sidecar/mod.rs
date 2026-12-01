//! Backend supervisor (SPEC-P1.3): start the backend, wait for its handshake and `/health`, restart it with
//! back-off when it dies, and stop it (whole process tree) when the shell quits.
//!
//! Ported ideas from OpenJarvis `frontend/src-tauri/src/lib.rs` (commit 2e3203b, Apache-2.0, see NOTICE):
//! kill-on-drop children, a rolling stderr tail, and a health wait that also notices an early exit.

mod backoff;
mod command;
mod handshake;
mod job;
mod net;
mod stderr;

use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use serde::Serialize;
use tokio::io::{AsyncBufReadExt, BufReader};
use tokio::process::{Child, ChildStdin};
use tokio::sync::watch;
use tokio::time::{sleep, timeout};

use backoff::{Backoff, Decision};
pub use command::Launcher;

const HANDSHAKE_TIMEOUT: Duration = Duration::from_secs(60); // first start runs migrations
const HEALTH_TIMEOUT: Duration = Duration::from_secs(60);
const HEALTH_POLL: Duration = Duration::from_millis(250);
const GRACEFUL_STOP: Duration = Duration::from_secs(4); // backend hard-exits 5 s after stdin closes
const EXIT_STATUS_WAIT: Duration = Duration::from_secs(1);

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Starting,
    Ready,
    Restarting,
    Failed,
    Stopped,
}

/// What the UI sees (`backend_status` command and `backend://status` event).
#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct BackendStatus {
    pub state: State,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub base_url: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub token: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub attempt: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub stderr_tail: Option<String>,
}

impl BackendStatus {
    fn bare(state: State) -> Self {
        Self { state, base_url: None, token: None, attempt: None, reason: None, stderr_tail: None }
    }
}

pub type StatusSink = Arc<dyn Fn(&BackendStatus) + Send + Sync>;

/// A started, healthy backend.
struct Running {
    child: Child,
    stdin: Option<ChildStdin>,
    job: job::Job,
}

#[derive(Clone)]
pub struct Supervisor {
    launcher: Launcher,
    status: Arc<Mutex<BackendStatus>>,
    sink: StatusSink,
    stop_tx: Arc<Mutex<Option<watch::Sender<bool>>>>,
    task: Arc<tokio::sync::Mutex<Option<tauri::async_runtime::JoinHandle<()>>>>,
    tail: stderr::Tail,
}

impl Supervisor {
    /// Supervisor for the backend this machine should run (see `command::program`).
    pub fn new(sink: StatusSink) -> Self {
        Self::with_launcher(Launcher::for_this_machine(), sink)
    }

    pub fn with_launcher(launcher: Launcher, sink: StatusSink) -> Self {
        Self {
            launcher,
            status: Arc::new(Mutex::new(BackendStatus::bare(State::Stopped))),
            sink,
            stop_tx: Arc::new(Mutex::new(None)),
            task: Arc::new(tokio::sync::Mutex::new(None)),
            tail: stderr::Tail::default(),
        }
    }

    pub fn status(&self) -> BackendStatus {
        self.status.lock().map(|s| s.clone()).unwrap_or_else(|_| BackendStatus::bare(State::Failed))
    }

    /// Starts the supervision loop (stops a previous one first).
    pub async fn start(&self) {
        self.stop().await;
        let (tx, rx) = watch::channel(false);
        if let Ok(mut slot) = self.stop_tx.lock() {
            *slot = Some(tx);
        }
        let this = self.clone();
        let handle = tauri::async_runtime::spawn(async move { this.run(rx).await });
        *self.task.lock().await = Some(handle);
    }

    /// Stops the backend (gracefully, then the whole process tree) and waits for the loop to end.
    pub async fn stop(&self) {
        let tx = self.stop_tx.lock().ok().and_then(|mut slot| slot.take());
        if let Some(tx) = tx {
            let _ = tx.send(true);
        }
        if let Some(handle) = self.task.lock().await.take() {
            let _ = handle.await;
        }
    }

    fn set(&self, status: BackendStatus) {
        if let Ok(mut current) = self.status.lock() {
            *current = status.clone();
        }
        (self.sink)(&status);
    }

    async fn run(&self, mut stop: watch::Receiver<bool>) {
        let mut backoff = Backoff::default();
        let mut attempt = 0;
        loop {
            let state = if attempt == 0 { State::Starting } else { State::Restarting };
            self.set(BackendStatus { attempt: (attempt > 0).then_some(attempt), ..BackendStatus::bare(state) });

            let reason = tokio::select! {
                _ = stop.changed() => { self.set(BackendStatus::bare(State::Stopped)); return; }
                launched = self.launch() => match launched {
                    Ok((running, ready)) => {
                        backoff.reset();
                        self.set(ready);
                        match self.watch(running, &mut stop).await {
                            None => { self.set(BackendStatus::bare(State::Stopped)); return; }
                            Some(reason) => reason,
                        }
                    }
                    Err(reason) => reason,
                },
            };

            match backoff.record_failure(Instant::now()) {
                Decision::GiveUp => {
                    self.set(BackendStatus {
                        reason: Some(reason),
                        stderr_tail: Some(self.tail.text()).filter(|t| !t.is_empty()),
                        ..BackendStatus::bare(State::Failed)
                    });
                    return;
                }
                Decision::Retry { attempt: next, delay } => {
                    attempt = next;
                    tokio::select! {
                        _ = stop.changed() => { self.set(BackendStatus::bare(State::Stopped)); return; }
                        _ = sleep(delay) => {}
                    }
                }
            }
        }
    }

    /// Spawns the backend, reads its handshake, waits for `/health`. Errors are user-facing reasons.
    async fn launch(&self) -> Result<(Running, BackendStatus), String> {
        self.tail.clear();
        let port = net::free_port().map_err(|e| format!("no free local port: {e}"))?;
        let job = job::Job::new().map_err(|e| format!("could not create a job object: {e}"))?;
        let mut child = self.launcher.command(port).spawn().map_err(|e| {
            format!("could not start the backend ({}): {e}. Is it installed?", self.launcher.program.display())
        })?;
        job.assign(job::process_ref(&child)).map_err(|e| format!("could not track the backend process: {e}"))?;
        if let Some(err) = child.stderr.take() {
            stderr::drain(err, self.tail.clone());
        }
        let stdout = child.stdout.take().ok_or("backend stdout not captured")?;
        let mut running = Running { stdin: child.stdin.take(), child, job };

        let handshake = match timeout(HANDSHAKE_TIMEOUT, read_handshake(stdout)).await {
            Ok(Some(handshake)) if handshake.port == port => handshake,
            Ok(Some(_)) => return Err(shutdown(running, "backend reported a different port").await),
            Ok(None) => {
                let reason = exit_reason(&mut running.child, "before the handshake").await;
                return Err(shutdown(running, &reason).await);
            }
            Err(_) => return Err(shutdown(running, "backend did not answer within 60 s").await),
        };

        let deadline = Instant::now() + HEALTH_TIMEOUT;
        loop {
            if let Ok(Some(_)) = running.child.try_wait() {
                return Err(exit_reason(&mut running.child, "during startup").await);
            }
            if net::health_ok(port).await {
                break;
            }
            if Instant::now() >= deadline {
                return Err(shutdown(running, "backend did not become healthy within 60 s").await);
            }
            sleep(HEALTH_POLL).await;
        }

        let ready = BackendStatus {
            base_url: Some(format!("http://127.0.0.1:{port}")),
            token: Some(handshake.token),
            ..BackendStatus::bare(State::Ready)
        };
        Ok((running, ready))
    }

    /// Waits until the backend exits (→ `Some(reason)`) or a stop is requested (→ `None`, backend stopped).
    async fn watch(&self, mut running: Running, stop: &mut watch::Receiver<bool>) -> Option<String> {
        tokio::select! {
            status = running.child.wait() => Some(match status {
                Ok(s) => format!("backend stopped unexpectedly ({s})"),
                Err(e) => format!("lost track of the backend: {e}"),
            }),
            _ = stop.changed() => { stop_gracefully(running).await; None }
        }
    }
}

/// Reads stdout lines until the handshake; keeps draining the pipe afterwards so the child never blocks on it.
async fn read_handshake(stdout: tokio::process::ChildStdout) -> Option<handshake::Handshake> {
    let mut lines = BufReader::new(stdout).lines();
    while let Ok(Some(line)) = lines.next_line().await {
        if let Some(found) = handshake::parse(&line) {
            tauri::async_runtime::spawn(async move { while let Ok(Some(_)) = lines.next_line().await {} });
            return Some(found);
        }
    }
    None
}

/// Why the backend went away. Waits briefly for the exit status: stdout can reach EOF a moment before the OS
/// reports the exit (seen on Windows), and "exited (code 3)" is more useful than "closed its output".
async fn exit_reason(child: &mut Child, when: &str) -> String {
    match timeout(EXIT_STATUS_WAIT, child.wait()).await {
        Ok(Ok(status)) => format!("backend exited {when} ({status})"),
        _ => format!("backend closed its output {when}"),
    }
}

/// Close stdin (the backend shuts down cleanly), wait briefly, then end the whole process tree.
async fn stop_gracefully(mut running: Running) {
    drop(running.stdin.take());
    if timeout(GRACEFUL_STOP, running.child.wait()).await.is_err() {
        running.job.terminate();
        let _ = running.child.kill().await;
    }
}

async fn shutdown(running: Running, reason: &str) -> String {
    stop_gracefully(running).await;
    reason.to_string()
}

#[cfg(test)]
mod tests;
