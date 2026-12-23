use std::{cell::{Cell, RefCell}, collections::BTreeMap, path::PathBuf, rc::Rc, sync::mpsc, time::Duration};

use gtk4::prelude::*;

use crate::{
    i18n::{self, Lang},
    services::free_api_routes::{self, PaidSnapshot, Snapshot, Update},
};

struct PriceRow {
    prices: gtk4::glib::WeakRef<gtk4::FlowBox>,
    tags: gtk4::glib::WeakRef<gtk4::Label>,
    tier_label: gtk4::glib::WeakRef<gtk4::Label>,
    tiers: Rc<Cell<(bool, bool)>>,
}

type PriceRows = BTreeMap<(String, String), PriceRow>;

#[derive(Clone)]
pub struct PriceRowWidgets {
    pub row: gtk4::FlowBox,
    pub tier_label: gtk4::Label,
    pub tiers: Rc<Cell<(bool, bool)>>,
}

#[derive(Default)]
pub struct ModelPrices {
    cache: Option<free_api_routes::PriceCache>,
    rows: PriceRows,
    free_only: bool,
    input_range: CostRange,
    output_range: CostRange,
    pub on_reload: Option<std::rc::Weak<dyn Fn()>>,
}

impl ModelPrices {
    pub fn create_row() -> PriceRowWidgets {
        let row = gtk4::FlowBox::builder()
            .selection_mode(gtk4::SelectionMode::None)
            .column_spacing(8)
            .max_children_per_line(3)
            .build();
        let tier_label = gtk4::Label::builder().xalign(0.0).css_classes(["dim-label"]).build();
        row.insert(&tier_label, -1);
        PriceRowWidgets { row, tier_label, tiers: Rc::new(Cell::new((false, false))) }
    }

    pub fn bind(&mut self, widgets: &PriceRowWidgets, tags: &gtk4::Label, provider: &str, model: &str, lang: Lang) {
        let key = (provider.to_owned(), model.to_owned());
        if let Some(existing) = self.rows.get(&key) {
            let same_row = existing.prices.upgrade().is_some_and(|row| row == widgets.row);
            let same_tags = existing.tags.upgrade().is_some_and(|label| label == *tags);
            if same_row && same_tags {
                widgets.tiers.set(existing.tiers.get());
                return;
            }
        }
        let price_row = PriceRow {
            prices: widgets.row.downgrade(),
            tags: tags.downgrade(),
            tier_label: widgets.tier_label.downgrade(),
            tiers: widgets.tiers.clone(),
        };
        self.update_row(&price_row, provider, model, lang);
        self.rows.insert(key, price_row);
    }

    pub fn row(&mut self, provider: &str, model: &str, tags: &gtk4::Label, tiers: &Rc<Cell<(bool, bool)>>, lang: Lang) -> gtk4::FlowBox {
        let row = gtk4::FlowBox::builder().selection_mode(gtk4::SelectionMode::None)
            .column_spacing(8).max_children_per_line(3).build();
        let tier_label = gtk4::Label::builder().xalign(0.0).css_classes(["dim-label"]).build();
        row.insert(&tier_label, -1);
        let price_row = PriceRow {
            prices: row.downgrade(),
            tags: tags.downgrade(),
            tier_label: tier_label.downgrade(),
            tiers: tiers.clone(),
        };
        self.update_row(&price_row, provider, model, lang);
        self.rows.insert((provider.into(), model.into()), price_row);
        row
    }

    fn route_tiers(&self, provider: &str, model: &str) -> (bool, Option<&free_api_routes::TokenPrice>) {
        let (listed_free, paid) = self.cache.as_ref()
            .map_or((false, None), |cache| cache.model(provider, model));
        (listed_free || free_api_routes::model_id_marks_free(model), paid)
    }

    pub fn prune_rows(&mut self) {
        self.rows.retain(|_, row| row.prices.upgrade().is_some());
    }

    pub fn set_free_only(&mut self, free_only: bool, lang: Lang) {
        if self.free_only == free_only {
            return;
        }
        self.free_only = free_only;
        for row in self.rows.values().filter(|row| row.tiers.get().1) {
            self.update_route_display(row, lang);
        }
    }

    fn update_route_display(&self, price_row: &PriceRow, lang: Lang) {
        let (Some(row), Some(tier_label)) = (price_row.prices.upgrade(), price_row.tier_label.upgrade()) else {
            return;
        };
        let (free, paid) = price_row.tiers.get();
        let show_paid = paid && !self.free_only;
        let tier_key = match (free, show_paid) {
            (true, true) => Some("free-api-model-tier-both"),
            (false, true) => Some("free-api-model-tier-paid"),
            (true, false) => None,
            (false, false) => Some("free-api-model-unknown"),
        };
        if let Some(key) = tier_key {
            tier_label.set_label(&i18n::t(lang, key));
        }
        let tier_cell = row.first_child();
        if let Some(cell) = &tier_cell {
            cell.set_visible(tier_key.is_some());
        }
        let mut field = tier_cell.and_then(|child| child.next_sibling());
        while let Some(child) = field {
            field = child.next_sibling();
            child.set_visible(show_paid);
        }
    }

