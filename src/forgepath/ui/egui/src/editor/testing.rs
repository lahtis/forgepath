use std::sync::mpsc;
use std::thread;

use eframe::egui;

use crate::graph;
use crate::graph::PolicyNode;
use crate::simulation::{evaluate, Outcome, Run, TestResult, TestRun, TEMPLATE_POLICY};

use super::Editor;

impl Editor {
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
