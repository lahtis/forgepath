use std::fs;
use std::path::Path;

use super::settings::ScaffoldSettings;

#[derive(Clone, Debug)]
pub struct TemplateFile {
    pub relative_path: String,
    pub content: String,
}

#[derive(Clone, Debug)]
pub struct ScaffoldPlan {
    pub profile: String,
    pub missing: Vec<String>,
    pub existing: Vec<String>,
    pub gitignore_path: String,
    pub gitignore_missing: Vec<String>,
    pub gitignore_exists: bool,
    pub missing_templates: Vec<TemplateFile>,
}

pub const PROFILES: [&str; 5] = [
    "python_minimal", "python_modular", "gtk4_rust", "forgepath_monorepo", "custom",
];

pub fn profile_directories(profile: &str) -> Vec<String> {
    match profile {
        "python_minimal" => vec!["docs".into(), "src/app".into(), "tests".into()],
        "python_modular" => vec!["docs".into(), ".github".into(), "src/app/core".into(), "src/app/cli".into(), "src/app/ui".into(), "src/app/services".into(), "src/app/i18n".into(), "tests".into()],
        "gtk4_rust" => vec!["docs".into(), "src/core".into(), "src/ui".into(), "src/domain".into(), "src/services".into(), "src/i18n".into(), "resources".into(), "tests".into()],
        "forgepath_monorepo" => vec!["src/app/core".into(), "src/app/cli".into(), "src/app/ui".into(), "docs".into(), "tests".into()],
        "custom" => vec!["docs".into()],
        _ => Vec::new(),
    }
}

pub fn create_project_folder(root: &Path, relative: &str) -> std::io::Result<()> {
    use std::{io, path::Component};

    let mut folder = root.canonicalize()?;
    let mut components = Path::new(relative).components().peekable();
    if components.peek().is_none() {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "Empty folder path"));
    }
    let parts: Vec<_> = components.collect();
    if parts.iter().any(|part| !matches!(part, Component::Normal(_))) {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "Expected a relative folder path inside the project"));
    }
    for part in parts {
        folder.push(part.as_os_str());
        match fs::symlink_metadata(&folder) {
            Ok(metadata) if metadata.is_dir() => {}
            Ok(_) => return Err(io::Error::new(io::ErrorKind::AlreadyExists, "Path is a file or symbolic link")),
            Err(error) if error.kind() == io::ErrorKind::NotFound => fs::create_dir(&folder)?,
            Err(error) => return Err(error),
        }
    }
    Ok(())
}

pub fn gitignore_lines(profile: &str) -> Vec<String> {
    let mut lines = match profile {
        "python_minimal" | "python_modular" => vec![
            "__pycache__/".into(), "*.py[cod]".into(), ".venv/".into(), "venv/".into(),
            ".pytest_cache/".into(), ".ruff_cache/".into(), "*.egg-info/".into(), "dist/".into(), "build/".into(),
        ],
        "gtk4_rust" => vec!["target/".into(), "**/*.rs.bk".into()],
        "forgepath_monorepo" => vec![
            "__pycache__/".into(), "*.py[cod]".into(), ".venv/".into(), "venv/".into(),
            ".pytest_cache/".into(), ".ruff_cache/".into(), "target/".into(), "**/*.rs.bk".into(),
        ],
        "custom" => Vec::new(),
        _ => return Vec::new(),
    };
    lines.push(".env".into());
    lines
}

pub fn template_files(profile: &str) -> Vec<TemplateFile> {
    let (build_cmd, test_cmd) = match profile {
        "python_minimal" | "python_modular" | "forgepath_monorepo" => (
            "python -m pip install -e .",
            "PYTHONPATH=src python3 -m pytest -q",
        ),
        "gtk4_rust" => (
            "cargo build",
            "cargo test",
        ),
        _ => ("(add build command)", "(add test command)"),
    };
    vec![
        TemplateFile {
            relative_path: "AGENTS.md".into(),
            content: format!(
                "# AGENTS.md\n\nProject instructions for coding agents.\n\n## Overview\n- Profile: {profile}\n- Keep changes small and verifiable.\n\n## Build / test\n```bash\n{build_cmd}\n{test_cmd}\n```\n\n## Working rules\n- Read relevant files before editing.\n- Do not overwrite existing files unless requested.\n- Prefer deterministic scripts/templates over AI for repeatable scaffolding.\n"
            ),
        },
        TemplateFile {
            relative_path: "docs/CONTEXT.md".into(),
            content: "# CONTEXT.md\n\n## Purpose\nDescribe what this project does and the current task context.\n\n## Inputs\n- Relevant source files\n- Tests / logs / error messages\n\n## Outputs\n- Code changes\n- Updated docs/tests when needed\n\n## Check\n- Build/test commands pass for the changed area.\n".into(),
        },
    ]
}

pub fn plan(root: &str, settings: &ScaffoldSettings) -> ScaffoldPlan {
    let dirs = profile_directories(&settings.profile);
    let mut missing = Vec::new();
    let mut existing = Vec::new();
    for rel in dirs {
        let p = Path::new(root).join(&rel);
        if p.exists() { existing.push(rel); } else { missing.push(rel); }
    }
    let gi_path = Path::new(root).join(".gitignore");
    let wanted = gitignore_lines(&settings.profile);
    let (gitignore_exists, gitignore_missing) = if gi_path.exists() {
        let text = fs::read_to_string(&gi_path).unwrap_or_default();
        let existing_lines: std::collections::HashSet<String> = text.lines().map(|l| l.trim().to_string()).collect();
        let missing: Vec<String> = wanted.into_iter().filter(|l| !existing_lines.contains(l)).collect();
        (true, missing)
    } else {
        (false, wanted)
    };
    let missing_templates = template_files(&settings.profile)
        .into_iter()
        .filter(|t| !Path::new(root).join(&t.relative_path).exists())
        .collect();
    ScaffoldPlan { profile: settings.profile.clone(), missing, existing, gitignore_path: gi_path.display().to_string(), gitignore_missing, gitignore_exists, missing_templates }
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

pub fn apply_gitignore(plan: &ScaffoldPlan) -> bool {
    if plan.gitignore_missing.is_empty() { return false; }
    let path = Path::new(&plan.gitignore_path);
    if !path.exists() {
        let content = format!("# Generated/managed by Forgepath scaffold\n{}\n", plan.gitignore_missing.join("\n"));
        return fs::write(path, content).is_ok();
    }
    let Ok(existing) = fs::read_to_string(path) else { return false; };
    let prefix = if existing.is_empty() || existing.ends_with('\n') { "" } else { "\n" };
    let block = format!("{}\n# Forgepath scaffold\n{}\n", prefix, plan.gitignore_missing.join("\n"));
    fs::write(path, format!("{}{}", existing, block)).is_ok()
}

pub fn apply_templates(root: &str, plan: &ScaffoldPlan) -> Vec<String> {
    let mut created = Vec::new();
    for t in &plan.missing_templates {
        let path = Path::new(root).join(&t.relative_path);
        if path.exists() { continue; }
        if let Some(parent) = path.parent() {
            let _ = fs::create_dir_all(parent);
        }
        if fs::write(&path, &t.content).is_ok() {
            created.push(t.relative_path.clone());
        }
    }
    created
}
