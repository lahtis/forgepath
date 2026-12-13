use gtk4::prelude::*;
use std::cell::RefCell;
use std::rc::Rc;

use crate::domain::graph::{Graph, PortSide};

const NODE_W: f64 = 240.0;
const NODE_H: f64 = 72.0;
const PORT_R: f64 = 7.0;
const PORT_PAD_Y: f64 = 28.0;
const PORT_GAP_Y: f64 = 20.0;
const NODE_PAD_X: f64 = 12.0;

type SelectCb = Rc<RefCell<Option<Box<dyn Fn(Option<String>)>>>>;

#[derive(Clone)]
pub struct GraphView {
    pub widget: gtk4::DrawingArea,
    graph: Rc<RefCell<Graph>>,
    selected_link: Rc<RefCell<Option<String>>>,
    selected_node: Rc<RefCell<Option<String>>>,
    status: Rc<RefCell<String>>,
    zoom: Rc<RefCell<f64>>,
    pan: Rc<RefCell<(f64, f64)>>,
    sim_path: Rc<RefCell<Vec<(f64,f64)>>>,
    sim_t: Rc<RefCell<f64>>,
    on_select: SelectCb,
}

#[derive(Clone)]
pub struct GraphEditor {
    pub root: gtk4::Box,
    pub view: GraphView,
}

#[derive(Clone, Debug)]
enum DragMode {
    None,
    MoveNode { node_id: String, offset_x: f64, offset_y: f64 },
    Connect { from_port: String, x: f64, y: f64 },
    Pan { start_sx: f64, start_sy: f64, orig_pan: (f64, f64) },
}

