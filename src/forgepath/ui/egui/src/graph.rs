use eframe::egui;
use egui_snarl::{
    InPin, InPinId, NodeId, OutPin, OutPinId, Snarl,
    ui::{PinInfo, SnarlViewer},
};

use crate::{
    Outcome,
    animation::{self, PinPositions, Port, Route},
    network::Network,
    rules::{DraftRule, RuleEdit, SavedForm, Template},
};

#[derive(Clone, Debug)]
pub struct ListItem {
    pub text: String,
    pub checked: bool,
}

pub enum PolicyNode {
    Input,
    Rule {
        id: String,
        label: String,
        order: Option<usize>,
        condition: String,
    },
    Fallback,
    PolicyTable {
        codes: Vec<String>,
    },
    Draft(DraftRule),
    ListBuilder {
        input_text: String,
        items: Vec<ListItem>,
    },
    ListFilter,
}

const RULE_ROW_SPACING: f32 = 250.0;

pub fn build(value: &toml::Value) -> Snarl<PolicyNode> {
    let mut graph = Snarl::new();
    let incoming = graph.insert_node(egui::pos2(30.0, 50.0), PolicyNode::Input);
    let mut codes = Vec::new();
    if let Some(table) = value.get("policy").and_then(toml::Value::as_table) {
        codes.extend(table.keys().cloned());
    }
    let mut policy_target: Option<(NodeId, std::collections::BTreeMap<String, usize>)> = None;
    if !codes.is_empty() {
        let mut index_by_code = std::collections::BTreeMap::new();
        for (index, code) in codes.iter().enumerate() {
            index_by_code.insert(code.clone(), index);
        }
        let node = graph.insert_node(
            egui::pos2(740.0, 50.0),
            PolicyNode::PolicyTable { codes },
        );
        policy_target = Some((node, index_by_code));
    }
    let rules = value.get("rule").and_then(toml::Value::as_array);
    for (index, rule) in rules.into_iter().flatten().enumerate() {
        let id = rule
            .get("id")
            .and_then(toml::Value::as_str)
            .unwrap_or_default();
        let code = rule
            .get("code")
            .and_then(toml::Value::as_str)
            .unwrap_or_default();
        let provider = rule.get("provider").and_then(toml::Value::as_str);
        let when = rule
            .get("when")
            .map(ToString::to_string)
            .unwrap_or_default();
        let condition = provider
            .map(|provider| format!("{provider} · {when}"))
            .unwrap_or(when);
        let node = graph.insert_node(
            egui::pos2(285.0, 50.0 + index as f32 * RULE_ROW_SPACING),
            PolicyNode::Rule {
                id: id.into(),
                label: rule_title(rule.get("when")).into(),
                order: Some(index + 1),
                condition,
            },
        );
        graph.connect(
            OutPinId {
                node: incoming,
                output: 0,
            },
            InPinId { node, input: 0 },
        );
        if let Some((target, index_by_code)) = &policy_target
            && let Some(&input) = index_by_code.get(code)
        {
            graph.connect(
                OutPinId { node, output: 0 },
                InPinId {
                    node: *target,
                    input,
                },
            );
        }
    }
    if let Some(code) = value
        .get("fallback")
        .and_then(|fallback| fallback.get("code"))
        .and_then(toml::Value::as_str)
    {
        let y = 50.0 + rules.map_or(0, Vec::len) as f32 * RULE_ROW_SPACING;
        let node = graph.insert_node(egui::pos2(285.0, y), PolicyNode::Fallback);
        graph.connect(
            OutPinId {
                node: incoming,
                output: 0,
            },
            InPinId { node, input: 0 },
        );
        if let Some((target, index_by_code)) = &policy_target
            && let Some(&input) = index_by_code.get(code)
        {
            graph.connect(
                OutPinId { node, output: 0 },
                InPinId {
                    node: *target,
                    input,
                },
            );
        }
    }
    graph
}

fn rule_title(when: Option<&toml::Value>) -> &'static str {
    Template::from_conditions(when).map_or("Rule", Template::label)
}

