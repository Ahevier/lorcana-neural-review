//! Line-oriented guest for the Lorcana lab referee.
//!
//! stdin: one JSON message per line. stdout: exactly one JSON reply per line.
//! Logs go to stderr. Every decide answers with the first offered action id.

use std::io::{self, BufRead, Write};

use lorcana_guest::Session;

fn main() {
    let mut session = Session::new();
    let self_check = std::env::var("LORCANA_SELF_CHECK")
        .ok()
        .map(|v| matches!(v.as_str(), "1" | "true" | "yes" | "on"))
        .unwrap_or(false);
    session.set_self_check(self_check);
    eprintln!("engine stub: first offered action, self-check {self_check}");
    let stdin = io::stdin();
    for line in stdin.lock().lines() {
        let line = match line {
            Ok(line) => line,
            Err(err) => {
                eprintln!("stdin: {err}");
                break;
            }
        };
        if line.trim().is_empty() {
            continue;
        }
        let message: serde_json::Value = match serde_json::from_str(&line) {
            Ok(value) => value,
            Err(err) => {
                eprintln!("bad json: {err}");
                continue;
            }
        };
        let reply = session.reply_isolated(&message);
        let encoded = serde_json::to_string(&reply).unwrap_or_else(|_| "{\"type\":\"ok\"}".into());
        println!("{encoded}");
        let _ = io::stdout().flush();
        if message.get("type").and_then(|v| v.as_str()) == Some("bye") {
            break;
        }
    }
}