impl GraphView {
    pub fn new() -> Self {
        let area = gtk4::DrawingArea::new();
        area.set_hexpand(true);
        area.set_vexpand(true);
        area.set_content_width(1200);
        area.set_content_height(900);
        area.set_focusable(true);

        let graph = Rc::new(RefCell::new(Graph::default()));
        let selected_link = Rc::new(RefCell::new(None::<String>));
        let selected_node = Rc::new(RefCell::new(None::<String>));
        let status = Rc::new(RefCell::new(String::new()));
        let drag = Rc::new(RefCell::new(DragMode::None));
        let zoom = Rc::new(RefCell::new(1.0_f64));
        let pan = Rc::new(RefCell::new((0.0_f64, 0.0_f64)));
        let sim_path = Rc::new(RefCell::new(Vec::<(f64,f64)>::new()));
        let sim_t = Rc::new(RefCell::new(-1.0_f64));
        let last_cursor = Rc::new(RefCell::new((0.0_f64, 0.0_f64)));
        let on_select: SelectCb = Rc::new(RefCell::new(None));

        let g = graph.clone();
        let sel = selected_link.clone();
        let sel_n = selected_node.clone();
        let drag_c = drag.clone();
        let zoom_c = zoom.clone();
        let pan_c = pan.clone();
        let sim_path_c = sim_path.clone();
        let sim_t_c = sim_t.clone();
        area.set_draw_func(move |_, cr, w, h| {
            draw_graph(cr, w, h, &g.borrow(), sel.borrow().as_deref(), sel_n.borrow().as_deref(), &drag_c.borrow(), *zoom_c.borrow(), *pan_c.borrow(), &sim_path_c.borrow(), *sim_t_c.borrow());
        });

        // mouse / pan / zoom
        {
            let click = gtk4::GestureClick::new();
            click.set_button(0);

            // pressed
            {
                let g = graph.clone();
                let sel = selected_link.clone();
                let sel_n = selected_node.clone();
                let drag_c = drag.clone();
                let area_c = area.clone();
                let status_c = status.clone();
                let zoom_c = zoom.clone();
                let pan_c = pan.clone();
                let last_cursor_c = last_cursor.clone();
                let on_select_c = on_select.clone();
                click.connect_pressed(move |gesture, _n, sx, sy| {
                    area_c.grab_focus();
                    *last_cursor_c.borrow_mut() = (sx, sy);
                    let button = gesture.current_button();
                    let z = *zoom_c.borrow();
                    let (pxp, pyp) = *pan_c.borrow();
                    let x = (sx - pxp) / z;
                    let y = (sy - pyp) / z;

                    if button == 2 {
                        *drag_c.borrow_mut() = DragMode::Pan { start_sx: sx, start_sy: sy, orig_pan: (pxp, pyp) };
                        area_c.queue_draw();
                        return;
                    }
                    if button != 1 { return; }

                    let mut found = None;
                    let graph = g.borrow();
                    for node in &graph.nodes {
                        for (i, port) in node.ports.iter().enumerate() {
                            let (px, py) = port_pos(node, i, port.side);
                            if (x - px).powi(2) + (y - py).powi(2) <= (PORT_R + 3.0).powi(2) {
                                if port.side == PortSide::Out {
                                    found = Some(DragMode::Connect { from_port: port.id.clone(), x, y });
                                }
                                break;
                            }
                        }
                        if found.is_some() { break; }
                    }
                    if found.is_none() {
                        for node in graph.nodes.iter().rev() {
                            let (nx, ny, nw, nh) = node_rect(node);
                            if x >= nx && x <= nx + nw && y >= ny && y <= ny + nh {
                                *sel_n.borrow_mut() = Some(node.id.clone());
                                found = Some(DragMode::MoveNode { node_id: node.id.clone(), offset_x: x - nx, offset_y: y - ny });
                                break;
                            }
                        }
                    }
                    if found.is_none() {
                        *sel_n.borrow_mut() = None;
                        let hit = hit_link(&graph, x, y);
                        *sel.borrow_mut() = hit.clone();
                        if hit.is_none() {
                            found = Some(DragMode::Pan { start_sx: sx, start_sy: sy, orig_pan: (pxp, pyp) });
                        }
                    }
                    if let Some(mode) = found {
                        if !matches!(mode, DragMode::Pan { .. }) { *sel.borrow_mut() = None; }
                        *drag_c.borrow_mut() = mode;
                    }
                    status_c.borrow_mut().clear();
                    let selected = sel_n.borrow().clone();
                    if let Some(cb) = on_select_c.borrow().as_ref() { cb(selected); }
                    area_c.queue_draw();
                });
            }

            // released
            {
                let g = graph.clone();
                let drag_c = drag.clone();
                let area_c = area.clone();
                let status_c = status.clone();
                let zoom_c = zoom.clone();
                let pan_c = pan.clone();
                click.connect_released(move |_, _, sx, sy| {
                    let z = *zoom_c.borrow();
                    let (pxp, pyp) = *pan_c.borrow();
                    let x = (sx - pxp) / z;
                    let y = (sy - pyp) / z;
                    let mode = drag_c.borrow().clone();
                    match mode {
                        DragMode::Connect { from_port, .. } => {
                            let graph_ref = g.borrow();
                            let target = hit_input_port(&graph_ref, x, y);
                            drop(graph_ref);
                            if let Some(to_port) = target {
                                let mut graph_mut = g.borrow_mut();
                                match graph_mut.connect(&from_port, &to_port) {
                                    Ok(_) => *status_c.borrow_mut() = format!("Yhdistetty: {from_port} -> {to_port}"),
                                    Err(e) => *status_c.borrow_mut() = format!("Connection rejected: {:?}", e),
                                }
                            }
                        }
                        _ => {}
                    }
                    *drag_c.borrow_mut() = DragMode::None;
                    area_c.queue_draw();
                });
            }
            area.add_controller(click);
        }

        // motion
        {
            let g = graph.clone();
            let drag_c = drag.clone();
            let area_c = area.clone();
            let motion = gtk4::EventControllerMotion::new();
            let zoom_m = zoom.clone();
            let pan_m = pan.clone();
            let last_cursor_m = last_cursor.clone();
            motion.connect_motion(move |_, sx, sy| {
                *last_cursor_m.borrow_mut() = (sx, sy);
                let z = *zoom_m.borrow();
                let (pxp, pyp) = *pan_m.borrow();
                let x = (sx - pxp) / z;
                let y = (sy - pyp) / z;
                let mut changed = false;
                let mut drag = drag_c.borrow_mut();
                match &mut *drag {
                    DragMode::MoveNode { node_id, offset_x, offset_y } => {
                        let nx = x - *offset_x;
                        let ny = y - *offset_y;
                        let id = node_id.clone();
                        drop(drag);
                        changed = g.borrow_mut().move_node(&id, nx, ny);
                    }
                    DragMode::Connect { x: cx, y: cy, .. } => {
                        *cx = x; *cy = y; changed = true;
                    }
                    DragMode::Pan { start_sx, start_sy, orig_pan } => {
                        let new_pan = (orig_pan.0 + (sx - *start_sx), orig_pan.1 + (sy - *start_sy));
                        drop(drag);
                        *pan_m.borrow_mut() = new_pan;
                        changed = true;
                    }
                    DragMode::None => {}
                }
                if changed { area_c.queue_draw(); }
            });
            area.add_controller(motion);
        }

        // scroll zoom (cursor-centered)
        {
            let zoom_c = zoom.clone();
            let pan_c = pan.clone();
            let area_c = area.clone();
            let last_cursor_s = last_cursor.clone();
            let scroll = gtk4::EventControllerScroll::new(gtk4::EventControllerScrollFlags::VERTICAL);
            scroll.connect_scroll(move |_, _dx, dy| {
                let (mx, my) = *last_cursor_s.borrow();
                let old_z = *zoom_c.borrow();
                let factor = if dy < 0.0 { 1.1 } else { 0.9 };
                let new_z = (old_z * factor).clamp(0.3, 3.0);
                if (new_z - old_z).abs() > f64::EPSILON {
                    let scale = new_z / old_z;
                    let mut p = pan_c.borrow_mut();
                    p.0 = mx - (mx - p.0) * scale;
                    p.1 = my - (my - p.1) * scale;
                    drop(p);
                    *zoom_c.borrow_mut() = new_z;
                    area_c.queue_draw();
                }
                gtk4::glib::Propagation::Stop
            });
            area.add_controller(scroll);
        }

        // keyboard delete
        {
            let g = graph.clone();
            let sel = selected_link.clone();
            let sel_n = selected_node.clone();
            let area_c = area.clone();
            let on_select_k = on_select.clone();
            let keys = gtk4::EventControllerKey::new();
            keys.connect_key_pressed(move |_, key, _, _| {
                use gtk4::gdk;
                match key {
                    gdk::Key::Delete | gdk::Key::BackSpace => {
                        // delete selected link first, then node
                        let selected_link = sel.borrow().clone();
                        if let Some(id) = selected_link {
                            let ok = g.borrow_mut().remove_link(&id);
                            if ok {
                                *sel.borrow_mut() = None;
                                area_c.queue_draw();
                                return gtk4::glib::Propagation::Stop;
                            }
                        }
                        let selected_node = sel_n.borrow().clone();
                        if let Some(id) = selected_node {
                            let mut graph = g.borrow_mut();
                            let before = graph.nodes.len();
                            graph.nodes.retain(|n| n.id != id);
                            let port_ids: std::collections::HashSet<String> = graph.nodes.iter().flat_map(|n| n.ports.iter().map(|p| p.id.clone())).collect();
                            graph.links.retain(|l| port_ids.contains(&l.from_port) && port_ids.contains(&l.to_port));
                            let removed = graph.nodes.len() != before;
                            drop(graph);
                            if removed {
                                *sel_n.borrow_mut() = None;
                                if let Some(cb) = on_select_k.borrow().as_ref() { cb(None); }
                                area_c.queue_draw();
                                return gtk4::glib::Propagation::Stop;
                            }
                        }
                        gtk4::glib::Propagation::Proceed
                    }
                    _ => gtk4::glib::Propagation::Proceed,
                }
            });
            area.add_controller(keys);
        }

        Self { widget: area, graph, selected_link, selected_node, status, zoom, pan, sim_path, sim_t, on_select }
    }