pub fn benchmark_graph(events: &[crate::benchmark::Event]) -> Snarl<PolicyNode> {
    let mut graph = Snarl::new();
    let source = graph.insert_node(egui::pos2(30.0, 60.0), PolicyNode::Input);
    let mut seen_routes = std::collections::BTreeSet::new();
    let mut result_rows = std::collections::BTreeMap::new();
    let mut actions = Vec::new();
    for event in events {
        let id = event.route_id();
        if !seen_routes.insert(id.clone()) {
            continue;
        }
        let y = 60.0 + (seen_routes.len() - 1) as f32 * 105.0;
        let action = graph.insert_node(
            egui::pos2(365.0, y),
            PolicyNode::Rule {
                id,
                label: event.label.clone(),
                order: None,
                condition: String::new(),
            },
        );
        graph.connect(
            OutPinId {
                node: source,
                output: 0,
            },
            InPinId {
                node: action,
                input: 0,
            },
        );
        let next_row = result_rows.len();
        let input = *result_rows.entry(event.result.clone()).or_insert(next_row);
        actions.push((action, input));
    }
    if result_rows.is_empty() {
        return graph;
    }
    let mut codes = vec![String::new(); result_rows.len()];
    for (code, index) in result_rows {
        codes[index] = code;
    }
    let result = graph.insert_node(
        egui::pos2(650.0, 60.0),
        PolicyNode::PolicyTable { codes },
    );
    for (action, input) in actions {
        graph.connect(
            OutPinId {
                node: action,
                output: 0,
            },
            InPinId {
                node: result,
                input,
            },
        );
    }
    graph
}

pub fn network_node(graph: &Snarl<PolicyNode>) -> Option<NodeId> {
    graph
        .node_ids()
        .find_map(|(id, node)| matches!(node, PolicyNode::Input).then_some(id))
}

pub fn insert_network(graph: &mut Snarl<PolicyNode>, position: egui::Pos2) {
    if network_node(graph).is_some() {
        return;
    }
    let inputs: Vec<_> = graph
        .node_ids()
        .filter_map(|(id, node)| {
            matches!(
                node,
                PolicyNode::Rule { .. } | PolicyNode::Fallback | PolicyNode::Draft(_)
            )
            .then_some(InPinId { node: id, input: 0 })
        })
        .collect();
    let node = graph.insert_node(position, PolicyNode::Input);
    let output = OutPinId { node, output: 0 };
    for input in inputs {
        graph.connect(output, input);
    }
}

pub fn insert_draft(graph: &mut Snarl<PolicyNode>, position: egui::Pos2, draft: DraftRule) {
    let incoming = network_node(graph);
    let node = graph.insert_node(position, PolicyNode::Draft(draft));
    if let Some(incoming) = incoming {
        graph.connect(
            OutPinId {
                node: incoming,
                output: 0,
            },
            InPinId { node, input: 0 },
        );
    }
}

pub fn insert_list_builder(graph: &mut Snarl<PolicyNode>, position: egui::Pos2) {
    graph.insert_node(
        position,
        PolicyNode::ListBuilder {
            input_text: String::new(),
            items: Vec::new(),
        },
    );
}

pub fn insert_list_filter(graph: &mut Snarl<PolicyNode>, position: egui::Pos2) {
    graph.insert_node(position, PolicyNode::ListFilter);
}

pub fn rebuild(value: &toml::Value, previous: &Snarl<PolicyNode>) -> Snarl<PolicyNode> {
    let mut next = build(value);
    if network_node(previous).is_none()
        && let Some(id) = network_node(&next)
    {
        next.remove_node(id);
    }
    let mut carried = std::collections::BTreeMap::new();
    for (old_id, position, node) in previous.nodes_pos_ids() {
        match node {
            PolicyNode::Draft(draft) => {
                insert_draft(&mut next, position, draft.clone());
                continue;
            }
            PolicyNode::ListBuilder { input_text, items } => {
                let new_id = next.insert_node(
                    position,
                    PolicyNode::ListBuilder {
                        input_text: input_text.clone(),
                        items: items.clone(),
                    },
                );
                carried.insert(old_id, new_id);
                continue;
            }
            PolicyNode::ListFilter => {
                let new_id = next.insert_node(position, PolicyNode::ListFilter);
                carried.insert(old_id, new_id);
                continue;
            }
            _ => {}
        }
        let matching = next
            .nodes_pos_ids()
            .find(|(_, _, candidate)| match (node, candidate) {
                (PolicyNode::Input, PolicyNode::Input)
                | (PolicyNode::Fallback, PolicyNode::Fallback)
                | (PolicyNode::PolicyTable { .. }, PolicyNode::PolicyTable { .. }) => true,
                (PolicyNode::Rule { id, .. }, PolicyNode::Rule { id: other, .. }) => id == other,
                _ => false,
            })
            .map(|(id, _, _)| id);
        if let Some(id) = matching
            && let Some(info) = next.get_node_info_mut(id)
        {
            info.pos = position;
        }
    }
    for (old_from, new_from) in &carried {
        let Some(node) = previous.get_node(*old_from) else {
            continue;
        };
        if !matches!(node, PolicyNode::ListBuilder { .. }) {
            continue;
        }
        let outs = previous.out_pin(OutPinId {
            node: *old_from,
            output: 0,
        });
        for remote in &outs.remotes {
            let Some(&new_to) = carried.get(&remote.node) else {
                continue;
            };
            next.connect(
                OutPinId {
                    node: *new_from,
                    output: 0,
                },
                InPinId {
                    node: new_to,
                    input: remote.input,
                },
            );
        }
    }
    next
}

