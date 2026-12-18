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

fn save_document(path: &Path, original: &str, document: &DocumentMut) -> Result<String, String> {
    if std::fs::read_to_string(path).map_err(|error| error.to_string())? != original {
        return Err("Configuration changed on disk. Reopen Node pool before saving.".into());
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

pub(super) fn inferred_tags(
    address: &str,
    tier: Option<&str>,
    rpm: Option<i64>,
) -> Vec<&'static str> {
    let mut tags = Vec::new();
    let local_address = gtk4::glib::Uri::parse(address, gtk4::glib::UriFlags::NONE)
        .ok()
        .and_then(|uri| uri.host())
        .is_some_and(|host| {
            let host = host.trim_matches(['[', ']']);
            host.eq_ignore_ascii_case("localhost")
                || match host.parse::<std::net::IpAddr>() {
                    Ok(std::net::IpAddr::V4(ip)) => {
                        ip.is_loopback() || ip.is_private() || ip.is_link_local()
                    }
                    Ok(std::net::IpAddr::V6(ip)) => {
                        ip.is_loopback() || ip.is_unique_local() || ip.is_unicast_link_local()
                    }
                    Err(_) => false,
                }
        });
    if tier == Some("local") || local_address {
        tags.push("local");
    }
    match rpm {
        Some(1..=4) => tags.push("slow"),
        Some(5..) => tags.push("fast"),
        _ => {}
    }
    tags
}

fn number_text(value: Option<&toml_edit::Item>) -> String {
    value
        .and_then(|value| {
            value
                .as_integer()
                .map(|n| n.to_string())
                .or_else(|| value.as_float().map(|n| n.to_string()))
        })
        .unwrap_or_default()
}

fn limits<'a>(
    entries: &[(&'a str, gtk4::Entry)],
    pool: bool,
) -> Result<Vec<(&'a str, Option<toml_edit::Value>)>, String> {
    entries
        .iter()
        .map(|(key, entry)| {
            let text = entry.text();
            let text = text.trim();
            let value = if text.is_empty() {
                None
            } else if pool && key.ends_with("_seconds") {
                Some(toml_edit::Value::from(
                    text.parse::<f64>()
                        .ok()
                        .filter(|n| n.is_finite() && *n >= 0.0)
                        .ok_or_else(|| format!("Invalid {key}"))?,
                ))
            } else {
                Some(toml_edit::Value::from(
                    text.parse::<i64>()
                        .ok()
                        .filter(|n| *key == "priority" || *n > 0)
                        .ok_or_else(|| format!("Invalid {key}"))?,
                ))
            };
            Ok((*key, value))
        })
        .collect()
}

fn update(table: &mut dyn toml_edit::TableLike, key: &str, value: Option<toml_edit::Value>) {
    if let Some(mut value) = value {
        if let Some(old) = table.get(key).and_then(toml_edit::Item::as_value) {
            *value.decor_mut() = old.decor().clone();
        }
        table.insert(key, toml_edit::Item::Value(value));
    } else {
        table.remove(key);
    }
}

pub fn open(parent: &impl IsA<gtk4::Window>, project: Option<&str>, lang: crate::i18n::Lang) {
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
    let saved = project_settings::load_project_settings(project.unwrap_or("."));
    let global = crate::services::settings::load_global_settings();
    let core_config_path = if !global.core_config_path.trim().is_empty() {
        global.core_config_path.trim().to_string()
    } else {
        saved.core_config_path.trim().to_string()
    };
    let result = (|| {
        let path = super::project_providers::core_config_source(
            project.unwrap_or("."),
            (!core_config_path.is_empty()).then_some(core_config_path.as_str()),
        )?
        .canonicalize()
        .map_err(|error| error.to_string())?;
        let original = std::fs::read_to_string(&path).map_err(|error| error.to_string())?;
        let mut document = original
            .parse::<DocumentMut>()
            .map_err(|error| error.to_string())?;
        let source = forgepath_table(&mut document, &path)?;
        let form = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        form.set_margin_start(16);
        form.set_margin_end(16);
        let path_label = gtk4::Label::builder()
            .label(path.to_string_lossy())
            .selectable(true)
            .wrap(true)
            .xalign(0.0)
            .build();
        form.append(&path_label);

        let picker = crate::ui::combo_box_text();
        picker.set_widget_name("node-picker");
        picker.update_property(&[gtk4::accessible::Property::Label(
            &t.text("ui-node-form-selected"),
        )]);
        form.append(
            &gtk4::Label::builder()
                .label(t.text("ui-node-form-selected"))
                .xalign(0.0)
                .build(),
        );
        form.append(&picker);
        form.append(
            &gtk4::Label::builder()
                .label(t.text("ui-node-form-help"))
                .wrap(true)
                .xalign(0.0)
                .build(),
        );
        if let Some(nodes) = source.get("nodes").and_then(toml_edit::Item::as_table_like) {
            for (id, _) in nodes.iter() {
                picker.append(Some(id), id);
            }
        }

        let node_form = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        let field = |container: &gtk4::Box, key: &str| {
            let label = t.text(&format!("ui-node-form-{key}"));
            let entry = gtk4::Entry::new();
            entry.set_widget_name(key);
            entry.update_property(&[gtk4::accessible::Property::Label(&label)]);
            container.append(&gtk4::Label::builder().label(&label).xalign(0.0).build());
            container.append(&entry);
            entry
        };
        let new_id = field(&form, "new-id");
        let add = gtk4::Button::with_label(&t.text("ui-node-form-add"));
        form.append(&add);
        let endpoint = field(&node_form, "endpoint");
        let models = field(&node_form, "models");
        let api_key_env = field(&node_form, "api-key-env");
        let node_limits = [
            "max_concurrent",
            "rpm_limit",
            "timeout",
            "max_ctx",
            "priority",
        ]
        .map(|key| (key, field(&node_form, key)));
        let tags = gtk4::Label::builder().xalign(0.0).selectable(true).build();
        node_form.append(&tags);
        let rpm = node_limits[1].1.clone();
        // Use weak widget references to keep the preview callbacks acyclic.
        for entry in [&endpoint, &rpm] {
            let endpoint = endpoint.downgrade();
            let rpm = rpm.downgrade();
            let tags = tags.clone();
            entry.connect_changed(move |_| {
                if let (Some(endpoint), Some(rpm)) = (endpoint.upgrade(), rpm.upgrade()) {
                    tags.set_label(
                        &inferred_tags(&endpoint.text(), None, rpm.text().trim().parse().ok())
                            .join(" · "),
                    );
                }
            });
        }
        form.append(&node_form);
        let pool_form = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        let pool_limits = [
            "max_attempts_per_request",
            "failure_threshold",
            "base_cooldown_seconds",
            "max_cooldown_seconds",
        ]
        .map(|key| (key, field(&pool_form, key)));
        let pool = gtk4::Expander::new(Some(&t.text("ui-node-form-pool")));
        pool.set_child(Some(&pool_form));
        form.append(&pool);
        for (key, entry) in &pool_limits {
            entry.set_text(&number_text(
                source.get("pool").and_then(|pool| pool.get(key)),
            ));
        }

        let document = std::rc::Rc::new(std::cell::RefCell::new(document));
        let creating = std::rc::Rc::new(std::cell::Cell::new(false));
        let link = gtk4::Button::with_label(&t.text("ui-node-form-link"));
        link.set_sensitive(false);
        let link_project = project.map(str::to_owned);
        let linked = t.text("ui-node-form-linked");
        link.connect_clicked({
            let picker = picker.downgrade();
            let status = status.clone();
            move |_| {
                let (Some(project), Some(id)) = (
                    link_project.as_deref(),
                    picker.upgrade().and_then(|picker| picker.active_id()),
                ) else {
                    return;
                };
                let mut settings = project_settings::load_project_settings(project);
                let selection = settings.node_pool_selection.get_or_insert_with(Vec::new);
                if !selection.iter().any(|node| node == id.as_str()) {
                    selection.push(id.to_string());
                    match project_settings::save_project_settings(&settings) {
                        Ok(()) => status.set_label(&linked),
                        Err(error) => status.set_label(&error.to_string()),
                    }
                } else {
                    status.set_label(&linked);
                }
            }
        });
        let load_node = {
            let document = document.clone();
            let path = path.clone();
            let endpoint = endpoint.clone();
            let models = models.clone();
            let api_key_env = api_key_env.clone();
            let creating = creating.clone();
            let link = link.clone();
            let has_project = project.is_some();
            let node_limits = node_limits.clone();
            let node_form = node_form.clone();
            let empty = t.text("ui-node-form-empty");
            let status = status.clone();
            move |picker: &gtk4::ComboBoxText| {
                let mut document = document.borrow_mut();
                let id = picker.active_id();
                let node = id.as_ref().and_then(|id| {
                    forgepath_table(&mut document, &path)
                        .ok()?
                        .get("nodes")?
                        .get(id.as_str())
                });
                creating.set(false);
                node_form.set_sensitive(node.is_some());
                link.set_sensitive(has_project && node.is_some());
                if let Some(node) = node {
                    let address = node.get("endpoint").or_else(|| node.get("base_url"));
                    endpoint.set_text(
                        address
                            .and_then(toml_edit::Item::as_str)
                            .unwrap_or_default(),
                    );
                    api_key_env.set_text(
                        node.get("api_key_env")
                            .and_then(toml_edit::Item::as_str)
                            .unwrap_or_default(),
                    );
                    let value = node.get("models");
                    let text = value
                        .and_then(toml_edit::Item::as_array)
                        .map(|list| {
                            list.iter()
                                .filter_map(toml_edit::Value::as_str)
                                .collect::<Vec<_>>()
                                .join(", ")
                        })
                        .or_else(|| value.and_then(toml_edit::Item::as_str).map(str::to_owned));
                    models.set_text(text.as_deref().unwrap_or_default());
                    for (key, entry) in &node_limits {
                        entry.set_text(&number_text(node.get(key)));
                    }
                    status.set_label("");
                } else {
                    status.set_label(&empty);
                }
            }
        };
        picker.connect_changed(load_node);
        if picker
            .model()
            .is_some_and(|model| model.iter_n_children(None) > 0)
        {
            picker.set_active(Some(0));
        } else {
            node_form.set_sensitive(false);
            status.set_label(&t.text("ui-node-form-empty"));
        }

        add.connect_clicked({
            let picker = picker.clone();
            let new_id = new_id.clone();
            let node_form = node_form.clone();
            let endpoint = endpoint.clone();
            let models = models.clone();
            let api_key_env = api_key_env.clone();
            let node_limits = node_limits.clone();
            let creating = creating.clone();
            let status = status.clone();
            let link = link.clone();
            let missing = t.text("ui-node-form-id-missing");
            move |_| {
                if new_id.text().trim().is_empty() {
                    status.set_label(&missing);
                    return;
                }
                picker.set_active(None);
                creating.set(true);
                link.set_sensitive(false);
                node_form.set_sensitive(true);
                endpoint.set_text("");
                models.set_text("");
                api_key_env.set_text("");
                for (_, entry) in &node_limits {
                    entry.set_text("");
                }
                status.set_label("");
                endpoint.grab_focus();
            }
        });
        form.append(&link);
        content.append(
            &gtk4::ScrolledWindow::builder()
                .vexpand(true)
                .child(&form)
                .build(),
        );
        let save = gtk4::Button::with_label(&t.text("common-save"));
        let saved_message = t.text("ui-node-pool-saved");
        let status = status.clone();
        let original = std::cell::RefCell::new(original);
        let duplicate = t.text("ui-node-form-id-invalid");
        save.connect_clicked(move |_| {
            let new = creating.get().then(|| new_id.text().trim().to_owned());
            let result = (|| {
                let mut next = document.borrow().clone();
                let config = forgepath_table(&mut next, &path)?;
                let pool_values = limits(&pool_limits, true)?;
                if pool_values.iter().any(|(_, value)| value.is_some())
                    || config.contains_key("pool")
                {
                    let pool = config
                        .entry("pool")
                        .or_insert(toml_edit::Item::Table(Table::new()))
                        .as_table_like_mut()
                        .ok_or("Invalid [pool]")?;
                    for (key, value) in pool_values {
                        update(pool, key, value);
                    }
                }
                let selected = picker.active_id().map(|id| id.to_string());
                if let Some(id) = new.as_ref().or(selected.as_ref()) {
                    let nodes = config
                        .entry("nodes")
                        .or_insert(toml_edit::Item::Table(Table::new()))
                        .as_table_like_mut()
                        .ok_or("Invalid [nodes]")?;
                    if new.is_some() {
                        if id.is_empty() || nodes.contains_key(id) {
                            return Err(duplicate.clone());
                        }
                        nodes.insert(id, toml_edit::Item::Table(Table::new()));
                    }
                    let node = nodes
                        .get_mut(id)
                        .and_then(toml_edit::Item::as_table_like_mut)
                        .ok_or("Invalid node table")?;
                    let address = endpoint.text();
                    let address = address.trim();
                    let url = gtk4::glib::Uri::parse(address, gtk4::glib::UriFlags::NONE)
                        .map_err(|_| "Enter a valid HTTP or HTTPS endpoint")?;
                    if !matches!(url.scheme().as_str(), "http" | "https") || url.host().is_none() {
                        return Err("Enter a valid HTTP or HTTPS endpoint".into());
                    }
                    let model_text = models.text();
                    let models: toml_edit::Array = model_text
                        .split(',')
                        .map(str::trim)
                        .filter(|model| !model.is_empty())
                        .collect();
                    if models.is_empty() {
                        return Err("Enter at least one model".into());
                    }
                    let address_key =
                        if node.contains_key("endpoint") || !node.contains_key("base_url") {
                            "endpoint"
                        } else {
                            "base_url"
                        };
                    update(node, address_key, Some(toml_edit::Value::from(address)));
                    update(node, "models", Some(toml_edit::Value::Array(models)));
                    let key = api_key_env.text();
                    let key = key.trim();
                    update(
                        node,
                        "api_key_env",
                        (!key.is_empty()).then(|| toml_edit::Value::from(key)),
                    );
                    for (key, value) in limits(&node_limits, false)? {
                        update(node, key, value);
                    }
                }
                let updated = save_document(&path, &original.borrow(), &next)?;
                *document.borrow_mut() = next;
                Ok::<String, String>(updated)
            })();
            match result {
                Ok(updated) => {
                    *original.borrow_mut() = updated;
                    if let Some(id) = new {
                        picker.append(Some(&id), &id);
                        picker.set_active_id(Some(&id));
                        new_id.set_text("");
                    }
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
    fn infers_locality_and_rpm_tags() {
        assert_eq!(
            inferred_tags("http://127.0.0.1:11434/v1", None, Some(4)),
            ["local", "slow"]
        );
        assert_eq!(
            inferred_tags("https://example.invalid/v1", None, Some(5)),
            ["fast"]
        );
        assert_eq!(
            inferred_tags("https://lan.example.invalid/v1", Some("local"), None),
            ["local"]
        );
        assert!(inferred_tags("https://example.invalid/v1", None, None).is_empty());
    }

    #[test]
    fn updates_only_node_pool_sections_in_the_selected_pyproject() {
        let directory = tempfile::tempdir().unwrap();
        let path = directory.path().join("pyproject.toml");
        let original = "# Project metadata\n[project]\nname = 'example'\n\n[tool.forgepath.agent]\nmax_planner_retries = 2\n\n[tool.forgepath.pool]\nfailure_threshold = 2\n";
        std::fs::write(&path, original).unwrap();
        let mut document = original.parse::<DocumentMut>().unwrap();
        let target = forgepath_table(&mut document, &path).unwrap();
        target["pool"]["failure_threshold"] = toml_edit::value(3);
        target["nodes"] = "[local]\nendpoint = 'http://127.0.0.1:11434/v1'\nmodels = ['example']"
            .parse::<DocumentMut>()
            .unwrap()
            .into_item();
        let result = save_document(&path, original, &document).unwrap();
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
        assert!(save_document(&path, original, &document).is_err());
        assert_eq!(std::fs::read_to_string(&path).unwrap(), result);
    }
}
