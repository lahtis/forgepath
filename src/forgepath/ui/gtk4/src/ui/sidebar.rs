use gtk4::prelude::*;

use crate::i18n::Lang;

#[derive(Clone)]
pub struct SidebarParts {
    pub root: gtk4::Widget,
    pub recent_list: gtk4::ListBox,
    pub new_chat_button: gtk4::Button,
    pub chat_list: gtk4::ListBox,
}

impl SidebarParts {
    pub fn set_recent_projects(&self, projects: &[String], empty_label: &str) {
        let mut child = self.recent_list.first_child();
        while let Some(c) = child {
            child = c.next_sibling();
            self.recent_list.remove(&c);
        }
        if projects.is_empty() {
            let row = gtk4::Label::builder()
                .label(empty_label)
                .halign(gtk4::Align::Start)
                .margin_top(8)
                .margin_bottom(8)
                .margin_start(8)
                .margin_end(8)
                .css_classes(["dim-label"])
                .build();
            let wrapper = gtk4::ListBoxRow::new();
            wrapper.set_activatable(false);
            wrapper.set_selectable(false);
            wrapper.set_child(Some(&row));
            self.recent_list.append(&wrapper);
            return;
        }
        for p in projects {
            let row = gtk4::ListBoxRow::new();
            let display = std::path::Path::new(p)
                .file_name()
                .and_then(|n| n.to_str())
                .filter(|n| !n.is_empty())
                .unwrap_or(p);
            let label = gtk4::Label::builder()
                .label(display)
                .halign(gtk4::Align::Start)
                .margin_top(8)
                .margin_bottom(8)
                .margin_start(8)
                .margin_end(8)
                .ellipsize(gtk4::pango::EllipsizeMode::End)
                .build();
            row.set_child(Some(&label));
            row.set_widget_name(p);
            row.set_tooltip_text(Some(p));
            self.recent_list.append(&row);
        }
    }
}

pub fn build(lang: Lang, provider_picker: &gtk4::MenuButton) -> SidebarParts {
    let t = crate::i18n::I18n::new(lang);
    let container = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    container.set_margin_top(12);
    container.set_margin_bottom(12);
    container.set_margin_start(12);
    container.set_margin_end(12);

    let title = gtk4::Label::builder()
        .label(&t.text("ui-app-title"))
        .halign(gtk4::Align::Start)
        .css_classes(["title-2"])
        .build();
    container.append(&title);

    let recent_label = gtk4::Label::builder()
        .label(&t.text("chat-recent-projects"))
        .halign(gtk4::Align::Start)
        .margin_top(12)
        .css_classes(["heading"])
        .build();
    container.append(&recent_label);

    let recent_list = gtk4::ListBox::new();
    recent_list.add_css_class("boxed-list");
    recent_list.set_selection_mode(gtk4::SelectionMode::Single);
    container.append(&recent_list);

    let new_chat_button = gtk4::Button::with_label(&t.text("chat-new-chat"));
    new_chat_button.set_sensitive(false);
    container.append(&new_chat_button);

    let chat_list = gtk4::ListBox::new();
    chat_list.add_css_class("boxed-list");
    container.append(&chat_list);

    let scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hscrollbar_policy(gtk4::PolicyType::Never)
        .child(&container)
        .build();
    let root = gtk4::Box::new(gtk4::Orientation::Vertical, 0);
    root.append(&scroller);
    provider_picker.set_margin_start(12);
    provider_picker.set_margin_bottom(12);
    root.append(provider_picker);
    SidebarParts {
        root: root.upcast(),
        recent_list,
        new_chat_button,
        chat_list,
    }
}