pub enum RuleAction {
    Save(NodeId),
    Delete(NodeId),
    ApplyEdit(NodeId),
    ApplyForm(NodeId),
}

fn fetch_connected_items(snarl: &Snarl<PolicyNode>, input_pin: InPinId) -> Option<Vec<ListItem>> {
    let in_pin = snarl.in_pin(input_pin);
    let out_pin_id = in_pin.remotes.first()?;
    match &snarl[out_pin_id.node] {
        PolicyNode::ListBuilder { items, .. } => Some(items.clone()),
        _ => None,
    }
}

pub struct PolicyViewer<'a> {
    pub outcome: Option<&'a Outcome>,
    pub route: Option<&'a Route>,
    pub positions: &'a PinPositions,
    pub network: &'a mut Network,
    pub codes: &'a [String],
    pub rules: &'a [String],
    pub transform: egui::emath::TSTransform,
    pub wheel_zoom: Option<(egui::Pos2, egui::Vec2)>,
    pub action: Option<RuleAction>,
    pub rule_edits: &'a mut std::collections::BTreeMap<String, RuleEdit>,
    pub saved_forms: &'a mut std::collections::BTreeMap<String, SavedForm>,
    pub policy_counts: &'a mut std::collections::BTreeMap<String, u64>,
    pub selected: Option<NodeId>,
}

impl PolicyViewer<'_> {
    fn active(&self, node: &PolicyNode) -> bool {
        if matches!(node, PolicyNode::Input) {
            return self.network.has_live_data() || self.outcome.is_some();
        }
        let Some(outcome) = self.outcome else {
            return false;
        };
        match node {
            PolicyNode::Input => false,
            PolicyNode::Rule { id, .. } => outcome.rule_id.as_ref() == Some(id),
            PolicyNode::Fallback => outcome.rule_id.is_none() && outcome.code.is_some(),
            PolicyNode::PolicyTable { codes } => {
                outcome.code.as_ref().is_some_and(|code| codes.contains(code))
            }
            PolicyNode::Draft(_) | PolicyNode::ListBuilder { .. } | PolicyNode::ListFilter => {
                false
            }
        }
    }

    fn active_policy_row(&self, codes: &[String], input: usize) -> bool {
        self.outcome
            .and_then(|outcome| outcome.code.as_deref())
            .is_some_and(|code| codes.get(input).is_some_and(|row| row == code))
    }
}

const ACTIVE: egui::Color32 = egui::Color32::from_rgb(46, 192, 154);
const OUTPUT: egui::Color32 = egui::Color32::from_rgb(60, 195, 86);
const WIRE: egui::Color32 = egui::Color32::GRAY;

