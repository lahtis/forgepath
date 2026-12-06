use gtk4::prelude::*;

pub fn build() -> gtk4::Widget {
    let scroller = gtk4::ScrolledWindow::builder()
        .vexpand(true)
        .hexpand(true)
        .build();

    let list = gtk4::Box::new(gtk4::Orientation::Vertical, 8);
    list.set_margin_top(12);
    list.set_margin_bottom(12);
    list.set_margin_start(12);
    list.set_margin_end(12);

    let placeholder = gtk4::Label::builder()
        .label("Chat / tapahtumavirta")
        .halign(gtk4::Align::Start)
        .valign(gtk4::Align::Start)
        .selectable(true)
        .wrap(true)
        .build();
    list.append(&placeholder);

    // TODO: render Forgepath --json events as messages/cards
    scroller.set_child(Some(&list));
    scroller.upcast()
}
