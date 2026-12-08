use super::cloud_profiles::CloudProfile;
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UiSettings {
    #[serde(default = "default_language")]
    pub language: String,
    #[serde(default = "default_true")]
    pub dry_run_default: bool,
    #[serde(default)]
    pub forgepath_bin: Option<String>,
    #[serde(default)]
    pub chat_model: Option<String>,
    #[serde(default)]
    pub ollama_hidden: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub provider_catalog_dir: Option<PathBuf>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub cloud_profiles: Vec<CloudProfile>,
}

fn default_language() -> String { "fi".to_string() }
fn default_true() -> bool { true }

impl Default for UiSettings {
    fn default() -> Self {
        Self {
            language: default_language(),
            dry_run_default: true,
            forgepath_bin: None,
            chat_model: None,
            ollama_hidden: false,
            provider_catalog_dir: None,
            cloud_profiles: Vec::new(),
        }
    }
}

pub fn default_settings_file() -> Option<PathBuf> {
    dirs::config_dir().map(|p| p.join("forgepath").join("ui").join("gtk4").join("settings.toml"))
}

pub fn load_settings(path: &PathBuf) -> UiSettings {
    let Ok(data) = fs::read_to_string(path) else { return UiSettings::default(); };
    toml::from_str(&data).unwrap_or_default()
}

pub fn resolve_catalog_dir(settings_file: &Path, directory: &Path) -> PathBuf {
    settings_file.parent().unwrap_or_else(|| Path::new(".")).join(directory)
}

pub fn save_settings(path: &PathBuf, settings: &UiSettings) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let body = toml::to_string_pretty(settings).unwrap_or_default();
    fs::write(path, body)
}