    fn update_row(&self, price_row: &PriceRow, provider: &str, model: &str, lang: Lang) {
        let Some(row) = price_row.prices.upgrade() else { return };
        while let Some(child) = row.first_child().and_then(|child| child.next_sibling()) {
            row.remove(&child);
        }
        let (free, paid) = self.route_tiers(provider, model);
        price_row.tiers.set((free, paid.is_some()));
        if let Some(tags) = price_row.tags.upgrade() {
            let automatic_tags: Vec<_> = [
                (free, "ui-cloud-model-tag-free-tier"),
                (paid.is_some(), "ui-cloud-model-tag-paid"),
            ].into_iter().filter(|(available, _)| *available)
                .map(|(_, key)| i18n::t(lang, key)).collect();
            let markup = gtk4::glib::markup_escape_text(&automatic_tags.join(" · "));
            tags.set_markup(&format!("<small>{markup}</small>"));
            tags.set_visible(!automatic_tags.is_empty());
        }
        if let Some(price) = paid {
            let today = free_api_routes::current_price_date();
            let input = free_api_routes::effective_token_price(&price.input, &today);
            let output = free_api_routes::effective_token_price(&price.output, &today);
            for (key, price, range) in [
                ("free-api-input-label", input, self.input_range),
                ("free-api-output-label", output, self.output_range),
            ] {
                let field = gtk4::Box::new(gtk4::Orientation::Horizontal, 4);
                let caption = format!("{} {}", i18n::t(lang, key), price_amounts(&price.current));
                field.append(&gtk4::Label::builder().label(caption).xalign(0.0).selectable(true).build());
                if !price.current.is_empty() {
                    field.append(&cost_tag_cell(range, &price.current, lang));
                }
                row.insert(&field, -1);
            }
        }
        self.update_route_display(price_row, lang);
    }

    pub fn matches_price_tag(&self, provider: &str, model: &str, query: &str, lang: Lang) -> bool {
        let (free, paid) = self.route_tiers(provider, model);
        [
            (free, "free_tier", "ui-cloud-model-tag-free-tier"),
            (paid.is_some(), "paid", "ui-cloud-model-tag-paid"),
        ].into_iter().any(|(available, tag, label)| {
            available && (tag.contains(query) || i18n::t(lang, label).to_lowercase().contains(query))
        })
    }

    pub fn matches_route_tiers(
        &self, provider: &str, model: &str, free: bool, paid: bool, unknown: bool,
    ) -> bool {
        if !free && !paid && !unknown {
            return true;
        }
        let (has_free, paid_route) = self.route_tiers(provider, model);
        match (has_free, paid_route.is_some()) {
            (true, _) => free,
            (false, true) => paid,
            // Unknown pricing should not hide models from selection.
            (false, false) => true,
        }
    }

    pub fn matches_cost_tags(
        &self,
        provider: &str,
        model: &str,
        date: &str,
        input_tag: Option<&str>,
        output_tag: Option<&str>,
    ) -> bool {
        if input_tag.is_none() && output_tag.is_none() {
            return true;
        }
        let Some(price) = self.cache.as_ref().and_then(|cache| cache.model(provider, model).1) else {
            return false;
        };
        let matches = |tag: Option<&str>, amount: &str, range: CostRange| {
            tag.is_none_or(|tag| {
                let price = free_api_routes::effective_token_price(amount, date);
                range.tag(minimum_amount(&price.current)).0 == tag
            })
        };
        matches(input_tag, &price.input, self.input_range)
            && matches(output_tag, &price.output, self.output_range)
    }

