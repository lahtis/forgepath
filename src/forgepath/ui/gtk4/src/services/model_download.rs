//! Per-engine model catalog/download interface with common progress reporting.

use std::sync::{
    atomic::{AtomicBool, Ordering},
    mpsc, Arc,
};

#[derive(Clone, Debug)]
pub struct DownloadProgress {
    pub fraction: Option<f64>,
    pub downloaded_bytes: Option<u64>,
    pub total_bytes: Option<u64>,
    pub text: String,
    pub done: bool,
    pub success: bool,
}

pub struct DownloadHandle {
    pub rx: mpsc::Receiver<DownloadProgress>,
    pub cancel: Arc<AtomicBool>,
}

impl DownloadHandle {
    pub fn cancel(&self) {
        self.cancel.store(true, Ordering::Relaxed);
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum EngineKind {
    Ollama,
    LlamaCpp,
    LocalAI,
    Vllm,
    Sglang,
    GenericOpenAi,
}

impl EngineKind {
    pub fn from_profile(local: bool, base_url: &str) -> Self {
        if !local {
            return Self::GenericOpenAi;
        }
        let b = base_url.to_lowercase();
        if b.contains(":11434") || b.ends_with("/api") || b.contains("/api/") {
            Self::Ollama
        } else if b.contains(":8080") {
            // common llama.cpp default; still treated as llama.cpp/local-file capable
            Self::LlamaCpp
        } else if b.contains(":8081") || b.contains("localai") {
            Self::LocalAI
        } else if b.contains(":8000") {
            Self::Vllm
        } else if b.contains(":30000") {
            Self::Sglang
        } else {
            Self::GenericOpenAi
        }
    }

    pub fn supports_download(self) -> bool {
        matches!(self, Self::Ollama | Self::LlamaCpp | Self::LocalAI)
    }

    pub fn catalog_source(self) -> Option<super::ollama_catalog::CatalogSource> {
        match self {
            Self::Ollama => Some(super::ollama_catalog::CatalogSource::OllamaLibrary),
            Self::LlamaCpp | Self::LocalAI => Some(super::ollama_catalog::CatalogSource::HuggingFaceGguf),
            _ => None,
        }
    }
}

#[derive(Clone, Debug)]
pub struct DownloadRequest {
    pub model: String,      // model id / repo id / filename
    pub host: Option<String>,
    pub base_url: Option<String>,
    pub hf_token: Option<String>,
}

pub fn start_download(kind: EngineKind, req: DownloadRequest) -> Result<DownloadHandle, String> {
    match kind {
        EngineKind::Ollama => start_ollama_pull(&req.model, req.host.as_deref()),
        EngineKind::LlamaCpp => start_hf_download(&req),
        EngineKind::LocalAI => start_localai_import(&req),
        _ => Err("Download is not supported for this engine".into()),
    }
}

fn start_ollama_pull(model: &str, host: Option<&str>) -> Result<DownloadHandle, String> {
    #[cfg(feature = "gui")]
    {
        let (rx, cancel) = super::chat_models::start_ollama_pull(model, host)?;
        // Adapt chat_models::PullProgress into DownloadProgress.
        let (tx2, rx2) = mpsc::channel();
        let cancel2 = cancel.clone();
        std::thread::spawn(move || {
            while let Ok(p) = rx.recv() {
                let (downloaded_bytes, total_bytes) = parse_bytes_pair(&p.text);
                let _ = tx2.send(DownloadProgress {
                    fraction: p.fraction,
                    downloaded_bytes,
                    total_bytes,
                    text: p.text,
                    done: p.done,
                    success: p.success,
                });
                if p.done { break; }
            }
        });
        return Ok(DownloadHandle { rx: rx2, cancel: cancel2 });
    }
    #[cfg(not(feature = "gui"))]
    {
        let _ = (model, host);
        Err("GUI feature disabled".into())
    }
}

fn parse_bytes_pair(text: &str) -> (Option<u64>, Option<u64>) {
    // Looks for patterns like "1.2 GB/2.7 GB" or "123 MB/456 MB"
    let tokens: Vec<&str> = text.split_whitespace().collect();
    for i in 0..tokens.len() {
        if let Some((left, right)) = tokens[i].split_once('/') {
                    // try previous token as number, current as "GB/2.7", next as "GB"
            if i > 0 && i + 1 < tokens.len() {
                if let Ok(ln) = tokens[i - 1].parse::<f64>() {
                    let lu = left; // unit before '/'
                    let ru = tokens[i + 1];
                    if let Ok(rn) = right.parse::<f64>() {
                        let total = to_bytes(rn, ru);
                        let done = to_bytes(ln, lu);
                        if total.is_some() || done.is_some() {
                            return (done, total);
                        }
                    }
                }
            }
            // try "1.2GB/2.7GB"
            if let (Some((ln, lu)), Some((rn, ru))) = (parse_num_unit(left), parse_num_unit(right)) {
                return (to_bytes(ln, lu), to_bytes(rn, ru));
            }
        }
    }
    // fallback: "1.2 GB/2.7 GB" as "1.2" "GB/2.7" "GB"
    for w in tokens.windows(3) {
        if w[1].contains('/') {
            if let Ok(ln) = w[0].parse::<f64>() {
                let mut parts = w[1].splitn(2, '/');
                let lu = parts.next().unwrap_or("");
                let rn_s = parts.next().unwrap_or("");
                if let Ok(rn) = rn_s.parse::<f64>() {
                    let ru = w[2].trim_end_matches(|c: char| !c.is_ascii_alphabetic());
                    return (to_bytes(ln, lu), to_bytes(rn, ru));
                }
            }
        }
    }
    (None, None)
}

fn parse_num_unit(s: &str) -> Option<(f64, &str)> {
    let idx = s.find(|c: char| c.is_ascii_alphabetic())?;
    let (n, u) = s.split_at(idx);
    Some((n.parse().ok()?, u))
}

fn to_bytes(n: f64, unit: &str) -> Option<u64> {
    let u = unit.trim().to_ascii_uppercase();
    let mul = match u.as_str() {
        "B" => 1.0,
        "KB" | "KIB" => 1024.0,
        "MB" | "MIB" => 1024.0 * 1024.0,
        "GB" | "GIB" => 1024.0 * 1024.0 * 1024.0,
        "TB" | "TIB" => 1024.0 * 1024.0 * 1024.0 * 1024.0,
        _ => return None,
    };
    Some((n * mul) as u64)
}

/// Download a model file from Hugging Face (or direct URL) using curl with progress.
/// For llama.cpp/LocalAI style GGUF workflows this gives a local file path in cache.
fn start_hf_download(req: &DownloadRequest) -> Result<DownloadHandle, String> {
    #[cfg(feature = "gui")]
    {
        use std::io::BufReader;
        use std::process::{Command, Stdio};

        let model = req.model.trim().to_string();
        if model.is_empty() {
            return Err("empty model".into());
        }
        // Accept either "owner/repo" (+ optional filename after ::) or a full https URL.
        let (url, filename) = if model.starts_with("https://") || model.starts_with("http://") {
            let name = model.rsplit('/').next().unwrap_or("model.bin").to_string();
            (model.clone(), name)
        } else {
            // owner/repo::file.gguf (explicit file required for direct download)
            let (repo, file) = if let Some((r, f)) = model.split_once("::") {
                (r.to_string(), f.to_string())
            } else {
                return Err("Hugging Face download requires owner/repo::filename.gguf or a direct URL".into());
            };
            if repo.is_empty() || file.is_empty() || file.contains('/') || file.contains("..") {
                return Err("Invalid Hugging Face model reference".into());
            }
            let url = format!("https://huggingface.co/{}/resolve/main/{}", repo, file);
            (url, file)
        };

        let base = dirs::cache_dir().ok_or("no cache dir")?.join("forgepath");
        let cache_dir = base.join("ui").join("gtk4").join("models");
        let old_dir = base.join("models");
        if !cache_dir.exists() && old_dir.exists() {
            if let Some(parent) = cache_dir.parent() {
                let _ = std::fs::create_dir_all(parent);
            }
            if std::fs::rename(&old_dir, &cache_dir).is_err() {
                std::fs::create_dir_all(&cache_dir).map_err(|e| e.to_string())?;
            }
        } else {
            std::fs::create_dir_all(&cache_dir).map_err(|e| e.to_string())?;
        }
        let dest = cache_dir.join(&filename);
        let part = cache_dir.join(format!("{filename}.part"));

        let mut cmd = Command::new("curl");
        cmd.args([
            "--disable", "--noproxy", "*", "--proto", "=http,https",
            "--location", "--fail", "--silent", "--show-error",
            "--progress-bar",
            "--output",
        ]);
        cmd.arg(&part);
        if let Some(token) = req.hf_token.as_deref().filter(|t| !t.trim().is_empty()) {
            cmd.args(["--header", &format!("Authorization: Bearer {}", token.trim())]);
        }
        cmd.arg("--");
        cmd.arg(&url);
        cmd.stdout(Stdio::null());
        cmd.stderr(Stdio::piped());

        let mut child = cmd.spawn().map_err(|e| e.to_string())?;
        let stderr = child.stderr.take().ok_or("no stderr")?;
        let (tx, rx) = mpsc::channel();
        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_flag = cancel.clone();
        let model_name = model.clone();
        std::thread::spawn(move || {
            let mut bytes = BufReader::new(stderr);
            let mut buf = [0u8; 256];
            let mut pending = String::new();
            use std::io::Read;
            loop {
                match bytes.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        pending.push_str(&String::from_utf8_lossy(&buf[..n]));
                        while let Some(pos) = pending.find(['\r', '\n']) {
                            let line = pending[..pos].trim().to_string();
                            pending = pending[pos + 1..].to_string();
                            if line.is_empty() { continue; }
                            if let Some(p) = parse_curl_progress(&line) {
                                let _ = tx.send(p);
                            }
                        }
                    }
                    Err(_) => break,
                }
            }
            let tail = pending.trim();
            if !tail.is_empty() {
                if let Some(p) = parse_curl_progress(tail) { let _ = tx.send(p); }
            }
            let success = loop {
                if cancel_flag.load(Ordering::Relaxed) { let _ = child.kill(); }
                match child.try_wait() {
                    Ok(Some(status)) => break status.success() && !cancel_flag.load(Ordering::Relaxed),
                    Ok(None) => std::thread::sleep(std::time::Duration::from_millis(50)),
                    Err(_) => break false,
                }
            };
            if success {
                let _ = std::fs::rename(&part, &dest);
            } else {
                let _ = std::fs::remove_file(&part);
            }
            let _ = tx.send(DownloadProgress {
                fraction: Some(if success { 1.0 } else { 0.0 }),
                downloaded_bytes: None,
                total_bytes: None,
                text: if success { format!("{} -> {}", model_name, dest.display()) } else { model_name },
                done: true,
                success,
            });
        });
        Ok(DownloadHandle { rx, cancel })
    }
    #[cfg(not(feature = "gui"))]
    {
        let _ = req;
        Err("GUI feature disabled".into())
    }
}

