use gtk4::prelude::*;
use rusqlite::{params, Connection};

use crate::{
    i18n::{self, Lang},
    services::router_graph::{SimInput, SimResult},
};

pub struct History {
    pub root: gtk4::Box,
    picker: gtk4::ComboBoxText,
    feedback: gtk4::Label,
    reference: String,
    lang: Lang,
}

impl History {
    pub fn new(
        reference: &str,
        lang: Lang,
        show: impl Fn(&SimResult) + 'static,
        reuse: impl Fn(&SimInput) + 'static,
    ) -> Self {
        let root = gtk4::Box::new(gtk4::Orientation::Horizontal, 6);
        let picker = crate::ui::combo_box_text();
        picker.set_hexpand(true);
        picker.set_widget_name("simulation-history");
        let title = i18n::t(lang, "simulation-history");
        picker.update_property(&[gtk4::accessible::Property::Label(&title)]);
        root.append(&gtk4::Label::new(Some(&title)));
        root.append(&picker);
        let feedback = gtk4::Label::builder().wrap(true).selectable(true).build();
        let history = Self {
            root,
            picker,
            feedback,
            reference: reference.into(),
            lang,
        };
        for (key, callback) in [
            (
                "simulation-history-open",
                Box::new(move |_: &SimInput, result: &SimResult| show(result))
                    as Box<dyn Fn(&SimInput, &SimResult)>,
            ),
            (
                "simulation-history-reuse",
                Box::new(move |input: &SimInput, _: &SimResult| reuse(input)),
            ),
        ] {
            let button = gtk4::Button::with_label(&i18n::t(lang, key));
            button.set_sensitive(false);
            history.picker.connect_changed({
                let button = button.downgrade();
                move |picker| {
                    if let Some(button) = button.upgrade() {
                        button.set_sensitive(picker.active_id().is_some());
                    }
                }
            });
            history.bind(&button, callback);
            history.root.append(&button);
        }
        history.root.append(&history.feedback);
        history.report(history.reload());
        history
    }

    fn bind(&self, button: &gtk4::Button, action: impl Fn(&SimInput, &SimResult) + 'static) {
        let (picker, feedback, reference, lang) = (
            self.picker.clone(),
            self.feedback.clone(),
            self.reference.clone(),
            self.lang,
        );
        button.connect_clicked(move |_| {
            let Some(id) = picker.active_id().and_then(|id| id.parse::<i64>().ok()) else {
                return;
            };
            let result =
                (|| {
                    let (input, outcome): (String, String) = database()?.query_row(
                    "SELECT input, outcome FROM simulations WHERE reference = ?1 AND id = ?2",
                    params![reference, id], |row| Ok((row.get(0)?, row.get(1)?)),
                ).map_err(|error| error.to_string())?;
                    let input = serde_json::from_str(&input).map_err(|error| error.to_string())?;
                    let outcome =
                        serde_json::from_str(&outcome).map_err(|error| error.to_string())?;
                    action(&input, &outcome);
                    Ok(())
                })();
            message(&feedback, lang, result);
        });
    }

    pub fn record(&self, input: &SimInput, outcome: &SimResult) {
        let result = (|| {
            let input = SimInput {
                status: input.status,
                provider: input
                    .provider
                    .as_deref()
                    .map(crate::services::state_store::redact_basic),
                body_code: crate::services::state_store::redact_basic(&input.body_code),
                text: crate::services::state_store::redact_basic(&input.text),
            };
            let input = serde_json::to_string(&input).map_err(|error| error.to_string())?;
            let outcome = serde_json::to_string(outcome).map_err(|error| error.to_string())?;
            let mut conn = database()?;
            let tx = conn.transaction().map_err(|error| error.to_string())?;
            tx.execute("INSERT INTO simulations (reference, created, input, outcome) VALUES (?1, unixepoch(), ?2, ?3)",
                params![self.reference, input, outcome]).map_err(|error| error.to_string())?;
            tx.execute(
                "DELETE FROM simulations WHERE reference = ?1 AND id NOT IN
                (SELECT id FROM simulations WHERE reference = ?1 ORDER BY id DESC LIMIT 100)",
                [&self.reference],
            )
            .map_err(|error| error.to_string())?;
            tx.commit().map_err(|error| error.to_string())?;
            self.reload()
        })();
        self.report(result);
    }

    fn reload(&self) -> Result<(), String> {
        let conn = database()?;
        let mut stmt = conn
            .prepare(
                "SELECT id, datetime(created, 'unixepoch', 'localtime'), outcome
             FROM simulations WHERE reference = ?1 ORDER BY id DESC",
            )
            .map_err(|error| error.to_string())?;
        let rows = stmt
            .query_map([&self.reference], |row| {
                Ok((
                    row.get::<_, i64>(0)?,
                    row.get::<_, String>(1)?,
                    row.get::<_, String>(2)?,
                ))
            })
            .map_err(|error| error.to_string())?;
        self.picker.remove_all();
        for row in rows {
            let (id, time, outcome) = row.map_err(|error| error.to_string())?;
            let outcome: SimResult =
                serde_json::from_str(&outcome).map_err(|error| error.to_string())?;
            self.picker.append(
                Some(&id.to_string()),
                &format!(
                    "{time} · {}",
                    outcome
                        .code
                        .unwrap_or_else(|| i18n::t(self.lang, "ui-router-no-matching-rule"))
                ),
            );
        }
        self.picker.set_active(Some(0));
        Ok(())
    }

    fn report(&self, result: Result<(), String>) {
        message(&self.feedback, self.lang, result);
    }
}

fn message(label: &gtk4::Label, lang: Lang, result: Result<(), String>) {
    match result {
        Ok(()) => label.set_text(""),
        Err(error) => label.set_text(&i18n::tf(
            lang,
            "simulation-history-error",
            &[("error", &error)],
        )),
    }
}

fn database() -> Result<Connection, String> {
    let dir = dirs::data_dir()
        .ok_or("Missing data directory")?
        .join("forgepath/ui/gtk4");
    std::fs::create_dir_all(&dir).map_err(|error| error.to_string())?;
    let conn = Connection::open(dir.join("error-simulations.sqlite"))
        .map_err(|error| error.to_string())?;
    conn.busy_timeout(std::time::Duration::from_millis(100))
        .map_err(|error| error.to_string())?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS simulations (
        id INTEGER PRIMARY KEY, reference TEXT NOT NULL, created INTEGER NOT NULL,
        input TEXT NOT NULL, outcome TEXT NOT NULL
    ); CREATE INDEX IF NOT EXISTS simulations_reference ON simulations(reference, id);",
    )
    .map_err(|error| error.to_string())?;
    Ok(conn)
}