    pub fn reload(prices: &Rc<RefCell<Self>>, database: PathBuf, lang: Lang) {
        let (sender, receiver) = mpsc::channel();
        if std::thread::Builder::new().spawn(move || {
            let result = free_api_routes::PriceCache::read(&database).map(|cache| {
                let today = free_api_routes::current_price_date();
                let mut input_range = CostRange::default();
                let mut output_range = CostRange::default();
                for price in cache.paid_prices() {
                    let input = free_api_routes::effective_token_price(&price.input, &today);
                    let output = free_api_routes::effective_token_price(&price.output, &today);
                    input_range.observe(minimum_amount(&input.current));
                    output_range.observe(minimum_amount(&output.current));
                }
                (cache, input_range, output_range)
            });
            let _ = sender.send(result);
        }).is_err() {
            return;
        }
        let prices = Rc::downgrade(prices);
        gtk4::glib::timeout_add_local(Duration::from_millis(75), move || {
            let Some(prices) = prices.upgrade() else { return gtk4::glib::ControlFlow::Break };
            match receiver.try_recv() {
                Ok(Ok((cache, input_range, output_range))) => {
                    let mut prices = prices.borrow_mut();
                    prices.input_range = input_range;
                    prices.output_range = output_range;
                    prices.cache = Some(cache);
                    for ((provider, model), row) in &prices.rows {
                        prices.update_row(row, provider, model, lang);
                    }
                    let on_reload = prices.on_reload.as_ref().and_then(std::rc::Weak::upgrade);
                    drop(prices);
                    if let Some(on_reload) = on_reload {
                        on_reload();
                    }
                    gtk4::glib::ControlFlow::Break
                }
                Err(mpsc::TryRecvError::Empty) => gtk4::glib::ControlFlow::Continue,
                _ => gtk4::glib::ControlFlow::Break,
            }
        });
    }
}

#[derive(Clone)]
struct PriceHistoryPanel {
    window: gtk4::Window,
    title: gtk4::Label,
    results: gtk4::Box,
    request: Rc<std::cell::Cell<u64>>,
    database: PathBuf,
    lang: Lang,
}

impl PriceHistoryPanel {
    fn new(database: PathBuf, lang: Lang) -> Self {
        let window = gtk4::Window::builder()
            .title(i18n::t(lang, "free-api-history-window"))
            .default_width(760)
            .default_height(420)
            .resizable(true)
            .hide_on_close(true)
            .destroy_with_parent(true)
            .build();
        let header = gtk4::HeaderBar::builder().show_title_buttons(true)
            .decoration_layout(":close").build();
        window.set_titlebar(Some(&header));

        let content = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
        content.set_margin_top(12);
        content.set_margin_bottom(12);
        content.set_margin_start(12);
        content.set_margin_end(12);
        let title = gtk4::Label::builder().xalign(0.0).wrap(true).css_classes(["heading"]).build();
        let results = gtk4::Box::new(gtk4::Orientation::Vertical, 4);
        let scroll = gtk4::ScrolledWindow::builder().vexpand(true).child(&results).build();
        let close = gtk4::Button::with_label(&i18n::t(lang, "common-close"));
        close.set_halign(gtk4::Align::End);
        let weak_window = window.downgrade();
        close.connect_clicked(move |_| {
            if let Some(window) = weak_window.upgrade() {
                window.close();
            }
        });
        content.append(&title);
        content.append(&scroll);
        content.append(&close);
        window.set_child(Some(&content));
        Self { window, title, results, request: Rc::new(std::cell::Cell::new(0)), database, lang }
    }

    fn show(&self, parent: Option<&gtk4::Window>, provider: &str, model: &str) {
        self.window.set_transient_for(parent);
        let lang = self.lang;
        let request = self.request.get().wrapping_add(1);
        self.request.set(request);
        self.title.set_label(&i18n::tf(lang, "free-api-history-title", &[("provider", provider), ("model", model)]));
        while let Some(child) = self.results.first_child() {
            self.results.remove(&child);
        }
        let status = gtk4::Label::builder().xalign(0.0).wrap(true).build();
        status.set_label(&i18n::t(lang, "free-api-history-loading"));
        self.results.append(&status);
        self.window.present();
        let (sender, receiver) = mpsc::channel();
        let (database, provider, model) = (self.database.clone(), provider.to_owned(), model.to_owned());
        if let Err(error) = std::thread::Builder::new().spawn(move || {
            let _ = sender.send(free_api_routes::price_history(&database, &provider, &model));
        }) {
            status.set_label(&i18n::tf(lang, "free-api-cache-error", &[("error", &error.to_string())]));
            return;
        }
        let results = self.results.downgrade();
        let latest = self.request.clone();
        gtk4::glib::timeout_add_local(Duration::from_millis(75), move || {
            let Some(results) = results.upgrade().filter(|_| latest.get() == request) else {
                return gtk4::glib::ControlFlow::Break;
            };
            match receiver.try_recv() {
                Ok(Ok(history)) => render_price_history(&results, &status, &history, lang),
                Ok(Err(error)) => status.set_label(&i18n::tf(
                    lang, "free-api-cache-error", &[("error", &error.to_string())],
                )),
                Err(mpsc::TryRecvError::Empty) => return gtk4::glib::ControlFlow::Continue,
                Err(mpsc::TryRecvError::Disconnected) => status.set_label(
                    &i18n::t(lang, "free-api-history-error"),
                ),
            }
            gtk4::glib::ControlFlow::Break
        });
    }
}

