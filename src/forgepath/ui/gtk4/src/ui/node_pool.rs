use std::{io::Write, path::Path};

use gtk4::prelude::*;
use libadwaita as adw;
use toml_edit::{DocumentMut, Table};

use crate::{i18n::I18n, services::project_settings};

fn forgepath_table<'a>(
    document: &'a mut DocumentMut,
    path: &Path,
) -> Result<&'a mut Table, String> {
    if path
        .file_name()
        .is_some_and(|name| name == "pyproject.toml")
    {
        document
            .get_mut("tool")
            .and_then(|tool| tool.get_mut("forgepath"))
            .and_then(toml_edit::Item::as_table_mut)
            .ok_or_else(|| "Missing [tool.forgepath]".into())
    } else {
        Ok(document.as_table_mut())
    }
}

fn save_sections(path: &Path, original: &str, input: &str) -> Result<String, String> {
    let sections = input
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    for (name, section) in sections.iter() {
        let table = section
            .as_table()
            .ok_or_else(|| format!("{name}: expected a table"))?;
        match name {
            "pool" => {
                for (key, value) in table.iter() {
                    let valid = match key {
                        "max_attempts_per_request" | "failure_threshold" => {
                            value.as_integer().is_some_and(|n| n > 0)
                        }
                        "base_cooldown_seconds" | "max_cooldown_seconds" => value
                            .as_float()
                            .or_else(|| value.as_integer().map(|n| n as f64))
                            .is_some_and(|n| n.is_finite() && n >= 0.0),
                        _ => true,
                    };
                    if !valid {
                        return Err(format!("Invalid pool.{key}"));
                    }
                }
            }
            "nodes" => {
                for (id, node) in table.iter() {
                    let endpoint = node.get("endpoint").or_else(|| node.get("base_url"));
                    let has_endpoint = endpoint
                        .and_then(toml_edit::Item::as_str)
                        .is_some_and(|url| !url.trim().is_empty());
                    let has_models = node.get("models").is_some_and(|models| {
                        models
                            .as_str()
                            .is_some_and(|model| !model.trim().is_empty())
                            || models.as_array().is_some_and(|list| {
                                !list.is_empty()
                                    && list.iter().all(|model| {
                                        model.as_str().is_some_and(|id| !id.trim().is_empty())
                                    })
                            })
                    });
                    if !has_endpoint || !has_models {
                        return Err(format!(
                            "Node '{id}' requires an endpoint and at least one model"
                        ));
                    }
                }
            }
            _ => return Err(format!("Unexpected table [{name}]; use [pool] and [nodes]")),
        }
    }

    if std::fs::read_to_string(path).map_err(|error| error.to_string())? != original {
        return Err("Configuration changed on disk. Reopen Node pool before saving.".into());
    }
    let mut document = original
        .parse::<DocumentMut>()
        .map_err(|error| error.to_string())?;
    let target = forgepath_table(&mut document, path)?;
    for key in ["pool", "nodes"] {
        if let Some(section) = sections.get(key) {
            target.insert(key, section.clone());
        } else {
            target.remove(key);
        }
    }
    let updated = document.to_string();
    let mut temporary =
        tempfile::NamedTempFile::new_in(path.parent().ok_or("Missing config directory")?)
            .map_err(|error| error.to_string())?;
    let permissions = std::fs::metadata(path)
        .map_err(|error| error.to_string())?
        .permissions();
    temporary
        .as_file()
        .set_permissions(permissions)
        .map_err(|error| error.to_string())?;
    temporary
        .write_all(updated.as_bytes())
        .map_err(|error| error.to_string())?;
    temporary
        .persist(path)
        .map_err(|error| error.error.to_string())?;
    Ok(updated)
}

