use gtk4::prelude::*;
use libadwaita as adw;
use adw::prelude::*;

use crate::i18n::{self, Lang};
use crate::services::catalog_defaults::{self, CatalogDefaults, CountryDefault, RegionDefault, TierDefault};

pub fn present(
    parent: &impl IsA<gtk4::Window>,
    lang: Lang,
    on_saved: impl Fn(CatalogDefaults) + 'static,
) {
    let t = i18n::I18n::new(lang);
    let window = adw::Window::builder()
        .transient_for(parent)
        .modal(true)
        .title(t.text("ui-catalog-defaults-title"))
        .default_width(860)
        .default_height(640)
        .build();

    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    let header = adw::HeaderBar::new();
    header.set_title_widget(Some(&gtk4::Label::new(Some(&t.text("ui-catalog-defaults-title")))));
    root.append(&header);

    let status = gtk4::Label::builder()
        .label(&t.text("ui-catalog-defaults-hint"))
        .xalign(0.0)
        .wrap(true)
        .margin_top(8)
        .margin_bottom(8)
        .margin_start(12)
        .margin_end(12)
        .build();
    root.append(&status);

    let scroller = gtk4::ScrolledWindow::builder().vexpand(true).hexpand(true).build();
    let content = gtk4::Box::new(gtk4::Orientation::Vertical, 16);
    content.set_margin_top(12);
    content.set_margin_bottom(12);
    content.set_margin_start(12);
    content.set_margin_end(12);
    scroller.set_child(Some(&content));
    root.append(&scroller);

    let defaults = catalog_defaults::load_defaults();

    // --- Default tiers ---
    let tiers_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let tiers_frame = section_frame(&t.text("ui-catalog-defaults-tiers"), &tiers_box);
    content.append(&tiers_frame);
    let tier_rows: std::rc::Rc<std::cell::RefCell<Vec<TierRow>>> = Default::default();
    let add_tier = gtk4::Button::with_label(&t.text("ui-catalog-defaults-add-tier"));
    tiers_box.append(&add_tier);
    {
        let rows = tier_rows.clone();
        let box_ = tiers_box.clone();
        let lang = lang;
        add_tier.connect_clicked(move |_| {
            append_tier_row(&box_, &rows, lang, TierDefault { id: String::new(), label_en: String::new(), label_fi: String::new() });
        });
    }
    for tier in defaults.default_tiers {
        append_tier_row(&tiers_box, &tier_rows, lang, tier);
    }

    // --- Countries ---
    let countries_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let countries_frame = section_frame(&t.text("ui-catalog-defaults-countries"), &countries_box);
    content.append(&countries_frame);
    let country_rows: std::rc::Rc<std::cell::RefCell<Vec<CountryRow>>> = Default::default();
    let add_country = gtk4::Button::with_label(&t.text("ui-catalog-defaults-add-country"));
    countries_box.append(&add_country);
    {
        let rows = country_rows.clone();
        let box_ = countries_box.clone();
        add_country.connect_clicked(move |_| {
            append_country_row(&box_, &rows, CountryDefault { name_en: String::new(), name_fi: String::new() });
        });
    }
    for country in defaults.countries {
        append_country_row(&countries_box, &country_rows, country);
    }

    // --- Regions ---
    let regions_box = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    let regions_frame = section_frame(&t.text("ui-catalog-defaults-regions"), &regions_box);
    content.append(&regions_frame);
    let region_rows: std::rc::Rc<std::cell::RefCell<Vec<RegionRow>>> = Default::default();
    let add_region = gtk4::Button::with_label(&t.text("ui-catalog-defaults-add-region"));
    regions_box.append(&add_region);
    {
        let rows = region_rows.clone();
        let box_ = regions_box.clone();
        add_region.connect_clicked(move |_| {
            append_region_row(&box_, &rows, RegionDefault { id: String::new(), label_en: String::new(), label_fi: String::new() });
        });
    }
    for region in defaults.regions {
        append_region_row(&regions_box, &region_rows, region);
    }

    // Actions
    let actions = gtk4::Box::new(gtk4::Orientation::Horizontal, 8);
    actions.set_margin_top(8);
    actions.set_margin_bottom(12);
    actions.set_margin_start(12);
    actions.set_margin_end(12);
    actions.set_halign(gtk4::Align::End);
    let save = gtk4::Button::with_label(&t.text("common-save"));
    save.add_css_class("suggested-action");
    let close = gtk4::Button::with_label(&t.text("common-cancel"));
    actions.append(&close);
    actions.append(&save);
    root.append(&actions);

    let status_c = status.clone();
    let window_c = window.clone();
    close.connect_clicked(move |_| window_c.close());

    let on_saved = std::rc::Rc::new(on_saved);
    save.connect_clicked(move |_| {
        let defaults = CatalogDefaults {
            default_tiers: tier_rows.borrow().iter().map(|r| TierDefault {
                id: r.id.text().to_string(),
                label_en: r.label_en.text().to_string(),
                label_fi: r.label_fi.text().to_string(),
            }).collect(),
            countries: country_rows.borrow().iter().map(|r| CountryDefault {
                name_en: r.name_en.text().to_string(),
                name_fi: r.name_fi.text().to_string(),
            }).collect(),
            regions: region_rows.borrow().iter().map(|r| RegionDefault {
                id: r.id.text().to_string(),
                label_en: r.label_en.text().to_string(),
                label_fi: r.label_fi.text().to_string(),
            }).collect(),
        }.normalized();
        match catalog_defaults::save_defaults(&defaults) {
            Ok(path) => {
                status_c.set_label(&format!("{} {}", t.text("ui-catalog-defaults-saved"), path.display()));
                on_saved(defaults);
            }
            Err(error) => {
                status_c.set_label(&format!("{} {error}", t.text("ui-catalog-defaults-save-failed")));
            }
        }
    });

    window.set_content(Some(&root));
    window.present();
}

