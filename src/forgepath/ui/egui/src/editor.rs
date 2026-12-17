use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::mpsc::{self, Receiver};
use std::thread;

use eframe::egui;
use egui_snarl::{
    Snarl,
    ui::{SnarlStyle, SnarlWidget, WireStyle},
};

use crate::animation;
use crate::benchmark;
use crate::graph;
use crate::graph::{PolicyNode, PolicyViewer, RuleAction};
use crate::layout;
use crate::network::Network;
use crate::profiles;
use crate::rules;
use crate::rules::{DraftRule, RuleEdit, SavedForm, Template};
use crate::simulation::*;

mod app;
mod io;

pub(crate) use io::{replace_open_policy, toml_layout_job};
pub(super) use io::wheel_zoom;

pub(crate) const EXAMPLE: &str = include_str!("../example-policy.toml");
pub(crate) const EMPTY_POLICY: &str = "schema_version = 1\nrule = []\n\n[policy]\n";

pub(crate) struct Editor {
    pub(crate) program: OsString,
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

    pub(crate) fn simulate(&mut self, ctx: &egui::Context) -> Result<(), String> {
        let rules: toml::Value = self
            .draft
            .parse()
            .map_err(|error: toml::de::Error| error.to_string())?;
        self.refresh_graph(&rules);
        let case = self.case.clone();
        let program = self.program.clone();
        let ctx = ctx.clone();
        let (sender, receiver) = mpsc::channel();
        thread::spawn(move || {
            let outcome = evaluate(&program, &rules, &case);
            let _ = sender.send(Run { case, outcome });
            ctx.request_repaint();
        });
        self.pending = Some((self.draft.clone(), receiver));
        self.active = None;
        self.message = "Simulating…".into();
        Ok(())
    }

    pub(crate) fn receive_result(&mut self) {
        let Some((source, receiver)) = &self.pending else {
            return;
        };
        match receiver.try_recv() {
            Ok(run) => {
                if source == &self.draft && source == &self.graph_source {
                    self.active = Some(self.history.len());
                    if !self.network.is_benchmark() {
                        self.network.replay_path();
                    }
                }
                self.message = run
                    .outcome
                    .as_ref()
                    .map(Outcome::summary)
                    .unwrap_or_else(|error| error.clone());
                if let Some(tests) = &mut self.test_run {
                    let test = self
                        .catalog
                        .group
                        .iter()
                        .find(|group| group.reference == TEMPLATE_POLICY)
                        .expect("bundled template examples")
                        .cases
                        .get(tests.started - 1)
                        .expect("started example");
                    match &run.outcome {
                        Ok(outcome) => {
                            let result = if outcome.code.as_deref() == Some(&test.expected) {
                                TestResult::Passed
                            } else {
                                TestResult::Failed {
                                    expected: test.expected.clone(),
                                    actual: outcome
                                        .code
                                        .clone()
                                        .unwrap_or_else(|| outcome.summary()),
                                }
                            };
                            self.test_results.push(result);
                            self.message = format!("{} · {}", test.name, self.message);
                        }
                        Err(_) => {
                            self.test_results.push(TestResult::Error);
                            self.test_run = None;
                        }
                    }
                }
                self.history.push(run);
                self.pending = None;
            }
            Err(mpsc::TryRecvError::Disconnected) => {
                self.pending = None;
                if self.test_run.take().is_some() {
                    self.test_results.push(TestResult::Error);
                }
                self.message = "Simulation worker stopped".into();
            }
            Err(mpsc::TryRecvError::Empty) => {}
        }
    }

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

