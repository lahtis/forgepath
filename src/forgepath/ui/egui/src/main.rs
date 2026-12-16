mod animation;
mod benchmark;
mod graph;
mod layout;
mod network;
mod profiles;
mod rules;

use std::collections::BTreeMap;
use std::ffi::OsString;
use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::mpsc::{self, Receiver};
use std::thread;

use eframe::egui;
use egui_snarl::{
    Snarl,
    ui::{SnarlStyle, SnarlWidget, WireStyle},
};
use serde::{Deserialize, Serialize};

use graph::{PolicyNode, PolicyViewer, RuleAction};
use network::Network;
use rules::{DraftRule, RuleEdit, SavedForm, Template};

const EXAMPLE: &str = include_str!("../example-policy.toml");
const EMPTY_POLICY: &str = "schema_version = 1\nrule = []\n\n[policy]\n";

#[derive(Clone, Default, Deserialize)]
#[serde(default)]
struct Case {
    status: String,
    provider: String,
    body_code: String,
    text: String,
}

#[derive(Deserialize)]
struct TestCatalog {
    group: Vec<TestGroup>,
}

#[derive(Deserialize)]
struct TestGroup {
    title: String,
    reference: String,
    description: Option<String>,
    cases: Vec<TestCase>,
}

#[derive(Deserialize)]
struct TestCase {
    name: String,
    expected: String,
    source: Option<String>,
    #[serde(flatten)]
    input: Case,
}

#[derive(Default, PartialEq)]
enum PolicyTab {
    #[default]
    Toml,
    TestCases,
    Providers,
    RuleTemplates,
}

#[derive(Deserialize)]
struct Outcome {
    #[serde(skip)]
    success_status: Option<u16>,
    rule_id: Option<String>,
    code: Option<String>,
    cooldown: Option<String>,
}

impl Outcome {
    fn summary(&self) -> String {
        if let Some(status) = self.success_status {
            return format!("HTTP {status} → Success");
        }
        match &self.code {
            Some(code) => format!(
                "{} → {} · Cooldown: {}",
                self.rule_id.as_deref().unwrap_or("Fallback"),
                code,
                self.cooldown.as_deref().unwrap_or("—"),
            ),
            None => "No matching rule".into(),
        }
    }
}

#[derive(Serialize)]
struct Input<'a> {
    status: Option<u16>,
    provider: Option<&'a str>,
    body_code: &'a str,
    text: &'a str,
}

#[derive(Serialize)]
struct Request<'a> {
    rules: &'a toml::Value,
    input: Input<'a>,
}

fn evaluate(program: &OsString, rules: &toml::Value, case: &Case) -> Result<Outcome, String> {
    let status = match case.status.trim() {
        "" => None,
        value => Some(
            value
                .parse::<u16>()
                .ok()
                .filter(|n| (100..=599).contains(n))
                .ok_or("HTTP status must be between 100 and 599")?,
        ),
    };
    if let Some(status @ 200..=299) = status
        && case.body_code.trim().is_empty()
        && case.text.trim().is_empty()
    {
        return Ok(Outcome {
            success_status: Some(status),
            rule_id: None,
            code: None,
            cooldown: None,
        });
    }
    let provider = case.provider.trim();
    let request = serde_json::to_vec(&Request {
        rules,
        input: Input {
            status,
            provider: (!provider.is_empty()).then_some(provider),
            body_code: case.body_code.trim(),
            text: &case.text,
        },
    })
    .map_err(|error| error.to_string())?;
    let mut child = Command::new(program)
        .args(["errors", "simulate"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| format!("Could not start ForgePath: {error}"))?;
    let sent = child.stdin.take().expect("piped stdin").write_all(&request);
    let output = child
        .wait_with_output()
        .map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_owned());
    }
    sent.map_err(|error| error.to_string())?;
    serde_json::from_slice(&output.stdout).map_err(|error| error.to_string())
}

struct Run {
    case: Case,
    outcome: Result<Outcome, String>,
}

impl Run {
    fn result_text(&self) -> String {
        match &self.outcome {
            Ok(outcome) => outcome.summary(),
            Err(error) => format!("Simulation error: {error}"),
        }
    }

    fn clipboard_text(&self) -> String {
        format!(
            "HTTP status: {:?}\nProvider: {:?}\nBody code: {:?}\nMessage: {:?}\nResult: {}",
            self.case.status,
            self.case.provider,
            self.case.body_code,
            self.case.text,
            self.result_text(),
        )
    }
}

#[derive(Clone, Copy)]
enum PaletteItem {
    Rule(Template),
    Network,
    ListBuilder,
    ListFilter,
}

impl From<Template> for PaletteItem {
    fn from(template: Template) -> Self {
        Self::Rule(template)
    }
}

impl PaletteItem {
    fn label(&self) -> &'static str {
        match self {
            Self::Rule(template) => template.label(),
            Self::Network => "Network",
            Self::ListBuilder => "List builder",
            Self::ListFilter => "Checked items",
        }
    }
}

const TEMPLATE_POLICY: &str = "template-test-policy.toml";

struct TestRun {
    draft: String,
    started: usize,
}

#[derive(PartialEq)]
enum TestResult {
    Passed,
    Failed { expected: String, actual: String },
    Error,
}

impl TestResult {
    fn label(&self) -> &'static str {
        match self {
            Self::Passed => "Passed",
            Self::Failed { .. } => "Failed",
            Self::Error => "Simulation error",
        }
    }
}

