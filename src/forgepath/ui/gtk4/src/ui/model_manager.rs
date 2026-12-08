use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;
use std::cell::{Cell, RefCell};
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{
    chat_models::{self, InstalledModel},
    local_engines::{self, EngineProtocol},
    ollama_catalog::{self, CatalogModel, Purpose},
    provider_catalog, settings,
};
use crate::ui::strings::Strings;

enum Target {
    Ollama {
        host: Option<String>,
    },
    Profile {
        name: String,
        local: bool,
        base_url: String,
        saved_models: Vec<String>,
    },
    None,
}

impl Target {
    fn profile_name(&self) -> Option<&str> {
        match self {
            Self::Profile { name, .. } => Some(name),
            _ => None,
        }
    }

    async fn models(&self, timeout: u32) -> (Vec<InstalledModel>, bool) {
        let as_models =
            |names: Vec<String>| names.into_iter().map(InstalledModel::from_name).collect();
        match self {
            Self::Ollama { host } => {
                match chat_models::installed_models(host.as_deref(), timeout).await {
                    Ok(models) => (models, false),
                    Err(_) => (Vec::new(), true),
                }
            }
            Self::Profile {
                local: true,
                base_url,
                saved_models,
                ..
            } => {
                let engine = EngineProtocol::OpenAiCompatible;
                if let Ok((_, endpoint)) = local_engines::endpoint(base_url, engine) {
                    if let Ok(models) = local_engines::probe(&endpoint, engine, timeout).await {
                        return (as_models(models), false);
                    }
                }
                (as_models(saved_models.clone()), true)
            }
            Self::Profile { saved_models, .. } => (as_models(saved_models.clone()), false),
            Self::None => (Vec::new(), false),
        }
    }
}

