use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum PortSide {
    In,
    Out,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Port {
    pub id: String,
    pub side: PortSide,
    pub label: String,
    pub kind: String,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Node {
    pub id: String,
    pub title: String,
    pub ports: Vec<Port>,
    pub x: f64,
    pub y: f64,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Link {
    pub id: String,
    pub from_port: String,
    pub to_port: String,
    pub order: Option<u32>,
}

#[derive(Debug, Clone, Default, PartialEq, Serialize, Deserialize)]
pub struct Graph {
    pub nodes: Vec<Node>,
    pub links: Vec<Link>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ConnectError {
    SamePort,
    MissingPort,
    SameNode,
    WrongDirection,
    KindMismatch { from: String, to: String },
    Duplicate,
}

impl Graph {
    pub fn find_port(&self, port_id: &str) -> Option<(&Node, &Port)> {
        for n in &self.nodes {
            for p in &n.ports {
                if p.id == port_id {
                    return Some((n, p));
                }
            }
        }
        None
    }

    pub fn can_connect(&self, from_port: &str, to_port: &str) -> Result<(), ConnectError> {
        if from_port == to_port {
            return Err(ConnectError::SamePort);
        }
        let (from_node, from) = self.find_port(from_port).ok_or(ConnectError::MissingPort)?;
        let (to_node, to) = self.find_port(to_port).ok_or(ConnectError::MissingPort)?;
        if from_node.id == to_node.id {
            return Err(ConnectError::SameNode);
        }
        if from.side != PortSide::Out || to.side != PortSide::In {
            return Err(ConnectError::WrongDirection);
        }
        if !from.kind.is_empty() && !to.kind.is_empty() && from.kind != to.kind {
            return Err(ConnectError::KindMismatch {
                from: from.kind.clone(),
                to: to.kind.clone(),
            });
        }
        if self
            .links
            .iter()
            .any(|l| l.from_port == from_port && l.to_port == to_port)
        {
            return Err(ConnectError::Duplicate);
        }
        Ok(())
    }

    pub fn connect(&mut self, from_port: &str, to_port: &str) -> Result<Link, ConnectError> {
        self.can_connect(from_port, to_port)?;
        let id = format!("link-{}-{}-{}", from_port, to_port, self.links.len() + 1);
        let link = Link {
            id,
            from_port: from_port.to_string(),
            to_port: to_port.to_string(),
            order: None,
        };
        self.links.push(link.clone());
        Ok(link)
    }

    pub fn remove_link(&mut self, link_id: &str) -> bool {
        let before = self.links.len();
        self.links.retain(|l| l.id != link_id);
        before != self.links.len()
    }

    pub fn move_node(&mut self, node_id: &str, x: f64, y: f64) -> bool {
        if let Some(node) = self.nodes.iter_mut().find(|n| n.id == node_id) {
            node.x = x;
            node.y = y;
            return true;
        }
        false
    }

    pub fn auto_layout(&mut self, origin_x: f64, origin_y: f64, col_w: f64, row_h: f64, cols: usize) {
        let cols = cols.max(1);
        for (i, node) in self.nodes.iter_mut().enumerate() {
            if node.x == 0.0 && node.y == 0.0 {
                let col = i % cols;
                let row = i / cols;
                node.x = origin_x + (col as f64) * col_w;
                node.y = origin_y + (row as f64) * row_h;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample_graph() -> Graph {
        Graph {
            nodes: vec![
                Node {
                    id: "role:coder".into(),
                    title: "coder".into(),
                    x: 10.0,
                    y: 10.0,
                    ports: vec![Port {
                        id: "role:coder.out".into(),
                        side: PortSide::Out,
                        label: "provider".into(),
                        kind: "provider".into(),
                    }],
                },
                Node {
                    id: "prov:ollama".into(),
                    title: "Ollama".into(),
                    x: 260.0,
                    y: 10.0,
                    ports: vec![Port {
                        id: "prov:ollama.in".into(),
                        side: PortSide::In,
                        label: "role".into(),
                        kind: "provider".into(),
                    }],
                },
            ],
            links: vec![],
        }
    }

    #[test]
    fn connects_matching_ports() {
        let mut g = sample_graph();
        let link = g.connect("role:coder.out", "prov:ollama.in").unwrap();
        assert_eq!(g.links.len(), 1);
        assert_eq!(link.order, None);
    }

    #[test]
    fn rejects_wrong_direction() {
        let g = sample_graph();
        let err = g.can_connect("prov:ollama.in", "role:coder.out").unwrap_err();
        assert_eq!(err, ConnectError::WrongDirection);
    }

    #[test]
    fn rejects_kind_mismatch() {
        let mut g = sample_graph();
        g.nodes[1].ports[0].kind = "error".into();
        let err = g.can_connect("role:coder.out", "prov:ollama.in").unwrap_err();
        assert!(matches!(err, ConnectError::KindMismatch { .. }));
    }

    #[test]
    fn rejects_duplicate() {
        let mut g = sample_graph();
        g.connect("role:coder.out", "prov:ollama.in").unwrap();
        let err = g.connect("role:coder.out", "prov:ollama.in").unwrap_err();
        assert_eq!(err, ConnectError::Duplicate);
    }

    #[test]
    fn moves_node() {
        let mut g = sample_graph();
        assert!(g.move_node("role:coder", 99.0, 88.0));
        assert_eq!(g.nodes[0].x, 99.0);
    }
}
