//! The shipped guest must start with no card files beside it.

use std::io::{BufRead, BufReader, Write};
use std::process::{Command, Stdio};

#[test]
fn guest_binary_runs_from_an_empty_directory() {
    let bin = env!("CARGO_BIN_EXE_lorcana-guest");
    let dir = std::env::temp_dir().join(format!(
        "lorcana-guest-empty-{}-{}",
        std::process::id(),
        std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .unwrap()
            .as_nanos()
    ));
    std::fs::create_dir_all(&dir).unwrap();
    assert!(std::fs::read_dir(&dir).unwrap().next().is_none());

    let mut child = Command::new(bin)
        .current_dir(&dir)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .expect("spawn guest");
    let mut stdin = child.stdin.take().unwrap();
    let mut stdout = BufReader::new(child.stdout.take().unwrap());

    writeln!(
        stdin,
        r#"{{"type":"hello","protocol":"lorcana-guest/1","referee":"lorcana-lab","decision_timeout_seconds":30.0}}"#
    )
    .unwrap();
    stdin.flush().unwrap();

    let mut line = String::new();
    stdout.read_line(&mut line).expect("hello reply");
    let reply: serde_json::Value = serde_json::from_str(line.trim()).expect("json reply");
    assert_eq!(reply["type"], "hello");
    assert_eq!(reply["protocol"], "lorcana-guest/1");

    writeln!(stdin, r#"{{"type":"bye"}}"#).unwrap();
    drop(stdin);
    let status = child.wait().expect("wait");
    let err = child.stderr.take().unwrap();
    let stderr = std::io::read_to_string(err).unwrap_or_default();
    assert!(
        status.success(),
        "guest exited {status:?}\n{stderr}"
    );
    assert!(
        !stderr.contains("cards.json") && !stderr.contains("panicked"),
        "guest looked for card files:\n{stderr}"
    );
    let _ = std::fs::remove_dir_all(&dir);
}
