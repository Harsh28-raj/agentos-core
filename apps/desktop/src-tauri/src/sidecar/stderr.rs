//! Rolling tail of the backend's stderr, shown when it fails to start.
//! Ported from OpenJarvis `frontend/src-tauri/src/lib.rs` (`spawn_jarvis_stderr_drainer`, commit 2e3203b,
//! Apache-2.0; see NOTICE). Draining also keeps the pipe from filling and blocking the child.

use std::sync::{Arc, Mutex};

use tokio::io::{AsyncRead, AsyncReadExt};

pub const TAIL_LIMIT: usize = 16 * 1024;

#[derive(Clone, Default)]
pub struct Tail(Arc<Mutex<Vec<u8>>>);

impl Tail {
    pub fn push(&self, bytes: &[u8]) {
        let Ok(mut buf) = self.0.lock() else { return };
        buf.extend_from_slice(bytes);
        if buf.len() > TAIL_LIMIT {
            let excess = buf.len() - TAIL_LIMIT;
            buf.drain(..excess);
        }
    }

    pub fn text(&self) -> String {
        self.0.lock().map(|buf| String::from_utf8_lossy(&buf).trim().to_string()).unwrap_or_default()
    }

    pub fn clear(&self) {
        if let Ok(mut buf) = self.0.lock() {
            buf.clear();
        }
    }
}

/// Reads `stream` until EOF into `tail`. Ends when the child closes the pipe (i.e. exits).
pub fn drain<R: AsyncRead + Unpin + Send + 'static>(mut stream: R, tail: Tail) {
    tauri::async_runtime::spawn(async move {
        let mut chunk = [0u8; 4096];
        while let Ok(n) = stream.read(&mut chunk).await {
            if n == 0 {
                break;
            }
            tail.push(&chunk[..n]);
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn keeps_only_the_last_bytes() {
        let tail = Tail::default();
        tail.push(&vec![b'a'; TAIL_LIMIT]);
        tail.push(b"end");
        let text = tail.text();
        assert_eq!(text.len(), TAIL_LIMIT);
        assert!(text.ends_with("end"));
        tail.clear();
        assert_eq!(tail.text(), "");
    }
}
