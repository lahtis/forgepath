use gtk4::prelude::*;
use std::cell::RefCell;
use std::rc::Rc;

use crate::domain::graph::{Graph, PortSide};

const NODE_W: f64 = 180.0;
const NODE_H: f64 = 72.0;
const PORT_R: f64 = 6.0;
const PORT_PAD_Y: f64 = 28.0;
const PORT_GAP_Y: f64 = 20.0;

#[derive(Clone)]
pub struct GraphView {
    pub widget: gtk4::DrawingArea,
    graph: Rc<RefCell<Graph>>,
}

impl GraphView {
    pub fn new() -> Self {
        let area = gtk4::DrawingArea::new();
        area.set_hexpand(true);
        area.set_vexpand(true);
        area.set_content_width(900);
        area.set_content_height(500);
        let graph = Rc::new(RefCell::new(Graph::default()));
        let g = graph.clone();
        area.set_draw_func(move |_, cr, w, h| {
            draw_graph(cr, w, h, &g.borrow());
        });
        Self { widget: area, graph }
    }

    pub fn set_graph(&self, graph: Graph) {
        *self.graph.borrow_mut() = graph;
        self.widget.queue_draw();
    }

    pub fn graph(&self) -> Graph {
        self.graph.borrow().clone()
    }
}

fn node_rect(node: &crate::domain::graph::Node) -> (f64, f64, f64, f64) {
    (node.x, node.y, NODE_W, NODE_H.max(PORT_PAD_Y + (node.ports.len().max(1) as f64) * PORT_GAP_Y))
}

fn port_pos(node: &crate::domain::graph::Node, port_index: usize, side: PortSide) -> (f64, f64) {
    let (x, y, w, _h) = node_rect(node);
    let py = y + PORT_PAD_Y + (port_index as f64) * PORT_GAP_Y;
    let px = match side {
        PortSide::In => x,
        PortSide::Out => x + w,
    };
    (px, py)
}

fn draw_graph(cr: &gtk4::cairo::Context, w: i32, h: i32, graph: &Graph) {
    let _ = cr.save();
    // background
    cr.set_source_rgb(0.11, 0.12, 0.14);
    cr.rectangle(0.0, 0.0, w as f64, h as f64);
    let _ = cr.fill();

    // links first
    for link in &graph.links {
        let from = graph
            .nodes
            .iter()
            .find_map(|n| n.ports.iter().position(|p| p.id == link.from_port).map(|i| (n, i, PortSide::Out)));
        let to = graph
            .nodes
            .iter()
            .find_map(|n| n.ports.iter().position(|p| p.id == link.to_port).map(|i| (n, i, PortSide::In)));
        if let (Some((fnn, fi, fs)), Some((tn, ti, ts))) = (from, to) {
            let (x1, y1) = port_pos(fnn, fi, fs);
            let (x2, y2) = port_pos(tn, ti, ts);
            draw_link(cr, x1, y1, x2, y2, link.order);
        }
    }

    // nodes
    for node in &graph.nodes {
        draw_node(cr, node);
    }
    let _ = cr.restore();
}

fn draw_link(cr: &gtk4::cairo::Context, x1: f64, y1: f64, x2: f64, y2: f64, order: Option<u32>) {
    let dx = ((x2 - x1).abs() * 0.5).max(40.0);
    cr.new_path();
    cr.move_to(x1, y1);
    cr.curve_to(x1 + dx, y1, x2 - dx, y2, x2, y2);
    cr.set_source_rgb(0.55, 0.72, 0.95);
    cr.set_line_width(2.0);
    let _ = cr.stroke();

    if let Some(order) = order {
        let mx = (x1 + x2) / 2.0;
        let my = (y1 + y2) / 2.0 - 6.0;
        cr.set_source_rgb(0.95, 0.95, 0.98);
        cr.select_font_face("Sans", gtk4::cairo::FontSlant::Normal, gtk4::cairo::FontWeight::Bold);
        cr.set_font_size(12.0);
        cr.move_to(mx, my);
        let _ = cr.show_text(&order.to_string());
    }
}

fn draw_node(cr: &gtk4::cairo::Context, node: &crate::domain::graph::Node) {
    let (x, y, w, h) = node_rect(node);
    let r = 10.0;
    rounded_rect(cr, x, y, w, h, r);
    cr.set_source_rgb(0.20, 0.22, 0.27);
    let _ = cr.fill_preserve();
    cr.set_source_rgb(0.40, 0.45, 0.55);
    cr.set_line_width(1.0);
    let _ = cr.stroke();

    // title
    cr.set_source_rgb(0.95, 0.96, 0.98);
    cr.select_font_face("Sans", gtk4::cairo::FontSlant::Normal, gtk4::cairo::FontWeight::Bold);
    cr.set_font_size(13.0);
    cr.move_to(x + 10.0, y + 18.0);
    let _ = cr.show_text(&node.title);

    // ports
    for (i, port) in node.ports.iter().enumerate() {
        let (px, py) = port_pos(node, i, port.side);
        cr.new_path();
        cr.arc(px, py, PORT_R, 0.0, std::f64::consts::PI * 2.0);
        let (rr, gg, bb) = if port.side == PortSide::Out { (0.35, 0.75, 0.55) } else { (0.95, 0.75, 0.35) };
        cr.set_source_rgb(rr, gg, bb);
        let _ = cr.fill_preserve();
        cr.set_source_rgb(0.1, 0.1, 0.1);
        cr.set_line_width(1.0);
        let _ = cr.stroke();

        cr.set_source_rgb(0.85, 0.86, 0.9);
        cr.select_font_face("Sans", gtk4::cairo::FontSlant::Normal, gtk4::cairo::FontWeight::Normal);
        cr.set_font_size(11.0);
        let tx = match port.side {
            PortSide::In => px + 10.0,
            PortSide::Out => px - 10.0 - (port.label.len() as f64) * 6.0,
        };
        cr.move_to(tx, py + 4.0);
        let _ = cr.show_text(&port.label);
    }
}

fn rounded_rect(cr: &gtk4::cairo::Context, x: f64, y: f64, w: f64, h: f64, r: f64) {
    let pi = std::f64::consts::PI;
    cr.new_sub_path();
    cr.arc(x + w - r, y + r, r, -pi / 2.0, 0.0);
    cr.arc(x + w - r, y + h - r, r, 0.0, pi / 2.0);
    cr.arc(x + r, y + h - r, r, pi / 2.0, pi);
    cr.arc(x + r, y + r, r, pi, 3.0 * pi / 2.0);
    cr.close_path();
}