pub fn present(
    parent: &gtk4::Window,
    s: &Strings,
    path: Option<PathBuf>,
    picker: &gtk4::MenuButton,
) {
    let settings = path
        .as_ref()
        .map(settings::load_settings)
        .unwrap_or_default();
    let (target, provider, selected) = if let Some(profile) = settings.active_profile() {
        let configured = profile
            .models
            .iter()
            .cloned()
            .chain(profile.primary_model.iter().cloned())
            .chain(profile.fallback_models.iter().cloned());
        let target = Target::Profile {
            name: profile.name.clone(),
            local: profile.local_engine,
            base_url: profile.base_url.clone(),
            saved_models: provider_catalog::merge_models(
                configured,
                profile.discovered_models.clone(),
            ),
        };
        (target, profile.name.clone(), profile.primary_model.clone())
    } else if !settings.ollama_hidden
        && (settings.ollama_host.is_some() || chat_models::ollama_is_installed())
    {
        (
            Target::Ollama {
                host: settings.ollama_host,
            },
            settings
                .ollama_display_name
                .unwrap_or_else(|| "Ollama".into()),
            settings.chat_model,
        )
    } else {
        (Target::None, s.no_model_provider.into(), None)
    };
    let can_manage = matches!(target, Target::Ollama { .. }) && chat_models::ollama_is_installed();

    let window = adw::Window::builder()
        .title(s.models)
        .default_width(740)
        .default_height(590)
        .transient_for(parent)
        .modal(true)
        .destroy_with_parent(true)
        .build();
    let toolbar = adw::ToolbarView::new();
    let header = adw::HeaderBar::new();
    header.set_title_widget(Some(&adw::WindowTitle::new(s.models, &provider)));
    toolbar.add_top_bar(&header);

    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_start(20);
    page.set_margin_end(20);
    page.set_margin_top(16);
    page.set_margin_bottom(20);
    let controls = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let search = gtk4::SearchEntry::builder()
        .placeholder_text(s.search_models)
        .hexpand(true)
        .build();
    search.update_property(&[gtk4::accessible::Property::Label(s.search_models)]);
    controls.append(&search);
    let refresh = gtk4::Button::with_label(s.refresh_models);
    refresh.set_sensitive(!matches!(target, Target::None));
    controls.append(&refresh);
    let add = gtk4::Button::with_label(s.add_model);
    add.set_visible(can_manage);
    add.add_css_class("suggested-action");
    controls.append(&add);
    page.append(&controls);

    let progress = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let spinner = gtk4::Spinner::new();
    progress.append(&spinner);
    let status = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .hexpand(true)
        .build();
    progress.append(&status);
    let stop = gtk4::Button::with_label(s.cancel);
    stop.set_visible(false);
    progress.append(&stop);
    page.append(&progress);

    let installed = !matches!(target, Target::Profile { local: false, .. });
    let group = adw::PreferencesGroup::builder()
        .title(if installed {
            s.installed_models
        } else {
            s.available_models
        })
        .build();
    let list = model_list(&search, s.no_matching_models);
    group.add(&list);
    if installed {
        let toggle = gtk4::ToggleButton::with_label(s.hide_models);
        toggle.set_active(true);
        toggle.set_valign(gtk4::Align::Center);
        group.set_header_suffix(Some(&toggle));
        let list = list.downgrade();
        let show = s.show_models;
        let hide = s.hide_models;
        toggle.connect_toggled(move |toggle| {
            let open = toggle.is_active();
            toggle.set_label(if open { hide } else { show });
            if let Some(list) = list.upgrade() {
                list.set_visible(open);
            }
        });
    }
    let lists = gtk4::Box::new(gtk4::Orientation::Vertical, 24);
    lists.append(&group);
    let available_list = matches!(target, Target::Ollama { .. }).then(|| {
        let available = adw::PreferencesGroup::builder()
            .title(s.available_models)
            .build();
        let list = model_list(&search, s.no_matching_models);
        available.add(&list);
        lists.append(&available);
        list
    });
    let catalog = if available_list.is_some() {
        ollama_catalog::bundled()
    } else {
        Vec::new()
    };
    page.append(
        &gtk4::ScrolledWindow::builder()
            .vexpand(true)
            .hscrollbar_policy(gtk4::PolicyType::Never)
            .child(&lists)
            .build(),
    );
    toolbar.set_content(Some(&page));
    window.set_content(Some(&toolbar));

    let view = Rc::new(ModelsView {
        target,
        path,
        selected: RefCell::new(selected),
        strings: s.clone(),
        list,
        available_list,
        catalog,
        models: RefCell::new(Vec::new()),
        status,
        spinner,
        stop,
        refresh: refresh.downgrade(),
        add: add.downgrade(),
        window: window.downgrade(),
        picker: picker.downgrade(),
        process: RefCell::new(None),
        cancelled: Cell::new(false),
        busy: Cell::new(false),
        can_manage,
        timeout: settings.local_probe_timeout_seconds.max(1),
    });
    let current = view.clone();
    refresh.connect_clicked(move |_| current.reload());
    let current = view.clone();
    add.connect_clicked(move |_| current.model_dialog(None));
    let current = Rc::downgrade(&view);
    view.stop.connect_clicked(move |button| {
        if let Some(current) = current.upgrade() {
            if let Some(process) = current.process.borrow().as_ref() {
                current.cancelled.set(true);
                process.force_exit();
                button.set_sensitive(false);
            }
        }
    });
    let current = Rc::downgrade(&view);
    window.connect_close_request(move |_| {
        if current
            .upgrade()
            .is_some_and(|view| view.process.borrow().is_some())
        {
            gtk4::glib::Propagation::Stop
        } else {
            gtk4::glib::Propagation::Proceed
        }
    });

    view.render_catalog();
    window.present();
    view.reload();
}