fn price_change_cell(value: &str) -> gtk4::Box {
    let cell = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    for change in value.split(" · ") {
        let label = gtk4::Label::builder().label(change).xalign(0.0).single_line_mode(true)
            .selectable(true).build();
        if change.starts_with('↑') {
            label.add_css_class("error");
        } else if change.starts_with('↓') {
            label.add_css_class("success");
        }
        cell.append(&label);
    }
    cell
}

fn render_price_history(
    results: &gtk4::Box,
    status: &gtk4::Label,
    history: &[free_api_routes::PriceObservation],
    lang: Lang,
) {
    use free_api_routes::display_token_price;
    let grid = gtk4::Grid::builder().column_spacing(12).row_spacing(6).build();
    for (column, key) in [
        (0, "free-api-history-time"), (1, "free-api-history-old-input"), (2, "free-api-history-new-input"),
        (3, "free-api-input-change"), (4, "free-api-history-old-output"),
        (5, "free-api-history-new-output"), (6, "free-api-output-change"),
    ] {
        let label = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .wrap(true).css_classes(["heading"]).build();
        grid.attach(&label, column, 0, 1, 1);
    }
    let mut row = 1;
    for pair in history.windows(2).rev() {
        let (old, new) = (&pair[0], &pair[1]);
        let (old_input, new_input) = (display_token_price(&old.input), display_token_price(&new.input));
        let (old_output, new_output) = (display_token_price(&old.output), display_token_price(&new.output));
        if old_input == new_input && old_output == new_output {
            continue;
        }
        let input_change = new.input_change.clone()
            .unwrap_or_else(|| free_api_routes::price_delta(&old.input, &new.input));
        let output_change = new.output_change.clone()
            .unwrap_or_else(|| free_api_routes::price_delta(&old.output, &new.output));
        grid.attach(&price_change_cell(&input_change), 3, row, 1, 1);
        grid.attach(&price_change_cell(&output_change), 6, row, 1, 1);
        for (column, value) in [
            (0, new.checked_at.clone()), (1, old_input), (2, new_input),
            (4, old_output), (5, new_output),
        ] {
            let label = gtk4::Label::builder().label(value).xalign(0.0).wrap(true)
                .wrap_mode(gtk4::pango::WrapMode::WordChar).selectable(true).build();
            grid.attach(&label, column, row, 1, 1);
        }
        row += 1;
    }
    if row == 1 {
        status.set_label(&i18n::t(lang, "free-api-history-empty"));
    } else {
        results.remove(status);
        results.append(&grid);
    }
}

