//! Local networking helpers: a free port and a minimal `/health` probe.
//! Raw HTTP/1.1 over `TcpStream` keeps an HTTP client crate (and its TLS stack) out of the installer.

use std::net::{Ipv4Addr, SocketAddr, TcpListener};
use std::time::Duration;

use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpStream;
use tokio::time::timeout;

const PROBE_TIMEOUT: Duration = Duration::from_secs(2);

/// A port that was free a moment ago. If the backend loses the race for it, it exits early and the
/// supervisor retries with a new port.
pub fn free_port() -> std::io::Result<u16> {
    let listener = TcpListener::bind(SocketAddr::from((Ipv4Addr::LOCALHOST, 0)))?;
    Ok(listener.local_addr()?.port())
}

/// True when `GET /health` on 127.0.0.1:`port` answers `200`.
pub async fn health_ok(port: u16) -> bool {
    timeout(PROBE_TIMEOUT, probe(port)).await.unwrap_or(false)
}

async fn probe(port: u16) -> bool {
    let Ok(mut stream) = TcpStream::connect((Ipv4Addr::LOCALHOST, port)).await else { return false };
    let request = "GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n";
    if stream.write_all(request.as_bytes()).await.is_err() {
        return false;
    }
    let mut head = [0u8; 32];
    let Ok(n) = stream.read(&mut head).await else { return false };
    status_is_ok(&head[..n])
}

fn status_is_ok(head: &[u8]) -> bool {
    std::str::from_utf8(head)
        .ok()
        .and_then(|text| text.split_whitespace().nth(1))
        .is_some_and(|code| code == "200")
}

#[cfg(test)]
mod tests {
    use super::*;
    use tokio::net::TcpListener as AsyncListener;

    async fn serve_once(response: &'static str) -> u16 {
        let listener = AsyncListener::bind((Ipv4Addr::LOCALHOST, 0)).await.expect("bind");
        let port = listener.local_addr().expect("addr").port();
        tokio::spawn(async move {
            if let Ok((mut socket, _)) = listener.accept().await {
                let mut buf = [0u8; 256];
                let _ = socket.read(&mut buf).await;
                let _ = socket.write_all(response.as_bytes()).await;
            }
        });
        port
    }

    #[tokio::test]
    async fn healthy_on_200() {
        let port = serve_once("HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\nok").await;
        assert!(health_ok(port).await);
    }

    #[tokio::test]
    async fn unhealthy_on_503_or_closed_port() {
        let port = serve_once("HTTP/1.1 503 Service Unavailable\r\n\r\n").await;
        assert!(!health_ok(port).await);
        let closed = free_port().expect("port");
        assert!(!health_ok(closed).await);
    }

    #[test]
    fn free_port_is_nonzero() {
        assert_ne!(free_port().expect("port"), 0);
    }
}
