//! Recent/open project helpers (local XDG state).

use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct ProjectEntry {
    pub path: String,
    pub name: String,
    #[serde(default)]
    pub last_opened: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
struct ProjectsFile {
    #[serde(default)]
    recent: Vec<ProjectEntry>,
}

pub fn default_state_file() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("projects").join("gtk4-projects.json"))
}

pub fn load_recent_projects(path: &Path) -> Vec<ProjectEntry> {
    let Ok(data) = fs::read_to_string(path) else { return Vec::new() };
    serde_json::from_str::<ProjectsFile>(&data).map(|f| f.recent).unwrap_or_default()
}

pub fn add_recent_project(path: &Path, entry: ProjectEntry, limit: usize) -> std::io::Result<()> {
    let mut file = ProjectsFile { recent: load_recent_projects(path) };
    file.recent.retain(|p| p.path != entry.path);
    file.recent.insert(0, entry);
    file.recent.truncate(limit.max(1));
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let tmp = path.with_extension("json.tmp");
    fs::write(&tmp, serde_json::to_string_pretty(&file).unwrap_or_else(|_| "{}".into()))?;
    fs::rename(tmp, path)?;
    Ok(())
}

pub fn project_name_from_path(path: &str) -> String {
    Path::new(path)
        .file_name()
        .and_then(|s| s.to_str())
        .filter(|s| !s.is_empty())
        .unwrap_or(path)
        .to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn add_and_load_recent() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("projects").join("gtk4-projects.json");
        add_recent_project(&file, ProjectEntry { path: "/tmp/a".into(), name: "a".into(), last_opened: None }, 10).unwrap();
        add_recent_project(&file, ProjectEntry { path: "/tmp/b".into(), name: "b".into(), last_opened: None }, 10).unwrap();
        add_recent_project(&file, ProjectEntry { path: "/tmp/a".into(), name: "a".into(), last_opened: Some("now".into()) }, 10).unwrap();
        let recent = load_recent_projects(&file);
        assert_eq!(recent.len(), 2);
        assert_eq!(recent[0].path, "/tmp/a");
        assert_eq!(recent[1].path, "/tmp/b");
    }
}
