use gtk4::prelude::*;

use crate::i18n::{self, Lang};

#[derive(Clone)]
pub struct GeographyPicker {
    pub widget: gtk4::DropDown,
    choices: Vec<(String, String)>,
    values: std::rc::Rc<std::cell::RefCell<Vec<String>>>,
}

impl GeographyPicker {
    pub fn new(lang: Lang, country: bool) -> Self {
        let choices = if country {
            include_str!("../../data/countries.tsv")
                .lines()
                .filter_map(|line| {
                    let (en, fi) = line.split_once('\t')?;
                    let name = if lang == Lang::Fi { fi } else { en };
                    Some((name.to_owned(), name.to_owned()))
                })
                .collect()
        } else {
            [
                ("africa", "ui-router-region-africa"),
                ("americas", "ui-router-region-americas"),
                ("asia", "ui-router-region-asia"),
                ("europe", "ui-router-region-europe"),
                ("oceania", "ui-router-region-oceania"),
                ("local", "ui-router-region-local"),
            ]
            .into_iter()
            .map(|(value, key)| (i18n::t(lang, key), value.to_owned()))
            .collect()
        };
        let widget = gtk4::DropDown::from_strings(&[]);
        widget.set_expression(Some(gtk4::PropertyExpression::new(
            gtk4::StringObject::static_type(),
            None::<gtk4::Expression>,
            "string",
        )));
        widget.set_enable_search(true);
        let mut picker = Self {
            widget,
            choices,
            values: Default::default(),
        };
        picker
            .choices
            .sort_by_key(|(label, _)| label.to_lowercase());
        picker.choices.insert(
            0,
            (i18n::t(lang, "ui-router-status-unspecified"), String::new()),
        );
        picker.set_text("");
        picker
    }

    pub fn set_text(&self, current: &str) {
        let label = self
            .choices
            .iter()
            .find(|(_, value)| value == current)
            .map_or(current, |(label, _)| label.as_str());
        let mut labels = vec![label];
        let mut values = vec![current.to_owned()];
        for (label, value) in &self.choices {
            if value != current {
                labels.push(label);
                values.push(value.clone());
            }
        }
        *self.values.borrow_mut() = values;
        self.widget.set_model(Some(&gtk4::StringList::new(&labels)));
        self.widget.set_selected(0);
    }

    pub fn text(&self) -> String {
        self.values
            .borrow()
            .get(self.widget.selected() as usize)
            .cloned()
            .unwrap_or_default()
    }
}