#[derive(Clone)]
struct TierRow { row: gtk4::Box, id: gtk4::Entry, label_en: gtk4::Entry, label_fi: gtk4::Entry }
#[derive(Clone)]
struct CountryRow { row: gtk4::Box, name_en: gtk4::Entry, name_fi: gtk4::Entry }
#[derive(Clone)]
struct RegionRow { row: gtk4::Box, id: gtk4::Entry, label_en: gtk4::Entry, label_fi: gtk4::Entry }

fn section_frame(title: &str, content: &gtk4::Box) -> gtk4::Frame {
    let outer = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    outer.set_margin_top(8);
    outer.set_margin_bottom(8);
    outer.set_margin_start(8);
    outer.set_margin_end(8);
    outer.append(&gtk4::Label::builder().label(title).xalign(0.0).css_classes(["heading"]).build());
    outer.append(content);
    let frame = gtk4::Frame::new(None);
    frame.set_child(Some(&outer));
    frame
}

fn labeled_entry(placeholder: &str, value: &str, width: i32) -> gtk4::Entry {
    let e = gtk4::Entry::builder().placeholder_text(placeholder).hexpand(true).build();
    e.set_width_chars(width);
    e.set_text(value);
    e
}

fn append_tier_row(parent: &gtk4::Box, rows: &std::rc::Rc<std::cell::RefCell<Vec<TierRow>>>, _lang: Lang, tier: TierDefault) {
    let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    let id = labeled_entry("id (free)", &tier.id, 10);
    let label_en = labeled_entry("Label EN", &tier.label_en, 16);
    let label_fi = labeled_entry("Label FI", &tier.label_fi, 16);
    let remove = gtk4::Button::with_label("✕");
    row.append(&id);
    row.append(&label_en);
    row.append(&label_fi);
    row.append(&remove);
    insert_before_last(parent, &row);
    let row_data = TierRow { row: row.clone(), id, label_en, label_fi };
    rows.borrow_mut().push(row_data.clone());
    let rows_c = rows.clone();
    let row_c = row.clone();
    let parent_c = parent.clone();
    remove.connect_clicked(move |_| {
        rows_c.borrow_mut().retain(|r| r.row != row_c);
        parent_c.remove(&row_c);
    });
}

fn append_country_row(parent: &gtk4::Box, rows: &std::rc::Rc<std::cell::RefCell<Vec<CountryRow>>>, country: CountryDefault) {
    let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    let name_en = labeled_entry("Name EN", &country.name_en, 18);
    let name_fi = labeled_entry("Name FI", &country.name_fi, 18);
    let remove = gtk4::Button::with_label("✕");
    row.append(&name_en);
    row.append(&name_fi);
    row.append(&remove);
    insert_before_last(parent, &row);
    let row_data = CountryRow { row: row.clone(), name_en, name_fi };
    rows.borrow_mut().push(row_data.clone());
    let rows_c = rows.clone();
    let row_c = row.clone();
    let parent_c = parent.clone();
    remove.connect_clicked(move |_| {
        rows_c.borrow_mut().retain(|r| r.row != row_c);
        parent_c.remove(&row_c);
    });
}

fn append_region_row(parent: &gtk4::Box, rows: &std::rc::Rc<std::cell::RefCell<Vec<RegionRow>>>, region: RegionDefault) {
    let row = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
    let id = labeled_entry("id (europe)", &region.id, 10);
    let label_en = labeled_entry("Label EN", &region.label_en, 16);
    let label_fi = labeled_entry("Label FI", &region.label_fi, 16);
    let remove = gtk4::Button::with_label("✕");
    row.append(&id);
    row.append(&label_en);
    row.append(&label_fi);
    row.append(&remove);
    insert_before_last(parent, &row);
    let row_data = RegionRow { row: row.clone(), id, label_en, label_fi };
    rows.borrow_mut().push(row_data.clone());
    let rows_c = rows.clone();
    let row_c = row.clone();
    let parent_c = parent.clone();
    remove.connect_clicked(move |_| {
        rows_c.borrow_mut().retain(|r| r.row != row_c);
        parent_c.remove(&row_c);
    });
}

fn insert_before_last(parent: &gtk4::Box, row: &gtk4::Box) {
    if let Some(last) = parent.last_child() {
        // last is expected to be the "Add" button
        let prev = last.prev_sibling();
        match prev {
            Some(ref p) => parent.insert_child_after(row, Some(p)),
            None => parent.prepend(row),
        }
    } else {
        parent.append(row);
    }
}
