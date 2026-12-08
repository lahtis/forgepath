use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::AdwWindowExt;

use crate::services::chat_models;
use crate::ui::strings::Strings;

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
    let main_window = parent.downgrade();
    cloud.connect_clicked(move |_| {
        if let (Some(window), Some(main)) = (cloud_window.upgrade(), main_window.upgrade()) {
            present_cloud(&window, &main, &strings);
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

fn present_cloud(parent: &adw::Window, main: &gtk4::Window, s: &Strings) {
    let (window, page) = build_window(parent.upcast_ref(), s.cloud_provider);
    append_note(&page, s.cloud_chat_pending);
    let profiles = gtk4::Button::with_label(s.open_provider_profiles);
    page.append(&profiles);

    let main = main.downgrade();
    let parent = parent.downgrade();
    profiles.connect_clicked(move |_| {
        if let (Some(main), Some(parent)) = (main.upgrade(), parent.upgrade()) {
            parent.close();
            let _ = main.activate_action("win.router-drafts", None);
        }
    });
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
    let (window, page) = build_window(parent, s.choose_local_engine);
    let picker = gtk4::DropDown::from_strings(&ENGINES.map(|(name, _)| name));
    page.append(&picker);

    let guide = gtk4::LinkButton::with_label(ENGINES[0].1, s.install_guide);
    guide.set_halign(gtk4::Align::Start);
    page.append(&guide);

    let installed = chat_models::ollama_is_installed();
    let note = gtk4::Label::builder()
        .xalign(0.0)
        .wrap(true)
        .css_classes(["dim-label"])
        .build();
    page.append(&note);

    let enable = (!ollama_active && installed).then(|| {
        add_enable_button(&page, &window, s, {
            let parent = parent.downgrade();
            move || {
                if enable_ollama() {
                    if let Some(parent) = parent.upgrade() {
                        parent.close();
                    }
                    true
                } else {
                    false
                }
            }
        })
    });

    let strings = s.clone();
    let update = move |picker: &gtk4::DropDown| {
        let Some((name, uri)) = ENGINES.get(picker.selected() as usize) else {
            return;
        };
        let existing = *name == "Ollama" && installed;
        guide.set_uri(uri);
        note.set_label(if existing && ollama_active {
            strings.ollama_already_active
        } else if existing {
            ""
        } else {
            strings.automatic_install_pending
        });
        note.set_visible(!existing || ollama_active);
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
            if let Some(window) = window.upgrade() {
                window.close();
            }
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