    pub(crate) fn validate_policy_draft(&self) -> Result<toml::Value, String> {
        let rules = self
            .draft
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
        evaluate(&self.program, &rules, &Case::default())?;
        Ok(rules)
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

    pub(crate) fn load_policy(&mut self, path: &Path) -> Result<String, String> {
        let draft = fs::read_to_string(path).map_err(|error| error.to_string())?;
        let rules = draft
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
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

    pub(crate) fn new_policy_controls(&mut self, ui: &mut egui::Ui) {
        if ui.button("New policy").clicked() {
            if self.draft != self.saved_policy
                || self.rule_edits.values().any(RuleEdit::has_changes)
                || self
                    .graph
                    .nodes()
                    .any(|node| matches!(node, PolicyNode::Draft(_)))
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

    pub(crate) fn can_simulate(&self) -> bool {
        self.pending.is_none()
            && self.test_run.is_none()
            && self.network.simulates()
            && !self.network.is_benchmark()
            && graph::network_node(&self.graph).is_some()
    }

    pub(crate) fn advance_tests(&mut self, ctx: &egui::Context) {
        let Some(tests) = &mut self.test_run else {
            return;
        };
        if tests.draft != self.draft
            || !self.network.simulates()
            || self.network.is_benchmark()
            || graph::network_node(&self.graph).is_none()
        {
            self.test_run = None;
            self.pending = None;
            self.active = None;
            self.message = "Test run stopped because the policy or Network mode changed".into();
            ctx.request_repaint();
            return;
        }
        if self.pending.is_some() {
            return;
        }
        if tests.started > 0 && !self.network.ready_for_next_path(ctx) {
            return;
        }
        let cases = &self
            .catalog
            .group
            .iter()
            .find(|group| group.reference == TEMPLATE_POLICY)
            .expect("bundled template examples")
            .cases;
        if let Some(test) = cases.get(tests.started) {
            self.case = test.input.clone();
            tests.started += 1;
            let name = test.name.clone();
            if let Err(error) = self.simulate(ctx) {
                self.test_results.push(TestResult::Error);
                self.test_run = None;
                self.message = error;
            } else {
                self.message = format!("Simulating {name}…");
            }
        } else {
            let passed = self
                .test_results
                .iter()
                .filter(|result| **result == TestResult::Passed)
                .count();
            self.message = format!(
                "Finished {} tests · {passed} matched the expected result",
                tests.started
            );
            self.test_run = None;
        }
        ctx.request_repaint();
    }

    pub(crate) fn test_cases(&mut self, ui: &mut egui::Ui) {
        ui.label("Use input fills the simulator above. Simulate evaluates the current TOML draft.");
        egui::ScrollArea::vertical().show(ui, |ui| {
            for group in &self.catalog.group {
                ui.heading(&group.title);
                ui.label(format!("Expected results for {}", group.reference));
                if let Some(description) = &group.description {
                    ui.label(description);
                }
                let template_examples = group.reference == TEMPLATE_POLICY;
                if template_examples {
                    let label = format!("Run all {} tests", group.cases.len());
                    let can_start = self.can_simulate();
                    if ui
                        .add_enabled(can_start, egui::Button::new(label))
                        .on_disabled_hover_text(
                            "Use Network → Simulation → Single input and wait for any active run",
                        )
                        .clicked()
                    {
                        self.test_run = Some(TestRun {
                            draft: self.draft.clone(),
                            started: 0,
                        });
                        self.test_results.clear();
                    }
                }
                let current = self
                    .test_run
                    .as_ref()
                    .and_then(|run| run.started.checked_sub(1));
                if template_examples && let Some(index) = current {
                    ui.label(format!(
                        "Test {} of {} · {}",
                        index + 1,
                        group.cases.len(),
                        group.cases[index].name
                    ));
                }
                for (index, test) in group.cases.iter().enumerate() {
                    ui.horizontal_wrapped(|ui| {
                        if ui.button("Use input").clicked() {
                            self.case = test.input.clone();
                        }
                        ui.strong(&test.name);
                        if template_examples {
                            let status =
                                match (self.test_results.get(index), current == Some(index)) {
                                    (Some(result), _) => result.label(),
                                    (None, true) => "Running",
                                    (None, false) if self.test_run.is_some() => "Waiting",
                                    (None, false) => "Not run",
                                };
                            ui.label(status);
                        }
                    });
                    if template_examples
                        && let Some(TestResult::Failed { expected, actual }) =
                            self.test_results.get(index)
                    {
                        ui.label(format!("Expected: {expected}"));
                        ui.label(format!("Actual: {actual}"));
                    } else {
                        ui.label(&test.expected);
                    }
                    if let Some(source) = &test.source {
                        ui.label(source);
                    }
                }
                ui.separator();
            }
        });
    }

    pub(crate) fn template_hint(&self) -> Option<&'static str> {
        if graph::network_node(&self.graph).is_none() {
            return Some("Suggested next step: add Network as the input source.");
        }
        let mut nodes = self.graph.nodes();
        if nodes.any(|node| matches!(node, PolicyNode::Rule { .. })) {
            return None;
        }
        if self
            .graph
            .nodes()
            .any(|node| matches!(node, PolicyNode::Draft(_)))
        {
            Some(
                "Suggested next step: fill in the rule, choose its classification, then select Add rule.",
            )
        } else {
            Some("Suggested next step: add HTTP status and start with 400 → INVALID_REQUEST.")
        }
    }

    pub(crate) fn rule_templates(&mut self, ui: &mut egui::Ui) {
        ui.label("Drag a template into the graph.");
        if let Some(hint) = self.template_hint() {
            ui.label(egui::RichText::new(hint).weak());
        }
        if graph::network_node(&self.graph).is_none() {
            self.template_row(ui, PaletteItem::Network);
        }
        for template in Template::ALL {
            self.template_row(ui, template.into());
        }
        ui.separator();
        ui.label("Node examples");
        self.template_row(ui, PaletteItem::ListBuilder);
        self.template_row(ui, PaletteItem::ListFilter);
    }

    pub(crate) fn template_row(&mut self, ui: &mut egui::Ui, template: PaletteItem) -> egui::Response {
        ui.horizontal_wrapped(|ui| {
            ui.dnd_drag_source(ui.id().with(template.label()), template, |ui| {
                ui.strong(template.label());
            });
            let add = ui.button("Add");
            if add.clicked() {
                self.add_template = Some(template);
            }
            add
        })
        .inner
    }

    pub(crate) fn policy_graph(&mut self, ui: &mut egui::Ui) {
        let canvas = ui.available_rect_before_wrap();
        let graph_zoom = wheel_zoom(ui.ctx(), canvas);
        let (drag_started, drag_released) = ui.input(|input| {
            let pointer = &input.pointer;
            (
                pointer.button_pressed(egui::PointerButton::Primary)
                    && pointer
                        .interact_pos()
                        .is_some_and(|point| canvas.contains(point)),
                pointer.button_released(egui::PointerButton::Primary),
            )
        });
        if drag_started && !self.network.is_benchmark() {
            self.drag_positions = self
                .graph
                .nodes_pos_ids()
                .map(|(id, pos, _)| (id, pos))
                .collect();
        }
        let mut codes = self.reference_codes.clone();
        let mut rules = Vec::new();
        for (_, _, node) in self.graph.nodes_pos_ids() {
            match node {
                PolicyNode::PolicyTable { codes: table } => codes.extend(table.iter().cloned()),
                PolicyNode::Rule { id, .. } => rules.push(id.clone()),
                _ => {}
            }
        }
        codes.sort();
        codes.dedup();
        self.network.update(ui.ctx());
        let is_benchmark = self.network.is_benchmark();
        let benchmark_outcome = if is_benchmark {
            let (revision, events) = self.network.benchmark_routes();
            if revision != self.benchmark_revision {
                self.benchmark_graph = graph::benchmark_graph(events);
                self.benchmark_revision = revision;
            }
            self.network
                .benchmark_event()
                .map(benchmark::Event::outcome)
        } else {
            None
        };
        let outcome = self
            .active
            .filter(|_| !is_benchmark)
            .filter(|_| self.network.simulates())
            .and_then(|index| self.history[index].outcome.as_ref().ok());
        let outcome = benchmark_outcome.as_ref().or(outcome);
        let graph = if is_benchmark {
            &mut self.benchmark_graph
        } else {
            &mut self.graph
        };
        let route = outcome.and_then(|outcome| animation::Route::from_outcome(graph, outcome));
        let positions = animation::PinPositions::default();
        let mut viewer = PolicyViewer {
            outcome,
            route: route.as_ref(),
            positions: &positions,
            network: &mut self.network,
            codes: &codes,
            rules: &rules,
            transform: egui::emath::TSTransform::IDENTITY,
            wheel_zoom: graph_zoom,
            action: None,
            rule_edits: &mut self.rule_edits,
            saved_forms: &mut self.saved_forms,
            policy_counts: &mut self.policy_counts,
            selected: (!is_benchmark).then_some(self.selected_rule).flatten(),
        };
        let graph_id = if is_benchmark { "benchmark" } else { "policy" };
        SnarlWidget::new()
            .style(SnarlStyle {
                wire_style: Some(WireStyle::Line),
                ..Default::default()
            })
            .id_salt(graph_id)
            .show(graph, &mut viewer, ui);
        let dropped = ui
            .ctx()
            .input(|input| {
                input
                    .pointer
                    .any_released()
                    .then(|| input.pointer.interact_pos())
                    .flatten()
            })
            .filter(|point| canvas.contains(*point))
            .and_then(|point| {
                egui::DragAndDrop::take_payload::<PaletteItem>(ui.ctx())
                    .map(|template| (*template, point))
            });
        let transform = viewer.transform;
        let action = viewer.action;
        if !is_benchmark {
            self.selected_rule = viewer.selected;
        }
        let progress = self.network.animation_progress(ui.ctx());
        if let Some(route) = &route
            && let Some(progress) = progress
        {
            route.paint(
                &positions,
                progress,
                transform,
                &ui.painter().with_clip_rect(canvas),
            );
        }
        if !is_benchmark && self.network.is_benchmark() && self.tab == PolicyTab::RuleTemplates {
            self.tab = PolicyTab::TestCases;
        }
        let count_key = if is_benchmark {
            self.network.benchmark_current().map(|index| format!("bench:{index}"))
        } else {
            self.active.map(|index| format!("sim:{index}"))
        };
        if let (Some(key), Some(outcome), Some(progress)) = (count_key, outcome, progress)
            && progress >= 1.0
            && self.counted_simulation.as_deref() != Some(key.as_str())
        {
            if let Some(code) = &outcome.code {
                *self.policy_counts.entry(code.clone()).or_insert(0) += 1;
            }
            self.counted_simulation = Some(key);
        }
        if let Some(key) = self.network.live_count_key() {
            let live_key = format!("live:{key}");
            if self.counted_simulation.as_deref() != Some(live_key.as_str()) {
                if let Some(code) = self.network.live_code() {
                    *self.policy_counts.entry(code).or_insert(0) += 1;
                }
                self.counted_simulation = Some(live_key);
            }
        }
        if is_benchmark {
            return;
        }
        if drag_released {
            for (id, info) in self.graph.nodes_ids_data_mut() {
                if self
                    .drag_positions
                    .get(&id)
                    .is_some_and(|original| original.distance(info.pos) > 0.1)
                {
                    info.pos = layout::snap(info.pos);
                }
            }
            self.drag_positions.clear();
        }
        if let Some((template, position)) = dropped.or_else(|| {
            self.add_template
                .take()
                .map(|template| (template, canvas.center()))
        }) {
            let position = layout::snap(transform.inverse() * position);
            match template {
                PaletteItem::Rule(template) => {
                    graph::insert_draft(&mut self.graph, position, DraftRule::new(template))
                }
                PaletteItem::Network => {
                    graph::insert_network(&mut self.graph, position);
                    self.save_layout();
                }
                PaletteItem::ListBuilder => {
                    graph::insert_list_builder(&mut self.graph, position);
                }
                PaletteItem::ListFilter => {
                    graph::insert_list_filter(&mut self.graph, position);
                }
            }
            ui.ctx().request_repaint();
        }
        let action = action.or_else(|| {
            let node = self.selected_rule?;
            if !ui.ctx().text_edit_focused()
                && ui.input_mut(|input| input.consume_key(egui::Modifiers::NONE, egui::Key::Delete))
            {
                Some(RuleAction::Delete(node))
            } else {
                None
            }
        });
        let action_taken = action.is_some();
        match action {
            Some(RuleAction::Save(node)) => self.save_rule(node),
            Some(RuleAction::Delete(node)) => self.delete_rule(node),
            Some(RuleAction::ApplyEdit(node)) => self.apply_rule_edit(node),
            Some(RuleAction::ApplyForm(node)) => self.apply_saved_form(node),
            None => {}
        }
        if action_taken || drag_released {
            self.save_layout();
        }
    }

    pub(crate) fn apply_saved_form(&mut self, node: egui_snarl::NodeId) {
        let Some(PolicyNode::Rule { id, .. }) = self.graph.get_node(node) else {
            return;
        };
        let Some(form) = self.saved_forms.get_mut(id) else {
            return;
        };
        let result = form.apply(&self.draft).and_then(|draft| {
            let parsed = draft
                .parse::<toml::Value>()
                .map_err(|error| error.to_string())?;
            evaluate(&self.program, &parsed, &Case::default())?;
            form.mark_applied(&draft)?;
            Ok((draft, parsed))
        });
        match result {
            Ok((draft, parsed)) => {
                self.message = format!("Updated rule {id}");
                self.draft = draft;
                self.active = None;
                self.refresh_graph(&parsed);
            }
            Err(error) => form.draft.error = error,
        }
    }

    pub(crate) fn apply_rule_edit(&mut self, node: egui_snarl::NodeId) {
        let Some(PolicyNode::Rule { id, .. }) = self.graph.get_node(node) else {
            return;
        };
        let Some(edit) = self.rule_edits.get_mut(id) else {
            return;
        };
        let result = edit.apply(&self.draft).and_then(|draft| {
            let parsed = draft
                .parse::<toml::Value>()
                .map_err(|error| error.to_string())?;
            evaluate(&self.program, &parsed, &Case::default())?;
            Ok((draft, parsed))
        });
        match result {
            Ok((draft, parsed)) => {
                self.message = format!("Updated rule {}", edit.id);
                self.draft = draft;
                self.active = None;
                self.refresh_graph(&parsed);
            }
            Err(error) => edit.error = error,
        }
    }

    pub(crate) fn delete_rule(&mut self, node: egui_snarl::NodeId) {
        match self.graph.get_node(node) {
            Some(PolicyNode::Input) => {
                self.graph.remove_node(node);
                self.active = None;
                self.message = "Network removed. Add it again from Rule templates.".into();
            }
            Some(PolicyNode::Draft(_)) => {
                self.graph.remove_node(node);
            }
            Some(PolicyNode::Rule { id, .. }) => {
                let updated = rules::remove_rule(&self.draft, id).and_then(|draft| {
                    let parsed = draft
                        .parse::<toml::Value>()
                        .map_err(|error| error.to_string())?;
                    Ok((draft, parsed))
                });
                match updated {
                    Ok((draft, parsed)) => {
                        self.message = format!("Deleted rule {id}");
                        self.draft = draft;
                        self.active = None;
                        self.refresh_graph(&parsed);
                    }
                    Err(error) => {
                        self.message = error;
                        return;
                    }
                }
            }
            Some(PolicyNode::PolicyTable { .. }) => {
                self.message = "Policy classifications are defined in Policy TOML".into();
                return;
            }
            Some(PolicyNode::Fallback) => {
                match rules::remove_fallback(&self.draft).and_then(|draft| {
                    let parsed = draft
                        .parse::<toml::Value>()
                        .map_err(|error| error.to_string())?;
                    Ok((draft, parsed))
                }) {
                    Ok((draft, parsed)) => {
                        self.message = "Deleted fallback".into();
                        self.draft = draft;
                        self.active = None;
                        self.refresh_graph(&parsed);
                    }
                    Err(error) => {
                        self.message = error;
                        return;
                    }
                }
            }
            _ => return,
        }
        self.selected_rule = None;
    }

    pub(crate) fn save_rule(&mut self, node: egui_snarl::NodeId) {
        let PolicyNode::Draft(draft) = &self.graph[node] else {
            return;
        };
        let result = draft.insert(&self.draft).and_then(|(text, id)| {
            let rules = text
                .parse::<toml::Value>()
                .map_err(|error| error.to_string())?;
            let form = SavedForm::new(draft.clone(), &text, &id)?;
            Ok((text, id, rules, form))
        });
        match result {
            Ok((text, id, rules, form)) => {
                self.saved_forms.insert(id.clone(), form);
                let position = self
                    .graph
                    .get_node_info(node)
                    .expect("draft node exists")
                    .pos;
                self.graph.remove_node(node);
                self.draft = text;
                self.active = None;
                self.refresh_graph(&rules);
                let saved = self.graph.node_ids().find_map(|(key, entry)| {
                    matches!(entry, PolicyNode::Rule { id: saved_id, .. } if saved_id == &id)
                        .then_some(key)
                });
                if let Some(key) = saved
                    && let Some(info) = self.graph.get_node_info_mut(key)
                {
                    info.pos = position;
                }
                self.message = format!("Added rule {id}");
            }
            Err(error) => {
                if let PolicyNode::Draft(draft) = &mut self.graph[node] {
                    draft.error = error;
                }
            }
        }
    }

    pub(crate) fn simulator(&mut self, ui: &mut egui::Ui) {
        ui.horizontal_wrapped(|ui| {
            for (hint, value, width) in [
                ("HTTP status", &mut self.case.status, 85.0),
                ("Provider ID", &mut self.case.provider, 120.0),
                ("Body code", &mut self.case.body_code, 100.0),
                ("Error message", &mut self.case.text, 220.0),
            ] {
                ui.add(
                    egui::TextEdit::singleline(value)
                        .hint_text(hint)
                        .desired_width(width),
                );
            }
            if ui
                .add_enabled(self.can_simulate(), egui::Button::new("Simulate"))
                .on_disabled_hover_text(
                    "Add Network from Rule templates and turn on Simulation mode",
                )
                .clicked()
                && let Err(error) = self.simulate(ui.ctx())
            {
                self.active = None;
                self.message = error;
            }
        });
        if self.network.simulates()
            && !self.network.is_benchmark()
            && self
                .graph
                .nodes()
                .any(|node| matches!(node, PolicyNode::Draft(_)))
        {
            ui.label("Use Add rule on draft nodes to include them in the simulation.");
        }
        ui.add_sized(
            [
                ui.available_width(),
                ui.text_style_height(&egui::TextStyle::Body),
            ],
            egui::Label::new(&self.message).truncate(),
        )
        .on_hover_text(&self.message);
    }
}

