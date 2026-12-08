use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;

use crate::services::chat_models;
use crate::ui::{cloud_provider, provider_form, strings::Strings};

const ENGINES: [(&str, &str); 5] = [
    ("Ollama", "https://docs.ollama.com/linux"),
    (
        "vLLM",
        "https://docs.vllm.ai/en/latest/getting_started/installation/",
    ),
    ("SGLang", "https://docs.sglang.io/docs/get-started/install"),
    ("LocalAI", "https://localai.io/docs/installation/"),
    (
        "llama.cpp",
        "https://github.com/ggml-org/llama.cpp#quick-start",
    ),
];

pub fn present(
    parent: &gtk4::Window,
    s: &Strings,
    ollama_active: bool,
    enable_ollama: impl Fn() -> bool + Clone + 'static,
    on_cloud_saved: impl Fn() + Clone + 'static,
) {
    let (window, page) = build_window(parent, s.add_provider_title);

    let setup = gtk4::Button::with_label(s.set_up_for_me);
    setup.add_css_class("suggested-action");
    page.append(&setup);

    let connect = gtk4::Button::with_label(s.connect_existing);
    page.append(&connect);

    let cloud = gtk4::Button::with_label(s.cloud_provider);
    page.append(&cloud);

    let strings = s.clone();
    let setup_window = window.downgrade();
    let setup_enable = enable_ollama.clone();
    setup.connect_clicked(move |_| {
        if let Some(window) = setup_window.upgrade() {
            present_engines(
                window.upcast_ref(),
                &strings,
                ollama_active,
                setup_enable.clone(),
            );
        }
    });

    let strings = s.clone();
    let connect_window = window.downgrade();
    connect.connect_clicked(move |_| {
        if let Some(window) = connect_window.upgrade() {
            present_existing(&window, &strings, ollama_active, enable_ollama.clone());
        }
    });

    let strings = s.clone();
    let cloud_window = window.downgrade();
    cloud.connect_clicked(move |_| {
        if let Some(window) = cloud_window.upgrade() {
            cloud_provider::present(
                window.upcast_ref(),
                &strings,
                None,
                true,
                on_cloud_saved.clone(),
            );
        }
    });
    window.present();
}

fn present_existing(
    parent: &adw::Window,
    s: &Strings,
    ollama_active: bool,
    enable_ollama: impl Fn() -> bool + 'static,
) {
    let (window, page) = build_window(parent.upcast_ref(), s.connect_existing);
    if chat_models::ollama_is_installed() && !ollama_active {
        let parent = parent.downgrade();
        let _ = add_enable_button(&page, &window, s, move || {
            if !enable_ollama() {
                return false;
            }
            if let Some(parent) = parent.upgrade() {
                parent.close();
            }
            true
        });
    } else {
        append_note(
            &page,
            if ollama_active {
                s.ollama_already_active
            } else {
                s.no_existing_provider
            },
        );
    }
    window.present();
}

fn append_note(page: &gtk4::Box, text: &str) {
    let note = gtk4::Label::builder()
        .label(text)
        .xalign(0.0)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&note);
}

fn present_engines(
    parent: &gtk4::Window,
    s: &Strings,
    ollama_active: bool,
    enable_ollama: impl Fn() -> bool + 'static,
) {
    let (window, page) = provider_form::window(
        parent,
        s.choose_local_engine,
        s.local_engine_description,
        460,
    );
    let connection = provider_form::group(&page, s.connection_group);
    let picker = provider_form::combo(
        &connection,
        s.local_engine_field,
        &ENGINES.map(|(name, _)| name),
    );
    picker.set_use_markup(true);
    picker.set_title(&format!(
        "<b>{}</b>",
        gtk4::glib::markup_escape_text(s.local_engine_field)
    ));

    let installation = provider_form::group(&page, s.local_installation);
    let status = adw::ActionRow::builder()
        .title(s.local_engine_status)
        .build();
    installation.add(&status);
    let help = adw::ActionRow::builder().title(s.install_guide).build();
    let guide = gtk4::LinkButton::with_label(ENGINES[0].1, s.open_install_guide);
    guide.set_valign(gtk4::Align::Center);
    help.add_suffix(&guide);
    help.set_activatable_widget(Some(&guide));
    installation.add(&help);

    let installed = chat_models::ollama_is_installed();
    let enable = (!ollama_active && installed).then(|| {
        add_enable_button(&page, &window, s, {
            let parent = parent.downgrade();
            move || {
                if enable_ollama() {
                    let parent = parent.clone();
                    gtk4::glib::idle_add_local_once(move || {
                        if let Some(parent) = parent.upgrade() {
                            parent.close();
                        }
                    });
                    true
                } else {
                    false
                }
            }
        })
    });
    let cancel = gtk4::Button::with_label(s.cancel);
    page.append(&cancel);
    let dialog = window.downgrade();
    cancel.connect_clicked(move |_| {
        if let Some(dialog) = dialog.upgrade() {
            dialog.close();
        }
    });

    let strings = s.clone();
    let update = move |picker: &adw::ComboRow| {
        let Some((name, uri)) = ENGINES.get(picker.selected() as usize) else {
            return;
        };
        let existing = *name == "Ollama" && installed;
        guide.set_uri(uri);
        status.set_subtitle(if existing && ollama_active {
            strings.ollama_already_active
        } else if existing {
            strings.local_ollama_installed
        } else {
            strings.automatic_install_pending
        });
        if let Some(enable) = &enable {
            enable.set_visible(existing);
        }
    };
    update(&picker);
    picker.connect_selected_notify(move |picker| update(picker));
    window.present();
}

fn add_enable_button(
    page: &gtk4::Box,
    window: &adw::Window,
    s: &Strings,
    enable_ollama: impl Fn() -> bool + 'static,
) -> gtk4::Box {
    let actions = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let enable = gtk4::Button::with_label(s.use_installed_ollama);
    enable.add_css_class("suggested-action");
    let error = gtk4::Label::builder()
        .label(s.provider_save_failed)
        .xalign(0.0)
        .wrap(true)
        .visible(false)
        .css_classes(["error"])
        .build();
    actions.append(&enable);
    actions.append(&error);
    page.append(&actions);
    let window = window.downgrade();
    enable.connect_clicked(move |_| {
        if enable_ollama() {
            let window = window.clone();
            gtk4::glib::idle_add_local_once(move || {
                if let Some(window) = window.upgrade() {
                    window.close();
                }
            });
        } else {
            error.set_visible(true);
        }
    });
    actions
}

fn build_window(parent: &gtk4::Window, title: &str) -> (adw::Window, gtk4::Box) {
    let window = adw::Window::builder()
        .title(title)
        .default_width(420)
        .transient_for(parent)
        .modal(true)
        .destroy_with_parent(true)
        .build();
    let layout = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    layout.append(&adw::HeaderBar::new());
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_start(18);
    page.set_margin_end(18);
    page.set_margin_top(18);
    page.set_margin_bottom(18);
    layout.append(&page);
    window.set_content(Some(&layout));
    (window, page)
}
