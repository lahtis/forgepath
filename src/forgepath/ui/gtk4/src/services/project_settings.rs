use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProjectUiSettings {
    #[serde(default)]
    pub name: String,
    #[serde(default)]
    pub path: String,
    #[serde(default)]
    pub notes: String,
    /// Reference only; core config.toml is never written by UI.
    #[serde(default)]
    pub core_config_path: String,
    #[serde(default = "default_true")]
    pub dry_run_default: bool,
    #[serde(default)]
    pub no_branch_default: bool,
    #[serde(default)]
    pub planner_model: String,
    #[serde(default)]
    pub coder_model: String,
    #[serde(default)]
    pub reviewer_model: String,
    #[serde(default)]
    pub tester_model: String,
}

fn default_true() -> bool { true }

pub fn projects_dir() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("projects"))
}

fn slug(path: &str) -> String {
    let mut out = String::new();
    for c in path.chars() {
        let ch = if c.is_ascii_alphanumeric() { c.to_ascii_lowercase() } else { '-' };
        if ch == '-' {
            if !out.ends_with('-') { out.push('-'); }
        } else {
            out.push(ch);
        }
    }
    let trimmed = out.trim_matches('-').to_string();
    if trimmed.is_empty() { "project".into() } else { trimmed.chars().take(80).collect() }
}

pub fn settings_file_for_project(project_path: &str) -> Option<PathBuf> {
    projects_dir().map(|d| d.join(format!("{}.toml", slug(project_path))))
}

pub fn load_project_settings(project_path: &str) -> ProjectUiSettings {
    let Some(path) = settings_file_for_project(project_path) else { return default_for(project_path); };
    let Ok(data) = fs::read_to_string(path) else { return default_for(project_path); };
    let mut cfg: ProjectUiSettings = toml::from_str(&data).unwrap_or_else(|_| default_for(project_path));
    if cfg.path.is_empty() { cfg.path = project_path.to_string(); }
    if cfg.name.is_empty() { cfg.name = default_name(project_path); }
    cfg
}

pub fn save_project_settings(settings: &ProjectUiSettings) -> std::io::Result<()> {
    let Some(path) = settings_file_for_project(&settings.path) else {
        return Err(std::io::Error::new(std::io::ErrorKind::NotFound, "no config dir"));
    };
    if let Some(parent) = path.parent() { fs::create_dir_all(parent)?; }
    let body = toml::to_string_pretty(settings).unwrap_or_default();
    fs::write(path, body)
}

pub fn default_for(project_path: &str) -> ProjectUiSettings {
    ProjectUiSettings {
        name: default_name(project_path),
        path: project_path.to_string(),
        core_config_path: String::new(),
        dry_run_default: true,
        ..ProjectUiSettings::default()
    }
}

fn default_name(path: &str) -> String {
    Path::new(path).file_name().and_then(|s| s.to_str()).unwrap_or(path).to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn slug_and_file_path() {
        let f = settings_file_for_project("/home/user/My Repo").unwrap();
        assert!(f.to_string_lossy().ends_with("home-user-my-repo.toml"));
    }

    #[test]
    fn default_has_name_and_path() {
        let d = default_for("/tmp/demo-repo");
        assert_eq!(d.name, "demo-repo");
        assert_eq!(d.path, "/tmp/demo-repo");
        assert!(d.dry_run_default);
    }
}
