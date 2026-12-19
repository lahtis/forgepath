use std::{collections::BTreeMap, path::PathBuf, sync::mpsc, time::Duration};

use gtk4::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::free_api_routes::{self, PaidSnapshot, Snapshot, Update},
};

pub fn build(database: PathBuf, lang: Lang) -> gtk4::Box {
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let tabs = gtk4::Notebook::new();
    tabs.set_vexpand(true);
    let groups = append_provider_tab(&tabs, lang, "free-api-tab-free", free_api_routes::sources());
    let paid_groups = append_provider_tab(&tabs, lang, "free-api-tab-paid", free_api_routes::paid_sources());
    page.append(&tabs);

    let footer = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    let spinner = gtk4::Spinner::new();
    spinner.set_visible(false);
    let status = gtk4::Label::builder().wrap(true).xalign(0.0).hexpand(true).build();
    let refresh = gtk4::Button::with_label(&i18n::t(lang, "free-api-refresh"));
    footer.append(&spinner);
    footer.append(&status);
    footer.append(&refresh);
    page.append(&footer);

    let groups = std::rc::Rc::new(groups);
    let paid_groups = std::rc::Rc::new(paid_groups);
    refresh.connect_clicked(move |button| {
        let (sender, receiver) = mpsc::channel();
        let database = database.clone();
        let spawn = std::thread::Builder::new().spawn(move || {
            free_api_routes::refresh(&database, sender);
        });
        if let Err(error) = spawn {
            status.set_label(&i18n::tf(lang, "free-api-cache-error", &[("error", &error.to_string())]));
            return;
        }
        button.set_sensitive(false);
        spinner.set_visible(true);
        spinner.start();
        status.set_label(&i18n::t(lang, "free-api-reading"));

        let button = button.downgrade();
        let spinner = spinner.downgrade();
        let status = status.downgrade();
        let groups = groups.clone();
        let paid_groups = paid_groups.clone();
        let mut errors = Vec::new();
        gtk4::glib::timeout_add_local(Duration::from_millis(75), move || {
            let (Some(button), Some(spinner), Some(status)) =
                (button.upgrade(), spinner.upgrade(), status.upgrade())
            else {
                return gtk4::glib::ControlFlow::Break;
            };
            match receiver.try_recv() {
                Ok(Update::Cached(cached)) => {
                    for (provider, snapshot) in cached {
                        if let Some(group) = groups.get(provider.as_str()) {
                            show_snapshot(group, snapshot, lang);
                        }
                    }
                }
                Ok(Update::CachedPaid(cached)) => {
                    for (provider, snapshot) in cached {
                        if let Some(group) = paid_groups.get(provider.as_str()) {
                            show_paid_snapshot(group, snapshot, lang);
                        }
                    }
                }
                Ok(Update::UpdatedPaid(provider, snapshot)) => {
                    if let Some(group) = paid_groups.get(provider) {
                        show_paid_snapshot(group, snapshot, lang);
                    }
                }
                Ok(Update::FailedPaid(provider, error)) => {
                    errors.push(i18n::tf(lang, "free-api-paid-error", &[("provider", provider), ("error", &error)]));
                }
                Ok(Update::Fetching(provider)) => {
                    status.set_label(&i18n::tf(lang, "free-api-fetching-all", &[("provider", provider)]));
                }
                Ok(Update::Updated(provider, snapshot)) => {
                    if let Some(group) = groups.get(provider) {
                        show_snapshot(group, snapshot, lang);
                    }
                }
                Ok(Update::Failed(provider, error)) => {
                    errors.push(i18n::tf(lang, "free-api-provider-error", &[("provider", provider), ("error", &error)]));
                }
                Ok(Update::CacheError(error)) => {
                    errors.push(i18n::tf(lang, "free-api-cache-error", &[("error", &error)]));
                }
                Err(mpsc::TryRecvError::Empty) => (),
                Err(mpsc::TryRecvError::Disconnected) => {
                    spinner.stop();
                    spinner.set_visible(false);
                    button.set_sensitive(true);
                    let text = if errors.is_empty() {
                        i18n::t(lang, "free-api-updated-all")
                    } else {
                        errors.join("\n")
                    };
                    status.set_label(&text);
                    return gtk4::glib::ControlFlow::Break;
                }
            }
            gtk4::glib::ControlFlow::Continue
        });
    });
    refresh.emit_clicked();
    page
}

fn append_provider_tab(
    notebook: &gtk4::Notebook,
    lang: Lang,
    label: &str,
    sources: impl Iterator<Item = (&'static str, &'static str)>,
) -> BTreeMap<&'static str, gtk4::Box> {
    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true).child(&list).build();
    notebook.append_page(&scroll, Some(&gtk4::Label::new(Some(&i18n::t(lang, label)))));

    let mut groups = BTreeMap::new();
    for (provider, source) in sources {
        let group = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
        group.set_margin_top(8);
        group.set_margin_bottom(8);
        group.set_margin_start(8);
        group.set_margin_end(8);
        let source = gtk4::LinkButton::with_label(source, &i18n::t(lang, "free-api-source"));
        source.set_halign(gtk4::Align::Start);
        group.append(&source);
        let results = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
        group.append(&results);
        let frame = gtk4::Frame::new(Some(provider));
        frame.set_child(Some(&group));
        list.append(&frame);
        groups.insert(provider, results);
    }

    groups
}

fn show_paid_snapshot(group: &gtk4::Box, snapshot: PaidSnapshot, lang: Lang) {
    while let Some(child) = group.first_child() {
        group.remove(&child);
    }
    let timestamp = i18n::tf(lang, "free-api-checked", &[("time", &snapshot.checked_at)]);
    group.append(&gtk4::Label::builder().label(timestamp).xalign(0.0).wrap(true).build());
    let grid = gtk4::Grid::builder().column_spacing(14).row_spacing(6).build();
    for (column, key) in [
        (0, "free-api-model"), (1, "free-api-input-price"), (2, "free-api-output-price"),
    ] {
        let header = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .wrap(true).css_classes(["heading"]).build();
        grid.attach(&header, column, 0, 1, 1);
    }
    for (index, (id, price)) in snapshot.models.into_iter().enumerate() {
        let name = if price.name == id { id } else { format!("{} · {id}", price.name) };
        for (column, text) in [(0, name), (1, price.input), (2, price.output)] {
            let label = gtk4::Label::builder().label(text).xalign(0.0).wrap(true)
                .wrap_mode(gtk4::pango::WrapMode::WordChar).selectable(true).build();
            grid.attach(&label, column, index as i32 + 1, 1, 1);
        }
    }
    group.append(&grid);
}

fn show_snapshot(group: &gtk4::Box, snapshot: Snapshot, lang: Lang) {
    while let Some(child) = group.first_child() {
        group.remove(&child);
    }
    let timestamp = i18n::tf(lang, "free-api-checked", &[("time", &snapshot.checked_at)]);
    group.append(&gtk4::Label::builder().label(timestamp).xalign(0.0).wrap(true).build());
    for (model, limits) in snapshot.models {
        let text = if limits.is_empty() { model } else { format!("{model} · {limits}") };
        group.append(&gtk4::Label::builder()
            .label(text).xalign(0.0).wrap(true).wrap_mode(gtk4::pango::WrapMode::WordChar)
            .selectable(true).build());
    }
}
