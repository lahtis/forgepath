use eframe::egui;
use egui_snarl::{
    InPin, InPinId, OutPin, OutPinId, Snarl,
    ui::{PinInfo, SnarlViewer},
};

use crate::Outcome;

pub enum PolicyNode {
    Input,
    Rule {
        id: String,
        label: String,
        condition: String,
    },
    Fallback,
    Policy(String),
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

pub struct PolicyViewer<'a> {
    pub outcome: Option<&'a Outcome>,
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
        };
        if self.active(node) {
            format!("● {title}")
        } else {
            title.into()
        }
    }

    fn inputs(&mut self, node: &PolicyNode) -> usize {
        usize::from(!matches!(node, PolicyNode::Input))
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
        ui.label("Out");
        let node = &graph[pin.id.node];
        if self.active(node) && !matches!(node, PolicyNode::Input) {
            PinInfo::circle().with_fill(ACTIVE).with_wire_color(ACTIVE)
        } else {
            PinInfo::circle()
        }
    }

    fn has_body(&mut self, node: &PolicyNode) -> bool {
        matches!(node, PolicyNode::Rule { .. })
    }

    fn show_body(
        &mut self,
        node: egui_snarl::NodeId,
        _: &[InPin],
        _: &[OutPin],
        ui: &mut egui::Ui,
        graph: &mut Snarl<PolicyNode>,
    ) {
        if let PolicyNode::Rule { condition, .. } = &graph[node] {
            ui.set_max_width(320.0);
            ui.add(egui::Label::new(condition).truncate())
                .on_hover_text(condition);
        }
    }

    fn connect(&mut self, _: &OutPin, _: &InPin, _: &mut Snarl<PolicyNode>) {}
    fn disconnect(&mut self, _: &OutPin, _: &InPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_outputs(&mut self, _: &OutPin, _: &mut Snarl<PolicyNode>) {}
    fn drop_inputs(&mut self, _: &InPin, _: &mut Snarl<PolicyNode>) {}
}