struct Editor {
    program: OsString,
    draft: String,
    loaded_path: String,
    export_path: String,
    case: Case,
    tab: PolicyTab,
    catalog: TestCatalog,
    profiles: profiles::Profiles,
    graph: Snarl<PolicyNode>,
    benchmark_graph: Snarl<PolicyNode>,
    benchmark_revision: usize,
    selected_rule: Option<egui_snarl::NodeId>,
    rule_edits: BTreeMap<String, RuleEdit>,
    saved_forms: BTreeMap<String, SavedForm>,
    layout_state: Option<(PathBuf, layout::Layout)>,
    drag_positions: BTreeMap<egui_snarl::NodeId, egui::Pos2>,
    network: Network,
    graph_source: String,
    saved_policy: String,
    opened_policy_contents: Option<String>,
    confirm_new_policy: bool,
    reference_codes: Vec<String>,
    add_template: Option<PaletteItem>,
    pending: Option<(String, Receiver<Run>)>,
    test_run: Option<TestRun>,
    test_results: Vec<TestResult>,
    history: Vec<Run>,
    active: Option<usize>,
    policy_counts: BTreeMap<String, u64>,
    counted_simulation: Option<String>,
    message: String,
}

impl Editor {
    fn new() -> Self {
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

    fn sync_rule_forms(&mut self, policy: &toml::Value) {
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

    fn refresh_graph(&mut self, rules: &toml::Value) {
        if self.graph_source != self.draft {
            self.graph = graph::rebuild(rules, &self.graph);
            self.sync_rule_forms(rules);
            self.selected_rule = None;
            self.graph_source.clone_from(&self.draft);
        }
    }

    fn simulate(&mut self, ctx: &egui::Context) -> Result<(), String> {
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

    fn receive_result(&mut self) {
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

    fn export(&mut self) -> Result<(), String> {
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

    fn validate_policy_draft(&self) -> Result<toml::Value, String> {
        let rules = self
            .draft
            .parse::<toml::Value>()
            .map_err(|error| error.to_string())?;
        evaluate(&self.program, &rules, &Case::default())?;
        Ok(rules)
    }

    fn save_open_policy(&mut self) -> Result<(), String> {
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

    fn capture_layout(&self) -> layout::Layout {
        layout::Layout::capture(&self.graph)
    }

    fn save_layout(&mut self) {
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

    fn load_policy(&mut self, path: &Path) -> Result<String, String> {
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

    fn new_policy(&mut self) {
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

    fn new_policy_controls(&mut self, ui: &mut egui::Ui) {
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

    fn files(&mut self, ui: &mut egui::Ui, frame: &eframe::Frame) {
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

    fn save_policy_control(&mut self, ui: &mut egui::Ui) -> egui::Response {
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

    fn can_simulate(&self) -> bool {
        self.pending.is_none()
            && self.test_run.is_none()
            && self.network.simulates()
            && !self.network.is_benchmark()
            && graph::network_node(&self.graph).is_some()
    }

    fn advance_tests(&mut self, ctx: &egui::Context) {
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

    fn test_cases(&mut self, ui: &mut egui::Ui) {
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

    fn template_hint(&self) -> Option<&'static str> {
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

    fn rule_templates(&mut self, ui: &mut egui::Ui) {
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

    fn template_row(&mut self, ui: &mut egui::Ui, template: PaletteItem) -> egui::Response {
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

    fn policy_graph(&mut self, ui: &mut egui::Ui) {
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

    fn apply_saved_form(&mut self, node: egui_snarl::NodeId) {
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

    fn apply_rule_edit(&mut self, node: egui_snarl::NodeId) {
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

    fn delete_rule(&mut self, node: egui_snarl::NodeId) {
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

    fn save_rule(&mut self, node: egui_snarl::NodeId) {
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

    fn simulator(&mut self, ui: &mut egui::Ui) {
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

impl eframe::App for Editor {
    fn ui(&mut self, ui: &mut egui::Ui, frame: &mut eframe::Frame) {
        self.receive_result();
        egui::Panel::top("simulation").show(ui, |ui| {
            ui.heading("ForgePath Error Policy");
            self.simulator(ui);
        });
        egui::Panel::left("policy")
            .default_size(385.0)
            .resizable(true)
            .show(ui, |ui| {
                ui.horizontal_wrapped(|ui| {
                    ui.selectable_value(&mut self.tab, PolicyTab::Toml, "Policy TOML");
                    ui.selectable_value(&mut self.tab, PolicyTab::TestCases, "Test cases");
                    ui.selectable_value(&mut self.tab, PolicyTab::Providers, "Providers");
                    if ui
                        .selectable_value(&mut self.tab, PolicyTab::RuleTemplates, "Rule templates")
                        .clicked()
                    {
                        self.network.select_single_input();
                    }
                });
                match self.tab {
                    PolicyTab::TestCases => {
                        self.test_cases(ui);
                        return;
                    }
                    PolicyTab::Providers => {
                        self.profiles
                            .show(ui, &self.program, &mut self.case.provider);
                        return;
                    }
                    PolicyTab::RuleTemplates => {
                        self.rule_templates(ui);
                        return;
                    }
                    PolicyTab::Toml => {}
                }
                self.files(ui, frame);
                if ui.button("Refresh graph").clicked() {
                    match self.draft.parse::<toml::Value>() {
                        Ok(rules) => self.refresh_graph(&rules),
                        Err(error) => self.message = error.to_string(),
                    }
                }
                if self.draft != self.graph_source {
                    ui.label("Graph shows an earlier draft");
                }
                egui::ScrollArea::both().show(ui, |ui| {
                    let mut layouter = |ui: &egui::Ui, text: &dyn egui::TextBuffer, wrap_width: f32| {
                        let job = toml_layout_job(ui, text.as_str(), wrap_width);
                        ui.fonts_mut(|f| f.layout_job(job))
                    };
                    let output = egui::TextEdit::multiline(&mut self.draft)
                        .code_editor()
                        .desired_width(f32::INFINITY)
                        .layouter(&mut layouter)
                        .show(ui);
                    if output.response.changed() {
                        self.active = None;
                    }
                    let id = output.response.id;
                    output.response.context_menu(|ui| {
                        if ui.button("Cut").clicked() {
                            ui.memory_mut(|memory| memory.request_focus(id));
                            ui.ctx().send_viewport_cmd(egui::ViewportCommand::RequestCut);
                            ui.close();
                        }
                        if ui.button("Copy").clicked() {
                            ui.memory_mut(|memory| memory.request_focus(id));
                            ui.ctx().send_viewport_cmd(egui::ViewportCommand::RequestCopy);
                            ui.close();
                        }
                        if ui.button("Paste").clicked() {
                            ui.memory_mut(|memory| memory.request_focus(id));
                            ui.ctx()
                                .send_viewport_cmd(egui::ViewportCommand::RequestPaste);
                            ui.close();
                        }
                        ui.separator();
                        if ui.button("Select all").clicked() {
                            ui.memory_mut(|memory| memory.request_focus(id));
                            if let Some(mut state) =
                                egui::widgets::text_edit::TextEditState::load(ui.ctx(), id)
                            {
                                state.cursor.set_char_range(Some(
                                    egui::text::CCursorRange::two(
                                        egui::text::CCursor::new(0),
                                        egui::text::CCursor::new(self.draft.chars().count()),
                                    ),
                                ));
                                state.store(ui.ctx(), id);
                            }
                            ui.close();
                        }
                    });
                });
            });
        egui::Panel::bottom("history")
            .default_size(145.0)
            .resizable(true)
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.heading("Simulation history");
                    if ui
                        .add_enabled(!self.history.is_empty(), egui::Button::new("Copy history"))
                        .clicked()
                    {
                        let text = self
                            .history
                            .iter()
                            .rev()
                            .map(Run::clipboard_text)
                            .collect::<Vec<_>>()
                            .join("\n\n");
                        ui.ctx().copy_text(text);
                        self.message = "Simulation history copied".into();
                    }
                });
                egui::ScrollArea::vertical().show(ui, |ui| {
                    for run in self.history.iter().rev() {
                        ui.horizontal_wrapped(|ui| {
                            if ui.button("Reuse input").clicked() {
                                self.case = run.case.clone();
                            }
                            if ui.button("Copy").clicked() {
                                ui.ctx().copy_text(run.clipboard_text());
                                self.message = "Simulation copied".into();
                            }
                            ui.label(format!(
                                "HTTP {} · {} · {}",
                                run.case.status, run.case.provider, run.case.body_code
                            ));
                            ui.label(run.result_text());
                        });
                    }
                });
            });
        egui::CentralPanel::default().show(ui, |ui| self.policy_graph(ui));
        self.advance_tests(ui.ctx());
    }
}

fn replace_open_policy(path: &Path, expected: &str, draft: &str) -> Result<(), String> {
    let parent = path
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let metadata = fs::metadata(path).map_err(|error| error.to_string())?;
    if !metadata.is_file() {
        return Err("Expected an existing policy file".into());
    }
    let mut temporary =
        tempfile::NamedTempFile::new_in(parent).map_err(|error| error.to_string())?;
    temporary
        .write_all(draft.as_bytes())
        .map_err(|error| error.to_string())?;
    temporary
        .as_file()
        .set_permissions(metadata.permissions())
        .map_err(|error| error.to_string())?;
    let latest = fs::read_to_string(path).map_err(|error| error.to_string())?;
    if latest != expected {
        return Err(
            "Policy changed on disk. Reload it or use Export copy to keep this draft.".into(),
        );
    }
    temporary.persist(path).map_err(|error| error.to_string())?;
    Ok(())
}

#[derive(Clone, Copy)]
struct TomlColors {
    base: egui::Color32,
    string: egui::Color32,
    number: egui::Color32,
    comment: egui::Color32,
    punct: egui::Color32,
}

fn toml_layout_job(ui: &egui::Ui, text: &str, wrap_width: f32) -> egui::text::LayoutJob {
    let mut job = egui::text::LayoutJob::default();
    let font = egui::TextStyle::Monospace.resolve(ui.style());
    let colors = TomlColors {
        base: ui.visuals().widgets.inactive.text_color(),
        string: egui::Color32::from_rgb(220, 180, 120),
        number: egui::Color32::from_rgb(190, 140, 255),
        comment: egui::Color32::from_rgb(120, 150, 120),
        punct: ui.visuals().weak_text_color(),
    };
    let key = egui::Color32::from_rgb(130, 180, 255);
    let header = egui::Color32::from_rgb(255, 200, 120);
    let fmt = |color: egui::Color32| egui::TextFormat::simple(font.clone(), color);

    for line in text.split_inclusive('\n') {
        let trimmed = line.trim_start();
        if trimmed.starts_with('#') {
            job.append(line, 0.0, fmt(colors.comment));
            continue;
        }
        if trimmed.starts_with('[') {
            job.append(line, 0.0, fmt(header));
            continue;
        }
        if let Some((left, right)) = line.split_once('=') {
            job.append(left, 0.0, fmt(key));
            job.append("=", 0.0, fmt(colors.punct));
            append_toml_value(&mut job, right, &font, colors);
            continue;
        }
        job.append(line, 0.0, fmt(colors.base));
    }
    job.wrap.max_width = wrap_width;
    job
}

fn append_toml_value(
    job: &mut egui::text::LayoutJob,
    value: &str,
    font: &egui::FontId,
    colors: TomlColors,
) {
    let fmt = |color: egui::Color32| egui::TextFormat::simple(font.clone(), color);
    let mut chars = value.char_indices().peekable();
    let mut plain_start = 0usize;
    let flush_plain = |job: &mut egui::text::LayoutJob, start: usize, end: usize| {
        if start < end {
            let segment = &value[start..end];
            let color = {
                let trimmed = segment.trim();
                if trimmed.is_empty() {
                    colors.base
                } else if matches!(trimmed, "true" | "false") || trimmed.parse::<f64>().is_ok() {
                    colors.number
                } else {
                    colors.base
                }
            };
            job.append(segment, 0.0, egui::TextFormat::simple(font.clone(), color));
        }
    };
    while let Some((index, ch)) = chars.next() {
        match ch {
            '"' | '\'' => {
                flush_plain(job, plain_start, index);
                let quote = ch;
                let mut end = value.len();
                let mut escaped = false;
                for (i, c) in chars.by_ref() {
                    if quote == '"' && escaped {
                        escaped = false;
                        continue;
                    }
                    if quote == '"' && c == '\\' {
                        escaped = true;
                        continue;
                    }
                    if c == quote {
                        end = i + c.len_utf8();
                        break;
                    }
                }
                job.append(&value[index..end], 0.0, fmt(colors.string));
                plain_start = end;
            }
            '#' => {
                flush_plain(job, plain_start, index);
                job.append(&value[index..], 0.0, fmt(colors.comment));
                return;
            }
            '{' | '}' | '[' | ']' | ',' => {
                flush_plain(job, plain_start, index);
                let end = index + ch.len_utf8();
                job.append(&value[index..end], 0.0, fmt(colors.punct));
                plain_start = end;
            }
            _ => {}
        }
    }
    flush_plain(job, plain_start, value.len());
}

fn wheel_zoom(ctx: &egui::Context, canvas: egui::Rect) -> Option<(egui::Pos2, egui::Vec2)> {
    if egui::Popup::is_any_open(ctx) {
        return None;
    }
    ctx.input(|input| {
        let pointer = input.pointer.hover_pos()?;
        let pan = input.smooth_scroll_delta();
        (canvas.contains(pointer) && pan.y != 0.0).then_some((pointer, pan))
    })
}

fn main() -> eframe::Result {
    eframe::run_native(
        "ForgePath Error Policy",
        eframe::NativeOptions {
            viewport: egui::ViewportBuilder::default().with_inner_size([1440.0, 900.0]),
            ..Default::default()
        },
        Box::new(|_| Ok(Box::new(Editor::new()))),
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    const THREE_RULE_POLICY: &str = r#"schema_version = 1
rule = [{ id = "http-400", when = { status = 400 }, code = "UNKNOWN_ERROR" }, { id = "http-500", when = { status = 500 }, code = "UNKNOWN_ERROR" }, { id = "http-401", when = { status = 401 }, code = "MISSING_SESSION_ID" }]

[policy]
# Verify the UNKNOWN_ERROR cooldown policy against the implementation.
# An unknown error does not open the node circuit breaker.
[policy.UNKNOWN_ERROR]
temporary = false
node_breaker = false

[policy.MISSING_SESSION_ID]
temporary = false
cooldown = "none"
hint = "Tarkista OpenCode-istunnon vaatimukset."
"#;

    #[test]
    fn template_test_policy_loads_one_editable_form_per_template() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("template-test-policy.toml");
        let mut editor = Editor::new();
        editor.load_policy(&path).unwrap();
        assert_eq!(editor.saved_forms.len(), Template::ALL.len());
        for template in Template::ALL {
            assert_eq!(
                editor
                    .saved_forms
                    .values()
                    .filter(|form| form.draft.template == template)
                    .count(),
                1
            );
        }
    }

    #[test]
    fn in_place_save_keeps_inline_rules_and_rejects_external_changes() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("policy.toml");
        let original = THREE_RULE_POLICY;
        fs::write(&path, original).unwrap();
        let edit = original.replace("status = 500", "status = 503");
        replace_open_policy(&path, original, &edit).unwrap();
        assert_eq!(fs::read_to_string(&path).unwrap(), edit);
        let paste = original.replace("status = 500", "status = 502");
        assert!(
            replace_open_policy(&path, original, &paste)
                .unwrap_err()
                .contains("changed on disk")
        );
        assert_eq!(fs::read_to_string(&path).unwrap(), edit);
    }

    #[cfg(unix)]
    #[test]
    #[ignore = "requires Python 3 for the real ForgePath export validator"]
    fn policy_forms_remain_editable_after_export_and_in_place_save() {
        use std::os::unix::fs::PermissionsExt;

        fn labels(shape: &egui::Shape, label: &str, points: &mut Vec<egui::Pos2>) {
            match shape {
                egui::Shape::Text(text) if text.galley.text() == label => {
                    points.push(text.visual_bounding_rect().center());
                }
                egui::Shape::Vec(shapes) => {
                    for shape in shapes {
                        labels(shape, label, points);
                    }
                }
                _ => {}
            }
        }

        fn frame(
            editor: &mut Editor,
            ctx: &egui::Context,
            events: Vec<egui::Event>,
            label: &str,
        ) -> Vec<egui::Pos2> {
            let input = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::vec2(1920.0, 1200.0),
                )),
                events,
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
            });
            output.textures_delta.clear();
            let mut points = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, label, &mut points);
            }
            points
        }

        let directory = tempfile::tempdir().unwrap();
        let executable = directory.path().join("forgepath");
        let python_src = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../..")
            .canonicalize()
            .unwrap();
        fs::write(&executable, format!(
            "#!/usr/bin/env python3\nimport sys\nsys.path.insert(0, {})\nfrom forgepath.cli.main import main\nraise SystemExit(main())\n",
            serde_json::to_string(&python_src).unwrap()
        )).unwrap();
        fs::set_permissions(&executable, fs::Permissions::from_mode(0o700)).unwrap();

        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        editor.new_policy();
        graph::insert_network(&mut editor.graph, egui::pos2(-720.0, -250.0));
        for (status, code, point) in [
            (400, "INVALID_REQUEST", egui::pos2(-350.0, -270.0)),
            (503, "SERVICE_UNAVAILABLE", egui::pos2(-350.0, -35.0)),
        ] {
            graph::insert_draft(
                &mut editor.graph,
                point,
                DraftRule::for_http_test(status, code),
            );
        }

        frame(&mut editor, &ctx, vec![], "Add rule");
        for expected_count in [2, 1] {
            let mut buttons = frame(&mut editor, &ctx, vec![], "Add rule");
            buttons.sort_by(|first, second| first.y.total_cmp(&second.y));
            assert_eq!(buttons.len(), expected_count);
            let pos = buttons[0];
            for pressed in [true, false] {
                frame(
                    &mut editor,
                    &ctx,
                    vec![
                        egui::Event::PointerMoved(pos),
                        egui::Event::PointerButton {
                            pos,
                            button: egui::PointerButton::Primary,
                            pressed,
                            modifiers: egui::Modifiers::NONE,
                        },
                    ],
                    "Add rule",
                );
            }
        }
        let visible = frame(&mut editor, &ctx, vec![], "Apply");
        assert_eq!(visible.len(), 2);
        let before: BTreeMap<_, _> = editor
            .graph
            .nodes_pos()
            .filter_map(|(pos, node)| {
                if let PolicyNode::Rule { id, .. } = node {
                    Some((id.clone(), pos))
                } else {
                    None
                }
            })
            .collect();

        let path = directory.path().join("two-rules.toml");
        editor.program = executable.into();
        editor.export_path = path.to_string_lossy().into_owned();
        editor.export().unwrap();
        let mut reopened = Editor::new();
        reopened.load_policy(&path).unwrap();
        let reopened_ctx = egui::Context::default();
        assert_eq!(
            frame(&mut reopened, &reopened_ctx, vec![], "Apply").len(),
            2
        );
        assert!(frame(&mut reopened, &reopened_ctx, vec![], "Close form").is_empty());
        for (pos, node) in reopened.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(Some(&pos), before.get(id));
                assert!(reopened.saved_forms.contains_key(id));
            }
        }
        let rules: toml::Value = reopened.draft.parse().unwrap();
        assert_eq!(rules["rule"].as_array().unwrap().len(), 2);
        assert_eq!(rules["rule"][0]["when"]["status"].as_integer(), Some(400));
        assert_eq!(rules["rule"][1]["when"]["status"].as_integer(), Some(503));

        reopened.program = editor.program;
        reopened.draft = reopened.draft.replace("status = 503", "status = 502");
        reopened.save_open_policy().unwrap();
        let mut saved_again = Editor::new();
        saved_again.load_policy(&path).unwrap();
        let parsed: toml::Value = saved_again.draft.parse().unwrap();
        assert_eq!(parsed["rule"][1]["when"]["status"].as_integer(), Some(502));
        for (pos, node) in saved_again.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(Some(&pos), before.get(id));
            }
        }

        let three_path = directory.path().join("three-rules.toml");
        fs::write(&three_path, THREE_RULE_POLICY).unwrap();
        let mut three = Editor::new();
        three.program = reopened.program;
        three.load_policy(&three_path).unwrap();
        let positions = BTreeMap::from([
            ("http-400", egui::pos2(-352.0, -320.0)),
            ("http-500", egui::pos2(-352.0, -128.0)),
            ("http-401", egui::pos2(-352.0, 64.0)),
        ]);
        for node in three.graph.nodes_info_mut() {
            if let PolicyNode::Rule { id, .. } = &node.value {
                node.pos = positions[id.as_str()];
            }
        }
        // Change just the 500 rule by the same edit path used by its form.
        let mut edit = RuleEdit::open(&three.draft, "http-500").unwrap();
        edit.set_condition_for_test("{ status = 503 }");
        three.draft = edit.apply(&three.draft).unwrap();
        let save_ctx = egui::Context::default();
        let mut save_button = egui::Rect::NOTHING;
        for pressed in [None, Some(true), Some(false)] {
            let events = pressed.map_or_else(Vec::new, |pressed| {
                let pos = save_button.center();
                vec![
                    egui::Event::PointerMoved(pos),
                    egui::Event::PointerButton {
                        pos,
                        button: egui::PointerButton::Primary,
                        pressed,
                        modifiers: egui::Modifiers::NONE,
                    },
                ]
            });
            let mut output = save_ctx.run_ui(
                egui::RawInput {
                    events,
                    ..Default::default()
                },
                |ui| {
                    save_button = three.save_policy_control(ui).rect;
                },
            );
            output.textures_delta.clear();
        }
        assert_eq!(three.message, "Policy saved");
        let text = fs::read_to_string(&three_path).unwrap();
        assert!(text.contains("rule = ["));
        assert!(text.contains("# An unknown error does not open the node circuit breaker."));
        let mut three_reopened = Editor::new();
        three_reopened.load_policy(&three_path).unwrap();
        assert_eq!(three_reopened.saved_forms.len(), 3);
        for (pos, node) in three_reopened.graph.nodes_pos() {
            if let PolicyNode::Rule { id, .. } = node {
                assert_eq!(pos, positions[id.as_str()]);
            }
        }
        let graph_ctx = egui::Context::default();
        assert_eq!(
            frame(&mut three_reopened, &graph_ctx, vec![], "Apply").len(),
            3
        );
        let parsed: toml::Value = three_reopened.draft.parse().unwrap();
        let old: toml::Value = THREE_RULE_POLICY.parse().unwrap();
        assert_eq!(parsed["policy"], old["policy"]);
        assert_eq!(parsed["rule"][0], old["rule"][0]);
        assert_eq!(parsed["rule"][2], old["rule"][2]);
        assert_eq!(parsed["rule"][1]["when"]["status"].as_integer(), Some(503));

        let template_path = directory.path().join("template-test-policy.toml");
        fs::write(&template_path, include_str!("../template-test-policy.toml")).unwrap();
        let mut simulator = Editor::new();
        simulator.program = three.program;
        simulator.load_policy(&template_path).unwrap();
        let templates: toml::Value = simulator.draft.parse().unwrap();
        let rules = templates["rule"].as_array().unwrap();
        for (index, rule) in rules.iter().enumerate() {
            let rule_id = rule["id"].as_str().unwrap();
            let _code = rule["code"].as_str().unwrap();
            let y = -620.0 + index as f32 * 225.0;
            for node in simulator.graph.nodes_info_mut() {
                match &node.value {
                    PolicyNode::Rule { id, .. } if id == rule_id => {
                        node.pos = egui::pos2(-560.0, y)
                    }
                    PolicyNode::PolicyTable { .. } => node.pos = egui::pos2(100.0, -620.0),
                    PolicyNode::Input => node.pos = egui::pos2(-970.0, -620.0),
                    _ => {}
                }
            }
        }

        fn has_ball(shape: &egui::Shape) -> bool {
            match shape {
                egui::Shape::Circle(circle) => {
                    circle.radius == 6.0 && circle.stroke.color == egui::Color32::BLACK
                }
                egui::Shape::Vec(shapes) => shapes.iter().any(has_ball),
                _ => false,
            }
        }

        fn simulation_frame(
            editor: &mut Editor,
            ctx: &egui::Context,
            events: Vec<egui::Event>,
        ) -> (Option<egui::Pos2>, Vec<egui::Pos2>, bool) {
            let input = egui::RawInput {
                screen_rect: Some(egui::Rect::from_min_size(
                    egui::Pos2::ZERO,
                    egui::vec2(3000.0, 3200.0),
                )),
                events,
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                editor.receive_result();
                egui::Panel::top("test-simulation").show(ui, |ui| editor.simulator(ui));
                egui::Panel::left("test-cases")
                    .default_size(385.0)
                    .show(ui, |ui| editor.test_cases(ui));
                egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
                editor.advance_tests(ui.ctx());
            });
            output.textures_delta.clear();
            let mut buttons = Vec::new();
            let mut forms = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, "Run all 6 tests", &mut buttons);
                labels(&shape.shape, "Apply", &mut forms);
            }
            forms.sort_by(|left, right| left.y.total_cmp(&right.y));
            (
                buttons.first().copied(),
                forms,
                output.shapes.iter().any(|entry| has_ball(&entry.shape)),
            )
        }

        let original_expected = simulator.catalog.group[0].cases[1].expected.clone();
        for fail_one in [false, true] {
            simulator.history.clear();
            simulator.active = None;
            simulator.catalog.group[0].cases[1].expected = if fail_one {
                "INTENTIONAL_TEST_MISMATCH".into()
            } else {
                original_expected.clone()
            };
            let ctx = egui::Context::default();
            simulation_frame(&mut simulator, &ctx, vec![]);
            let (button, baseline, _) = simulation_frame(&mut simulator, &ctx, vec![]);
            assert_eq!(baseline.len(), 6);
            let pos = button.expect("batch button");
            for pressed in [true, false] {
                simulation_frame(
                    &mut simulator,
                    &ctx,
                    vec![
                        egui::Event::PointerMoved(pos),
                        egui::Event::PointerButton {
                            pos,
                            button: egui::PointerButton::Primary,
                            pressed,
                            modifiers: egui::Modifiers::NONE,
                        },
                    ],
                );
            }
            let deadline = std::time::Instant::now() + std::time::Duration::from_secs(30);
            for (index, rule) in rules.iter().enumerate() {
                let drawn = loop {
                    assert!(std::time::Instant::now() < deadline, "batch timed out");
                    std::thread::sleep(std::time::Duration::from_millis(15));
                    let (_, after, drawn) = simulation_frame(&mut simulator, &ctx, vec![]);
                    assert_eq!(after, baseline, "rule forms shifted during the batch");
                    if simulator.history.len() > index {
                        break drawn;
                    }
                };
                assert!(drawn, "route ball was not painted for {}", rule["id"]);
                assert_eq!(simulator.history.len(), index + 1);
                let outcome = simulator.history[index].outcome.as_ref().unwrap();
                assert_eq!(outcome.rule_id.as_deref(), rule["id"].as_str());
                assert_eq!(outcome.code.as_deref(), rule["code"].as_str());
                let route = animation::Route::from_outcome(&simulator.graph, outcome).unwrap();
                let [
                    animation::Port::Out(_),
                    animation::Port::In(input),
                    animation::Port::Out(output),
                    animation::Port::In(_),
                ] = route.ports()
                else {
                    panic!("expected Network → rule → classification")
                };
                assert_eq!(input.node, output.node);
                assert!(
                    matches!(&simulator.graph[input.node], PolicyNode::Rule { id, .. } if Some(id.as_str()) == rule["id"].as_str())
                );
            }
            while simulator.test_run.is_some() {
                assert!(
                    std::time::Instant::now() < deadline,
                    "final route timed out"
                );
                std::thread::sleep(std::time::Duration::from_millis(15));
                let (_, after, drawn) = simulation_frame(&mut simulator, &ctx, vec![]);
                assert!(drawn);
                assert_eq!(after, baseline);
            }
            assert_eq!(simulator.history.len(), 6);
            let output = ctx.run_ui(egui::RawInput::default(), |ui| simulator.test_cases(ui));
            let mut passed_labels = Vec::new();
            let mut failed_labels = Vec::new();
            for shape in &output.shapes {
                labels(&shape.shape, "Passed", &mut passed_labels);
                labels(&shape.shape, "Failed", &mut failed_labels);
            }
            assert_eq!(passed_labels.len(), if fail_one { 5 } else { 6 });
            assert_eq!(failed_labels.len(), usize::from(fail_one));
            if fail_one {
                assert!(
                    matches!(&simulator.test_results[1], TestResult::Failed { expected, actual }
                    if expected == "INTENTIONAL_TEST_MISMATCH" && actual == "MISSING_SESSION_ID")
                );
                let mut expected_labels = Vec::new();
                let mut actual_labels = Vec::new();
                for shape in &output.shapes {
                    labels(
                        &shape.shape,
                        "Expected: INTENTIONAL_TEST_MISMATCH",
                        &mut expected_labels,
                    );
                    labels(
                        &shape.shape,
                        "Actual: MISSING_SESSION_ID",
                        &mut actual_labels,
                    );
                }
                assert_eq!(expected_labels.len(), 1);
                assert_eq!(actual_labels.len(), 1);
                assert!(
                    simulator.test_results[2..]
                        .iter()
                        .all(|result| *result == TestResult::Passed)
                );
            }
            assert_eq!(
                simulator.message,
                if fail_one {
                    "Finished 6 tests · 5 matched the expected result"
                } else {
                    "Finished 6 tests · 6 matched the expected result"
                }
            );
        }
    }

    #[test]
    fn loaded_rules_have_editable_forms_without_layout_metadata() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        let text = EXAMPLE.replace("status = 405", "status = 405, status_in = [405, 409]");
        fs::write(&policy, text).unwrap();
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        assert!(editor.rule_edits.contains_key("http-method-not-allowed"));
    }

    #[test]
    fn new_policy_has_no_network_or_rules_and_accepts_a_network_template() {
        let mut editor = Editor::new();
        editor.loaded_path = "old.toml".into();
        editor.new_policy();
        assert!(editor.loaded_path.is_empty());
        assert_eq!(editor.graph.nodes().count(), 0);
        let policy: toml::Value = editor.draft.parse().unwrap();
        assert!(policy["rule"].as_array().unwrap().is_empty());
        assert!(policy["policy"].as_table().unwrap().is_empty());
        assert!(editor.tab == PolicyTab::RuleTemplates);
        assert!(editor.template_hint().unwrap().contains("add Network"));

        editor.add_template = Some(PaletteItem::Network);
        let mut output =
            egui::Context::default().run_ui(Default::default(), |ui| editor.policy_graph(ui));
        output.textures_delta.clear();
        assert_eq!(editor.graph.nodes().count(), 1);
        assert!(graph::network_node(&editor.graph).is_some());
        assert_eq!(editor.draft, EMPTY_POLICY);
        assert!(
            editor
                .template_hint()
                .unwrap()
                .contains("400 → INVALID_REQUEST")
        );
        graph::insert_draft(
            &mut editor.graph,
            egui::pos2(300.0, 100.0),
            DraftRule::new(Template::Http),
        );
        assert!(editor.template_hint().unwrap().contains("Add rule"));
    }

    #[test]
    fn network_can_be_removed_reopened_and_added_from_the_palette() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        fs::write(&policy, EXAMPLE).unwrap();
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        editor.delete_rule(graph::network_node(&editor.graph).unwrap());
        editor.save_layout();
        assert_eq!(editor.draft, EXAMPLE);

        let mut reopened = Editor::new();
        reopened.load_policy(&policy).unwrap();
        assert!(graph::network_node(&reopened.graph).is_none());
        let parsed = EXAMPLE.parse().unwrap();
        let rebuilt = graph::rebuild(&parsed, &reopened.graph);
        assert!(graph::network_node(&rebuilt).is_none());

        reopened.add_template = Some(PaletteItem::Network);
        let mut output =
            egui::Context::default().run_ui(Default::default(), |ui| reopened.policy_graph(ui));
        output.textures_delta.clear();
        let source = graph::network_node(&reopened.graph).unwrap();
        let outgoing = reopened.graph.out_pin(egui_snarl::OutPinId {
            node: source,
            output: 0,
        });
        assert_eq!(outgoing.remotes.len(), 2);
        assert_eq!(reopened.draft, EXAMPLE);
    }

    #[test]
    fn reopening_a_policy_restores_positions_and_open_template_forms() {
        let directory = tempfile::tempdir().unwrap();
        let policy = directory.path().join("policy.toml");
        fs::write(&policy, EXAMPLE).unwrap();
        let id = "http-method-not-allowed";
        let mut editor = Editor::new();
        editor.load_policy(&policy).unwrap();
        let point = layout::snap(egui::pos2(483.0, 269.0));
        let rule_node = editor
            .graph
            .nodes_info_mut()
            .find(|node| {
                matches!(
                    &node.value, PolicyNode::Rule { id: rule_id, .. } if rule_id == id
                )
            })
            .unwrap();
        rule_node.pos = point;
        let document: toml::Value = EXAMPLE.parse().unwrap();
        editor.saved_forms.insert(
            id.into(),
            SavedForm::restore(Template::Http, EXAMPLE, &document["rule"][0]).unwrap(),
        );
        editor.save_layout();

        let mut reopened = Editor::new();
        reopened.load_policy(&policy).unwrap();
        assert!(reopened.graph.nodes_pos().any(|(pos, node)| {
            pos == point && matches!(node, PolicyNode::Rule { id: rule_id, .. } if rule_id == id)
        }));
        assert!(reopened.saved_forms.contains_key(id));

        assert_eq!(fs::read_to_string(policy).unwrap(), EXAMPLE);
    }

    #[test]
    fn an_open_dropdown_blocks_mouse_wheel_zoom() {
        for popup_open in [false, true] {
            let ctx = egui::Context::default();
            let canvas = egui::Rect::from_min_size(egui::Pos2::ZERO, egui::vec2(640.0, 480.0));
            let input = egui::RawInput {
                screen_rect: Some(canvas),
                events: vec![
                    egui::Event::PointerMoved(canvas.center()),
                    egui::Event::MouseWheel {
                        unit: egui::MouseWheelUnit::Point,
                        delta: egui::vec2(0.0, 120.0),
                        phase: egui::TouchPhase::Move,
                        modifiers: egui::Modifiers::NONE,
                    },
                ],
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |_| {
                if popup_open {
                    egui::Popup::open_id(&ctx, egui::Id::new("test-dropdown"));
                }
                assert_eq!(wheel_zoom(&ctx, canvas).is_none(), popup_open);
            });
            output.textures_delta.clear();
        }
    }

    #[test]
    fn deleting_fallback_preserves_the_unknown_error_policy() {
        let mut editor = Editor::new();
        let fallback = editor
            .graph
            .node_ids()
            .find_map(|(id, entry)| matches!(entry, PolicyNode::Fallback).then_some(id))
            .unwrap();
        editor.delete_rule(fallback);
        let draft: toml::Value = editor.draft.parse().unwrap();
        assert!(draft.get("fallback").is_none());
        assert!(draft["policy"].get("UNKNOWN_ERROR").is_some());
        assert!(
            !editor
                .graph
                .nodes()
                .any(|node| matches!(node, PolicyNode::Fallback))
        );
    }

    #[test]
    fn delete_key_removes_the_selected_rule_from_toml_and_graph() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        editor.selected_rule = editor.graph.node_ids().find_map(|(node, entry)| {
            matches!(entry, PolicyNode::Rule { id, .. } if id == "http-method-not-allowed")
                .then_some(node)
        });
        let input = egui::RawInput {
            events: vec![egui::Event::Key {
                key: egui::Key::Delete,
                physical_key: None,
                pressed: true,
                repeat: false,
                modifiers: egui::Modifiers::NONE,
            }],
            ..Default::default()
        };
        let mut output = ctx.run_ui(input, |ui| editor.policy_graph(ui));
        output.textures_delta.clear();
        assert!(!editor.draft.contains("http-method-not-allowed"));
        assert!(!editor.graph.nodes().any(
            |entry| matches!(entry, PolicyNode::Rule { id, .. } if id == "http-method-not-allowed")
        ));
        assert!(editor.draft.contains("[policy.METHOD_NOT_ALLOWED]"));
    }

    #[test]
    fn clicking_add_creates_the_selected_template_in_the_policy_graph() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        let mut button = egui::Rect::NOTHING;
        let screen_rect = Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(900.0, 600.0),
        ));
        for pressed in [None, Some(true), Some(false)] {
            let events = pressed.map_or_else(Vec::new, |pressed| {
                let pos = button.center();
                vec![
                    egui::Event::PointerMoved(pos),
                    egui::Event::PointerButton {
                        pos,
                        button: egui::PointerButton::Primary,
                        pressed,
                        modifiers: egui::Modifiers::NONE,
                    },
                ]
            });
            let mut output = ctx.run_ui(
                egui::RawInput {
                    screen_rect,
                    events,
                    ..Default::default()
                },
                |ui| {
                    egui::Panel::left("test-templates").show(ui, |ui| {
                        button = editor
                            .template_row(ui, Template::MessageContains.into())
                            .rect;
                    });
                    egui::CentralPanel::default().show(ui, |ui| editor.policy_graph(ui));
                },
            );
            output.textures_delta.clear();
        }
        assert!(editor.graph.nodes().any(|node| matches!(
            node, PolicyNode::Draft(draft) if matches!(draft.template, Template::MessageContains)
        )));
    }

    #[test]
    fn dropping_a_template_on_the_canvas_adds_a_draft_node() {
        let ctx = egui::Context::default();
        let mut editor = Editor::new();
        let original = editor.draft.clone();
        let point = egui::pos2(450.0, 300.0);
        let screen_rect = Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(900.0, 600.0),
        ));
        for pressed in [true, false] {
            let input = egui::RawInput {
                screen_rect,
                events: vec![egui::Event::PointerButton {
                    pos: point,
                    button: egui::PointerButton::Primary,
                    pressed,
                    modifiers: egui::Modifiers::NONE,
                }],
                ..Default::default()
            };
            let mut output = ctx.run_ui(input, |ui| {
                if pressed {
                    egui::DragAndDrop::set_payload(&ctx, PaletteItem::Rule(Template::Http));
                }
                editor.policy_graph(ui);
            });
            output.textures_delta.clear();
        }
        assert_eq!(
            editor
                .graph
                .nodes()
                .filter(|node| matches!(node, PolicyNode::Draft(_)))
                .count(),
            1
        );
        let draft_id = editor
            .graph
            .node_ids()
            .find_map(|(id, node)| matches!(node, PolicyNode::Draft(_)).then_some(id))
            .unwrap();
        let input = editor.graph.in_pin(egui_snarl::InPinId {
            node: draft_id,
            input: 0,
        });
        assert_eq!(input.remotes.len(), 1);
        assert!(matches!(
            editor.graph[input.remotes[0].node],
            PolicyNode::Input
        ));
        assert_eq!(editor.draft, original);
    }

    #[test]
    fn successful_response_without_error_fields_skips_policy_evaluation() {
        let case = Case {
            status: "200".into(),
            provider: "openrouter".into(),
            ..Case::default()
        };
        let outcome = evaluate(&OsString::new(), &EXAMPLE.parse().unwrap(), &case).unwrap();
        assert_eq!(outcome.summary(), "HTTP 200 → Success");
        assert!(outcome.code.is_none());
        assert!(outcome.cooldown.is_none());
    }
}
