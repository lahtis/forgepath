use eframe::egui;
use egui_snarl::ui::{SnarlStyle, SnarlWidget, WireStyle};

use crate::animation;
use crate::benchmark;
use crate::graph::{self, PolicyNode, PolicyViewer, RuleAction};
use crate::layout;
use crate::rules::{self, DraftRule, SavedForm, Template};
use crate::simulation::{evaluate, Case, PaletteItem, PolicyTab};

use super::{wheel_zoom, Editor};

impl Editor {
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
        for (template, definition) in Template::catalog() {
            self.template_row(ui, template.into())
                .on_hover_text(&definition.description);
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

}
