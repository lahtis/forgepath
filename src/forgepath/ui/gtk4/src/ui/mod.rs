pub mod chat_view;
pub mod composer;
pub mod sidebar;

use std::cell::RefCell;
use std::rc::Rc;

#[derive(Clone, Default)]
pub struct AppState {
    pub active_project: Option<String>,
    pub recent_projects: Vec<String>,
    pub dry_run: bool,
}

pub type SharedState = Rc<RefCell<AppState>>;

pub fn shared_state() -> SharedState {
    Rc::new(RefCell::new(AppState {
        active_project: None,
        recent_projects: Vec::new(),
        dry_run: true,
    }))
}