    pub fn set_graph(&self, graph: Graph) {
        *self.graph.borrow_mut() = graph;
        *self.selected_link.borrow_mut() = None;
        *self.selected_node.borrow_mut() = None;
        self.emit_select();
        self.widget.queue_draw();
    }

    pub fn graph(&self) -> Graph {
        self.graph.borrow().clone()
    }

    pub fn selected_node_id(&self) -> Option<String> {
        self.selected_node.borrow().clone()
    }

    pub fn set_on_select<F: Fn(Option<String>) + 'static>(&self, f: F) {
        *self.on_select.borrow_mut() = Some(Box::new(f));
    }

    fn emit_select(&self) {
        let id = self.selected_node.borrow().clone();
        if let Some(cb) = self.on_select.borrow().as_ref() {
            cb(id);
        }
    }

    pub fn remove_selected_link(&self) -> bool {
        let Some(id) = self.selected_link.borrow().clone() else { return false; };
        let ok = self.graph.borrow_mut().remove_link(&id);
        if ok { *self.selected_link.borrow_mut() = None; self.widget.queue_draw(); }
        ok
    }

    pub fn remove_selected_node(&self) -> bool {
        let Some(id) = self.selected_node.borrow().clone() else { return false; };
        let mut g = self.graph.borrow_mut();
        let before = g.nodes.len();
        g.nodes.retain(|n| n.id != id);
        // also remove links connected to removed node ports
        let port_ids: std::collections::HashSet<String> = g.nodes.iter().flat_map(|n| n.ports.iter().map(|p| p.id.clone())).collect();
        g.links.retain(|l| port_ids.contains(&l.from_port) && port_ids.contains(&l.to_port));
        let removed = g.nodes.len() != before;
        drop(g);
        if removed {
            *self.selected_node.borrow_mut() = None;
            self.emit_select();
            self.widget.queue_draw();
        }
        removed
    }

    pub fn status_text(&self) -> String {
        self.status.borrow().clone()
    }

    pub fn set_sim_path(&self, points: Vec<(f64, f64)>) {
        *self.sim_path.borrow_mut() = points;
        *self.sim_t.borrow_mut() = 0.0;
        let sim_t = self.sim_t.clone();
        let area = self.widget.clone();
        let sim_path = self.sim_path.clone();
        gtk4::glib::timeout_add_local(std::time::Duration::from_millis(30), move || {
            let mut t = sim_t.borrow_mut();
            if *t < 0.0 || sim_path.borrow().len() < 2 {
                return gtk4::glib::ControlFlow::Break;
            }
            *t += 0.02;
            if *t >= 1.0 {
                *t = 1.0;
                drop(t);
                area.queue_draw();
                return gtk4::glib::ControlFlow::Break;
            }
            drop(t);
            area.queue_draw();
            gtk4::glib::ControlFlow::Continue
        });
        self.widget.queue_draw();
    }

    pub fn clear_sim(&self) {
        self.sim_path.borrow_mut().clear();
        *self.sim_t.borrow_mut() = -1.0;
        self.widget.queue_draw();
    }
}