impl SnarlViewer<PolicyNode> for PolicyViewer<'_> {
    fn title(&mut self, node: &PolicyNode) -> String {
        match node {
            PolicyNode::Input => "Network",
            PolicyNode::Rule { label, .. } => label,
            PolicyNode::Fallback => "Fallback",
            PolicyNode::PolicyTable { .. } => "Policy classifications",
            PolicyNode::Draft(draft) => draft.template.label(),
            PolicyNode::ListBuilder { .. } => "List builder",
            PolicyNode::ListFilter => "Checked items",
        }
        .into()
    }

    fn show_header(
        &mut self,
        node: NodeId,
        _: &[InPin],
        _: &[OutPin],
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) {
        let title = self.title(&graph[node]);
        let text = if self.selected == Some(node) {
            egui::RichText::new(title)
                .strong()
                .color(ui.visuals().selection.stroke.color)
        } else if self.active(&graph[node]) {
            egui::RichText::new(title).color(ACTIVE)
        } else {
            egui::RichText::new(title)
        };
        let response = ui.label(text);
        if response.contains_pointer()
            && ui.input(|input| input.pointer.button_clicked(egui::PointerButton::Primary))
        {
            self.selected = (!self.network.is_benchmark()).then_some(node);
            if let Some(focused) = ui.ctx().memory(|memory| memory.focused()) {
                ui.ctx()
                    .memory_mut(|memory| memory.surrender_focus(focused));
            }
        }
    }

    fn has_node_menu(&mut self, node: &PolicyNode) -> bool {
        !self.network.is_benchmark() && !matches!(node, PolicyNode::PolicyTable { .. })
    }

    fn show_node_menu(
        &mut self,
        node: NodeId,
        _: &[InPin],
        _: &[OutPin],
        ui: &mut egui::Ui,
        _: &mut Snarl<PolicyNode>,
    ) {
        if ui.button("Delete node").clicked() {
            self.action = Some(RuleAction::Delete(node));
            ui.close();
        }
    }

    fn inputs(&mut self, node: &PolicyNode) -> usize {
        match node {
            PolicyNode::Input => 0,
            PolicyNode::PolicyTable { codes } => codes.len(),
            _ => 1,
        }
    }

    fn outputs(&mut self, node: &PolicyNode) -> usize {
        usize::from(!matches!(
            node,
            PolicyNode::PolicyTable { .. } | PolicyNode::ListFilter
        ))
    }

    fn show_input(
        &mut self,
        pin: &InPin,
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) -> impl egui_snarl::ui::SnarlPin + 'static {
        ui.add_space(8.0);
        let node = &graph[pin.id.node];
        let wire = match node {
            PolicyNode::PolicyTable { codes } => {
                let active = self.active_policy_row(codes, pin.id.input);
                let wire = if active { ACTIVE } else { WIRE };
                let code = codes
                    .get(pin.id.input)
                    .map(String::as_str)
                    .unwrap_or("Unknown");
                let count = self.policy_counts.get(code).copied().unwrap_or(0);
                let text = if active {
                    egui::RichText::new(format!("{code}  ({count})"))
                        .color(ACTIVE)
                        .strong()
                } else {
                    egui::RichText::new(format!("{code}  ({count})"))
                };
                ui.label(text);
                wire
            }
            _ => {
                ui.label("In");
                let active = self.active(node) && !matches!(node, PolicyNode::PolicyTable { .. });
                if active { ACTIVE } else { WIRE }
            }
        };
        let info = PinInfo::circle()
            .with_fill(egui::Color32::WHITE)
            .with_wire_color(wire);
        animation::pin(info, Port::In(pin.id), self.route, self.positions)
    }

    fn show_output(
        &mut self,
        pin: &OutPin,
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) -> impl egui_snarl::ui::SnarlPin + 'static {
        ui.add_space(8.0);
        ui.label("Out");
        let node = &graph[pin.id.node];
        let wire = if self.active(node) && !matches!(node, PolicyNode::Input) {
            ACTIVE
        } else {
            WIRE
        };
        let info = PinInfo::circle().with_fill(OUTPUT).with_wire_color(wire);
        animation::pin(info, Port::Out(pin.id), self.route, self.positions)
    }

    fn has_body(&mut self, node: &PolicyNode) -> bool {
        matches!(
            node,
            PolicyNode::Input
                | PolicyNode::Rule { .. }
                | PolicyNode::Draft(_)
                | PolicyNode::Fallback
                | PolicyNode::ListBuilder { .. }
                | PolicyNode::ListFilter
        )
    }

    fn show_body(
        &mut self,
        node: egui_snarl::NodeId,
        inputs: &[InPin],
        _: &[OutPin],
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) {
        match &mut graph[node] {
            PolicyNode::Input => {
                let simulation = self.outcome.map(Outcome::summary);
                self.network.show(ui, simulation.as_deref());
                if !self.network.simulates() {
                    self.outcome = None;
                }
                if !self.network.is_benchmark() && ui.button("Delete").clicked() {
                    self.action = Some(RuleAction::Delete(node));
                }
            }
            PolicyNode::Rule {
                id,
                order,
                condition,
                ..
            } => {
                ui.set_max_width(320.0);
                if self.network.is_benchmark() {
                    ui.add(egui::Label::new(condition.as_str()).truncate())
                        .on_hover_text(condition.as_str());
                    return;
                }
                if let Some(form) = self.saved_forms.get_mut(id) {
                    ui.push_id(node, |ui| {
                        ui.vertical(|ui| {
                            form.draft.fields(ui, self.codes, self.rules, *order);
                            if !form.draft.error.is_empty() {
                                ui.colored_label(ui.visuals().error_fg_color, &form.draft.error);
                            }
                            ui.horizontal(|ui| {
                                if ui.button("Apply").clicked() {
                                    self.action = Some(RuleAction::ApplyForm(node));
                                }
                                if ui.button("Delete").clicked() {
                                    self.action = Some(RuleAction::Delete(node));
                                }
                            });
                        });
                    });
                } else if let Some(edit) = self.rule_edits.get_mut(id) {
                    ui.push_id(node, |ui| {
                        ui.vertical(|ui| {
                            edit.fields(ui, self.codes);
                            ui.horizontal(|ui| {
                                if ui.button("Apply").clicked() {
                                    self.action = Some(RuleAction::ApplyEdit(node));
                                }
                                if ui.button("Delete").clicked() {
                                    self.action = Some(RuleAction::Delete(node));
                                }
                            });
                        });
                    });
                } else {
                    ui.vertical(|ui| {
                        if let Some(order) = order {
                            ui.label(egui::RichText::new(format!("{order} · {id}")).weak());
                        }
                        ui.add(egui::Label::new(condition.as_str()).truncate())
                            .on_hover_text(condition.as_str());
                        ui.label("Correct this rule in Policy TOML.");
                        if ui.button("Delete").clicked() {
                            self.action = Some(RuleAction::Delete(node));
                        }
                    });
                }
            }
            PolicyNode::Draft(draft) => {
                let previous_code = draft.code.clone();
                ui.push_id(node, |ui| {
                    ui.vertical(|ui| {
                        draft.fields(ui, self.codes, self.rules, None);
                        if !draft.error.is_empty() {
                            ui.colored_label(ui.visuals().error_fg_color, &draft.error);
                        }
                        ui.horizontal(|ui| {
                            if ui.button("Add rule").clicked() {
                                self.action = Some(RuleAction::Save(node));
                            }
                            if ui.button("Delete").clicked() {
                                self.action = Some(RuleAction::Delete(node));
                            }
                        });
                    });
                });
                if previous_code != draft.code {
                    graph.drop_outputs(OutPinId { node, output: 0 });
                }
            }
            PolicyNode::ListBuilder { input_text, items } => {
                ui.vertical(|ui| {
                    ui.horizontal(|ui| {
                        let text_edit = ui.add(
                            egui::TextEdit::singleline(input_text)
                                .desired_width(140.0)
                                .hint_text("New item..."),
                        );
                        let enter_pressed =
                            text_edit.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
                        let add_clicked = ui.button("Add").clicked();
                        if (add_clicked || enter_pressed) && !input_text.trim().is_empty() {
                            items.push(ListItem {
                                text: input_text.trim().to_owned(),
                                checked: false,
                            });
                            input_text.clear();
                        }
                    });

                    if !items.is_empty() {
                        ui.separator();
                        let mut delete_index = None;
                        for (index, item) in items.iter_mut().enumerate() {
                            ui.horizontal(|ui| {
                                ui.checkbox(&mut item.checked, &item.text);
                                ui.with_layout(
                                    egui::Layout::right_to_left(egui::Align::Center),
                                    |ui| {
                                        if ui.button("Delete").clicked() {
                                            delete_index = Some(index);
                                        }
                                    },
                                );
                            });
                        }
                        if let Some(index) = delete_index {
                            items.remove(index);
                        }
                    }
                });
            }
            PolicyNode::ListFilter => {
                let incoming_items = inputs
                    .first()
                    .and_then(|pin| fetch_connected_items(graph, pin.id));
                ui.vertical(|ui| match incoming_items {
                    Some(items) => {
                        let checked: Vec<_> = items.iter().filter(|item| item.checked).collect();
                        if checked.is_empty() {
                            ui.weak("No checked items.");
                        } else {
                            for item in checked {
                                ui.label(format!("✔ {}", item.text));
                            }
                        }
                    }
                    None => {
                        ui.weak("Connect a list builder to the input pin.");
                    }
                });
            }
            PolicyNode::Fallback
                if !self.network.is_benchmark() && ui.button("Delete").clicked() =>
            {
                self.action = Some(RuleAction::Delete(node));
            }
            _ => {}
        }
    }

    fn current_transform(
        &mut self,
        to_global: &mut egui::emath::TSTransform,
        _: &mut Snarl<PolicyNode>,
    ) {
        if let Some((pointer, pan)) = self.wheel_zoom.take() {
            // Scene treats mouse wheel as pan; convert vertical wheel to zoom.
            *to_global = egui::emath::TSTransform::from_translation(-pan) * *to_global;
            let factor = (pan.y * 0.002).exp().clamp(0.2, 5.0);
            let graph_pos = to_global.inverse() * pointer;
            *to_global = *to_global
                * egui::emath::TSTransform::from_translation(graph_pos.to_vec2())
                * egui::emath::TSTransform::from_scaling(factor)
                * egui::emath::TSTransform::from_translation(-graph_pos.to_vec2());
            to_global.scaling = to_global.scaling.clamp(0.1, 5.0);
        }
        self.transform = *to_global;
    }

    fn connect(&mut self, from: &OutPin, to: &InPin, graph: &mut Snarl<PolicyNode>) {
        match (&graph[from.id.node], &graph[to.id.node]) {
            (PolicyNode::Draft(_), PolicyNode::PolicyTable { codes }) => {
                let Some(code) = codes.get(to.id.input).cloned() else {
                    return;
                };
                let PolicyNode::Draft(draft) = &mut graph[from.id.node] else {
                    return;
                };
                draft.code = code;
                graph.drop_outputs(from.id);
                graph.connect(from.id, to.id);
            }
            (PolicyNode::ListBuilder { .. }, PolicyNode::ListFilter) => {
                graph.drop_inputs(to.id);
                graph.connect(from.id, to.id);
            }
            _ => {}
        }
    }

    fn disconnect(&mut self, _: &OutPin, _: &InPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_outputs(&mut self, _: &OutPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_inputs(&mut self, _: &InPin, _: &mut Snarl<PolicyNode>) {}
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn saved_http_rule_uses_the_same_title_as_its_template() {
        let policy: toml::Value = r#"
            [[rule]]
            id = "http-500"
            when = { status = 500 }
            code = "UNKNOWN_ERROR"
            [policy.UNKNOWN_ERROR]
        "#
        .parse()
        .unwrap();
        let graph = build(&policy);
        assert!(graph.nodes().any(|node| matches!(
            node, PolicyNode::Rule { id, label, order: Some(1), .. }
                if id == "http-500" && label == Template::Http.label()
        )));
    }

    #[test]
    fn rebuild_preserves_list_nodes_and_connections() {
        let policy: toml::Value = "fallback = { code = \"UNKNOWN_ERROR\" }\n[policy.UNKNOWN_ERROR]\n"
            .parse()
            .unwrap();
        let mut graph = build(&policy);
        let builder = graph.insert_node(
            egui::pos2(10.0, 10.0),
            PolicyNode::ListBuilder {
                input_text: String::new(),
                items: vec![ListItem {
                    text: "a".into(),
                    checked: true,
                }],
            },
        );
        let filter = graph.insert_node(egui::pos2(20.0, 10.0), PolicyNode::ListFilter);
        graph.connect(
            OutPinId {
                node: builder,
                output: 0,
            },
            InPinId {
                node: filter,
                input: 0,
            },
        );
        let rebuilt = rebuild(&policy, &graph);
        let (new_builder, items) = rebuilt
            .node_ids()
            .find_map(|(id, node)| match node {
                PolicyNode::ListBuilder { items, .. } => Some((id, items.clone())),
                _ => None,
            })
            .unwrap();
        let new_filter = rebuilt
            .node_ids()
            .find_map(|(id, node)| matches!(node, PolicyNode::ListFilter).then_some(id))
            .unwrap();
        assert_eq!(items.len(), 1);
        assert!(items[0].checked);
        assert!(
            rebuilt
                .out_pin(OutPinId {
                    node: new_builder,
                    output: 0,
                })
                .remotes
                .contains(&InPinId {
                    node: new_filter,
                    input: 0,
                })
        );
    }
}