pub fn open(parent: &impl IsA<gtk4::Window>, project: &str, lang: crate::i18n::Lang) {
    let t = I18n::new(lang);
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    content.append(&adw::HeaderBar::new());
    let window = adw::Window::builder()
        .transient_for(parent)
        .title(t.text("ui-node-pool"))
        .default_width(740)
        .default_height(520)
        .content(&content)
        .build();
    let status = gtk4::Label::builder()
        .wrap(true)
        .selectable(true)
        .xalign(0.0)
        .build();
    let saved = project_settings::load_project_settings(project);
    let result = (|| {
        let path = super::project_providers::core_config_source(
            project,
            Some(saved.core_config_path.trim()).filter(|path| !path.is_empty()),
        )?
        .canonicalize()
        .map_err(|error| error.to_string())?;
        let original = std::fs::read_to_string(&path).map_err(|error| error.to_string())?;
        let mut document = original
            .parse::<DocumentMut>()
            .map_err(|error| error.to_string())?;
        let source = forgepath_table(&mut document, &path)?;
        let mut sections = DocumentMut::new();
        for key in ["pool", "nodes"] {
            if let Some(section) = source.get(key) {
                sections[key] = section.clone();
            }
        }
        let editor = gtk4::TextView::builder().monospace(true).build();
        editor.update_property(&[gtk4::accessible::Property::Label(&t.text("ui-node-pool"))]);
        let text = sections.to_string();
        editor.buffer().set_text(if text.is_empty() {
            "[pool]\n\n[nodes]\n"
        } else {
            &text
        });
        let path_label = gtk4::Label::builder()
            .label(path.to_string_lossy())
            .selectable(true)
            .wrap(true)
            .xalign(0.0)
            .build();
        content.append(&path_label);
        content.append(
            &gtk4::ScrolledWindow::builder()
                .vexpand(true)
                .child(&editor)
                .build(),
        );
        let save = gtk4::Button::with_label(&t.text("common-save"));
        let saved_message = t.text("ui-node-pool-saved");
        let status = status.clone();
        let original = std::cell::RefCell::new(original);
        save.connect_clicked(move |_| {
            let buffer = editor.buffer();
            let (start, end) = buffer.bounds();
            let result =
                save_sections(&path, &original.borrow(), &buffer.text(&start, &end, false));
            match result {
                Ok(updated) => {
                    *original.borrow_mut() = updated;
                    status.set_label(&saved_message);
                }
                Err(error) => status.set_label(&error),
            }
        });
        content.append(&save);
        Ok::<(), String>(())
    })();
    if let Err(error) = result {
        status.set_label(&error);
    }
    content.append(&status);
    window.present();
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn updates_only_node_pool_sections_in_the_selected_pyproject() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("pyproject.toml");
        let original = "# Project metadata\n[project]\nname = 'example'\n\n[tool.forgepath.agent]\nmax_planner_retries = 2\n\n[tool.forgepath.pool]\nfailure_threshold = 2\n";
        std::fs::write(&path, original).unwrap();
        let update = "[pool]\nfailure_threshold = 3\n\n[nodes.local]\nendpoint = 'http://127.0.0.1:11434/v1'\nmodels = ['example']\n";
        let result = save_sections(&path, original, update).unwrap();
        assert_eq!(std::fs::read_to_string(&path).unwrap(), result);
        assert!(result.contains("# Project metadata\n[project]\nname = 'example'"));
        let parsed: toml::Value = result.parse().unwrap();
        let config = &parsed["tool"]["forgepath"];
        assert_eq!(config["pool"]["failure_threshold"].as_integer(), Some(3));
        assert_eq!(
            config["nodes"]["local"]["models"][0].as_str(),
            Some("example")
        );
        assert_eq!(config["agent"]["max_planner_retries"].as_integer(), Some(2));
        assert!(save_sections(&path, original, update).is_err());
        assert!(save_sections(&path, &result, "[nodes.broken]\nmodels = []").is_err());
        assert_eq!(std::fs::read_to_string(&path).unwrap(), result);
    }
}
