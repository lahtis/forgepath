use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;
use std::cell::{Cell, RefCell};
use std::path::PathBuf;
use std::rc::Rc;

use crate::services::{
    chat_models::{self, InstalledModel},
    local_engines::{self, EngineProtocol},
    model_download,
    model_hardware,
    ollama_catalog::{self, CatalogModel, Purpose},
    provider_catalog, settings,
};
use crate::ui::provider_form;
use crate::i18n::Lang;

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
    lang: Lang,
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
        (Target::None, crate::i18n::I18n::new(lang).text("models-no-model-provider"), None)
    };
    let can_manage = matches!(target, Target::Ollama { .. }) && chat_models::ollama_is_installed();
    let catalog_source = match &target {
        Target::Ollama { .. } => Some(ollama_catalog::CatalogSource::OllamaLibrary),
        Target::Profile { local: true, base_url, .. } => {
            let b = base_url.to_lowercase();
            if b.contains(":11434") || b.ends_with("/api") || b.contains("/api/") {
                Some(ollama_catalog::CatalogSource::OllamaLibrary)
            } else {
                Some(ollama_catalog::CatalogSource::HuggingFaceGguf)
            }
        }
        _ => None,
    };

    let window = adw::Window::builder()
        .title(crate::i18n::t(lang, "models-models"))
        .default_width(740)
        .default_height(590)
        .transient_for(parent)
        .modal(true)
        .destroy_with_parent(true)
        .build();
    let toolbar = adw::ToolbarView::new();
    let header = adw::HeaderBar::new();
    header.set_title_widget(Some(&adw::WindowTitle::new(&crate::i18n::t(lang, "models-models"), &provider)));
    toolbar.add_top_bar(&header);

    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_start(20);
    page.set_margin_end(20);
    page.set_margin_top(16);
    page.set_margin_bottom(20);
    let controls = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let t = crate::i18n::I18n::new(lang);
    let search = gtk4::SearchEntry::builder()
        .placeholder_text(&t.text("models-search-models"))
        .hexpand(true)
        .build();
    search.update_property(&[gtk4::accessible::Property::Label(&t.text("models-search-models"))]);
    search.set_tooltip_text(Some(&t.text("common-search-hint")));
    controls.append(&search);
    let refresh = gtk4::Button::with_label(&t.text("models-refresh-models"));
    refresh.set_tooltip_text(Some(&t.text("common-refresh-hint")));
    refresh.update_property(&[gtk4::accessible::Property::Label(&t.text("models-refresh-models"))]);
    refresh.update_property(&[gtk4::accessible::Property::Description(&t.text("common-refresh-hint"))]);
    refresh.set_sensitive(!matches!(target, Target::None));
    controls.append(&refresh);
    let add = gtk4::Button::with_label(&t.text("models-add-model"));
    add.set_tooltip_text(Some(&t.text("common-add-hint")));
    add.update_property(&[gtk4::accessible::Property::Label(&t.text("models-add-model"))]);
    add.update_property(&[gtk4::accessible::Property::Description(&t.text("common-add-hint"))]);
    add.set_visible(can_manage);
    add.add_css_class("suggested-action");
    controls.append(&add);
    page.append(&controls);

    let download_bar = gtk4::ProgressBar::builder()
        .hexpand(true)
        .show_text(true)
        .build();
    download_bar.set_visible(false);
    download_bar.set_ellipsize(gtk4::pango::EllipsizeMode::End);
    download_bar.update_property(&[gtk4::accessible::Property::Label(
        &t.text("models-download-progress"),
    )]);
    download_bar.update_property(&[gtk4::accessible::Property::Description(
        &t.text("models-download-progress"),
    )]);
    page.append(&download_bar);

    let progress = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let spinner = gtk4::Spinner::new();
    progress.append(&spinner);
    let status = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .wrap_mode(gtk4::pango::WrapMode::WordChar)
        .hexpand(true)
        .max_width_chars(48)
        .ellipsize(gtk4::pango::EllipsizeMode::End)
        .lines(2)
        .build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    progress.append(&status);
    let stop = gtk4::Button::with_label(&t.text("common-cancel"));
    stop.set_tooltip_text(Some(&t.text("common-cancel-hint")));
    stop.update_property(&[gtk4::accessible::Property::Label(&t.text("common-cancel"))]);
    stop.update_property(&[gtk4::accessible::Property::Description(&t.text("common-cancel-hint"))]);
    stop.set_visible(false);
    progress.append(&stop);
    page.append(&progress);

    let installed = !matches!(target, Target::Profile { local: false, .. });
    let list = model_list(&search, &t.text("models-no-matching-models"));
    let lists = gtk4::Box::new(gtk4::Orientation::Vertical, 24);
    if installed {
        let section = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
        section.append(&installed_heading(&t.text("models-installed-models"), &list));
        section.append(&list);
        lists.append(&section);
    } else {
        let group = adw::PreferencesGroup::builder()
            .title(&t.text("models-available-models"))
            .build();
        group.add(&list);
        lists.append(&group);
    }
    let available_list = catalog_source.map(|_| {
        let available = adw::PreferencesGroup::builder()
            .title(&t.text("models-available-models"))
            .build();
        let list = model_list(&search, &t.text("models-no-matching-models"));
        available.add(&list);
        lists.append(&available);
        list
    });
    let catalog = catalog_source.map(ollama_catalog::load_for).unwrap_or_default();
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
        lang,
        i18n: crate::i18n::I18n::new(lang),
        list,
        available_list,
        catalog: RefCell::new(catalog),
        catalog_source,
        models: RefCell::new(Vec::new()),
        status,
        download_bar,
        spinner,
        stop,
        refresh: refresh.downgrade(),
        add: add.downgrade(),
        window: window.downgrade(),
        picker: picker.downgrade(),
        process: RefCell::new(None),
        pull_cancel: RefCell::new(None),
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
            if let Some(flag) = current.pull_cancel.borrow().as_ref() {
                current.cancelled.set(true);
                flag.store(true, std::sync::atomic::Ordering::Relaxed);
                button.set_sensitive(false);
            } else if let Some(process) = current.process.borrow().as_ref() {
                current.cancelled.set(true);
                process.force_exit();
                button.set_sensitive(false);
            }
        }
    });
    let current = Rc::downgrade(&view);
    window.connect_close_request(move |_| {
        if current.upgrade().is_some_and(|view| {
            view.process.borrow().is_some() || view.pull_cancel.borrow().is_some()
        }) {
            gtk4::glib::Propagation::Stop
        } else {
            gtk4::glib::Propagation::Proceed
        }
    });

    view.render_catalog();
    window.present();
    view.reload();
}

