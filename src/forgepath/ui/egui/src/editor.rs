use std::collections::BTreeMap;
use std::ffi::OsString;
use std::path::PathBuf;
use std::sync::mpsc::Receiver;

use eframe::egui;
use egui_snarl::Snarl;

use crate::graph;
use crate::graph::PolicyNode;
use crate::layout;
use crate::network::Network;
use crate::profiles;
use crate::rules;
use crate::rules::{RuleEdit, SavedForm, Template};
use crate::simulation::*;

mod app;
mod archive;
mod io;
mod packages;
mod policy_io;
mod rules_ui;
mod testing;

pub(crate) use io::{replace_open_policy, toml_layout_job};
pub(super) use io::wheel_zoom;

pub(crate) const EXAMPLE: &str = include_str!("../example-policy.toml");
pub(crate) const EMPTY_POLICY: &str = "schema_version = 1\nrule = []\n\n[policy]\n";

pub(crate) struct Editor {
    pub(crate) program: OsString,
    packages: packages::PackageView,
    archive: archive::ArchiveView,
    package_source: Option<packages::PackageSource>,
    pub(crate) draft: String,
    pub(crate) loaded_path: String,
    pub(crate) export_path: String,
    pub(crate) case: Case,
    pub(crate) tab: PolicyTab,
    pub(crate) catalog: TestCatalog,
    pub(crate) profiles: profiles::Profiles,
    pub(crate) graph: Snarl<PolicyNode>,
    pub(crate) benchmark_graph: Snarl<PolicyNode>,
    pub(crate) benchmark_revision: usize,
    pub(crate) selected_rule: Option<egui_snarl::NodeId>,
    pub(crate) rule_edits: BTreeMap<String, RuleEdit>,
    pub(crate) saved_forms: BTreeMap<String, SavedForm>,
    pub(crate) layout_state: Option<(PathBuf, layout::Layout)>,
    pub(crate) drag_positions: BTreeMap<egui_snarl::NodeId, egui::Pos2>,
    pub(crate) network: Network,
    pub(crate) graph_source: String,
    pub(crate) saved_policy: String,
    pub(crate) opened_policy_contents: Option<String>,
    pub(crate) confirm_new_policy: bool,
    pub(crate) reference_codes: Vec<String>,
    pub(crate) add_template: Option<PaletteItem>,
    pub(crate) pending: Option<(String, Receiver<Run>)>,
    pub(crate) test_run: Option<TestRun>,
    pub(crate) test_results: Vec<TestResult>,
    pub(crate) history: Vec<Run>,
    pub(crate) active: Option<usize>,
    pub(crate) policy_counts: BTreeMap<String, u64>,
    pub(crate) counted_simulation: Option<String>,
    pub(crate) message: String,
}

impl Editor {
    pub(crate) fn new() -> Self {
        let rules = EXAMPLE.parse().expect("example TOML must parse");
        let mut editor = Self {
            program: std::env::var_os("FORGEPATH_BIN").unwrap_or_else(|| "forgepath".into()),
            packages: packages::PackageView::default(),
            archive: archive::ArchiveView::default(),
            package_source: None,
            draft: EXAMPLE.into(),
            loaded_path: String::new(),
            export_path: String::new(),
            case: Case::default(),
            tab: PolicyTab::default(),
            catalog: toml::from_str(include_str!("../test-cases.toml"))
                .expect("bundled test cases must parse"),
            profiles: profiles::Profiles::default(),
            graph: graph::build(&rules),
            graph_source: EXAMPLE.into(),
            saved_policy: EXAMPLE.into(),
            opened_policy_contents: None,
            confirm_new_policy: false,
            network: Network::default(),
            benchmark_graph: graph::benchmark_graph(&[]),
            benchmark_revision: 0,
            selected_rule: None,
            rule_edits: BTreeMap::new(),
            saved_forms: BTreeMap::new(),
            layout_state: None,
            drag_positions: BTreeMap::new(),
            reference_codes: rules::reference_codes(),
            add_template: None,
            pending: None,
            test_run: None,
            test_results: Vec::new(),
            history: Vec::new(),
            active: None,
            policy_counts: BTreeMap::new(),
            counted_simulation: None,
            message: String::new(),
        };
        editor.sync_rule_forms(&rules);
        editor
    }

    pub(crate) fn sync_rule_forms(&mut self, policy: &toml::Value) {
        let mut previous_forms = std::mem::take(&mut self.saved_forms);
        let mut previous_edits = std::mem::take(&mut self.rule_edits);
        for rule in policy
            .get("rule")
            .and_then(toml::Value::as_array)
            .into_iter()
            .flatten()
        {
            let Some(id) = rule.get("id").and_then(toml::Value::as_str) else {
                continue;
            };
            let Ok(edit) = RuleEdit::open(&self.draft, id) else {
                continue;
            };
            if let Some(form) = previous_forms
                .remove(id)
                .filter(|form| form.matches_rule(&edit))
                .or_else(|| {
                    let template = Template::from_conditions(rule.get("when"))?;
                    SavedForm::restore(template, &self.draft, rule).ok()
                })
            {
                self.saved_forms.insert(id.into(), form);
            } else {
                let edit = previous_edits
                    .remove(id)
                    .filter(|old| old.matches_rule(&edit))
                    .unwrap_or(edit);
                self.rule_edits.insert(id.into(), edit);
            }
        }
    }

    pub(crate) fn refresh_graph(&mut self, rules: &toml::Value) {
        if self.graph_source != self.draft {
            self.graph = graph::rebuild(rules, &self.graph);
            self.sync_rule_forms(rules);
            self.selected_rule = None;
            self.graph_source.clone_from(&self.draft);
        }
    }

    pub(crate) fn validate_policy_draft(&self) -> Result<toml::Value, String> {
        let rules = self
            .draft
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
        evaluate(&self.program, &rules, &Case::default())?;
        Ok(rules)
    }

    pub(crate) fn capture_layout(&self) -> layout::Layout {
        layout::Layout::capture(&self.graph)
    }

    pub(crate) fn save_layout(&mut self) {
        let Some((path, previous)) = &self.layout_state else {
            return;
        };
        let current = self.capture_layout();
        if previous == &current {
            return;
        }
        let result = current.save(path);
        if let Some((_, previous)) = &mut self.layout_state {
            *previous = current;
        }
        if let Err(error) = result {
            self.message = format!("Could not save layout: {error}");
        }
    }

}
