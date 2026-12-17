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
    eframe::run_native(
        "Forgepath Blueprint Editor and Simulation",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default().with_inner_size([1440.0, 900.0]),
            ..Default::default()
        },
        Box::new(|_| Ok(Box::new(Editor::new()))),
    )
}

#[cfg(test)]
#[path = "tests/main.rs"]
mod tests;
