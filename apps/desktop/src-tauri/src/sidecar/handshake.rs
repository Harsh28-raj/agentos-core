//! The one JSON line the backend prints on stdout when started with `--handshake` (SPEC-P1.3).

use serde::Deserialize;

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
pub struct Handshake {
    pub port: u16,
    pub token: String,
}

#[derive(Deserialize)]
struct Line {
    event: String,
    port: u16,
    token: String,
}

/// Parses and validates a handshake line; `None` for anything else (log output, garbage, an empty token).
pub fn parse(line: &str) -> Option<Handshake> {
    let parsed: Line = serde_json::from_str(line.trim()).ok()?;
    (parsed.event == "handshake" && !parsed.token.is_empty() && parsed.port != 0)
        .then_some(Handshake { port: parsed.port, token: parsed.token })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_a_valid_line() {
        let line = r#"{"event":"handshake","port":4321,"token":"abc"}"#;
        assert_eq!(parse(line), Some(Handshake { port: 4321, token: "abc".into() }));
    }

    #[test]
    fn rejects_everything_else() {
        for line in [
            "INFO: Started server process",
            r#"{"event":"other","port":1,"token":"t"}"#,
            r#"{"event":"handshake","port":1,"token":""}"#,
            r#"{"event":"handshake","port":0,"token":"t"}"#,
            r#"{"event":"handshake","token":"t"}"#,
        ] {
            assert_eq!(parse(line), None, "{line}");
        }
    }
}
