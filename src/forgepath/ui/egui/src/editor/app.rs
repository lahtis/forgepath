use eframe::egui;

use crate::simulation::{PolicyTab, Run};

use super::{toml_layout_job, Editor};

impl eframe::App for Editor {
    fn ui(&mut self, ui: &mut egui::Ui, frame: &mut eframe::Frame) {
        self.receive_result();
        egui::Panel::top("simulation").show(ui, |ui| {
            ui.heading("Forgepath Blueprint Editor and Simulation");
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
                    ui.selectable_value(&mut self.tab, PolicyTab::Packages, "Packages");
                    if ui.selectable_value(&mut self.tab, PolicyTab::Archive, "Archive").clicked() {
                        self.archive.refresh(ui.ctx(), &self.program);
                    }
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
                    PolicyTab::Packages => {
                        self.package_controls(ui, frame);
                        return;
                    }
                    PolicyTab::Archive => {
                        let path = self.package_source.as_ref().map_or_else(
                            || std::path::Path::new(&self.loaded_path),
                            |source| source.path.as_path(),
                        );
                        let label = path.file_name().and_then(|name| name.to_str()).unwrap_or_default();
                        self.archive.show(ui, frame, &self.program, &self.draft, &self.case, label);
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
                    let cursor_range = output.cursor_range.filter(|range| !range.is_empty()).or_else(|| {
                        ui.ctx().data(|d| d.get_temp::<egui::text_selection::CCursorRange>(id.with("toml-selection")))
                    });
                    if let Some(range) = output.cursor_range.filter(|range| !range.is_empty()) {
                        ui.ctx()
                            .data_mut(|d| d.insert_temp(id.with("toml-selection"), range));
                    }
                    output.response.context_menu(|ui| {
                        let selected_bytes = |text: &str, range: egui::text_selection::CCursorRange| {
                            let [min, max] = range.sorted_cursors();
                            let start = text
                                .char_indices()
                                .nth(min.index.into())
                                .map_or(text.len(), |(i, _)| i);
                            let end = text
                                .char_indices()
                                .nth(max.index.into())
                                .map_or(text.len(), |(i, _)| i);
                            start..end
                        };
                        if ui.button("Cut").clicked() {
                            if let Some(range) = cursor_range {
                                let bytes = selected_bytes(&self.draft, range);
                                if bytes.start < bytes.end {
                                    ui.ctx().copy_text(self.draft[bytes.clone()].to_owned());
                                    self.draft.replace_range(bytes.clone(), "");
                                    let mut state =
                                        egui::widgets::text_edit::TextEditState::load(ui.ctx(), id)
                                            .unwrap_or_default();
                                    let cursor =
                                        egui::text::CCursor::new(range.sorted_cursors()[0].index);
                                    state.cursor.set_char_range(Some(
                                        egui::text_selection::CCursorRange::one(cursor),
                                    ));
                                    state.store(ui.ctx(), id);
                                    self.active = None;
                                }
                            }
                            ui.memory_mut(|memory| memory.request_focus(id));
                            ui.close();
                        }
                        if ui.button("Copy").clicked() {
                            if let Some(range) = cursor_range {
                                let bytes = selected_bytes(&self.draft, range);
                                if bytes.start < bytes.end {
                                    ui.ctx().copy_text(self.draft[bytes].to_owned());
                                }
                            }
                            ui.memory_mut(|memory| memory.request_focus(id));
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
                            let mut state =
                                egui::widgets::text_edit::TextEditState::load(ui.ctx(), id)
                                    .unwrap_or_default();
                            let end = egui::text::CCursor::new(self.draft.chars().count());
                            state
                                .cursor
                                .set_char_range(Some(egui::text_selection::CCursorRange::two(
                                    egui::text::CCursor::new(0),
                                    end,
                                )));
                            state.store(ui.ctx(), id);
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

