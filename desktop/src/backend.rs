//! The Python backend: start it, talk to it line by line, and make sure it ends.

use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use serde::Deserialize;

/// Running jobs are paused first; after this long the backend is ended the hard way.
const STOP_LIMIT: Duration = Duration::from_secs(35);

#[derive(Debug, Deserialize, PartialEq)]
#[serde(tag = "event", rename_all = "lowercase")]
pub enum Event {
    Ready {
        url: String,
        log_dir: String,
    },
    Error {
        message: String,
        log_dir: String,
    },
    Busy {
        question: Option<String>,
    },
    /// Answer to "update?": ready, or why not now.
    Update {
        problem: Option<String>,
    },
    /// The process ended. Never sent by the backend itself.
    #[serde(skip)]
    Gone,
}

pub fn parse(line: &str) -> Option<Event> {
    serde_json::from_str(line.trim()).ok()
}

#[derive(Default)]
pub struct Backend {
    running: Mutex<Option<(Child, ChildStdin)>>,
}

impl Backend {
    pub fn start(
        &self,
        mut command: Command,
        on_event: impl Fn(Event) + Send + 'static,
    ) -> std::io::Result<()> {
        command
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x0800_0000); // CREATE_NO_WINDOW
        }
        let mut child = command.spawn()?;
        let stdin = child.stdin.take().expect("stdin is piped");
        let stdout = child.stdout.take().expect("stdout is piped");
        *self.running.lock().unwrap() = Some((child, stdin));
        thread::spawn(move || {
            for line in BufReader::new(stdout).lines() {
                match line {
                    Ok(line) => {
                        if let Some(event) = parse(&line) {
                            on_event(event)
                        }
                    }
                    Err(_) => break,
                }
            }
            on_event(Event::Gone);
        });
        Ok(())
    }

    pub fn say(&self, command: &str) -> bool {
        match self.running.lock().unwrap().as_mut() {
            Some((_, stdin)) => writeln!(stdin, "{command}")
                .and_then(|()| stdin.flush())
                .is_ok(),
            None => false,
        }
    }

    /// Ask it to stop and wait. Blocks: call it from its own thread.
    pub fn stop(&self) {
        self.say("stop");
        let Some((mut child, stdin)) = self.running.lock().unwrap().take() else {
            return;
        };
        drop(stdin);
        let begun = Instant::now();
        while begun.elapsed() < STOP_LIMIT {
            if !matches!(child.try_wait(), Ok(None)) {
                return;
            }
            thread::sleep(Duration::from_millis(50));
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

/// Where the backend is: next to the installed app, or this repository during development.
pub fn command(resources: Option<PathBuf>) -> Command {
    if cfg!(debug_assertions) {
        let repo = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("..");
        let mut c = Command::new("uv");
        c.args(["run", "--no-sync", "cratewise", "app", "--shell"])
            .current_dir(repo);
        return c;
    }
    let name = if cfg!(windows) {
        "Cratewise-server.exe"
    } else {
        "Cratewise-server"
    };
    let mut c = Command::new(resources.unwrap_or_default().join("server").join(name));
    c.arg("--shell");
    c
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_the_messages_of_the_backend() {
        assert_eq!(
            parse(r#"{"event": "ready", "url": "http://127.0.0.1:8765", "log_dir": "x"}"#),
            Some(Event::Ready {
                url: "http://127.0.0.1:8765".into(),
                log_dir: "x".into()
            })
        );
        assert_eq!(
            parse(r#"{"event": "busy", "question": null}"#),
            Some(Event::Busy { question: None })
        );
        assert_eq!(parse("something a library printed"), None);
    }
}
