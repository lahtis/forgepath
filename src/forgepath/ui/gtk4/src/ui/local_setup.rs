use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;
use std::cell::{Cell, RefCell};
use std::rc::Rc;

use crate::services::{
    cloud_profiles::{self, CloudProfile},
    local_engines::{self, EngineProtocol, ProbeError},
    provider_catalog, settings,
};
use crate::ui::provider_form;
use crate::i18n::Lang;

#[derive(Clone)]
struct Engine {
    id: String,
    name: String,
    guide: &'static str,
    protocol: EngineProtocol,
    command: Option<&'static str>,
}

fn builtin_engines() -> [Engine; 5] {
    [
    Engine {
        id: "ollama".into(),
        name: "Ollama".into(),
        guide: "https://docs.ollama.com/linux",
        protocol: EngineProtocol::Ollama,
        command: Some("ollama"),
    },
    Engine {
        id: "vllm".into(),
        name: "vLLM".into(),
        guide: "https://docs.vllm.ai/en/latest/getting_started/installation/",
        protocol: EngineProtocol::OpenAiCompatible,
        command: Some("vllm"),
    },
    Engine {
        id: "sglang".into(),
        name: "SGLang".into(),
        guide: "https://docs.sglang.io/docs/get-started/install",
        protocol: EngineProtocol::OpenAiCompatible,
        command: None,
    },
    Engine {
        id: "localai".into(),
        name: "LocalAI".into(),
        guide: "https://localai.io/docs/installation/",
        protocol: EngineProtocol::OpenAiCompatible,
        command: Some("local-ai"),
    },
    Engine {
        id: "llamacpp".into(),
        name: "llama.cpp".into(),
        guide: "https://github.com/ggml-org/llama.cpp#quick-start",
        protocol: EngineProtocol::OpenAiCompatible,
        command: Some("llama-server"),
    },
    ]
}

struct Verified {
    base_url: String,
    models: Vec<String>,
}

