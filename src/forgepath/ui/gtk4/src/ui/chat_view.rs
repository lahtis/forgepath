use gtk4::prelude::*;

#[derive(Clone)]
pub struct ChatView {
    pub root: gtk4::Widget,
    list: gtk4::Box,
    scroller: gtk4::ScrolledWindow,
}

impl ChatView {
    pub fn append_message(&self, role: &str, text: &str) {
        let row = gtk4::Box::new(gtk4::Orientation::Vertical, 2);
        row.set_margin_top(4);
        row.set_margin_bottom(4);
        row.set_margin_start(4);
        row.set_margin_end(4);

        let role_label = gtk4::Label::builder()
            .label(role)
            .halign(gtk4::Align::Start)
            .css_classes(["caption", "dim-label"])
            .build();
        let body = gtk4::Label::builder()
            .label(text)
            .halign(gtk4::Align::Start)
            .valign(gtk4::Align::Start)
            .selectable(true)
            .wrap(true)
            .xalign(0.0)
            .build();
        row.append(&role_label);
        row.append(&body);
        self.list.append(&row);

        // Scroll to bottom.
        let adj = self.scroller.vadjustment();
        adj.set_value(adj.upper() - adj.page_size());
    }

    pub fn clear(&self) {
        while let Some(child) = self.list.first_child() {
            self.list.remove(&child);
        }
    }
}

pub fn build() -> ChatView {
    let scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .build();

    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 6);
    list.set_margin_top(12);
    list.set_margin_bottom(12);
    list.set_margin_start(12);
    list.set_margin_end(12);

    scroller.set_child(Some(&list));
    let root = scroller.clone().upcast();
    ChatView { root, list, scroller }
}
