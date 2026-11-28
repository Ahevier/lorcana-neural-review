//! Bakes the engine's git commit into the planner (crate::record tags every self-play game
//! with it): PLANNER_GIT_COMMIT (40 hex digits, or "unknown" outside a git checkout),
//! PLANNER_GIT_DIRTY ("true" when tracked files differ from that commit, "false", or
//! "unknown"), PLANNER_RUSTC and PLANNER_PROFILE.
//!
//! The script reruns when HEAD, the branch refs or the index move, and when anything under
//! crates/ or data/ changes, so the flag follows edits and commits. (An edit elsewhere, say
//! to docs/, shows up at the next commit or index change.)

use std::path::Path;
use std::process::Command;

fn run(cmd: &str, args: &[&str], dir: &Path) -> Option<String> {
    let out = Command::new(cmd).args(args).current_dir(dir).output().ok()?;
    if !out.status.success() {
        return None;
    }
    Some(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

fn main() {
    let manifest = std::env::var("CARGO_MANIFEST_DIR").expect("CARGO_MANIFEST_DIR");
    let crate_dir = Path::new(&manifest);
    let root = crate_dir.join("../..");
    let git = |args: &[&str]| run("git", args, &root);

    let commit = git(&["rev-parse", "HEAD"]).filter(|c| c.len() == 40).unwrap_or_else(|| "unknown".into());
    let dirty = if commit == "unknown" {
        "unknown".to_string()
    } else {
        // --no-optional-locks: status must not rewrite the index this script watches.
        match git(&["--no-optional-locks", "status", "--porcelain", "--untracked-files=no"]) {
            Some(s) if s.is_empty() => "false".into(),
            Some(_) => "true".into(),
            None => "unknown".into(),
        }
    };
    let rustc = std::env::var("RUSTC").unwrap_or_else(|_| "rustc".into());
    let rustc_version = run(&rustc, &["--version"], crate_dir).unwrap_or_else(|| "unknown".into());
    let profile = format!(
        "{} (opt-level {})",
        std::env::var("PROFILE").unwrap_or_default(),
        std::env::var("OPT_LEVEL").unwrap_or_default()
    );
    println!("cargo:rustc-env=PLANNER_GIT_COMMIT={commit}");
    println!("cargo:rustc-env=PLANNER_GIT_DIRTY={dirty}");
    println!("cargo:rustc-env=PLANNER_RUSTC={rustc_version}");
    println!("cargo:rustc-env=PLANNER_PROFILE={profile}");

    // Rerun when the commit, the branch or the index changes (a commit always rewrites the
    // index). Only files that exist: Cargo treats a missing one as always changed.
    let mut watch = Vec::new();
    if let Some(dir) = git(&["rev-parse", "--absolute-git-dir"]) {
        watch.push(format!("{dir}/HEAD"));
        watch.push(format!("{dir}/index"));
    }
    if let Some(common) = git(&["rev-parse", "--path-format=absolute", "--git-common-dir"]) {
        if let Some(branch) = git(&["symbolic-ref", "-q", "HEAD"]) {
            watch.push(format!("{common}/{branch}"));
        }
        watch.push(format!("{common}/packed-refs"));
    }
    for f in watch.iter().filter(|f| Path::new(f).exists()) {
        println!("cargo:rerun-if-changed={f}");
    }
    // ...and when a file that goes into the build changes (directories are scanned whole).
    for p in ["crates", "data", "Cargo.toml", "Cargo.lock"] {
        println!("cargo:rerun-if-changed={}", root.join(p).display());
    }
    println!("cargo:rerun-if-changed=build.rs");
}