impl GraphEditor {
    pub fn new(lang: crate::i18n::Lang) -> Self {
        let t = crate::i18n::I18n::new(lang);
        let view = GraphView::new();
        let root = gtk4::Box::new(gtk4::Orientation::Horizontal, 0);

        let palette = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
        palette.set_margin_top(8); palette.set_margin_bottom(8); palette.set_margin_start(8); palette.set_margin_end(8);
        palette.set_width_request(180);
        let title = gtk4::Label::builder().label(&t.text("ui-graph-boxes")).halign(gtk4::Align::Start).css_classes(["title-4"]).build();
        palette.append(&title);

        let items: Vec<(&str, String, Vec<(&str, PortSide, &str)>)> = vec![
            ("provider", t.text("ui-graph-provider"), vec![("in", PortSide::In, "flow"), ("out", PortSide::Out, "flow")]),
            ("tier", t.text("ui-graph-tier-limit"), vec![("in", PortSide::In, "tier"), ("out", PortSide::Out, "tier")]),
            ("routing", t.text("ui-graph-routing"), vec![("in", PortSide::In, "routing"), ("out", PortSide::Out, "routing")]),
            ("error_rule", t.text("ui-graph-error-rule"), vec![("in", PortSide::In, "error"), ("out", PortSide::Out, "code")]),
            ("error_code", t.text("ui-graph-error-code-policy"), vec![("in", PortSide::In, "code")]),
            ("generic", t.text("ui-graph-generic-box"), vec![("in", PortSide::In, "flow"), ("out", PortSide::Out, "flow")]),
        ];

        for (kind, label, ports) in items {
            let btn = gtk4::Button::with_label(&label);
            let view_c = view.clone();
            let kind = kind.to_string();
            let label_s = label.to_string();
            let ports: Vec<(String, PortSide, String)> = ports.into_iter().map(|(a,b,c)| (a.to_string(),b,c.to_string())).collect();
            btn.connect_clicked(move |_| {
                let mut g = view_c.graph();
                let n = g.nodes.len() + 1;
                let id = format!("{kind}:{n}");
                let node_ports = ports.iter().enumerate().map(|(i,(pl,side,pk))| crate::domain::graph::Port {
                    id: format!("{id}.{pl}{i}"),
                    side: *side,
                    label: pl.clone(),
                    kind: pk.clone(),
                }).collect();
                g.nodes.push(crate::domain::graph::Node {
                    id,
                    title: label_s.clone(),
                    x: 60.0 + ((n % 5) as f64) * 30.0,
                    y: 60.0 + ((n % 7) as f64) * 30.0,
                    ports: node_ports,
                });
                view_c.set_graph(g);
            });
            palette.append(&btn);
        }

        let sep = gtk4::Separator::new(gtk4::Orientation::Vertical);
        let scroller = gtk4::ScrolledWindow::builder().hexpand(true).vexpand(true).child(&view.widget).build();
        root.append(&palette);
        root.append(&sep);
        root.append(&scroller);
        Self { root, view }
    }
}