pub fn present(
    parent: &gtk4::Window,
    lang: Lang,
    editing: Option<CloudProfile>,
    close_parent: bool,
    on_saved: impl Fn() + 'static,
) {
    let path = settings::default_settings_file();
    let current = path
        .as_ref()
        .map(settings::load_settings)
        .unwrap_or_default();
    let directory = path
        .as_ref()
        .zip(current.provider_catalog_dir.as_ref())
        .map(|(path, dir)| settings::resolve_catalog_dir(path, dir));
    let defaults = provider_catalog::local_defaults(directory.as_deref());
    let mut engines = builtin_engines().to_vec();
    for (id, entry) in &defaults {
        let name = if entry.name.trim().is_empty() { id } else { &entry.name };
        if !engines.iter().any(|engine| engine.id == *id || engine.name.eq_ignore_ascii_case(name)) {
            engines.push(Engine {
                id: id.clone(),
                name: name.clone(),
                guide: "",
                protocol: EngineProtocol::OpenAiCompatible,
                command: None,
            });
        }
    }
    let engines = Rc::new(engines);
    let ollama_name = current.ollama_display_name.clone();
    let ollama_host = current
        .ollama_host
        .clone()
        .or_else(|| std::env::var("OLLAMA_HOST").ok())
        .filter(|host| !host.trim().is_empty())
        .map(|host| {
            if host.contains("://") {
                host
            } else {
                format!("http://{host}")
            }
        });

    let t = crate::i18n::I18n::new(lang);
    let (window, page) = provider_form::window(
        parent,
        &t.text("providers-choose-local-engine"),
        &t.text("providers-local-engine-description"),
        680,
    );
    let connection = provider_form::group(&page, &t.text("providers-connection-group"));
    let names = engines.iter().map(|engine| engine.name.as_str()).collect::<Vec<_>>();
    let picker = provider_form::combo(&connection, &t.text("providers-local-engine-field"), &names);
    let name = adw::EntryRow::builder().title(&t.text("providers-provider-name")).build();
    let address = adw::EntryRow::builder()
        .title(&t.text("providers-local-server-address"))
        .input_purpose(gtk4::InputPurpose::Url)
        .build();
    connection.add(&name);
    connection.add(&address);
    let installation = provider_form::group(&page, &t.text("providers-local-installation"));
    let status = adw::ActionRow::builder()
        .title(&t.text("providers-local-engine-status"))
        .build();
    installation.add(&status);
    let help = adw::ActionRow::builder().title(&t.text("providers-install-guide")).build();
    let guide = gtk4::LinkButton::with_label(engines[0].guide, &t.text("providers-open-install-guide"));
    guide.set_valign(gtk4::Align::Center);
    help.add_suffix(&guide);
    help.set_activatable_widget(Some(&guide));
    installation.add(&help);

    let test = gtk4::Button::with_label(&t.text("providers-test-local-connection"));
    test.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-test-local-connection"))]);
    test.set_tooltip_text(Some(&t.text("providers-test-local-connection")));
    page.append(&test);
    let connect = gtk4::Button::with_label(&t.text("providers-use-existing-local-engine"));
    connect.update_property(&[gtk4::accessible::Property::Label(&t.text("providers-use-existing-local-engine"))]);
    connect.set_tooltip_text(Some(&t.text("providers-use-existing-local-engine")));
    connect.set_sensitive(false);
    connect.add_css_class("suggested-action");
    page.append(&connect);
    let cancel = gtk4::Button::with_label(&t.text("common-cancel"));
    cancel.set_tooltip_text(Some(&t.text("common-cancel-hint")));
    cancel.update_property(&[gtk4::accessible::Property::Label(&t.text("common-cancel"))]);
    cancel.update_property(&[gtk4::accessible::Property::Description(&t.text("common-cancel-hint"))]);
    page.append(&cancel);

    let probe = Rc::new(ProbeControls {
        engines: engines.clone(),
        picker: picker.clone(),
        address: address.clone(),
        status: status.clone(),
        connect: connect.clone(),
        timeout: current.local_probe_timeout_seconds.max(1),
        revision: Cell::new(0),
        verified: RefCell::new(None),
        lang,
        i18n: crate::i18n::I18n::new(lang),
    });
    let current_probe = Rc::downgrade(&probe);
    address.connect_changed(move |_| {
        if let Some(probe) = current_probe.upgrade() {
            probe.invalidate();
            probe
                .status
                .set_subtitle(&probe.i18n.text("providers-local-connection-untested"));
        }
    });
    let current_probe = probe.clone();
    test.connect_clicked(move |_| current_probe.start());
    let engine_changed = {
        let name = name.clone();
        let address = address.clone();
        let guide = guide.clone();
        let engines = engines.clone();
        move |index: u32| {
            let Some(engine) = engines.get(index as usize) else { return; };
            guide.set_uri(engine.guide);
            guide.set_visible(!engine.guide.is_empty());
            name.set_text(if engine.protocol == EngineProtocol::Ollama {
                ollama_name.as_deref().unwrap_or(&engine.name)
            } else {
                &engine.name
            });
            let default = if engine.protocol == EngineProtocol::Ollama {
                ollama_host.as_deref()
            } else {
                None
            };
            address.set_text(
                default
                    .or_else(|| defaults.get(&engine.id).map(|entry| entry.base_url.as_str()))
                    .unwrap_or_default(),
            );
        }
    };
    if let Some(profile) = &editing {
        let index = engines
            .iter()
            .position(|engine| engine.id == profile.preset)
            .unwrap_or(0);
        picker.set_selected(index as u32);
        engine_changed(index as u32);
        picker.set_sensitive(false);
        name.set_text(&profile.name);
        address.set_text(&profile.base_url);
    } else {
        engine_changed(picker.selected());
    }

    let current_probe = Rc::downgrade(&probe);
    picker.connect_selected_notify(move |picker| {
        engine_changed(picker.selected());
        if let Some(probe) = current_probe.upgrade() {
            probe.start();
        }
    });
    let dialog = window.downgrade();
    cancel.connect_clicked(move |_| {
        if let Some(dialog) = dialog.upgrade() {
            dialog.close();
        }
    });
    let dialog = window.downgrade();
    let setup = parent.downgrade();
    let on_saved = Rc::new(on_saved);
    let current_probe = Rc::downgrade(&probe);
    connect.connect_clicked(move |_| {
        let Some(probe) = current_probe.upgrade() else {
            return;
        };
        let verified = probe.verified.borrow();
        let Some(verified) = verified.as_ref() else {
            return;
        };
        let Some(engine) = probe.engines.get(probe.picker.selected() as usize) else { return; };
        let name = name.text();
        let name = name.trim();
        if name.is_empty() {
            status.set_subtitle(&probe.i18n.text("providers-provider-name-required"));
            return;
        }
        let Some(path) = &path else {
            return;
        };
        if save_local(path, engine, name, verified, editing.as_ref()).is_err() {
            status.set_subtitle(&probe.i18n.text("providers-provider-save-failed"));
            return;
        }
        let dialog = dialog.clone();
        let setup = setup.clone();
        let on_saved = on_saved.clone();
        gtk4::glib::idle_add_local_once(move || {
            on_saved();
            if let Some(dialog) = dialog.upgrade() {
                dialog.close();
            }
            if close_parent {
                if let Some(setup) = setup.upgrade() {
                    setup.close();
                }
            }
        });
    });

    window.present();
    probe.start();
}

struct ProbeControls {
    engines: Rc<Vec<Engine>>,
    picker: adw::ComboRow,
    address: adw::EntryRow,
    status: adw::ActionRow,
    connect: gtk4::Button,
    timeout: u32,
    revision: Cell<u64>,
    verified: RefCell<Option<Verified>>,
    lang: Lang,
    i18n: crate::i18n::I18n,
}

