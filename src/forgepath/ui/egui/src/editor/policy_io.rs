use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};

use eframe::egui;
use egui_snarl::Snarl;

use crate::graph;
use crate::graph::PolicyNode;
use crate::layout;
use crate::rules::RuleEdit;
use crate::simulation::PolicyTab;

use super::{replace_open_policy, Editor, EMPTY_POLICY};

impl Editor {
    pub(crate) fn export(&mut self) -> Result<(), String> {
        self.validate_policy_draft()?;
        let path = PathBuf::from(self.export_path.trim());
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .open(&path)
            .map_err(|error| error.to_string())?;
        file.write_all(self.draft.as_bytes())
            .map_err(|error| error.to_string())?;
        self.saved_policy.clone_from(&self.draft);
        let layout = self.capture_layout();
        if self.layout_state.is_none() {
            let opened = path.canonicalize().unwrap_or_else(|_| path.clone());
            self.loaded_path = opened.to_string_lossy().into_owned();
            self.opened_policy_contents = Some(self.draft.clone());
            self.layout_state = Some((opened, self.capture_layout()));
        }
        layout
            .save(&path)
            .map_err(|error| format!("Policy exported, but layout could not be saved: {error}"))
    }

    pub(crate) fn save_open_policy(&mut self) -> Result<(), String> {
        let Some((path, _)) = &self.layout_state else {
            return Err("Open a policy file or use Export copy for a new policy".into());
        };
        let expected = self
            .opened_policy_contents
            .as_deref()
            .ok_or("Missing opened policy contents")?;
        let path = path.clone();
        let rules = self.validate_policy_draft()?;
        replace_open_policy(&path, expected, &self.draft)?;
        self.opened_policy_contents = Some(self.draft.clone());
        self.saved_policy.clone_from(&self.draft);
        self.refresh_graph(&rules);
        let layout = self.capture_layout();
        layout
            .save(&path)
            .map_err(|error| format!("Policy saved, but layout could not be saved: {error}"))?;
        self.layout_state = Some((path, layout));
        Ok(())
    }

    pub(crate) fn load_policy(&mut self, path: &Path) -> Result<String, String> {
        let draft = fs::read_to_string(path).map_err(|error| error.to_string())?;
        let rules = draft
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
        self.package_source = None;
        if self.test_run.take().is_some() {
            self.pending = None;
        }
        self.test_results.clear();
        self.draft = draft;
        self.active = None;
        self.graph = graph::build(&rules);
        self.selected_rule = None;
        self.rule_edits.clear();
        self.saved_forms.clear();
        let path = path.canonicalize().unwrap_or_else(|_| path.to_owned());
        let message = match layout::Layout::load(&path) {
            Ok(layout) => {
                if layout.network_hidden
                    && let Some(node) = graph::network_node(&self.graph)
                {
                    self.graph.remove_node(node);
                }
                layout.restore_positions(&mut self.graph);
                "Policy loaded".into()
            }
            Err(error) => format!("Policy loaded, but layout could not be restored: {error}"),
        };
        self.sync_rule_forms(&rules);
        self.opened_policy_contents = Some(self.draft.clone());
        self.saved_policy.clone_from(&self.draft);
        self.confirm_new_policy = false;
        self.graph_source.clone_from(&self.draft);
        self.drag_positions.clear();
        self.layout_state = Some((path, self.capture_layout()));
        Ok(message)
    }

    pub(crate) fn new_policy(&mut self) {
        self.package_source = None;
        self.draft = EMPTY_POLICY.into();
        self.saved_policy.clone_from(&self.draft);
        self.graph_source.clone_from(&self.draft);
        self.graph = Snarl::new();
        self.loaded_path.clear();
        self.export_path.clear();
        self.opened_policy_contents = None;
        self.layout_state = None;
        self.drag_positions.clear();
        self.selected_rule = None;
        self.rule_edits.clear();
        self.saved_forms.clear();
        self.add_template = None;
        self.pending = None;
        self.test_run = None;
        self.test_results.clear();
        self.active = None;
        self.confirm_new_policy = false;
        self.network.select_single_input();
        self.tab = PolicyTab::RuleTemplates;
        self.message = "New policy. Add Network and rule templates.".into();
    }