fn node_id_clone(s: &str) -> String { s.to_string() }

fn wrap_line(s: &str, max_chars: usize) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    for word in s.split_whitespace() {
        if word.chars().count() > max_chars {
            if !cur.is_empty() { out.push(cur); cur = String::new(); }
            let mut chunk = String::new();
            for ch in word.chars() {
                chunk.push(ch);
                if chunk.chars().count() >= max_chars {
                    out.push(chunk);
                    chunk = String::new();
                }
            }
            if !chunk.is_empty() { cur = chunk; }
            continue;
        }
        if cur.is_empty() {
            cur.push_str(word);
        } else if cur.chars().count() + 1 + word.chars().count() <= max_chars {
            cur.push(' ');
            cur.push_str(word);
        } else {
            out.push(cur);
            cur = word.to_string();
        }
    }
    if !cur.is_empty() { out.push(cur); }
    if out.is_empty() { out.push(String::new()); }
    out
}

fn node_lines(node: &crate::domain::graph::Node) -> Vec<String> {
    let mut lines: Vec<String> = Vec::new();
    for (i, raw) in node.title.lines().enumerate() {
        let max = if i == 0 { 20 } else { 24 };
        for l in wrap_line(raw, max) { lines.push(l); }
    }
    if lines.is_empty() { lines.push(node.title.clone()); }
    lines.truncate(12);
    lines
}

fn node_rect(node: &crate::domain::graph::Node) -> (f64, f64, f64, f64) {
    let lines = node_lines(node);
    let max_chars = lines.iter().map(|l| l.chars().count()).max().unwrap_or(10);
    let max_port_chars = node.ports.iter().map(|p| p.label.chars().count().min(16)).max().unwrap_or(0);
    let text_w = (max_chars as f64) * 7.6 + NODE_PAD_X * 2.0;
    let ports_w = (max_port_chars as f64) * 6.5 * 2.0 + 56.0;
    let w = NODE_W.max(text_w).max(ports_w).min(560.0);
    let text_bottom = 22.0 + (lines.len() as f64) * 13.0;
    let base = PORT_PAD_Y.max(text_bottom + 8.0);
    let ports_bottom = if node.ports.is_empty() { base } else { base + ((node.ports.len() - 1) as f64) * PORT_GAP_Y + PORT_R + 10.0 };
    let h = NODE_H.max(text_bottom + 10.0).max(ports_bottom);
    (node.x, node.y, w, h)
}

