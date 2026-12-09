use std::cell::RefCell;
use std::collections::HashMap;
use std::rc::Rc;

use eframe::egui;
use egui_snarl::{
    InPinId, NodeId, OutPinId, Snarl,
    ui::{PinInfo, PinWireInfo, SnarlPin, SnarlStyle, WireStyle},
};

use crate::{Outcome, graph::PolicyNode};

const GREEN: egui::Color32 = egui::Color32::from_rgb(60, 195, 86);
const RED: egui::Color32 = egui::Color32::from_rgb(241, 83, 87);
const YELLOW: egui::Color32 = egui::Color32::from_rgb(244, 205, 76);

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub enum Port {
    In(InPinId),
    Out(OutPinId),
}

#[derive(Clone, Default)]
pub struct PinPositions(Rc<RefCell<HashMap<Port, egui::Pos2>>>);

pub struct MeasuredPin {
    info: PinInfo,
    port: Port,
    positions: Option<PinPositions>,
}

impl SnarlPin for MeasuredPin {
    fn draw(
        self,
        graph_style: &SnarlStyle,
        style: &egui::Style,
        rect: egui::Rect,
        painter: &egui::Painter,
    ) -> PinWireInfo {
        if let Some(positions) = self.positions {
            positions.0.borrow_mut().insert(self.port, rect.center());
        }
        self.info.draw(graph_style, style, rect, painter)
    }
}

pub fn pin(
    info: PinInfo,
    port: Port,
    route: Option<&Route>,
    positions: &PinPositions,
) -> MeasuredPin {
    let tracks_port = route.is_some_and(|route| route.ports.contains(&port));
    let straight = route.is_some_and(|route| route.straight_pins.contains(&port));
    let info = if straight {
        info.with_wire_style(WireStyle::Line)
    } else {
        info
    };
    MeasuredPin {
        info,
        port,
        positions: tracks_port.then(|| positions.clone()),
    }
}

pub struct Route {
    ports: Vec<Port>,
    straight_pins: Vec<Port>,
    arrival: egui::Color32,
}

impl Route {
    pub fn from_outcome(graph: &Snarl<PolicyNode>, outcome: &Outcome) -> Option<Self> {
        let find = |is_target: &dyn Fn(&PolicyNode) -> bool| {
            graph
                .node_ids()
                .find_map(|(id, node)| is_target(node).then_some(id))
        };
        let source = find(&|node| matches!(node, PolicyNode::Input))?;
        let source_port = OutPinId {
            node: source,
            output: 0,
        };
        let mut ports = vec![Port::Out(source_port)];
        let mut straight_pins = Vec::new();

        if let Some(code) = &outcome.code
            && let Some(matched) = find(&|node| match node {
                PolicyNode::Rule { id, .. } => outcome.rule_id.as_deref() == Some(id),
                PolicyNode::Fallback => outcome.rule_id.is_none(),
                _ => false,
            })
        {
            let rule_input = InPinId {
                node: matched,
                input: 0,
            };
            if graph.out_pin(source_port).remotes.contains(&rule_input) {
                ports.push(Port::In(rule_input));
                straight_pins.push(Port::In(rule_input));
                if let Some(policy) =
                    find(&|node| matches!(node, PolicyNode::Policy(id) if id == code))
                    && let Some(target) = connected_target(graph, matched, policy)
                {
                    let rule_output = OutPinId {
                        node: matched,
                        output: 0,
                    };
                    ports.extend([Port::Out(rule_output), Port::In(target)]);
                    straight_pins.push(Port::Out(rule_output));
                }
            }
        }
        Some(Self {
            ports,
            straight_pins,
            arrival: arrival_color(outcome),
        })
    }

    pub fn paint(
        &self,
        positions: &PinPositions,
        progress: f32,
        transform: egui::emath::TSTransform,
        painter: &egui::Painter,
    ) {
        let points = positions.0.borrow();
        let Some(points) = self
            .ports
            .iter()
            .map(|port| points.get(port).map(|pos| transform * *pos))
            .collect::<Option<Vec<_>>>()
        else {
            return;
        };
        let Some(position) = at_distance(&points, progress) else {
            return;
        };
        let color = if progress >= 1.0 { self.arrival } else { GREEN };
        painter.circle(
            position,
            6.0,
            color,
            egui::Stroke::new(1.0, egui::Color32::BLACK),
        );
    }
}

fn connected_target(graph: &Snarl<PolicyNode>, from: NodeId, to: NodeId) -> Option<InPinId> {
    let output = OutPinId {
        node: from,
        output: 0,
    };
    let input = InPinId { node: to, input: 0 };
    graph
        .out_pin(output)
        .remotes
        .contains(&input)
        .then_some(input)
}

fn arrival_color(outcome: &Outcome) -> egui::Color32 {
    if outcome.success_status.is_some() {
        GREEN
    } else if outcome
        .cooldown
        .as_deref()
        .is_some_and(|mode| !mode.is_empty() && mode != "none")
    {
        YELLOW
    } else {
        RED
    }
}

fn at_distance(points: &[egui::Pos2], progress: f32) -> Option<egui::Pos2> {
    let segments = points.windows(2);
    let total: f32 = segments.clone().map(|pair| pair[0].distance(pair[1])).sum();
    let mut remaining = total * progress.clamp(0.0, 1.0);
    for pair in segments {
        let length = pair[0].distance(pair[1]);
        if length > 0.0 && remaining < length {
            return Some(pair[0].lerp(pair[1], remaining / length));
        }
        remaining -= length;
    }
    points.last().copied()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn progresses_by_distance_across_wires_and_stops_at_the_last_port() {
        let points = [
            egui::pos2(0.0, 0.0),
            egui::pos2(0.0, 20.0),
            egui::pos2(60.0, 20.0),
        ];
        assert_eq!(at_distance(&points, 0.5), Some(egui::pos2(20.0, 20.0)));
        assert_eq!(at_distance(&points, 1.0), points.last().copied());
    }

    #[test]
    fn uses_actual_graph_links_and_distinguishes_cooldown_from_failure() {
        let graph = crate::graph::build(&crate::EXAMPLE.parse().unwrap());
        let mut outcome = Outcome {
            success_status: None,
            rule_id: Some("http-method-not-allowed".into()),
            code: Some("METHOD_NOT_ALLOWED".into()),
            cooldown: Some("none".into()),
        };
        let route = Route::from_outcome(&graph, &outcome).unwrap();
        assert_eq!(route.ports.len(), 4);
        assert_eq!(route.straight_pins.len(), 2);
        assert_eq!(route.arrival, RED);
        outcome.cooldown = Some("transient".into());
        assert_eq!(arrival_color(&outcome), YELLOW);
        outcome.success_status = Some(200);
        assert_eq!(arrival_color(&outcome), GREEN);
    }
}