fn recommendation_for_gpus(
    gpus: &[crate::services::model_hardware::GraphicsCard],
    i18n: &crate::i18n::I18n,
) -> String {
    let max_total_mib = gpus.iter().filter_map(|g| g.memory_total).max();
    match max_total_mib {
        Some(mib) if mib >= 24 * 1024 => i18n.text("models-recommendation-24gb"),
        Some(mib) if mib >= 12 * 1024 => i18n.text("models-recommendation-12gb"),
        Some(mib) if mib >= 8 * 1024 => i18n.text("models-recommendation-8gb"),
        Some(mib) if mib >= 4 * 1024 => i18n.text("models-recommendation-4gb"),
        Some(_) => i18n.text("models-recommendation-low"),
        None => i18n.text("models-recommendation-unknown"),
    }
}

fn installed_heading(title: &str, list: &gtk4::ListBox) -> gtk4::Button {
    let heading = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    heading.append(
        &gtk4::Label::builder()
            .label(title)
            .xalign(0.0)
            .hexpand(true)
            .css_classes(["heading"])
            .build(),
    );
    let arrow = gtk4::Image::from_icon_name("pan-down-symbolic");
    heading.append(&arrow);
    let button = gtk4::Button::builder()
        .child(&heading)
        .css_classes(["flat"])
        .build();
    button.update_property(&[gtk4::accessible::Property::Label(title)]);
    button.update_state(&[gtk4::accessible::State::Expanded(Some(true))]);
    let list = list.downgrade();
    button.connect_clicked(move |button| {
        if let Some(list) = list.upgrade() {
            let open = !list.is_visible();
            list.set_visible(open);
            arrow.set_icon_name(Some(if open {
                "pan-down-symbolic"
            } else {
                "pan-end-symbolic"
            }));
            button.update_state(&[gtk4::accessible::State::Expanded(Some(open))]);
        }
    });
    button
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
    lang: Lang,
    i18n: crate::i18n::I18n,
    list: gtk4::ListBox,
    available_list: Option<gtk4::ListBox>,
    catalog: RefCell<Vec<CatalogModel>>,
    catalog_source: Option<ollama_catalog::CatalogSource>,
    models: RefCell<Vec<InstalledModel>>,
    status: gtk4::Label,
    download_bar: gtk4::ProgressBar,
    spinner: gtk4::Spinner,
    stop: gtk4::Button,
    refresh: gtk4::glib::WeakRef<gtk4::Button>,
    add: gtk4::glib::WeakRef<gtk4::Button>,
    window: gtk4::glib::WeakRef<adw::Window>,
    picker: gtk4::glib::WeakRef<gtk4::MenuButton>,
    process: RefCell<Option<gtk4::gio::Subprocess>>,
    pull_cancel: RefCell<Option<std::sync::Arc<std::sync::atomic::AtomicBool>>>,
    cancelled: Cell<bool>,
    busy: Cell<bool>,
    can_manage: bool,
    timeout: u32,
}