fn port_pos(node: &crate::domain::graph::Node, port_index: usize, side: PortSide) -> (f64, f64) {
    let (x, y, w, _h) = node_rect(node);
    let lines = node_lines(node);
    let text_bottom = 22.0 + (lines.len() as f64) * 13.0;
    let base = PORT_PAD_Y.max(text_bottom + 8.0);
    let py = y + base + (port_index as f64) * PORT_GAP_Y;
    let px = match side { PortSide::In => x, PortSide::Out => x + w };
    (px, py)
}

fn hit_input_port(graph: &Graph, x: f64, y: f64) -> Option<String> {
    for node in &graph.nodes {
        for (i, port) in node.ports.iter().enumerate() {
            if port.side != PortSide::In { continue; }
            let (px, py) = port_pos(node, i, port.side);
            if (x - px).powi(2) + (y - py).powi(2) <= (PORT_R + 4.0).powi(2) {
                return Some(port.id.clone());
            }
        }
    }
    None
}

fn hit_link(graph: &Graph, x: f64, y: f64) -> Option<String> {
    for link in &graph.links {
        let from = graph.nodes.iter().find_map(|n| n.ports.iter().position(|p| p.id == link.from_port).map(|i| (n, i, PortSide::Out)));
        let to = graph.nodes.iter().find_map(|n| n.ports.iter().position(|p| p.id == link.to_port).map(|i| (n, i, PortSide::In)));
        if let (Some((fnn, fi, fs)), Some((tn, ti, ts))) = (from, to) {
            let (x1, y1) = port_pos(fnn, fi, fs);
            let (x2, y2) = port_pos(tn, ti, ts);
            let mx = (x1 + x2) / 2.0;
            let my = (y1 + y2) / 2.0;
            if (x - mx).powi(2) + (y - my).powi(2) < 100.0 {
                return Some(link.id.clone());
            }
        }
    }
    None
}

fn draw_graph(cr: &gtk4::cairo::Context, w: i32, h: i32, graph: &Graph, selected_link: Option<&str>, selected_node: Option<&str>, drag: &DragMode, zoom: f64, pan: (f64, f64), sim_path: &[(f64,f64)], sim_t: f64) {
    let _ = cr.save();
    cr.set_source_rgb(0.11, 0.12, 0.14);
    cr.rectangle(0.0, 0.0, w as f64, h as f64);
    let _ = cr.fill();

    let _ = cr.save();
    cr.translate(pan.0, pan.1);
    cr.scale(zoom, zoom);

    for link in &graph.links {
        let from = graph.nodes.iter().find_map(|n| n.ports.iter().position(|p| p.id == link.from_port).map(|i| (n, i, PortSide::Out)));
        let to = graph.nodes.iter().find_map(|n| n.ports.iter().position(|p| p.id == link.to_port).map(|i| (n, i, PortSide::In)));
        if let (Some((fnn, fi, fs)), Some((tn, ti, ts))) = (from, to) {
            let (x1, y1) = port_pos(fnn, fi, fs);
            let (x2, y2) = port_pos(tn, ti, ts);
            let selected = selected_link == Some(link.id.as_str());
            draw_link(cr, x1, y1, x2, y2, link.order, selected);
        }
    }

    if let DragMode::Connect { from_port, x, y } = drag {
        if let Some((node, idx, side)) = graph.nodes.iter().find_map(|n| n.ports.iter().position(|p| p.id == *from_port).map(|i| (n, i, PortSide::Out))) {
            let (x1, y1) = port_pos(node, idx, side);
            draw_link(cr, x1, y1, *x, *y, None, false);
        }
    }

    for node in &graph.nodes {
        draw_node(cr, node, selected_node == Some(node.id.as_str()));
    }

    // simulation path + ball
    if sim_path.len() >= 2 {
        cr.set_source_rgba(1.0, 0.55, 0.15, 0.9);
        cr.set_line_width(3.0);
        cr.new_path();
        cr.move_to(sim_path[0].0, sim_path[0].1);
        for p in sim_path.iter().skip(1) { cr.line_to(p.0, p.1); }
        let _ = cr.stroke();

        if sim_t >= 0.0 {
            let t = sim_t.clamp(0.0, 1.0);
            let total = (sim_path.len() - 1) as f64;
            let pos = t * total;
            let i = (pos.floor() as usize).min(sim_path.len().saturating_sub(2));
            let frac = pos - (i as f64);
            let (ax, ay) = sim_path[i];
            let (bx, by) = sim_path[i + 1];
            let x = ax + (bx - ax) * frac;
            let y = ay + (by - ay) * frac;
            cr.new_path();
            cr.arc(x, y, 8.0, 0.0, std::f64::consts::PI * 2.0);
            cr.set_source_rgb(1.0, 0.62, 0.2);
            let _ = cr.fill_preserve();
            cr.set_source_rgb(0.2, 0.1, 0.0);
            cr.set_line_width(1.5);
            let _ = cr.stroke();
        }
    }

    let _ = cr.restore();
    let _ = cr.restore();
}