fn model_list(search: &gtk4::SearchEntry, empty: &str) -> gtk4::ListBox {
    let list = gtk4::ListBox::builder()
        .selection_mode(gtk4::SelectionMode::None)
        .css_classes(["boxed-list"])
        .build();
    list.set_placeholder(Some(
        &gtk4::Label::builder()
            .label(empty)
            .margin_top(12)
            .margin_bottom(12)
            .build(),
    ));
    let search_ref = search.downgrade();
    list.set_filter_func(move |row| {
        let query = search_ref
            .upgrade()
            .map(|search| search.text())
            .unwrap_or_default();
        row.widget_name()
            .to_lowercase()
            .contains(&query.trim().to_lowercase())
    });
    let list_ref = list.downgrade();
    search.connect_search_changed(move |_| {
        if let Some(list) = list_ref.upgrade() {
            list.invalidate_filter();
        }
    });
    list
}

struct ModelsView {
    target: Target,
    path: Option<PathBuf>,
    selected: RefCell<Option<String>>,
    strings: Strings,
    list: gtk4::ListBox,
    available_list: Option<gtk4::ListBox>,
    catalog: Vec<CatalogModel>,
    models: RefCell<Vec<InstalledModel>>,
    status: gtk4::Label,
    spinner: gtk4::Spinner,
    stop: gtk4::Button,
    refresh: gtk4::glib::WeakRef<gtk4::Button>,
    add: gtk4::glib::WeakRef<gtk4::Button>,
    window: gtk4::glib::WeakRef<adw::Window>,
    picker: gtk4::glib::WeakRef<gtk4::MenuButton>,
    process: RefCell<Option<gtk4::gio::Subprocess>>,
    cancelled: Cell<bool>,
    busy: Cell<bool>,
    can_manage: bool,
    timeout: u32,
}

impl ModelsView {
    fn set_busy(&self, busy: bool) {
        self.busy.set(busy);
        self.spinner.set_spinning(busy);
        self.list.set_sensitive(!busy);
        if let Some(list) = &self.available_list {
            list.set_sensitive(!busy);
        }
        if let Some(refresh) = self.refresh.upgrade() {
            refresh.set_sensitive(!busy && !matches!(self.target, Target::None));
        }
        if let Some(add) = self.add.upgrade() {
            add.set_sensitive(!busy);
        }
    }

    fn reload(self: &Rc<Self>) {
        if self.busy.get() || matches!(self.target, Target::None) {
            return;
        }
        self.set_busy(true);
        self.status.set_label(self.strings.loading_models);
        let view = self.clone();
        gtk4::glib::MainContext::default().spawn_local(async move {
            let (models, failed) = view.target.models(view.timeout).await;
            view.set_busy(false);
            if !models.is_empty() || !failed {
                *view.models.borrow_mut() = models;
                view.render_rows();
                view.render_catalog();
            }
            view.status
                .set_label(if failed && !view.models.borrow().is_empty() {
                    view.strings.using_saved_models
                } else if failed {
                    view.strings.model_load_failed
                } else if view.models.borrow().is_empty() {
                    view.strings.no_installed_models
                } else {
                    ""
                });
        });
    }

    fn render_catalog(self: &Rc<Self>) {
        let Some(list) = &self.available_list else {
            return;
        };
        while let Some(row) = list.row_at_index(0) {
            list.remove(&row);
        }
        let installed = self.models.borrow();
        for model in self
            .catalog
            .iter()
            .filter(|model| !model.is_installed(&installed))
        {
            let purpose = match model.purpose {
                Purpose::Coding => self.strings.catalog_coding,
                Purpose::Chat => self.strings.catalog_chat,
                Purpose::Images => self.strings.catalog_images,
            };
            let row = adw::ActionRow::builder()
                .title(&model.title)
                .subtitle(format!("{purpose} · {}", model.size))
                .use_markup(false)
                .build();
            row.set_widget_name(&format!("{} {} {purpose}", model.title, model.id));
            if self.can_manage {
                let download = gtk4::Button::with_label(self.strings.download_model);
                download.set_valign(gtk4::Align::Center);
                download.set_tooltip_text(Some(&model.id));
                let view = Rc::downgrade(self);
                let name = model.id.clone();
                download.connect_clicked(move |_| {
                    if let Some(view) = view.upgrade() {
                        view.change_model(name.clone(), false);
                    }
                });
                row.add_suffix(&download);
            }
            list.append(&row);
        }
    }

