pub mod local_engines;
pub mod provider_catalog;
pub mod cloud_profiles;
pub mod chat_models;
pub mod chat_client;
pub mod mcp_client;
pub mod projects;
pub mod project_settings;
pub mod runner;
pub mod router_drafts;
pub mod router_graph;
pub mod settings;
pub mod state_store;
pub mod templates;
pub mod ollama_catalog;
pub mod model_download;
pub mod model_hardware;
pub mod notes_recall;
pub mod scaffold;
pub mod catalog_defaults;

#[cfg(feature = "gui")]
pub mod prompt_guard_models;

#[cfg(feature = "gui")]
pub mod model_help_tags;

#[cfg(feature = "gui")]
pub mod free_api_routes;

#[cfg(feature = "gui")]
mod model_help_metadata;