pub fn build(database: PathBuf, lang: Lang, on_refresh: impl Fn() + 'static) -> gtk4::Box {
    let page = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let tabs = gtk4::Notebook::new();
    tabs.set_vexpand(true);
    let groups = append_provider_tab(&tabs, lang, "free-api-tab-free", free_api_routes::sources(), None);
    let paid_groups = append_provider_tab(&tabs, lang, "free-api-tab-paid", free_api_routes::paid_sources(), None);
    let history = PriceHistoryPanel::new(database.clone(), lang);
    let comparison = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let comparison_scroll = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hscrollbar_policy(gtk4::PolicyType::Always)
        .child(&comparison)
        .build();
    let comparison_page = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    let sort_order = crate::ui::combo_box_text();
    sort_order.set_halign(gtk4::Align::Start);
    let sort_label = i18n::t(lang, "free-api-sort-label");
    sort_order.update_property(&[gtk4::accessible::Property::Label(&sort_label)]);
    for (id, label) in [
        ("provider", "free-api-sort-provider"),
        ("cheapest", "free-api-cheapest-first"),
        ("input", "free-api-sort-paid-input"),
        ("output", "free-api-sort-paid-output"),
    ] {
        sort_order.append(Some(id), &i18n::t(lang, label));
    }
    sort_order.set_active_id(Some("provider"));
    let search_label = i18n::t(lang, "free-api-comparison-search");
    let search = gtk4::SearchEntry::builder().placeholder_text(&search_label).build();
    search.update_property(&[gtk4::accessible::Property::Label(&search_label)]);
    comparison_page.append(&search);
    comparison_page.append(&sort_order);
    comparison_page.append(&comparison_scroll);
    let comparison_label = gtk4::Label::new(Some(&i18n::t(lang, "free-api-tab-compare")));
    let comparison_index = tabs.append_page(&comparison_page, Some(&comparison_label));
    let free_snapshots = Rc::new(RefCell::new(BTreeMap::<String, Snapshot>::new()));
    let paid_snapshots = Rc::new(RefCell::new(BTreeMap::<String, PaidSnapshot>::new()));
    let comparison_dirty = Rc::new(std::cell::Cell::new(true));
    let refresh_comparison = {
        let tabs = tabs.downgrade();
        let sort_order = sort_order.downgrade();
        let search = search.downgrade();
        let free_snapshots = free_snapshots.clone();
        let paid_snapshots = paid_snapshots.clone();
        let dirty = comparison_dirty.clone();
        move || {
            if tabs.upgrade().and_then(|tabs| tabs.current_page()) == Some(comparison_index) && dirty.replace(false) {
                let (Some(sort_order), Some(search)) = (sort_order.upgrade(), search.upgrade()) else {
                    return;
                };
                show_comparison(&comparison, &free_snapshots.borrow(), &paid_snapshots.borrow(),
                    &history, lang, &sort_order, search.text().trim());
            }
        }
    };
    {
        let refresh_comparison = refresh_comparison.clone();
        tabs.connect_switch_page(move |_, _, index| {
            if index == comparison_index {
                let refresh = refresh_comparison.clone();
                gtk4::glib::idle_add_local_once(move || refresh());
            }
        });
    }
    {
        let comparison_dirty = comparison_dirty.clone();
        let refresh_comparison = refresh_comparison.clone();
        sort_order.connect_changed(move |_| {
            comparison_dirty.set(true);
            refresh_comparison();
        });
    }
    {
        let comparison_dirty = comparison_dirty.clone();
        let refresh_comparison = refresh_comparison.clone();
        search.connect_search_changed(move |_| {
            comparison_dirty.set(true);
            refresh_comparison();
        });
    }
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
    let start = move |button: &gtk4::Button, fetch_updates: bool| {
        let (sender, receiver) = mpsc::channel();
        let database = database.clone();
        let spawn = std::thread::Builder::new().spawn(move || {
            if fetch_updates {
                free_api_routes::refresh(&database, sender);
            } else {
                free_api_routes::load_cached(&database, sender);
            }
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
        let free_snapshots = free_snapshots.clone();
        let paid_snapshots = paid_snapshots.clone();
        let refresh_comparison = refresh_comparison.clone();
        let comparison_dirty = comparison_dirty.clone();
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
                    for (provider, group) in groups.iter() {
                        if let Some(snapshot) = cached.get(*provider) {
                            show_snapshot(group, snapshot, lang);
                        } else {
                            while let Some(child) = group.first_child() {
                                group.remove(&child);
                            }
                        }
                    }
                    *free_snapshots.borrow_mut() = cached;
                    comparison_dirty.set(true);
                }
                Ok(Update::CachedPaid(cached)) => {
                    for (provider, group) in paid_groups.iter() {
                        if let Some(snapshot) = cached.get(*provider) {
                            show_paid_snapshot(group, snapshot, lang);
                        } else {
                            while let Some(child) = group.first_child() {
                                group.remove(&child);
                            }
                        }
                    }
                    *paid_snapshots.borrow_mut() = cached;
                    comparison_dirty.set(true);
                    refresh_comparison();
                }
                Ok(Update::UpdatedPaid(provider, snapshot)) => {
                    if let Some(group) = paid_groups.get(provider) {
                        show_paid_snapshot(group, &snapshot, lang);
                    }
                    paid_snapshots.borrow_mut().insert(provider.into(), snapshot);
                    comparison_dirty.set(true);
                }
                Ok(Update::FailedPaid(provider, error)) => {
                    errors.push(i18n::tf(lang, "free-api-paid-error", &[("provider", provider), ("error", &error)]));
                }
                Ok(Update::Fetching(provider)) => {
                    status.set_label(&i18n::tf(lang, "free-api-fetching-all", &[("provider", provider)]));
                }
                Ok(Update::Updated(provider, snapshot)) => {
                    if let Some(group) = groups.get(provider) {
                        show_snapshot(group, &snapshot, lang);
                    }
                    free_snapshots.borrow_mut().insert(provider.into(), snapshot);
                    comparison_dirty.set(true);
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
                        if fetch_updates { i18n::t(lang, "free-api-updated-all") } else { String::new() }
                    } else {
                        errors.join("\n")
                    };
                    status.set_label(&text);
                    refresh_comparison();
                    on_refresh();
                    return gtk4::glib::ControlFlow::Break;
                }
            }
            gtk4::glib::ControlFlow::Continue
        });
    };
    let start = Rc::new(start);
    let load_cached = start.clone();
    let refresh_button = refresh.downgrade();
    page.connect_map(move |_| {
        if let Some(button) = refresh_button.upgrade().filter(|button| button.is_sensitive()) {
            load_cached(&button, false);
        }
    });
    refresh.connect_clicked(move |button| start(button, true));
    page
}

fn append_provider_tab(
    notebook: &gtk4::Notebook,
    lang: Lang,
    label: &str,
    sources: impl Iterator<Item = (&'static str, &'static str)>,
    header: Option<&gtk4::Box>,
) -> BTreeMap<&'static str, gtk4::Box> {
    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 12);
    let scroll = gtk4::ScrolledWindow::builder().vexpand(true)
        .hscrollbar_policy(gtk4::PolicyType::Automatic).child(&list).build();
    let tab = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    if let Some(header) = header {
        tab.append(header);
    }
    if label == "free-api-tab-free" {
        tab.append(&gtk4::Label::builder()
            .label(i18n::t(lang, "free-api-public-limits"))
            .xalign(0.0).wrap(true).build());
    }
    tab.append(&scroll);
    notebook.append_page(&tab, Some(&gtk4::Label::new(Some(&i18n::t(lang, label)))));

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