    fn render_rows(self: &Rc<Self>) {
        while let Some(row) = self.list.row_at_index(0) {
            self.list.remove(&row);
        }
        for model in self.models.borrow().iter() {
            let (title, tag) = if matches!(self.target, Target::Profile { local: false, .. }) {
                (model.name.as_str(), None)
            } else {
                chat_models::split_tag(&model.name)
            };
            let row = adw::ActionRow::builder()
                .title(title)
                .title_lines(1)
                .use_markup(false)
                .build();
            row.set_widget_name(&model.name);
            if let Some(tag) = tag {
                let badge = gtk4::Label::builder()
                    .label(tag)
                    .valign(gtk4::Align::Center)
                    .ellipsize(gtk4::pango::EllipsizeMode::End)
                    .max_width_chars(24)
                    .css_classes(["caption", "dim-label"])
                    .tooltip_text(format!("{}: {tag}", self.strings.model_tag))
                    .build();
                row.add_suffix(&badge);
            }
            if let Some(size) = &model.size {
                row.set_subtitle(size);
            }
            if model.supports_chat == Some(false) {
                row.set_subtitle(&match &model.size {
                    Some(size) => format!("{size} · {}", self.strings.non_chat_model),
                    None => self.strings.non_chat_model.into(),
                });
            } else {
                let active = self.selected.borrow().as_deref() == Some(&model.name);
                let use_model = gtk4::Button::with_label(if active {
                    self.strings.active_model
                } else {
                    self.strings.use_model
                });
                use_model.set_valign(gtk4::Align::Center);
                use_model.set_sensitive(!active);
                let view = Rc::downgrade(self);
                let name = model.name.clone();
                use_model.connect_clicked(move |_| {
                    if let Some(view) = view.upgrade() {
                        view.select(Some(name.clone()));
                    }
                });
                row.add_suffix(&use_model);
            }
            if self.can_manage {
                let remove = gtk4::Button::builder()
                    .icon_name("user-trash-symbolic")
                    .tooltip_text(self.strings.remove_model)
                    .valign(gtk4::Align::Center)
                    .css_classes(["flat"])
                    .build();
                remove.update_property(&[gtk4::accessible::Property::Label(
                    self.strings.remove_model,
                )]);
                let view = Rc::downgrade(self);
                let name = model.name.clone();
                remove.connect_clicked(move |_| {
                    if let Some(view) = view.upgrade() {
                        view.model_dialog(Some(&name));
                    }
                });
                row.add_suffix(&remove);
            }
            self.list.append(&row);
        }
    }

    fn select(self: &Rc<Self>, model: Option<String>) {
        if let Some(path) = &self.path {
            if settings::select_chat_model(path, self.target.profile_name(), model.clone()).is_err()
            {
                self.status.set_label(self.strings.model_save_failed);
                return;
            }
        }
        if let Some(picker) = self.picker.upgrade() {
            picker.set_label(model.as_deref().unwrap_or(self.strings.select_model));
        }
        *self.selected.borrow_mut() = model;
        let view = self.clone();
        gtk4::glib::idle_add_local_once(move || view.render_rows());
    }