fn draw_link(cr: &gtk4::cairo::Context, x1: f64, y1: f64, x2: f64, y2: f64, order: Option<u32>, selected: bool) {
    let dx = ((x2 - x1).abs() * 0.5).max(40.0);
    cr.new_path();
    cr.move_to(x1, y1);
    cr.curve_to(x1 + dx, y1, x2 - dx, y2, x2, y2);
    if selected { cr.set_source_rgb(1.0, 0.75, 0.35); } else { cr.set_source_rgb(0.55, 0.72, 0.95); }
    cr.set_line_width(if selected { 3.0 } else { 2.0 });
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

fn draw_node(cr: &gtk4::cairo::Context, node: &crate::domain::graph::Node, selected: bool) {
    let (x, y, w, h) = node_rect(node);
    rounded_rect(cr, x, y, w, h, 10.0);
    cr.set_source_rgb(0.20, 0.22, 0.27);
    let _ = cr.fill_preserve();
    if selected {
        cr.set_source_rgb(0.95, 0.75, 0.35);
        cr.set_line_width(2.0);
    } else {
        cr.set_source_rgb(0.40, 0.45, 0.55);
        cr.set_line_width(1.0);
    }
    let _ = cr.stroke();

    // clip text inside node
    let _ = cr.save();
    cr.rectangle(x + 4.0, y + 4.0, (w - 8.0).max(10.0), (h - 8.0).max(10.0));
    cr.clip();

    let lines = node_lines(node);
    cr.set_source_rgb(0.95, 0.96, 0.98);
    cr.select_font_face("Sans", gtk4::cairo::FontSlant::Normal, gtk4::cairo::FontWeight::Bold);
    cr.set_font_size(12.0);
    let mut ty = y + 18.0;
    if let Some(first) = lines.first() {
        cr.move_to(x + NODE_PAD_X, ty);
        let _ = cr.show_text(first);
        ty += 14.0;
    }

    cr.set_source_rgb(0.78, 0.80, 0.86);
    cr.select_font_face("Sans", gtk4::cairo::FontSlant::Normal, gtk4::cairo::FontWeight::Normal);
    cr.set_font_size(10.0);
    for line in lines.iter().skip(1) {
        cr.move_to(x + NODE_PAD_X, ty);
        let _ = cr.show_text(line);
        ty += 12.0;
    }
    let _ = cr.restore();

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
        cr.set_font_size(10.0);
        let label = if port.label.chars().count() > 16 {
            let mut s: String = port.label.chars().take(15).collect();
            s.push('…');
            s
        } else { port.label.clone() };
        let tx = match port.side {
            PortSide::In => px + 9.0,
            PortSide::Out => px - 9.0 - ((label.chars().count() as f64) * 5.8),
        };
        // clip port label to node interior-ish
        let _ = cr.save();
        cr.rectangle(x + 6.0, py - 8.0, (w - 12.0).max(10.0), 16.0);
        cr.clip();
        cr.move_to(tx, py + 4.0);
        let _ = cr.show_text(&label);
        let _ = cr.restore();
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
