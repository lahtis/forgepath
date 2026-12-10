use std::collections::BTreeMap;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};

use eframe::egui;
use egui_snarl::Snarl;
use serde::{Deserialize, Serialize};

use crate::graph::PolicyNode;
use crate::rules::{SavedForm, Template};

#[derive(Default, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Layout {
    positions: BTreeMap<String, [f32; 2]>,
    pub open_templates: BTreeMap<String, Template>,
    pub open_rule: Option<String>,
    pub network_hidden: bool,
}

impl Layout {
    pub fn capture(
        graph: &Snarl<PolicyNode>,
        forms: &BTreeMap<String, SavedForm>,
        open_rule: Option<String>,
    ) -> Self {
        Self {
            positions: graph
                .nodes_pos()
                .filter_map(|(pos, node)| node_key(node).map(|key| (key, [pos.x, pos.y])))
                .collect(),
            open_templates: forms
                .iter()
                .map(|(id, form)| (id.clone(), form.draft.template))
                .collect(),
            open_rule,
            network_hidden: crate::graph::network_node(graph).is_none(),
        }
    }

    pub fn restore_positions(&self, graph: &mut Snarl<PolicyNode>) {
        for node in graph.nodes_info_mut() {
            if let Some(key) = node_key(&node.value)
                && let Some(&[x, y]) = self.positions.get(&key)
                && x.is_finite()
                && y.is_finite()
            {
                node.pos = egui::pos2(x, y);
            }
        }
    }

    pub fn load(policy: &Path) -> io::Result<Self> {
        match fs::read(sidecar(policy)) {
            Ok(bytes) => Ok(serde_json::from_slice(&bytes)?),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(Self::default()),
            Err(error) => Err(error),
        }
    }

    pub fn save(&self, policy: &Path) -> io::Result<()> {
        let path = sidecar(policy);
        let parent = path
            .parent()
            .filter(|path| !path.as_os_str().is_empty())
            .unwrap_or(Path::new("."));
        let mut file = tempfile::NamedTempFile::new_in(parent)?;
        serde_json::to_writer_pretty(&mut file, self)?;
        file.write_all(b"\n")?;
        file.persist(path)?;
        Ok(())
    }
}

fn sidecar(policy: &Path) -> PathBuf {
    let mut name = policy.as_os_str().to_os_string();
    name.push(".layout.json");
    name.into()
}

fn node_key(node: &PolicyNode) -> Option<String> {
    match node {
        PolicyNode::Input => Some("network".into()),
        PolicyNode::Fallback => Some("fallback".into()),
        PolicyNode::Rule { id, .. } => Some(format!("rule:{id}")),
        PolicyNode::Policy(code) => Some(format!("policy:{code}")),
        PolicyNode::Draft(_) => None,
    }
}

pub fn snap(position: egui::Pos2) -> egui::Pos2 {
    const GRID: f32 = 16.0;
    egui::pos2(
        (position.x / GRID).round() * GRID,
        (position.y / GRID).round() * GRID,
    )
}
