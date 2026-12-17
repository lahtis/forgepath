use std::{cell::RefCell, rc::Rc, time::Duration};

use gtk4::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::{
        prompt_guard_models::{self as models, Model},
        settings,
    },
};

pub fn present(parent: &gtk4::Window, lang: Lang, model_path: &gtk4::Entry) {
    let t = i18n::I18n::new(lang);
    let window = gtk4::Window::builder()
        .title(t.text("prompt-guard-models-title"))
        .transient_for(parent)
        .modal(true)
        .default_width(510)
        .build();
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    page.set_margin_top(20);
    page.set_margin_bottom(20);
    page.set_margin_start(20);
    page.set_margin_end(20);
    window.set_child(Some(&page));

    let memory = models::available_memory_mib();
    let threads = std::thread::available_parallelism().map_or(1, |count| count.get());
    let recommended = models::recommended(memory, threads);
    let ram = memory.map_or_else(
        || t.text("prompt-guard-models-unknown"),
        |value| format!("{value} MiB"),
    );
    let hardware = t.format(
        "prompt-guard-models-recommend",
        &[
            ("ram", &ram),
            ("threads", &threads.to_string()),
            ("model", recommended.name()),
        ],
    );
    page.append(
        &gtk4::Label::builder()
            .label(hardware)
            .wrap(true)
            .xalign(0.0)
            .build(),
    );
    page.append(
        &gtk4::Label::builder()
            .label(t.text("prompt-guard-models-access"))
            .wrap(true)
            .xalign(0.0)
            .build(),
    );

    let choices = Model::ALL.map(Model::name);
    let picker = crate::ui::drop_down_strings(&choices);
    picker.set_selected(if recommended == Model::Large { 1 } else { 0 });
    page.append(&super::settings_row(
        &t.text("ui-project-local-instance-model"),
        &picker,
    ));
    let access =
        gtk4::LinkButton::with_label(&recommended.page(), &t.text("prompt-guard-models-open"));
    access.set_halign(gtk4::Align::Start);
    page.append(&access);
    let status = gtk4::Label::builder().wrap(true).xalign(0.0).build();
    status.set_accessible_role(gtk4::AccessibleRole::Status);
    page.append(&status);
    let progress = gtk4::ProgressBar::new();
    progress.set_visible(false);
    page.append(&progress);
    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let download = gtk4::Button::with_label(&t.text("prompt-guard-models-download"));
    let choose = gtk4::Button::with_label(&t.text("prompt-guard-models-use"));
    let cancel = gtk4::Button::with_label(&t.text("prompt-guard-models-cancel"));
    cancel.set_visible(false);
    actions.append(&download);
    actions.append(&choose);
    actions.append(&cancel);
    page.append(&actions);

    let selected =
        move |picker: &gtk4::DropDown| Model::ALL.get(picker.selected() as usize).copied();
    let refresh = Rc::new({
        let (access, download, choose, status) = (
            access.downgrade(),
            download.downgrade(),
            choose.downgrade(),
            status.downgrade(),
        );
        move |picker: &gtk4::DropDown| {
            if let (Some(model), Some(access), Some(download), Some(choose), Some(status)) = (
                selected(picker),
                access.upgrade(),
                download.upgrade(),
                choose.upgrade(),
                status.upgrade(),
            ) {
                access.set_uri(&model.page());
                let installed = model.installed().is_some();
                choose.set_sensitive(installed);
                download.set_sensitive(!installed);
                status.set_label(&i18n::t(
                    lang,
                    if installed {
                        "prompt-guard-models-installed"
                    } else {
                        "prompt-guard-models-missing"
                    },
                ));
            }
        }
    });
    refresh(&picker);
    picker.connect_selected_notify({
        let refresh = refresh.clone();
        move |picker| refresh(picker)
    });
    choose.connect_clicked({
        let (picker, window, model_path) =
            (picker.clone(), window.downgrade(), model_path.downgrade());
        move |_| {
            if let (Some(path), Some(entry), Some(window)) = (
                selected(&picker).and_then(Model::installed),
                model_path.upgrade(),
                window.upgrade(),
            ) {
                entry.set_text(&path.to_string_lossy());
                entry.grab_focus();
                window.close();
            }
        }
    });
    let active = Rc::new(RefCell::new(None::<ArcFlag>));
    window.connect_close_request({
        let active = active.clone();
        move |_| {
            if let Some(flag) = active.borrow().as_ref() {
                flag.store(true, std::sync::atomic::Ordering::Relaxed);
            }
            gtk4::glib::Propagation::Proceed
        }
    });
    cancel.connect_clicked({
        let active = active.clone();
        move |_| {
            if let Some(flag) = active.borrow().as_ref() {
                flag.store(true, std::sync::atomic::Ordering::Relaxed);
            }
        }
    });
    download.connect_clicked({
        let (picker, choose, cancel, progress, status) = (
            picker.clone(),
            choose.clone(),
            cancel.clone(),
            progress.clone(),
            status.clone(),
        );
        move |download| {
            let Some(model) = selected(&picker) else {
                return;
            };
            let bin = settings::default_settings_file()
                .and_then(|path| settings::load_settings(&path).forgepath_bin);
            let handle = match models::start(model, bin.as_deref().map(std::path::Path::new)) {
                Ok(handle) => handle,
                Err(_) => {
                    status.set_label(&i18n::t(lang, "prompt-guard-models-cache"));
                    return;
                }
            };
            *active.borrow_mut() = Some(handle.cancel.clone());
            picker.set_sensitive(false);
            choose.set_sensitive(false);
            download.set_sensitive(false);
            cancel.set_visible(true);
            progress.set_visible(true);
            status.set_label(&i18n::t(lang, "prompt-guard-models-running"));
            let (picker, cancel, progress, status, active, refresh) = (
                picker.clone(),
                cancel.clone(),
                progress.clone(),
                status.clone(),
                active.clone(),
                refresh.clone(),
            );
            gtk4::glib::timeout_add_local(Duration::from_millis(150), move || {
                let key = match handle.rx.try_recv() {
                    Ok(result) => match result.text.as_str() {
                        _ if result.success => "prompt-guard-models-installed",
                        "cancelled" => "prompt-guard-models-cancelled",
                        "missing-cli" => "prompt-guard-models-cli",
                        "no-cache" => "prompt-guard-models-cache",
                        _ => "prompt-guard-models-failed",
                    },
                    Err(std::sync::mpsc::TryRecvError::Empty) => {
                        progress.pulse();
                        return gtk4::glib::ControlFlow::Continue;
                    }
                    Err(std::sync::mpsc::TryRecvError::Disconnected) => {
                        "prompt-guard-models-failed"
                    }
                };
                active.borrow_mut().take();
                picker.set_sensitive(true);
                cancel.set_visible(false);
                progress.set_visible(false);
                refresh(&picker);
                status.set_label(&i18n::t(lang, key));
                gtk4::glib::ControlFlow::Break
            });
        }
    });
    window.present();
}

type ArcFlag = std::sync::Arc<std::sync::atomic::AtomicBool>;