impl ModelsView {
    fn t(&self, key: &str) -> String { self.i18n.text(key) }
    fn tf(&self, key: &str, args: &[(&str, &str)]) -> String { self.i18n.format(key, args) }

    fn engine_kind(&self) -> model_download::EngineKind {
        match &self.target {
            Target::Ollama { .. } => model_download::EngineKind::Ollama,
            Target::Profile { local, base_url, .. } => model_download::EngineKind::from_profile(*local, base_url),
            Target::None => model_download::EngineKind::GenericOpenAi,
        }
    }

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
        // Reload catalog from cache so external updates are visible.
        if let Some(source) = self.catalog_source {
            let refreshed_catalog = ollama_catalog::load_for(source);
            if !refreshed_catalog.is_empty() {
                *self.catalog.borrow_mut() = refreshed_catalog;
            }
        }
        self.set_busy(true);
        self.status.set_label(&self.t("models-loading-models"));
        let view = self.clone();
        let source = view.catalog_source;
        gtk4::glib::MainContext::default().spawn_local(async move {
            let (models, failed) = view.target.models(view.timeout).await;
            let remote = if let Some(source) = source {
                Some(ollama_catalog::refresh_remote(source).await)
            } else {
                None
            };
            view.set_busy(false);
            if failed {
                // Avoid hiding downloadable catalog entries behind stale install state.
                view.models.borrow_mut().clear();
            } else {
                *view.models.borrow_mut() = models;
            }
            let mut catalog_note = None;
            if let Some(result) = remote {
                match result {
                    Ok(models) if !models.is_empty() => {
                        *view.catalog.borrow_mut() = models;
                    }
                    Ok(_) => {}
                    Err(_) => {
                        // Keep cached/bundled catalog on network errors.
                        catalog_note = Some(crate::i18n::t(view.lang, "models-using-saved-models"));
                    }
                }
            }
            // Always re-render so catalog availability reflects current installed list.
            view.render_rows();
            view.render_catalog();
            let failed_label = crate::i18n::t(view.lang, "models-model-load-failed");
            let note_label = catalog_note.unwrap_or_default();
            view.status.set_label(if failed {
                &failed_label
            } else if !note_label.is_empty() {
                &note_label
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
        let catalog = self.catalog.borrow();
        for model in catalog
            .iter()
            .filter(|model| !model.is_installed(&installed))
        {
            let purpose = purpose_label(&self.i18n, model.purpose);
            let row = adw::ActionRow::builder()
                .title(&model.title)
                .subtitle(format!("{purpose} · {}", model.size))
                .use_markup(false)
                .build();
            row.set_widget_name(&format!("{} {} {purpose}", model.title, model.id));
            let can_download = match self.engine_kind() {
                model_download::EngineKind::Ollama => chat_models::ollama_is_installed(),
                // HF catalog entries are repo IDs; direct download needs repo::file or URL.
                model_download::EngineKind::LlamaCpp => model.id.contains("::") || model.id.starts_with("http://") || model.id.starts_with("https://"),
                model_download::EngineKind::LocalAI => model.id.contains('/'),
                _ => false,
            };
            if can_download {
                let t = crate::i18n::I18n::new(self.lang);
                let download = gtk4::Button::with_label(&self.t("models-download-model"));
                download.set_valign(gtk4::Align::Center);
                download.set_tooltip_text(Some(&format!("{} — {}", t.text("models-download-hint"), model.id)));
                download.update_property(&[gtk4::accessible::Property::Label(&self.t("models-download-model"))]);
                download.update_property(&[gtk4::accessible::Property::Description(&t.text("models-download-hint"))]);
                let view = Rc::downgrade(self);
                let name = model.id.clone();
                download.connect_clicked(move |_| {
                    if let Some(view) = view.upgrade() {
                        view.change_model(name.clone(), false);
                    }
                });
                row.add_suffix(&download);
            }
            row.add_suffix(&self.details_button(InstalledModel::from_name(model.id.clone())));
            list.append(&row);
        }
    }

    fn render_rows(self: &Rc<Self>) {
        while let Some(row) = self.list.row_at_index(0) {
            self.list.remove(&row);
        }
        let selected = self.selected.borrow().clone();
        let mut models: Vec<InstalledModel> = self.models.borrow().iter().cloned().collect();
        // Keep the active model at the top of the installed list for quick confirmation.
        models.sort_by(|a, b| {
            let a_active = selected.as_deref() == Some(&a.name);
            let b_active = selected.as_deref() == Some(&b.name);
            b_active.cmp(&a_active).then_with(|| a.name.cmp(&b.name))
        });
        for model in &models {
            let row = adw::ActionRow::builder()
                .title(&model.name)
                .title_lines(1)
                .use_markup(false)
                .build();
            row.set_widget_name(&model.name);
            let purpose = if model.supports_chat == Some(false) {
                self.t("models-non-chat-model")
            } else if let Some(known) = self
                .catalog
                .borrow()
                .iter()
                .find(|candidate| candidate.matches(model))
            {
                purpose_label(&self.i18n, known.purpose)
            } else if model.supports_images {
                self.t("models-catalog-images")
            } else if model.supports_chat == Some(true) {
                self.t("models-catalog-chat")
            } else {
                self.t("models-catalog-unknown")
            };
            let active = selected.as_deref() == Some(&model.name);
            let state = if active {
                self.t("models-active-badge")
            } else {
                self.t("models-installed-badge")
            };
            row.set_subtitle(&match &model.size {
                Some(size) => format!("{purpose} · {size} · {state}"),
                None => format!("{purpose} · {state}"),
            });
            if active {
                let badge = gtk4::Label::builder()
                    .label(&self.t("models-active-badge"))
                    .valign(gtk4::Align::Center)
                    .css_classes(["dim-label"])
                    .build();
                row.add_suffix(&badge);
            }
            if model.supports_chat != Some(false) {
                let use_model = gtk4::Button::with_label(&if active {
                    self.t("models-active-model")
                } else {
                    self.t("models-use-model")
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
            if self.catalog_source.is_some() || !self.catalog.borrow().is_empty() {
                row.add_suffix(&self.details_button(model.clone()));
            }
            if self.can_manage {
                let menu = gtk4::gio::Menu::new();
                menu.append(Some(self.t("models-remove-model").as_str()), Some("model.remove"));
                let options = gtk4::MenuButton::builder()
                    .icon_name("view-more-symbolic")
                    .tooltip_text(&self.t("models-model-options"))
                    .valign(gtk4::Align::Center)
                    .css_classes(["flat"])
                    .menu_model(&menu)
                    .build();
                options.update_property(&[gtk4::accessible::Property::Label(
                    &self.t("models-model-options"),
                )]);
                options.update_property(&[gtk4::accessible::Property::Description(
                    &self.t("models-model-options"),
                )]);

                let view = Rc::downgrade(self);
                let name = model.name.clone();
                let remove = gtk4::gio::SimpleAction::new("remove", None);
                remove.connect_activate(move |_, _| {
                    if let Some(view) = view.upgrade() {
                        view.model_dialog(Some(&name));
                    }
                });
                let actions = gtk4::gio::SimpleActionGroup::new();
                actions.add_action(&remove);
                options.insert_action_group("model", Some(&actions));
                row.add_suffix(&options);
            }
            self.list.append(&row);
        }
    }

    fn details_button(self: &Rc<Self>, model: InstalledModel) -> gtk4::Button {
        let label = self.t("models-model-variants-and-gpu");
        let button = gtk4::Button::builder()
            .icon_name("dialog-information-symbolic")
            .valign(gtk4::Align::Center)
            .tooltip_text(&label)
            .css_classes(["flat"])
            .build();
        button.update_property(&[gtk4::accessible::Property::Label(&label)]);
        button.update_property(&[gtk4::accessible::Property::Description(&label)]);
        let view = Rc::downgrade(self);
        button.connect_clicked(move |_| {
            if let Some(view) = view.upgrade() {
                view.show_details(&model);
            }
        });
        button
    }

    fn show_details(self: &Rc<Self>, model: &InstalledModel) {
        let Some(parent) = self.window.upgrade() else {
            return;
        };
        let (window, page) = provider_form::window(
            parent.upcast_ref(),
            &self.t("models-model-variants-and-gpu"),
            &model.name,
            660,
        );
        let t = crate::i18n::I18n::new(self.lang);
        let catalog = self.catalog.borrow().clone();
        let variants = ollama_catalog::variants(&catalog, model);
        if variants.smaller.is_empty() && variants.larger.is_empty() && variants.other.is_empty() {
            let group = provider_form::group(&page, &self.t("models-related-model-variants"));
            group.add(
                &adw::ActionRow::builder()
                    .title(&self.t("models-no-related-models"))
                    .build(),
            );
        } else {
            for (title, models) in [
                (self.t("models-smaller-model-variants"), variants.smaller),
                (self.t("models-larger-model-variants"), variants.larger),
                (self.t("models-related-model-variants"), variants.other),
            ] {
                if models.is_empty() {
                    continue;
                }
                let group = provider_form::group(&page, &title);
                for candidate in models {
                    let installed = candidate.is_installed(&self.models.borrow());
                    let active = self.selected.borrow().as_deref() == Some(&candidate.id);
                    let status_text = if active {
                        self.t("models-active-badge")
                    } else if installed {
                        self.t("models-installed-badge")
                    } else {
                        self.t("models-not-installed")
                    };
                    let row = adw::ActionRow::builder()
                        .title(&candidate.title)
                        .subtitle(format!("{} · {} · {}", candidate.id, candidate.size, status_text))
                        .use_markup(false)
                        .build();
                    if installed {
                        let badge = gtk4::Label::builder()
                            .label(&status_text)
                            .valign(gtk4::Align::Center)
                            .css_classes(["dim-label"])
                            .build();
                        row.add_suffix(&badge);
                    } else if self.can_manage {
                        let download = gtk4::Button::with_label(&self.t("models-download-model"));
                        download.set_valign(gtk4::Align::Center);
                        let hint = format!("{} — {}", self.t("models-download-hint"), candidate.id);
                        download.set_tooltip_text(Some(&hint));
                        download.update_property(&[gtk4::accessible::Property::Label(&self.t("models-download-model"))]);
                        download.update_property(&[gtk4::accessible::Property::Description(&hint)]);
                        let view = Rc::downgrade(self);
                        let dialog = window.downgrade();
                        let name = candidate.id.clone();
                        download.connect_clicked(move |_| {
                            let name = name.clone();
                            let dialog = dialog.clone();
                            let view = view.clone();
                            gtk4::glib::idle_add_local_once(move || {
                                if let Some(dialog) = dialog.upgrade() {
                                    dialog.close();
                                }
                                if let Some(view) = view.upgrade() {
                                    view.change_model(name, false);
                                }
                            });
                        });
                        row.add_suffix(&download);
                    } else {
                        let badge = gtk4::Label::builder()
                            .label(&status_text)
                            .valign(gtk4::Align::Center)
                            .css_classes(["dim-label"])
                            .build();
                        row.add_suffix(&badge);
                    }
                    group.add(&row);
                }
            }
        }

        let hardware = provider_form::group(&page, &self.t("providers-gpu-group"));
        let placement = adw::ActionRow::builder()
            .title(&self.t("models-model-placement"))
            .subtitle(&self.t("providers-reading-gpu-info"))
            .build();
        hardware.add(&placement);
        let rec_row = adw::ActionRow::builder()
            .title(&t.text("models-recommendation"))
            .subtitle(&t.text("models-recommendation-unknown"))
            .build();
        hardware.add(&rec_row);
        let cards = adw::PreferencesGroup::builder()
            .title(&self.t("models-local-gpu-group"))
            .build();
        page.append(&cards);
        let card_status = adw::ActionRow::builder()
            .title(&self.t("providers-reading-gpu-info"))
            .build();
        cards.add(&card_status);

        let placement = placement.downgrade();
        let card_status = card_status.downgrade();
        let cards = cards.downgrade();
        let rec_row = rec_row.downgrade();
        let model = model.clone();
        let host = match &self.target {
            Target::Ollama { host } => host.clone(),
            _ => None,
        };
        let i18n = crate::i18n::I18n::new(self.lang);
        gtk4::glib::MainContext::default().spawn_local(async move {
            let (where_running, gpus) = tokio::join!(
                chat_models::model_placement(&model, host.as_deref()),
                model_hardware::graphics_cards(),
            );
            if let Some(placement) = placement.upgrade() {
                match where_running {
                    Ok(Some(processor)) => placement.set_subtitle(&processor),
                    Ok(None) => placement.set_subtitle(&i18n.text("models-model-not-loaded")),
                    Err(_) => placement.set_subtitle(&i18n.text("models-model-placement-unavailable")),
                }
            }
            let recommendation = recommendation_for_gpus(&gpus, &i18n);
            if let Some(rec_row) = rec_row.upgrade() {
                rec_row.set_subtitle(&recommendation);
            }
            if let (Some(cards), Some(status)) = (cards.upgrade(), card_status.upgrade()) {
                if gpus.is_empty() {
                    status.set_title(&i18n.text("models-local-gpu-unavailable"));
                    return;
                }
                cards.remove(&status);
                for gpu in gpus {
                    let used = gpu
                        .memory_used
                        .map(|size| format!("{size} MiB"))
                        .unwrap_or_else(|| i18n.text("providers-gpu-value-unavailable"));
                    let total = gpu
                        .memory_total
                        .map(|size| format!("{size} MiB"))
                        .unwrap_or_else(|| i18n.text("providers-gpu-value-unavailable"));
                    let driver = if gpu.driver.trim().is_empty() {
                        i18n.text("providers-gpu-value-unavailable")
                    } else {
                        gpu.driver.clone()
                    };
                    cards.add(
                        &adw::ActionRow::builder()
                            .title(&gpu.name)
                            .subtitle(format!(
                                "{} {} · {} {used} / {total}",
                                i18n.text("providers-gpu-driver"), driver, i18n.text("providers-gpu-memory")
                            ))
                            .use_markup(false)
                            .build(),
                    );
                }
            }
        });
        window.present();
    }

    fn select(self: &Rc<Self>, model: Option<String>) {
        if let Some(path) = &self.path {
            if settings::select_chat_model(path, self.target.profile_name(), model.clone()).is_err()
            {
                self.status.set_label(&self.t("models-model-save-failed"));
                return;
            }
        }
        if let Some(picker) = self.picker.upgrade() {
            picker.set_label(model.as_deref().unwrap_or(&self.t("providers-select-model")));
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
            self.t("models-remove-model")
        } else {
            self.t("models-add-model")
        };
        let t = crate::i18n::I18n::new(self.lang);
        let dialog = gtk4::Dialog::builder()
            .title(title)
            .transient_for(&window)
            .modal(true)
            .default_width(400)
            .build();
        dialog.add_button(&t.text("common-cancel"), gtk4::ResponseType::Cancel);
        dialog.add_button(
            &if removing {
                self.t("models-remove-model")
            } else {
                self.t("models-download-model")
            },
            gtk4::ResponseType::Accept,
        );
        dialog.set_default_response(if removing {
            gtk4::ResponseType::Cancel
        } else {
            gtk4::ResponseType::Accept
        });
        if let Some(btn) = dialog.widget_for_response(gtk4::ResponseType::Cancel) {
            btn.set_tooltip_text(Some(&t.text("common-cancel-hint")));
            btn.update_property(&[gtk4::accessible::Property::Description(&t.text("common-cancel-hint"))]);
        }
        if let Some(button) = dialog.widget_for_response(gtk4::ResponseType::Accept) {
            button.add_css_class(if removing {
                "destructive-action"
            } else {
                "suggested-action"
            });
            let hint = if removing { t.text("common-remove-confirm-hint") } else { t.text("models-download-hint") };
            button.set_tooltip_text(Some(&hint));
            button.update_property(&[gtk4::accessible::Property::Description(&hint)]);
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
                    .label(&self.t("models-remove-model-prompt"))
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
                .placeholder_text(&self.t("models-model-id"))
                .activates_default(true)
                .build();
            entry.update_property(&[gtk4::accessible::Property::Label(&self.t("models-model-id"))]);
            area.append(&entry);
            area.append(&gtk4::LinkButton::with_label(
                "https://ollama.com/library",
                &self.t("models-ollama-model-library"),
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

    fn hide_download_progress(&self) {
        self.download_bar.set_visible(false);
        self.download_bar.set_fraction(0.0);
        self.download_bar.set_text(None);
    }

    fn show_download_progress(&self, fraction: Option<f64>, text: &str) {
        self.download_bar.set_visible(true);
        match fraction {
            Some(f) => self.download_bar.set_fraction(f.clamp(0.0, 1.0)),
            None => self.download_bar.pulse(),
        }
        // Keep bar text short to avoid widening the window.
        let compact = compact_progress_text(text, 56);
        self.download_bar.set_text(Some(&compact));
        self.download_bar.set_tooltip_text(Some(text));
    }

    fn change_model(self: &Rc<Self>, name: String, remove: bool) {
        if self.busy.get() {
            return;
        }

        // Removal: Ollama only (no meaningful byte progress).
        if remove {
            let host = match &self.target {
                Target::Ollama { host } => host.clone(),
                Target::Profile { base_url, .. } if self.engine_kind() == model_download::EngineKind::Ollama => Some(base_url.clone()),
                _ => {
                    self.status.set_label(&self.t("models-model-operation-failed"));
                    return;
                }
            };
            let Ok(process) = chat_models::change_ollama_model(&name, true, host.as_deref()) else {
                self.status.set_label(&self.t("models-model-operation-failed"));
                return;
            };
            *self.process.borrow_mut() = Some(process.clone());
            self.set_busy(true);
            self.cancelled.set(false);
            self.stop.set_sensitive(true);
            self.stop.set_visible(false);
            self.hide_download_progress();
            self.status
                .set_label(&format!("{} {name}", self.t("models-removing-model")));
            let view = self.clone();
            gtk4::glib::MainContext::default().spawn_local(async move {
                let success = process.wait_check_future().await.is_ok();
                view.process.borrow_mut().take();
                view.set_busy(false);
                view.stop.set_visible(false);
                if success {
                    if view.selected.borrow().as_deref() == Some(&name) {
                        view.select(None);
                    }
                    view.reload();
                } else if view.cancelled.get() {
                    view.status.set_label(&view.t("models-cancelled"));
                } else {
                    view.status.set_label(&view.t("models-model-operation-failed"));
                }
            });
            return;
        }

        // Download/import via per-engine interface with common progress type.
        let kind = self.engine_kind();
        if !kind.supports_download() {
            self.status.set_label(&self.t("models-model-operation-failed"));
            return;
        }
        let req = model_download::DownloadRequest {
            model: name.clone(),
            host: match &self.target { Target::Ollama { host } => host.clone(), _ => None },
            base_url: match &self.target {
                Target::Profile { base_url, .. } => Some(base_url.clone()),
                Target::Ollama { host } => host.clone(),
                Target::None => None,
            },
            hf_token: std::env::var("HF_TOKEN").ok().or_else(|| std::env::var("HUGGING_FACE_HUB_TOKEN").ok()),
        };
        let handle = match model_download::start_download(kind, req) {
            Ok(v) => v,
            Err(_) => {
                self.status.set_label(&self.t("models-model-operation-failed"));
                return;
            }
        };
        *self.pull_cancel.borrow_mut() = Some(handle.cancel.clone());
        self.set_busy(true);
        self.cancelled.set(false);
        self.stop.set_sensitive(true);
        self.stop.set_visible(true);
        self.status
            .set_label(&format!("{} {name}", self.t("models-downloading-model")));
        self.show_download_progress(Some(0.0), &self.t("models-download-preparing"));

        let view = self.clone();
        let name_for_done = name.clone();
        gtk4::glib::timeout_add_local(std::time::Duration::from_millis(100), move || {
            let mut last: Option<model_download::DownloadProgress> = None;
            while let Ok(progress) = handle.rx.try_recv() {
                last = Some(progress);
            }
            if let Some(progress) = last {
                if progress.done {
                    view.pull_cancel.borrow_mut().take();
                    view.set_busy(false);
                    view.stop.set_visible(false);
                    if progress.success {
                        view.show_download_progress(Some(1.0), &view.t("models-download-complete"));
                        view.status
                            .set_label(&format!("{} {}", view.t("models-download-complete"), name_for_done));
                        let v = view.clone();
                        gtk4::glib::timeout_add_local_once(std::time::Duration::from_millis(800), move || {
                            v.hide_download_progress();
                            v.reload();
                        });
                    } else if view.cancelled.get() {
                        view.hide_download_progress();
                        view.status.set_label(&view.t("models-cancelled"));
                        view.reload();
                    } else {
                        let msg = if progress.text.trim().is_empty() { view.t("models-model-operation-failed") } else { progress.text.clone() };
                        view.hide_download_progress();
                        view.status.set_label(&msg);
                        view.reload();
                    }
                    return gtk4::glib::ControlFlow::Break;
                } else {
                    let lower = progress.text.to_lowercase();
                    let label = if lower.contains("verifying") {
                        view.t("models-download-verifying")
                    } else if lower.contains("writing") || lower.contains("manifest") {
                        view.t("models-download-writing")
                    } else {
                        progress.text.clone()
                    };
                    let fraction = progress.fraction.or_else(|| match (progress.downloaded_bytes, progress.total_bytes) {
                        (Some(d), Some(t)) if t > 0 => Some((d as f64 / t as f64).clamp(0.0, 1.0)),
                        _ => None,
                    });
                    let bar_text = if fraction.is_some() { progress.text.as_str() } else { label.as_str() };
                    view.status
                        .set_label(&format!("{} {name_for_done}", view.t("models-downloading-model")));
                    view.show_download_progress(fraction, bar_text);
                }
            } else if !view.cancelled.get() {
                if view.download_bar.is_visible() && view.download_bar.fraction() <= 0.0 {
                    view.download_bar.pulse();
                }
            }
            gtk4::glib::ControlFlow::Continue
        });
    }
}

fn purpose_label(i18n: &crate::i18n::I18n, purpose: Purpose) -> String {
    match purpose {
        Purpose::Coding => i18n.text("models-catalog-coding"),
        Purpose::Chat => i18n.text("models-catalog-chat"),
        Purpose::Images => i18n.text("models-catalog-images"),
    }
}

fn compact_progress_text(text: &str, max_chars: usize) -> String {
    let t = text.trim();
    if t.is_empty() {
        return String::new();
    }
    // For Ollama pull lines like:
    // "pulling digest:  45% ▕██▏ 1.2 GB/2.7 GB  10 MB/s  2m"
    // show a compact "45% · 1.2 GB/2.7 GB".
    if let Some(percent_pos) = t.find('%') {
        let before = &t[..percent_pos];
        let num: String = before
            .chars()
            .rev()
            .take_while(|c| c.is_ascii_digit())
            .collect::<String>()
            .chars()
            .rev()
            .collect();
        if !num.is_empty() {
            // find size pair like "1.2 GB/2.7 GB"
            let after = &t[percent_pos + 1..];
            let mut size_pair: Option<String> = None;
            let tokens: Vec<&str> = after.split_whitespace().collect();
            for i in 0..tokens.len() {
                if tokens[i].contains('/') {
                    // include unit after if present (e.g. "GB/2.7" unlikely) or "1.2 GB/2.7 GB"
                    // common forms: "1.2" "GB/2.7" "GB" OR "1.2" "GB/2.7" ...
                    // easier: look for token with '/'
                    let candidate = tokens[i];
                    // if previous looks like number and next looks like unit, build "1.2 GB/2.7 GB"
                    if i > 0 && i + 1 < tokens.len() {
                        let prev = tokens[i - 1];
                        let next = tokens[i + 1];
                        if prev.chars().any(|c| c.is_ascii_digit()) && next.chars().any(|c| c.is_ascii_alphabetic()) {
                            size_pair = Some(format!("{prev} {candidate} {next}"));
                            break;
                        }
                    }
                    size_pair = Some(candidate.to_string());
                    break;
                }
            }
            // Fallback: sometimes format is "1.2 GB/2.7 GB" split across tokens
            if size_pair.is_none() {
                // try to detect "X GB/.."
                for w in tokens.windows(3) {
                    if w[1].contains('/') {
                        size_pair = Some(w.join(" "));
                        break;
                    }
                }
            }
            if let Some(size) = size_pair {
                return format!("{num}% · {size}");
            }
            return format!("{num}%");
        }
    }
    // Non-percent lines (verifying/writing/manifest): keep short.
    let lower = t.to_lowercase();
    if lower.starts_with("pulling manifest") {
        return "Pulling manifest…".to_string();
    }
    if lower.starts_with("verifying") {
        return "Verifying…".to_string();
    }
    if lower.starts_with("writing manifest") || lower.starts_with("writing") {
        return "Writing…".to_string();
    }
    if lower.starts_with("success") {
        return "Done".to_string();
    }
    // Generic truncation by chars.
    let mut out = String::new();
    for (i, ch) in t.chars().enumerate() {
        if i >= max_chars {
            out.push('…');
            return out;
        }
        out.push(ch);
    }
    out
}