    fn has_unsaved_policy(&self) -> bool {
        self.draft != self.saved_policy
            || self.rule_edits.values().any(RuleEdit::has_changes)
            || self.graph.nodes().any(|node| matches!(node, PolicyNode::Draft(_)))
    }

    pub(super) fn package_controls(&mut self, ui: &mut egui::Ui, frame: &eframe::Frame) {
        let dirty = self.has_unsaved_policy();
        if let Some(imported) = self.packages.show(
            ui, frame, &self.program, &self.draft, self.package_source.as_ref(), dirty,
        ) {
            if let Err(error) = self.apply_package_import(imported) {
                self.message = error;
            }
        }
    }

    pub(super) fn apply_package_import(&mut self, imported: super::packages::ImportedDraft) -> Result<(), String> {
        let rules = imported.policy_toml.parse::<toml::Value>().map_err(|error| error.to_string())?;
        self.new_policy();
        self.draft = imported.policy_toml;
        self.saved_policy.clone_from(&self.draft);
        self.graph = graph::build(&rules);
        self.graph_source.clone_from(&self.draft);
        self.sync_rule_forms(&rules);
        self.package_source = Some(imported.source);
        self.tab = PolicyTab::Toml;
        self.message = "Package rules imported".into();
        Ok(())
    }

    pub(crate) fn new_policy_controls(&mut self, ui: &mut egui::Ui) {
        if ui.button("New policy").clicked() {
            if self.has_unsaved_policy()
            {
                self.confirm_new_policy = true;
            } else {
                self.new_policy();
            }
        }
        if self.confirm_new_policy {
            ui.label("Start a new policy and discard the current draft?");
            ui.horizontal(|ui| {
                if ui.button("Discard and start new").clicked() {
                    self.new_policy();
                }
                if ui.button("Keep draft").clicked() {
                    self.confirm_new_policy = false;
                }
            });
        }
    }

    pub(crate) fn files(&mut self, ui: &mut egui::Ui, frame: &eframe::Frame) {
        self.new_policy_controls(ui);
        let mut selected = None;
        ui.horizontal(|ui| {
            if ui.button("Policy file…").clicked() {
                let mut dialog = rfd::FileDialog::new()
                    .set_title("Open policy TOML")
                    .add_filter("TOML policy", &["toml"])
                    .set_parent(frame);
                if let Some(directory) = Path::new(&self.loaded_path).parent()
                    && directory.is_dir()
                {
                    dialog = dialog.set_directory(directory);
                }
                selected = dialog.pick_file();
            }
            ui.text_edit_singleline(&mut self.loaded_path);
            if ui.button("Load").clicked() {
                selected = Some(self.loaded_path.trim().into());
            }
        });
        if let Some(path) = selected {
            self.message = match self.load_policy(&path) {
                Ok(message) => {
                    self.loaded_path = path.to_string_lossy().into_owned();
                    message
                }
                Err(error) => format!("Could not open {}: {error}", path.display()),
            };
        }
        self.save_policy_control(ui);
        ui.horizontal(|ui| {
            ui.label("Export path");
            ui.text_edit_singleline(&mut self.export_path);
            if ui.button("Export copy").clicked() {
                self.message = self
                    .export()
                    .map(|()| "Policy exported".into())
                    .unwrap_or_else(|error| error);
            }
        });
    }

    pub(crate) fn save_policy_control(&mut self, ui: &mut egui::Ui) -> egui::Response {
        let response = ui
            .add_enabled(
                self.layout_state.is_some(),
                egui::Button::new("Save policy"),
            )
            .on_disabled_hover_text("Use Export copy to give a new policy its first filename");
        if response.clicked() {
            self.message = self
                .save_open_policy()
                .map(|()| "Policy saved".into())
                .unwrap_or_else(|error| error);
        }
        response
    }

}
