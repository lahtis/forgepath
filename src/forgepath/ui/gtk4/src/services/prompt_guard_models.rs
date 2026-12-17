use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Stdio},
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    time::{Duration, Instant},
};

use super::model_download::{DownloadHandle, DownloadProgress};

const FILES: [&str; 5] = [
    "config.json",
    "special_tokens_map.json",
    "tokenizer.json",
    "tokenizer_config.json",
    "model.safetensors",
];

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Model {
    Small,
    Large,
}

impl Model {
    pub const ALL: [Self; 2] = [Self::Small, Self::Large];

    pub fn name(self) -> &'static str {
        match self {
            Self::Small => "Llama-Prompt-Guard-2-22M",
            Self::Large => "Llama-Prompt-Guard-2-86M",
        }
    }

    fn revision(self) -> &'static str {
        match self {
            Self::Small => "11614a155199674a0a95e6602d6ab0417b790ed0",
            Self::Large => "a8ded8e697ce7c355e395a0df51f94adb4a2fd27",
        }
    }

    pub fn page(self) -> String {
        format!("https://huggingface.co/meta-llama/{}", self.name())
    }

    pub fn directory(self) -> Option<PathBuf> {
        Some(
            dirs::cache_dir()?
                .join("forgepath/ui/gtk4/models/prompt-guard")
                .join(self.name()),
        )
    }

    pub fn installed(self) -> Option<PathBuf> {
        self.directory().filter(|path| complete(path))
    }
}

fn complete(path: &Path) -> bool {
    FILES.iter().all(|file| {
        fs::metadata(path.join(file)).is_ok_and(|entry| entry.is_file() && entry.len() > 0)
    })
}

pub fn available_memory_mib() -> Option<u64> {
    let meminfo = fs::read_to_string("/proc/meminfo").ok()?;
    meminfo.lines().find_map(|line| {
        let value = line
            .strip_prefix("MemAvailable:")?
            .split_whitespace()
            .next()?;
        value.parse::<u64>().ok().map(|kib| kib / 1024)
    })
}

pub fn recommended(available_mib: Option<u64>, threads: usize) -> Model {
    // Conservative rule of thumb for the CPU-based Transformers runner.
    if available_mib.is_some_and(|memory| memory >= 4096) && threads >= 4 {
        Model::Large
    } else {
        Model::Small
    }
}

pub fn start(model: Model, forgepath_bin: Option<&Path>) -> Result<DownloadHandle, String> {
    let target = model.directory().ok_or("no-cache")?;
    let executable = forgepath_bin
        .and_then(Path::parent)
        .filter(|parent| !parent.as_os_str().is_empty())
        .map(|parent| parent.join("hf"))
        .filter(|candidate| candidate.is_file())
        .unwrap_or_else(|| PathBuf::from("hf"));
    let (tx, rx) = mpsc::channel();
    let cancel = Arc::new(AtomicBool::new(false));
    let cancelled = cancel.clone();
    std::thread::spawn(move || {
        let result = download(model, &executable, &target, &cancelled);
        let _ = tx.send(DownloadProgress {
            fraction: result.is_ok().then_some(1.0),
            downloaded_bytes: None,
            total_bytes: None,
            text: result.as_ref().err().copied().unwrap_or("").into(),
            done: true,
            success: result.is_ok(),
        });
    });
    Ok(DownloadHandle { rx, cancel })
}

fn download(
    model: Model,
    executable: &Path,
    target: &Path,
    cancel: &AtomicBool,
) -> Result<(), &'static str> {
    if complete(target) {
        return Ok(());
    }
    let parent = target.parent().ok_or("no-cache")?;
    fs::create_dir_all(parent).map_err(|_| "no-cache")?;
    let staging = tempfile::Builder::new()
        .prefix(".prompt-guard-")
        .tempdir_in(parent)
        .map_err(|_| "no-cache")?;
    let mut child = Command::new(executable)
        .args(["download", &format!("meta-llama/{}", model.name())])
        .args(FILES)
        .args(["--revision", model.revision(), "--local-dir"])
        .arg(staging.path())
        .args(["--quiet", "--max-workers", "2"])
        .env("HF_ENDPOINT", "https://huggingface.co")
        .env("HF_HUB_DOWNLOAD_TIMEOUT", "30")
        .env("HF_HUB_ETAG_TIMEOUT", "15")
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .map_err(|_| "missing-cli")?;
    let deadline = Instant::now() + Duration::from_secs(30 * 60);
    loop {
        if cancel.load(Ordering::Relaxed) || Instant::now() >= deadline {
            let _ = child.kill();
            let _ = child.wait();
            return Err(if cancel.load(Ordering::Relaxed) {
                "cancelled"
            } else {
                "download-failed"
            });
        }
        match child.try_wait() {
            Ok(Some(status)) if status.success() => break,
            Ok(Some(_)) => return Err("download-failed"),
            Ok(None) => std::thread::sleep(Duration::from_millis(100)),
            Err(_) => {
                let _ = child.kill();
                let _ = child.wait();
                return Err("download-failed");
            }
        }
    }
    if cancel.load(Ordering::Relaxed) {
        return Err("cancelled");
    }
    if !complete(staging.path()) {
        return Err("download-failed");
    }
    if fs::rename(staging.path(), target).is_err() && !complete(target) {
        return Err("no-cache");
    }
    Ok(())
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    #[test]
    fn recommends_according_to_available_cpu_and_memory() {
        assert!(recommended(None, 12) == Model::Small);
        assert!(recommended(Some(4096), 2) == Model::Small);
        assert!(recommended(Some(4095), 8) == Model::Small);
        assert!(recommended(Some(4096), 4) == Model::Large);
    }

    #[test]
    fn only_publishes_a_complete_download() {
        let root = tempfile::tempdir().unwrap();
        let executable = root.path().join("hf-fixture");
        let target = root.path().join("model");
        let cancel = AtomicBool::new(false);
        let write_fixture = |script: &str| {
            fs::write(&executable, script).unwrap();
            fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();
        };
        write_fixture("#!/bin/sh\nexit 0\n");
        assert_eq!(
            download(Model::Small, &executable, &target, &cancel),
            Err("download-failed")
        );
        assert!(!target.exists());
        write_fixture(
            r#"#!/bin/sh
set -eu
[ "$1" = download ]
[ "$2" = meta-llama/Llama-Prompt-Guard-2-22M ]
while [ "$1" != "--local-dir" ]; do shift; done
for file in config.json special_tokens_map.json tokenizer.json tokenizer_config.json model.safetensors; do
    printf fixture > "$2/$file"
done
"#,
        );
        download(Model::Small, &executable, &target, &cancel).unwrap();
        assert!(complete(&target));
    }
}
