use std::fs;
use std::path::{Path, PathBuf};

use super::settings::NotesRecallSettings;

#[derive(Clone, Debug)]
pub struct RecallHint {
    pub title: String,
    pub detail: String,
}

pub fn recall_hints(query: &str, project_root: &Path, settings: &NotesRecallSettings) -> Vec<RecallHint> {
    if !settings.enabled || !settings.show_panel {
        return Vec::new();
    }
    let terms: Vec<String> = query
        .split(|c: char| !c.is_alphanumeric() && c != '_' && c != '-')
        .filter(|t| t.chars().count() >= 4)
        .map(|t| t.to_lowercase())
        .collect();
    if terms.is_empty() {
        return Vec::new();
    }

    let mut files: Vec<PathBuf> = Vec::new();
    for src in settings.sources.iter().chain(settings.extra_paths.iter()) {
        let p = project_root.join(src);
        collect_files(&p, &settings.exclude, &mut files);
    }

    let mut hits: Vec<(i32, RecallHint)> = Vec::new();
    for path in files {
        let Ok(text) = fs::read_to_string(&path) else { continue; };
        let lower = text.to_lowercase();
        let mut score = 0i32;
        let mut matched: Vec<String> = Vec::new();
        for term in &terms {
            if lower.contains(term) {
                score += 1;
                if !matched.contains(term) { matched.push(term.clone()); }
            }
        }
        if score <= 0 { continue; }
        let line = best_line(&text, &matched);
        let rel = path.strip_prefix(project_root).unwrap_or(&path).display().to_string();
        let title = format!("{}:{}", rel, line.0.max(1));
        let detail = line.1.chars().take(220).collect::<String>();
        let detail = if matched.is_empty() { detail } else { format!("{} — {}", matched.join(", "), detail) };
        hits.push((score, RecallHint { title, detail }));
    }
    hits.sort_by(|a, b| b.0.cmp(&a.0).then(a.1.title.cmp(&b.1.title)));
    let limit = settings.max_files.max(1).min(settings.max_snippets.max(1)) as usize;
    hits.into_iter().take(limit).map(|(_, h)| h).collect()
}

fn collect_files(path: &Path, exclude: &[String], out: &mut Vec<PathBuf>) {
    if exclude.iter().any(|e| path.to_string_lossy().contains(e.as_str())) {
        return;
    }
    if path.is_file() {
        if is_text_like(path) { out.push(path.to_path_buf()); }
        return;
    }
    let Ok(entries) = fs::read_dir(path) else { return; };
    for entry in entries.flatten() {
        let p = entry.path();
        let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("");
        if exclude.iter().any(|e| e == name) { continue; }
        if p.is_dir() { collect_files(&p, exclude, out); }
        else if is_text_like(&p) { out.push(p); }
    }
}

fn is_text_like(path: &Path) -> bool {
    matches!(path.extension().and_then(|e| e.to_str()), Some("md"|"txt"|"toml"|"rs"|"py"|"json"|"yaml"|"yml"))
        || matches!(path.file_name().and_then(|n| n.to_str()), Some("AGENTS.md"|"README.md"|"CHANGELOG.md"|"BACKLOG.md"))
}

fn best_line(text: &str, matched: &[String]) -> (usize, String) {
    let mut best = (1usize, String::new(), -1i32);
    for (i, line) in text.lines().enumerate() {
        let low = line.to_lowercase();
        let mut s = 0i32;
        for t in matched { if low.contains(t) { s += 1; } }
        if s > best.2 { best = (i + 1, line.trim().to_string(), s); }
    }
    if best.1.is_empty() {
        if let Some(first) = text.lines().next() { best.1 = first.trim().to_string(); }
    }
    (best.0, best.1)
}