fn price_amounts(amounts: &[String]) -> String {
    if amounts.is_empty() { "—".into() } else { amounts.join(" · ") }
}

fn price_details(
    input: &free_api_routes::EffectiveTokenPrice,
    output: &free_api_routes::EffectiveTokenPrice,
    lang: Lang,
) -> (String, String, String, String) {
    let dates: Vec<_> = input.dates.union(&output.dates).cloned().collect();
    let terms = [("free-api-input-label", input), ("free-api-output-label", output)]
        .into_iter().filter(|(_, price)| !price.terms.is_empty())
        .map(|(key, price)| format!("{}: {}", i18n::t(lang, key), price.terms.join(" · ")))
        .collect::<Vec<_>>().join("  |  ");
    (
        price_amounts(&input.future),
        price_amounts(&output.future),
        if dates.is_empty() { "—".into() } else { dates.join(" · ") },
        terms,
    )
}

fn show_paid_snapshot(group: &gtk4::Box, snapshot: &PaidSnapshot, lang: Lang) {
    while let Some(child) = group.first_child() {
        group.remove(&child);
    }
    let timestamp = i18n::tf(lang, "free-api-checked", &[("time", &snapshot.checked_at)]);
    group.append(&gtk4::Label::builder().label(timestamp).xalign(0.0).single_line_mode(true).build());
    let grid = gtk4::Grid::builder().column_spacing(14).row_spacing(6).build();
    for (column, key) in [
        (0, "free-api-model"),
        (1, "free-api-model-id"),
        (2, "free-api-input-price"),
        (3, "free-api-output-price"),
        (4, "free-api-future-input"),
        (5, "free-api-future-output"),
        (6, "free-api-effective-date"),
        (7, "free-api-price-terms"),
    ] {
        let header = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .single_line_mode(true).css_classes(["heading"]).build();
        grid.attach(&header, column, 0, 1, 1);
    }
    let today = free_api_routes::current_price_date();
    for (index, (id, price)) in snapshot.models.iter().enumerate() {
        let input = free_api_routes::effective_token_price(&price.input, &today);
        let output = free_api_routes::effective_token_price(&price.output, &today);
        let (future_input, future_output, dates, terms) = price_details(&input, &output, lang);
        for (column, text) in [
            (0, price.name.clone()), (1, id.clone()),
            (2, price_amounts(&input.current)), (3, price_amounts(&output.current)),
            (4, future_input), (5, future_output), (6, dates), (7, terms),
        ] {
            let label = gtk4::Label::builder().label(text).xalign(0.0).single_line_mode(true)
                .selectable(true)
                .hexpand(column < 2).build();
            grid.attach(&label, column, index as i32 + 1, 1, 1);
        }
    }
    group.append(&grid);
}

fn show_snapshot(group: &gtk4::Box, snapshot: &Snapshot, lang: Lang) {
    while let Some(child) = group.first_child() {
        group.remove(&child);
    }
    let timestamp = i18n::tf(lang, "free-api-checked", &[("time", &snapshot.checked_at)]);
    group.append(&gtk4::Label::builder().label(timestamp).xalign(0.0).single_line_mode(true).build());
    let grid = gtk4::Grid::builder().column_spacing(14).row_spacing(6).build();
    for (column, key) in [
        (0, "free-api-model"), (1, "free-api-model-id"), (2, "free-api-rate-limits"),
    ] {
        let header = gtk4::Label::builder().label(i18n::t(lang, key)).xalign(0.0)
            .single_line_mode(true).css_classes(["heading"]).build();
        grid.attach(&header, column, 0, 1, 1);
    }
    for (index, (id, route)) in snapshot.models.iter().enumerate() {
        let name = if route.name.is_empty() { id } else { &route.name };
        let unknown = i18n::t(lang, "free-api-rate-limits-unknown");
        let limits = if route.limits.is_empty() { &unknown } else { &route.limits };
        for (column, text) in [(0, name), (1, id), (2, limits)] {
            let label = gtk4::Label::builder().label(text).xalign(0.0).single_line_mode(true)
                .selectable(true)
                .hexpand(true).build();
            grid.attach(&label, column, index as i32 + 1, 1, 1);
        }
    }
    group.append(&grid);
}

