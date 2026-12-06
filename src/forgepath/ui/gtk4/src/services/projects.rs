//! Recent/open/create project helpers.

#[derive(Debug, Clone, Default)]
pub struct ProjectEntry {
    pub path: String,
    pub name: String,
}

pub fn load_recent_projects() -> Vec<ProjectEntry> {
    // TODO: load from XDG state/config
    Vec::new()
}
