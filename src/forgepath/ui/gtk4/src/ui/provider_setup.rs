use gtk4::prelude::*;
use libadwaita as adw;
use libadwaita::prelude::*;

use crate::ui::{cloud_provider, local_setup, strings::Strings};

pub fn present(parent: &gtk4::Window, s: &Strings, on_provider_saved: impl Fn() + Clone + 'static) {
    let t = crate::i18n::I18n::new(s.lang);
    let (window, page) = build_window(parent, &t.text("providers-add-provider-title"));

    let setup = gtk4::Button::with_label(&t.text("ui-set-up-for-me"));
    setup.add_css_class("suggested-action");
    page.append(&setup);

    let connect = gtk4::Button::with_label(&t.text("providers-connect-existing"));
    page.append(&connect);

    let cloud = gtk4::Button::with_label(&t.text("providers-cloud-provider"));
    page.append(&cloud);

    for action in [&setup, &connect] {
        let strings = s.clone();
        let dialog = window.downgrade();
        let on_saved = on_provider_saved.clone();
        action.connect_clicked(move |_| {
            if let Some(window) = dialog.upgrade() {
                local_setup::present(window.upcast_ref(), &strings, None, true, on_saved.clone());
            }
        });
    }

    let strings = s.clone();
    let cloud_window = window.downgrade();
    cloud.connect_clicked(move |_| {
        if let Some(window) = cloud_window.upgrade() {
            cloud_provider::present(
                window.upcast_ref(),
                &strings,
                None,
                true,
                on_provider_saved.clone(),
            );
        }
    });
    window.present();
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