fn show_comparison(
    group: &gtk4::Box,
    free_snapshots: &BTreeMap<String, Snapshot>,
    paid_snapshots: &BTreeMap<String, PaidSnapshot>,
    history: &PriceHistoryPanel,
    lang: Lang,
    sort_picker: &gtk4::ComboBoxText,
    query: &str,
) {
    let order = sort_picker.active_id();
    let sort_order = order.as_deref().unwrap_or("provider");
    let query = query.to_lowercase();
    while let Some(child) = group.first_child() {
        group.remove(&child);
    }
    let grid = gtk4::Grid::builder()
        .column_spacing(14)
        .row_spacing(6)
        .width_request(1360)
        .build();
    for (column, key) in [
        (0, "free-api-provider"), (1, "free-api-model"), (2, "free-api-model-id"),
        (3, "free-api-comparison-free"),
        (4, "free-api-input-price"), (5, "free-api-input-cost-tag"), (6, "free-api-input-change"),
        (7, "free-api-output-price"), (8, "free-api-output-cost-tag"), (9, "free-api-output-change"),
        (10, "free-api-future-input"), (11, "free-api-future-output"),
        (12, "free-api-effective-date"), (13, "free-api-price-terms"),
        (14, "free-api-free-source"), (15, "free-api-paid-source"),
    ] {
        let label = i18n::t(lang, key);
        if column == 4 {
            let button = gtk4::Button::with_label(&label);
            button.set_tooltip_text(Some(&i18n::t(lang, "free-api-sort-paid-input")));
            let picker = sort_picker.downgrade();
            button.connect_clicked(move |_| {
                if let Some(picker) = picker.upgrade() {
                    picker.set_active_id(Some("input"));
                }
            });
            grid.attach(&button, column, 0, 1, 1);
        } else {
            let heading = gtk4::Label::builder().label(label).xalign(0.0)
                .single_line_mode(true).css_classes(["heading"]).build();
            grid.attach(&heading, column, 0, 1, 1);
        }
    }
    let unknown = i18n::t(lang, "free-api-rate-limits-unknown");
    let missing = "—";
    let today = free_api_routes::current_price_date();
    let mut rows = Vec::new();
    let mut input_range = CostRange::default();
    let mut output_range = CostRange::default();
    for (provider, _) in free_api_routes::paid_sources() {
        let free = free_snapshots.get(provider);
        let paid = paid_snapshots.get(provider);
        let mut models = BTreeMap::new();
        if let Some(free) = free {
            for (id, route) in &free.models {
                let comparison_id = if provider == "OpenRouter" {
                    id.strip_suffix(":free").filter(|base| paid.is_some_and(|paid| paid.models.contains_key(*base)))
                        .unwrap_or(id)
                } else {
                    id
                };
                models.entry(comparison_id).or_insert((None, None)).0 = Some((id.as_str(), route));
            }
        }
        if let Some(paid) = paid {
            for (id, price) in &paid.models {
                models.entry(id.as_str()).or_insert((None, None)).1 = Some(price);
            }
        }
        let provider_matches = provider.to_lowercase().contains(&query);
        let matches_query = |text: &str| text.to_lowercase().contains(&query);
        for (id, (free, price)) in models {
            let input = price.map(|price| free_api_routes::effective_token_price(&price.input, &today)).unwrap_or_default();
            let output = price.map(|price| free_api_routes::effective_token_price(&price.output, &today)).unwrap_or_default();
            let input_amount = minimum_amount(&input.current);
            let output_amount = minimum_amount(&output.current);
            input_range.observe(input_amount);
            output_range.observe(output_amount);
            if !(provider_matches || matches_query(id)
                || free.is_some_and(|(free_id, route)| matches_query(free_id) || matches_query(&route.name))
                || price.is_some_and(|price| matches_query(&price.name)))
            {
                continue;
            }
            if matches!(sort_order, "input" | "output") && price.is_none() {
                continue;
            }
            let previous = paid.and_then(|snapshot| snapshot.previous.get(id));
            let rank = match sort_order {
                "input" => input_amount,
                "output" => output_amount,
                "cheapest" if free.is_some() => 0.0,
                "cheapest" => input_amount + output_amount,
                _ => 0.0,
            };
            rows.push((rank, provider, id, free, price, previous, input, output));
        }
    }
    if sort_order != "provider" {
        rows.sort_by(|left, right| left.0.total_cmp(&right.0));
    }
    for (index, (_, provider, id, free, price, previous, input, output)) in rows.into_iter().enumerate() {
        let row = index as i32 + 1;
        let name = free.map(|(_, route)| route.name.as_str()).filter(|name| !name.is_empty())
            .or_else(|| price.map(|price| price.name.as_str())).unwrap_or(id);
        let free_route = free.map_or_else(|| missing.to_owned(), |(route, model)| {
            let limits = if model.limits.is_empty() { &unknown } else { &model.limits };
            format!("{route} · {limits}")
        });
        let (future_input, future_output, dates, terms) = price_details(&input, &output, lang);
        let input_change = price.zip(previous).map_or_else(|| missing.to_owned(), |(price, previous)| {
            free_api_routes::price_delta(&previous.0, &price.input)
        });
        let output_change = price.zip(previous).map_or_else(|| missing.to_owned(), |(price, previous)| {
            free_api_routes::price_delta(&previous.1, &price.output)
        });
        let provider_cell = gtk4::Box::new(gtk4::Orientation::Horizontal, 4);
        let provider_label = gtk4::Label::builder().label(provider).xalign(0.0).single_line_mode(true).build();
        provider_cell.append(&provider_label);
        if previous.is_some() {
            let history_label = i18n::t(lang, "free-api-history-window");
            let select = gtk4::Button::builder()
                .icon_name("document-open-recent-symbolic")
                .tooltip_text(&history_label)
                .valign(gtk4::Align::Start)
                .build();
            let accessible_name = format!("{history_label}: {provider} / {id}");
            select.update_property(&[gtk4::accessible::Property::Label(&accessible_name)]);
            let (history, provider_id, model_id) = (history.clone(), provider.to_owned(), id.to_owned());
            select.connect_clicked(move |button| {
                let parent = button.root().and_downcast::<gtk4::Window>();
                history.show(parent.as_ref(), &provider_id, &model_id);
            });
            provider_cell.append(&select);
        }
        grid.attach(&provider_cell, 0, row, 1, 1);
        for (column, value) in [(1, name), (2, id)] {
            let label = gtk4::Label::builder().label(value).tooltip_text(value).xalign(0.0)
                .single_line_mode(true).selectable(true).build();
            grid.attach(&label, column, row, 1, 1);
        }
        for (column, snapshot, source) in [
            (14, free_snapshots.get(provider).and_then(|item| item.model_checked_at.get(id)).map(String::as_str),
                free_api_routes::sources().find(|(name, _)| *name == provider)),
            (15, paid_snapshots.get(provider).and_then(|item| item.model_checked_at.get(id)).map(String::as_str),
                free_api_routes::paid_sources().find(|(name, _)| *name == provider)),
        ] {
            if let (Some(time), Some((_, url))) = (snapshot, source) {
                let link = gtk4::LinkButton::with_label(url, time);
                link.set_halign(gtk4::Align::Start);
                link.set_tooltip_text(Some(url));
                grid.attach(&link, column, row, 1, 1);
            }
        }
        grid.attach(&cost_tag_cell(input_range, &input.current, lang), 5, row, 1, 1);
        grid.attach(&price_change_cell(&input_change), 6, row, 1, 1);
        grid.attach(&cost_tag_cell(output_range, &output.current, lang), 8, row, 1, 1);
        grid.attach(&price_change_cell(&output_change), 9, row, 1, 1);
        for (column, value) in [
            (3, free_route), (4, price_amounts(&input.current)), (7, price_amounts(&output.current)),
            (10, future_input), (11, future_output), (12, dates), (13, terms),
        ] {
            let label = gtk4::Label::builder().label(value).xalign(0.0).single_line_mode(true)
                .selectable(true).build();
            grid.attach(&label, column, row, 1, 1);
        }
    }
    group.append(&grid);
}

