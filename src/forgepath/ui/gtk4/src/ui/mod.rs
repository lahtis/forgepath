pub mod cloud_provider;
pub mod model_picker;
pub mod model_manager;
pub mod provider_form;
pub mod provider_picker;
pub mod provider_setup;
pub mod chat_view;
pub mod graph_view;
pub mod composer;
pub mod sidebar;
pub mod templates;

use std::cell::RefCell;
use std::rc::Rc;

#[derive(Clone)]
pub struct AppState {
    pub active_project: Option<String>,
    pub conversation_id: Option<String>,
    pub recent_projects: Vec<String>,
    pub dry_run: bool,
    pub lang: crate::i18n::Lang,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            active_project: None,
            conversation_id: None,
            recent_projects: Vec::new(),
            dry_run: true,
            lang: crate::i18n::Lang::Fi,
        }
    }
}

pub type SharedState = Rc<RefCell<AppState>>;

pub fn shared_state() -> SharedState {
    Rc::new(RefCell::new(AppState::default()))
}

pub mod local_setup;

pub mod geography;

#[cfg(feature = "gui")]
pub mod node_pool;
pub mod project_providers;

pub mod plan_history;

#[cfg(feature = "gui")]
pub mod simulation_history;