    fn model_dialog(self: &Rc<Self>, remove: Option<&str>) {
        let Some(window) = self.window.upgrade() else {
            return;
        };
        let removing = remove.is_some();
        let title = if removing {
            self.strings.remove_model
        } else {
            self.strings.add_model
        };
        let dialog = gtk4::Dialog::builder()
            .title(title)
            .transient_for(&window)
            .modal(true)
            .default_width(400)
            .build();
        dialog.add_button(self.strings.cancel, gtk4::ResponseType::Cancel);
        dialog.add_button(
            if removing {
                self.strings.remove_model
            } else {
                self.strings.download_model
            },
            gtk4::ResponseType::Accept,
        );
        dialog.set_default_response(if removing {
            gtk4::ResponseType::Cancel
        } else {
            gtk4::ResponseType::Accept
        });
        if let Some(button) = dialog.widget_for_response(gtk4::ResponseType::Accept) {
            button.add_css_class(if removing {
                "destructive-action"
            } else {
                "suggested-action"
            });
        }
        let area = dialog.content_area();
        area.set_spacing(12);
        area.set_margin_start(14);
        area.set_margin_end(14);
        area.set_margin_top(14);
        area.set_margin_bottom(14);
        let entry = if let Some(name) = remove {
            area.append(
                &gtk4::Label::builder()
                    .label(self.strings.remove_model_prompt)
                    .xalign(0.0)
                    .wrap(true)
                    .build(),
            );
            area.append(
                &gtk4::Label::builder()
                    .label(name)
                    .xalign(0.0)
                    .wrap(true)
                    .build(),
            );
            None
        } else {
            let entry = gtk4::Entry::builder()
                .placeholder_text(self.strings.model_id)
                .activates_default(true)
                .build();
            entry.update_property(&[gtk4::accessible::Property::Label(self.strings.model_id)]);
            area.append(&entry);
            area.append(&gtk4::LinkButton::with_label(
                "https://ollama.com/library",
                self.strings.ollama_model_library,
            ));
            dialog.set_response_sensitive(gtk4::ResponseType::Accept, false);
            let target = dialog.downgrade();
            entry.connect_changed(move |entry| {
                if let Some(dialog) = target.upgrade() {
                    let id = entry.text();
                    let id = id.trim();
                    dialog.set_response_sensitive(
                        gtk4::ResponseType::Accept,
                        !id.is_empty() && !id.chars().any(char::is_whitespace),
                    );
                }
            });
            Some(entry)
        };
        let view = Rc::downgrade(self);
        let remove = remove.map(str::to_owned);
        dialog.connect_response(move |dialog, response| {
            if response == gtk4::ResponseType::Accept {
                if let Some(view) = view.upgrade() {
                    let model = remove
                        .clone()
                        .or_else(|| entry.as_ref().map(|entry| entry.text().trim().to_owned()));
                    if let Some(model) = model.filter(|id| !id.is_empty()) {
                        view.change_model(model, removing);
                    }
                }
            }
            dialog.close();
        });
        dialog.present();
    }

    fn change_model(self: &Rc<Self>, name: String, remove: bool) {
        let Target::Ollama { host } = &self.target else {
            return;
        };
        if self.busy.get() {
            return;
        }
        let Ok(process) = chat_models::change_ollama_model(&name, remove, host.as_deref()) else {
            self.status.set_label(self.strings.model_operation_failed);
            return;
        };

        *self.process.borrow_mut() = Some(process.clone());
        self.set_busy(true);
        self.cancelled.set(false);
        self.stop.set_sensitive(true);
        self.stop.set_visible(!remove);
        let action = if remove {
            self.strings.removing_model
        } else {
            self.strings.downloading_model
        };
        self.status.set_label(&format!("{action} {name}"));
        let view = self.clone();
        gtk4::glib::MainContext::default().spawn_local(async move {
            let success = process.wait_check_future().await.is_ok();
            view.process.borrow_mut().take();
            view.set_busy(false);
            view.stop.set_visible(false);
            if success {
                if remove && view.selected.borrow().as_deref() == Some(&name) {
                    view.select(None);
                }
                view.reload();
            } else if view.cancelled.get() {
                view.status.set_label(view.strings.cancelled);
            } else {
                view.status.set_label(view.strings.model_operation_failed);
            }
        });
    }
}
