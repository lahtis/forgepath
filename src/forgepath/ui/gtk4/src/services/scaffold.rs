use std::fs;
use std::path::Path;

use super::settings::ScaffoldSettings;

#[derive(Clone, Debug)]
pub struct ScaffoldPlan {
    pub profile: String,
    pub missing: Vec<String>,
    pub existing: Vec<String>,
}

pub fn profile_directories(profile: &str) -> Vec<String> {
    match profile {
        "python_minimal" => vec!["src/app".into(), "tests".into()],
        "python_modular" => vec!["src/app/core".into(), "src/app/cli".into(), "src/app/ui".into(), "src/app/services".into(), "src/app/i18n".into(), "tests".into()],
        "gtk4_rust" => vec!["src/ui".into(), "src/domain".into(), "src/services".into(), "src/i18n".into(), "resources".into(), "tests".into()],
        "forgepath_monorepo" => vec!["src/app/core".into(), "src/app/cli".into(), "src/app/ui".into(), "docs".into(), "tests".into()],
        _ => Vec::new(),
    }
}

pub fn plan(root: &str, settings: &ScaffoldSettings) -> ScaffoldPlan {
    let dirs = profile_directories(&settings.profile);
    let mut missing = Vec::new();
    let mut existing = Vec::new();
    for rel in dirs {
        let p = Path::new(root).join(&rel);
        if p.exists() { existing.push(rel); } else { missing.push(rel); }
    }
    ScaffoldPlan { profile: settings.profile.clone(), missing, existing }
}

pub fn create_missing_in(root: &str, plan: &ScaffoldPlan) -> Vec<String> {
    let mut created = Vec::new();
    for rel in &plan.missing {
        let p = Path::new(root).join(rel);
        if fs::create_dir_all(&p).is_ok() {
            created.push(rel.clone());
        }
    }
    created
}
