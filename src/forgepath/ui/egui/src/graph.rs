use eframe::egui;
use egui_snarl::{
    InPin, InPinId, NodeId, OutPin, OutPinId, Snarl,
    ui::{PinInfo, SnarlViewer},
};

use crate::{Outcome, rules::DraftRule};

pub enum PolicyNode {
    Input,
    Rule {
        id: String,
        label: String,
        condition: String,
    },
    Fallback,
    Policy(String),
    Draft(DraftRule),
}

pub fn build(value: &toml::Value) -> Snarl<PolicyNode> {
    let mut graph = Snarl::new();
    let incoming = graph.insert_node(egui::pos2(30.0, 50.0), PolicyNode::Input);
    let mut policies = std::collections::BTreeMap::new();
    if let Some(table) = value.get("policy").and_then(toml::Value::as_table) {
        for (index, code) in table.keys().enumerate() {
            let node = graph.insert_node(
                egui::pos2(740.0, 50.0 + index as f32 * 85.0),
                PolicyNode::Policy(code.clone()),
            );
            policies.insert(code.as_str(), node);
        }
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
            egui::pos2(285.0, 50.0 + index as f32 * 125.0),
            PolicyNode::Rule {
                id: id.into(),
                label: format!("{} · {id}", index + 1),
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
        if let Some(&target) = policies.get(code) {
            graph.connect(
                OutPinId { node, output: 0 },
                InPinId {
                    node: target,
                    input: 0,
                },
            );
        }
    }
    if let Some(code) = value
        .get("fallback")
        .and_then(|fallback| fallback.get("code"))
        .and_then(toml::Value::as_str)
    {
        let y = 50.0 + rules.map_or(0, Vec::len) as f32 * 125.0;
        let node = graph.insert_node(egui::pos2(285.0, y), PolicyNode::Fallback);
        graph.connect(
            OutPinId {
                node: incoming,
                output: 0,
            },
            InPinId { node, input: 0 },
        );
        if let Some(&target) = policies.get(code) {
            graph.connect(
                OutPinId { node, output: 0 },
                InPinId {
                    node: target,
                    input: 0,
                },
            );
        }
    }
    graph
}

pub fn rebuild(value: &toml::Value, previous: &Snarl<PolicyNode>) -> Snarl<PolicyNode> {
    let mut next = build(value);
    for (_, position, node) in previous.nodes_pos_ids() {
        if let PolicyNode::Draft(draft) = node {
            next.insert_node(position, PolicyNode::Draft(draft.clone()));
            continue;
        }
        let matching = next
            .nodes_pos_ids()
            .find(|(_, _, candidate)| match (node, candidate) {
                (PolicyNode::Input, PolicyNode::Input)
                | (PolicyNode::Fallback, PolicyNode::Fallback) => true,
                (PolicyNode::Rule { id, .. }, PolicyNode::Rule { id: other, .. })
                | (PolicyNode::Policy(id), PolicyNode::Policy(other)) => id == other,
                _ => false,
            })
            .map(|(id, _, _)| id);
        if let Some(id) = matching
            && let Some(info) = next.get_node_info_mut(id)
        {
            info.pos = position;
        }
    }
    next
}

pub enum RuleAction {
    Save(NodeId),
    Cancel(NodeId),
}

pub struct PolicyViewer<'a> {
    pub outcome: Option<&'a Outcome>,
    pub codes: &'a [String],
    pub rules: &'a [String],
    pub transform: egui::emath::TSTransform,
    pub action: Option<RuleAction>,
}

impl PolicyViewer<'_> {
    fn active(&self, node: &PolicyNode) -> bool {
        let Some(outcome) = self.outcome else {
            return false;
        };
        match node {
            PolicyNode::Input => outcome.code.is_some(),
            PolicyNode::Rule { id, .. } => outcome.rule_id.as_ref() == Some(id),
            PolicyNode::Fallback => outcome.rule_id.is_none() && outcome.code.is_some(),
            PolicyNode::Policy(code) => outcome.code.as_ref() == Some(code),
            PolicyNode::Draft(_) => false,
        }
    }
}