/// Import a model into LocalAI via POST /models/import-uri.
fn start_localai_import(req: &DownloadRequest) -> Result<DownloadHandle, String> {
    #[cfg(feature = "gui")]
    {
        use std::process::{Command, Stdio};
        let base = req.base_url.as_deref().ok_or("missing LocalAI base URL")?.trim().trim_end_matches('/');
        if base.is_empty() { return Err("missing LocalAI base URL".into()); }
        // Accept owner/repo (gallery/hf style) or full URL.
        let uri = if req.model.starts_with("http://") || req.model.starts_with("https://") || req.model.starts_with("huggingface://") {
            req.model.clone()
        } else if req.model.contains('/') {
            format!("huggingface://{}", req.model)
        } else {
            return Err("LocalAI import requires owner/repo or a model URI".into());
        };
        let endpoint = format!("{}/models/import-uri", base.trim_end_matches("/v1"));
        let body = serde_json::json!({"uri": uri}).to_string();
        let mut cmd = Command::new("curl");
        cmd.args([
            "--disable", "--noproxy", "*", "--proto", "=http,https",
            "--silent", "--show-error", "--location", "--max-time", "300",
            "--write-out", "\n%{http_code}",
            "--header", "Content-Type: application/json",
            "--request", "POST",
            "--data", &body,
            "--",
            &endpoint,
        ]);
        cmd.stdout(Stdio::piped());
        cmd.stderr(Stdio::piped());
        let mut child = cmd.spawn().map_err(|e| e.to_string())?;
        let (tx, rx) = mpsc::channel();
        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_flag = cancel.clone();
        let name = req.model.clone();
        let _ = tx.send(DownloadProgress { fraction: None, downloaded_bytes: None, total_bytes: None, text: "Importing…".into(), done: false, success: false });
        std::thread::spawn(move || {
            let success = loop {
                if cancel_flag.load(Ordering::Relaxed) { let _ = child.kill(); }
                match child.try_wait() {
                    Ok(Some(status)) => {
                        // treat 2xx as success best-effort (curl exits 0; body has code)
                        let mut ok = status.success() && !cancel_flag.load(Ordering::Relaxed);
                        if let Some(mut out) = child.stdout.take() {
                            use std::io::Read;
                            let mut s = String::new();
                            let _ = out.read_to_string(&mut s);
                            if let Some((_, code)) = s.rsplit_once('\n') {
                                ok = ok && code.starts_with('2');
                            }
                        }
                        break ok;
                    }
                    Ok(None) => std::thread::sleep(std::time::Duration::from_millis(100)),
                    Err(_) => break false,
                }
            };
            let _ = tx.send(DownloadProgress { fraction: Some(if success {1.0} else {0.0}), downloaded_bytes: None, total_bytes: None, text: name, done: true, success });
        });
        Ok(DownloadHandle { rx, cancel })
    }
    #[cfg(not(feature = "gui"))]
    {
        let _ = req; Err("GUI feature disabled".into())
    }
}

fn parse_curl_progress(line: &str) -> Option<DownloadProgress> {
    // curl --progress-bar outputs lines like:
    // "##############                                                            20.0%"
    // or with sizes in other modes. Handle percent.
    let trimmed = line.trim();
    if trimmed.is_empty() { return None; }
    if let Some(pos) = trimmed.rfind('%') {
        let before = &trimmed[..pos];
        let num: String = before.chars().rev().take_while(|c| c.is_ascii_digit() || *c == '.').collect::<String>().chars().rev().collect();
        if let Ok(pct) = num.parse::<f64>() {
            return Some(DownloadProgress {
                fraction: Some((pct / 100.0).clamp(0.0, 1.0)),
                downloaded_bytes: None,
                total_bytes: None,
                text: format!("{:.1}%", pct),
                done: false,
                success: false,
            });
        }
    }
    Some(DownloadProgress {
        fraction: None,
        downloaded_bytes: None,
        total_bytes: None,
        text: trimmed.to_string(),
        done: false,
        success: false,
    })
}
