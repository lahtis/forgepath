use std::{cell::RefCell, collections::BTreeMap, path::PathBuf, rc::Rc, sync::mpsc, time::Duration};

use gtk4::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::free_api_routes::{self, PaidSnapshot, Snapshot, Update},
};

type PriceLabels = BTreeMap<(String, String), gtk4::glib::WeakRef<gtk4::Label>>;

#[derive(Default)]
pub struct ModelPrices {
    cache: Option<free_api_routes::PriceCache>,
    labels: PriceLabels,
}

impl ModelPrices {
    pub fn label(&mut self, provider: &str, model: &str, lang: Lang) -> gtk4::Label {
        let label = gtk4::Label::builder().xalign(0.0).wrap(true)
            .wrap_mode(gtk4::pango::WrapMode::WordChar).css_classes(["dim-label"]).build();
        self.update_label(&label, provider, model, lang);
        self.labels.insert((provider.into(), model.into()), label.downgrade());
        label
    }

    fn update_label(&self, label: &gtk4::Label, provider: &str, model: &str, lang: Lang) {
        let (free, paid) = self.cache.as_ref().map_or((false, None), |cache| cache.model(provider, model));
        let text = if let Some(price) = paid {
            let key = if free { "free-api-model-both" } else { "free-api-model-paid" };
            i18n::tf(lang, key, &[("input", &price.input), ("output", &price.output)])
        } else {
            i18n::t(lang, if free { "free-api-model-free" } else { "free-api-model-unknown" })
        };
        label.set_label(&text);
    }

    pub fn reload(prices: &Rc<RefCell<Self>>, database: PathBuf, lang: Lang) {
        let (sender, receiver) = mpsc::channel();
        if std::thread::Builder::new().spawn(move || {
            let _ = sender.send(free_api_routes::PriceCache::read(&database));
        }).is_err() {
            return;
        }
        let prices = Rc::downgrade(prices);
        gtk4::glib::timeout_add_local(Duration::from_millis(75), move || {
            let Some(prices) = prices.upgrade() else { return gtk4::glib::ControlFlow::Break };
            match receiver.try_recv() {
                Ok(Ok(cache)) => {
                    let mut prices = prices.borrow_mut();
                    prices.cache = Some(cache);
                    for ((provider, model), label) in &prices.labels {
                        if let Some(label) = label.upgrade() {
                            prices.update_label(&label, provider, model, lang);
                        }
                    }
                    gtk4::glib::ControlFlow::Break
                }
                Err(mpsc::TryRecvError::Empty) => gtk4::glib::ControlFlow::Continue,
                _ => gtk4::glib::ControlFlow::Break,
            }
        });
    }
}

pub fn build(database: PathBuf, lang: Lang, on_refresh: impl Fn() + 'static) -> gtk4::Box {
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
    let on_refresh = Rc::new(on_refresh);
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
        let on_refresh = on_refresh.clone();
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
                    on_refresh();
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
        (0, "free-api-model"),
        (1, "free-api-model-id"),
        (2, "free-api-input-price"),
        (3, "free-api-output-price"),
    ] {
        let header = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .wrap(true).css_classes(["heading"]).build();
        grid.attach(&header, column, 0, 1, 1);
    }
    for (index, (id, price)) in snapshot.models.into_iter().enumerate() {
        for (column, text) in [(0, price.name), (1, id), (2, price.input), (3, price.output)] {
            let label = gtk4::Label::builder().label(text).xalign(0.0).wrap(true)
                .wrap_mode(gtk4::pango::WrapMode::WordChar).selectable(true)
                .hexpand(column < 2).build();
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
    let grid = gtk4::Grid::builder().column_spacing(14).row_spacing(6).build();
    for (column, key) in [
        (0, "free-api-model"), (1, "free-api-model-id"), (2, "free-api-rate-limits"),
    ] {
        let header = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .wrap(true).css_classes(["heading"]).build();
        grid.attach(&header, column, 0, 1, 1);
    }
    for (index, (id, route)) in snapshot.models.into_iter().enumerate() {
        let name = if route.name.is_empty() { id.clone() } else { route.name };
        let limits = if route.limits.is_empty() {
            i18n::t(lang, "free-api-rate-limits-unknown")
        } else {
            route.limits
        };
        for (column, text) in [(0, name), (1, id), (2, limits)] {
            let label = gtk4::Label::builder().label(text).xalign(0.0).wrap(true)
                .wrap_mode(gtk4::pango::WrapMode::WordChar).selectable(true)
                .hexpand(true).build();
            grid.attach(&label, column, index as i32 + 1, 1, 1);
        }
    }
    group.append(&grid);
}