#[derive(Clone, Copy, Default)]
struct CostRange(Option<(f64, f64)>);

impl CostRange {
    fn observe(&mut self, price: f64) {
        if price.is_finite() {
            self.0 = Some(self.0.map_or((price, price), |(low, high)| {
                (low.min(price), high.max(price))
            }));
        }
    }

    fn tag(self, price: f64) -> (&'static str, &'static str) {
        match self.0.filter(|_| price.is_finite()) {
            Some((low, _)) if price == low => ("lowest_cost", "success"),
            Some((_, high)) if price == high => ("highest_cost", "error"),
            Some(_) => ("typical_cost", "warning"),
            None => ("—", "dim-label"),
        }
    }
}

pub(super) fn cost_tag_label(lang: Lang, tag: &str) -> String {
    if tag == "—" {
        return tag.into();
    }
    i18n::t(lang, &format!("free-api-cost-{}", tag.replace('_', "-")))
}

fn cost_tag_cell(range: CostRange, amounts: &[String], lang: Lang) -> gtk4::Label {
    let (tag, style) = range.tag(minimum_amount(amounts));
    gtk4::Label::builder().label(cost_tag_label(lang, tag)).xalign(0.0).single_line_mode(true)
        .selectable(true).css_classes([style]).build()
}

fn minimum_amount(amounts: &[String]) -> f64 {
    amounts.iter().filter_map(|price| price.strip_prefix('$')?.parse::<f64>().ok())
        .filter(|value| value.is_finite() && *value >= 0.0)
        .min_by(f64::total_cmp)
        .unwrap_or(f64::INFINITY)
}
