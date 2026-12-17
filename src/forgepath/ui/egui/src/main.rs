pub(crate) mod animation;
pub(crate) mod benchmark;
pub(crate) mod editor;
pub(crate) mod graph;
pub(crate) mod layout;
pub(crate) mod network;
pub(crate) mod profiles;
pub(crate) mod rules;
pub(crate) mod simulation;

pub(crate) use eframe;
pub(crate) use eframe::egui;


pub(crate) use editor::*;
pub(crate) use graph::{PolicyNode, PolicyViewer, RuleAction};
pub(crate) use network::Network;
pub(crate) use rules::{DraftRule, RuleEdit, SavedForm, Template};
pub(crate) use simulation::*;

pub(crate) use std::collections::BTreeMap;
pub(crate) use std::ffi::OsString;
pub(crate) use std::fs;
pub(crate) use std::path::Path;

fn main() -> eframe::Result {
    let mut args = std::env::args_os().skip(1);
    let first = args.next();
    if first.as_deref() == Some(std::ffi::OsStr::new("--help")) {
        println!("Usage: forgepath-policy-egui [--] [POLICY.toml]");
        return Ok(());
    }
    let policy = if first.as_deref() == Some(std::ffi::OsStr::new("--")) {
        args.next()
    } else {
        first
    };
    if args.next().is_some() {
        eprintln!("Usage: forgepath-policy-egui [--] [POLICY.toml]");
        std::process::exit(2);
    }
    let policy = policy.map(std::path::PathBuf::from);

    eframe::run_native(
        "Forgepath Blueprint Editor and Simulation",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default().with_inner_size([1440.0, 900.0]),
            ..Default::default()
        },
        Box::new(move |_| Ok(Box::new(startup_editor(policy.as_deref())))),
    )
}

fn startup_editor(policy: Option<&Path>) -> Editor {
    let mut editor = Editor::new();
    if let Some(path) = policy {
        editor.message = match editor.load_policy(path) {
            Ok(message) => message,
            Err(error) => {
                editor.new_policy();
                editor.tab = PolicyTab::Toml;
                format!("Could not open {}: {error}", path.display())
            }
        };
        editor.loaded_path = path.to_string_lossy().into_owned();
    }
    editor
}

#[cfg(test)]
#[path = "tests/main.rs"]
mod tests;