const ACTIVE: egui::Color32 = egui::Color32::from_rgb(46, 192, 154);

impl SnarlViewer<PolicyNode> for PolicyViewer<'_> {
    fn title(&mut self, node: &PolicyNode) -> String {
        let title = match node {
            PolicyNode::Input => "Incoming error",
            PolicyNode::Rule { label, .. } => label,
            PolicyNode::Fallback => "Fallback",
            PolicyNode::Policy(code) => code,
            PolicyNode::Draft(draft) => draft.template.label(),
        };
        if self.active(node) {
            format!("● {title}")
        } else {
            title.into()
        }
    }

    fn inputs(&mut self, node: &PolicyNode) -> usize {
        usize::from(!matches!(node, PolicyNode::Input | PolicyNode::Draft(_)))
    }

    fn outputs(&mut self, node: &PolicyNode) -> usize {
        usize::from(!matches!(node, PolicyNode::Policy(_)))
    }

    fn show_input(
        &mut self,
        pin: &InPin,
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) -> impl egui_snarl::ui::SnarlPin + 'static {
        ui.label("In");
        let node = &graph[pin.id.node];
        if self.active(node) && !matches!(node, PolicyNode::Policy(_)) {
            PinInfo::circle().with_fill(ACTIVE).with_wire_color(ACTIVE)
        } else {
            PinInfo::circle()
        }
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
        if self.active(node) && !matches!(node, PolicyNode::Input) {
            PinInfo::circle().with_fill(ACTIVE).with_wire_color(ACTIVE)
        } else {
            PinInfo::circle()
        }
    }

    fn has_body(&mut self, node: &PolicyNode) -> bool {
        matches!(node, PolicyNode::Rule { .. } | PolicyNode::Draft(_))
    }

    fn show_body(
        &mut self,
        node: egui_snarl::NodeId,
        _: &[InPin],
        _: &[OutPin],
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) {
        match &mut graph[node] {
            PolicyNode::Rule { condition, .. } => {
                ui.set_max_width(320.0);
                ui.add(egui::Label::new(condition.as_str()).truncate())
                    .on_hover_text(condition.as_str());
            }
            PolicyNode::Draft(draft) => {
                let previous_code = draft.code.clone();
                ui.push_id(node, |ui| {
                    draft.fields(ui, self.codes, self.rules);
                    if !draft.error.is_empty() {
                        ui.colored_label(ui.visuals().error_fg_color, &draft.error);
                    }
                    ui.horizontal(|ui| {
                        if ui.button("Add rule").clicked() {
                            self.action = Some(RuleAction::Save(node));
                        }
                        if ui.button("Cancel").clicked() {
                            self.action = Some(RuleAction::Cancel(node));
                        }
                    });
                });
                if previous_code != draft.code {
                    graph.drop_outputs(OutPinId { node, output: 0 });
                }
            }
            _ => {}
        }
    }

    fn current_transform(
        &mut self,
        to_global: &mut egui::emath::TSTransform,
        _: &mut Snarl<PolicyNode>,
    ) {
        self.transform = *to_global;
    }

    fn connect(&mut self, from: &OutPin, to: &InPin, graph: &mut Snarl<PolicyNode>) {
        let PolicyNode::Policy(code) = &graph[to.id.node] else {
            return;
        };
        let code = code.clone();
        let PolicyNode::Draft(draft) = &mut graph[from.id.node] else {
            return;
        };
        draft.code = code;
        graph.drop_outputs(from.id);
        graph.connect(from.id, to.id);
    }

    fn disconnect(&mut self, _: &OutPin, _: &InPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_outputs(&mut self, _: &OutPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_inputs(&mut self, _: &InPin, _: &mut Snarl<PolicyNode>) {}
}