impl ProbeControls {
    fn invalidate(&self) {
        self.revision.set(self.revision.get().wrapping_add(1));
        self.verified.borrow_mut().take();
        self.connect.set_sensitive(false);
    }

    fn start(self: &Rc<Self>) {
        self.invalidate();
        let Some(engine) = self.engines.get(self.picker.selected() as usize) else { return; };
        let protocol = engine.protocol;
        let command = engine.command;
        let Ok((base_url, endpoint)) =
            local_engines::endpoint(&self.address.text(), engine.protocol)
        else {
            self.status
                .set_subtitle(&self.i18n.text("providers-local-address-required"));
            return;
        };
        self.status
            .set_subtitle(&self.i18n.text("providers-testing-local-connection"));
        let revision = self.revision.get();
        let timeout = self.timeout;
        let probe = Rc::downgrade(self);
        gtk4::glib::MainContext::default().spawn_local(async move {
            let result = local_engines::probe(&endpoint, protocol, timeout).await;
            let Some(probe) = probe.upgrade() else {
                return;
            };
            if probe.revision.get() != revision {
                return;
            }
            match result {
                Ok(models) => {
                    let message = if protocol == EngineProtocol::Ollama {
                        probe.i18n.text("providers-ollama-server-found")
                    } else {
                        probe.i18n.text("providers-compatible-server-found")
                    };
                    let found = probe.i18n.text("providers-local-models-found");
                    probe.status.set_subtitle(&format!(
                        "{message} {} {}",
                        models.len(),
                        found
                    ));
                    *probe.verified.borrow_mut() = Some(Verified { base_url, models });
                    probe.connect.set_sensitive(true);
                }
                Err(error) => {
                    let installed = command
                        .is_some_and(|command| gtk4::glib::find_program_in_path(command).is_some());
                    let msg = match error {
                        ProbeError::InvalidAddress => probe.i18n.text("providers-local-address-required"),
                        ProbeError::AuthenticationRequired => probe.i18n.text("providers-local-auth-required"),
                        ProbeError::UnexpectedResponse => probe.i18n.text("providers-local-server-unrecognized"),
                        ProbeError::Unreachable if installed => probe.i18n.text("providers-local-cli-found"),
                        ProbeError::Unreachable => probe.i18n.text("providers-local-server-unreachable"),
                    };
                    probe.status.set_subtitle(&msg);
                }
            }
        });
    }
}

fn save_local(
    path: &std::path::PathBuf,
    engine: &Engine,
    name: &str,
    verified: &Verified,
    editing: Option<&CloudProfile>,
) -> std::io::Result<()> {
    let mut current = settings::load_settings(path);
    let ollama = engine.protocol == EngineProtocol::Ollama;
    let managed_host = current.ollama_host.as_deref().unwrap_or("http://127.0.0.1:11434");
    let managed_address = local_engines::endpoint(managed_host, EngineProtocol::Ollama)
        .ok().map(|(base_url, _)| base_url);
    if ollama && editing.is_none() && managed_address.as_deref() == Some(&verified.base_url) {
        current.ollama_hidden = false;
        current.ollama_display_name = Some(name.into());
        current.ollama_host = Some(verified.base_url.clone());
        current.active_provider_profile = None;
    } else {
        let matching = current
            .cloud_profiles
            .iter()
            .find(|profile| profile.local_engine && profile.preset == engine.id && profile.base_url == verified.base_url)
            .cloned();
        if editing.is_some_and(|profile| {
            matching
                .as_ref()
                .is_some_and(|saved| saved.name != profile.name)
        }) {
            return Err(std::io::Error::other(
                "This local endpoint is already configured",
            ));
        }
        let previous = editing.or(matching.as_ref());
        let mut profile = previous.cloned().unwrap_or_else(|| CloudProfile {
            preset: engine.id.clone(),
            local_engine: true,
            name: name.into(),
            base_url: verified.base_url.clone(),
            api_format: if ollama { "ollama" } else { "openai_compatible" }.into(),
            authentication: "none".into(),
            key_source: None,
            env_file: None,
            key_reference: None,
            models: Vec::new(),
            primary_model: None,
            fallback_models: Vec::new(),
            discover_models: false,
            discovered_models: Vec::new(),
            message_sharing: "ask_each_chat".into(),
        });
        profile.name = name.into();
        profile.base_url.clone_from(&verified.base_url);
        profile.discovered_models.clone_from(&verified.models);
        cloud_profiles::update_profile(
            &mut current.cloud_profiles,
            &mut current.active_provider_profile,
            profile,
            previous.map(|profile| profile.name.as_str()),
            true,
        )?;
    }
    settings::save_settings(path, &current)
}
