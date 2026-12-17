use std::fs::{self, OpenOptions};
use std::io::Write;
use std::path::Path;

use eframe::egui;

pub(crate) fn replace_open_policy(path: &Path, expected: &str, draft: &str) -> Result<(), String> {
    let parent = path
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let metadata = fs::metadata(path).map_err(|error| error.to_string())?;
    if !metadata.is_file() {
        return Err("Expected an existing policy file".into());
    }
    let mut temporary =
        tempfile::NamedTempFile::new_in(parent).map_err(|error| error.to_string())?;
    temporary
        .write_all(draft.as_bytes())
        .map_err(|error| error.to_string())?;
    temporary
        .as_file()
        .set_permissions(metadata.permissions())
        .map_err(|error| error.to_string())?;
    let latest = fs::read_to_string(path).map_err(|error| error.to_string())?;
    if latest != expected {
        return Err(
            "Policy changed on disk. Reload it or use Export copy to keep this draft.".into(),
        );
    }
    temporary.persist(path).map_err(|error| error.to_string())?;
    Ok(())
}

#[derive(Clone, Copy)]
struct TomlColors {
    base: egui::Color32,
    string: egui::Color32,
    number: egui::Color32,
    comment: egui::Color32,
    punct: egui::Color32,
}

pub(crate) fn toml_layout_job(ui: &egui::Ui, text: &str, wrap_width: f32) -> egui::text::LayoutJob {
    let mut job = egui::text::LayoutJob::default();
    let font = egui::TextStyle::Monospace.resolve(ui.style());
    let colors = TomlColors {
        base: ui.visuals().widgets.inactive.text_color(),
        string: egui::Color32::from_rgb(220, 180, 120),
        number: egui::Color32::from_rgb(190, 140, 255),
        comment: egui::Color32::from_rgb(120, 150, 120),
        punct: ui.visuals().weak_text_color(),
    };
    let key = egui::Color32::from_rgb(130, 180, 255);
    let header = egui::Color32::from_rgb(255, 200, 120);
    let fmt = |color: egui::Color32| egui::TextFormat::simple(font.clone(), color);

    for line in text.split_inclusive('\n') {
        let trimmed = line.trim_start();
        if trimmed.starts_with('#') {
            job.append(line, 0.0, fmt(colors.comment));
            continue;
        }
        if trimmed.starts_with('[') {
            job.append(line, 0.0, fmt(header));
            continue;
        }
        if let Some((left, right)) = line.split_once('=') {
            job.append(left, 0.0, fmt(key));
            job.append("=", 0.0, fmt(colors.punct));
            append_toml_value(&mut job, right, &font, colors);
            continue;
        }
        job.append(line, 0.0, fmt(colors.base));
    }
    job.wrap.max_width = wrap_width;
    job
}

pub(crate) fn append_toml_value(
    job: &mut egui::text::LayoutJob,
    value: &str,
    font: &egui::FontId,
    colors: TomlColors,
) {
    let fmt = |color: egui::Color32| egui::TextFormat::simple(font.clone(), color);
    let mut chars = value.char_indices().peekable();
    let mut plain_start = 0usize;
    let flush_plain = |job: &mut egui::text::LayoutJob, start: usize, end: usize| {
        if start < end {
            let segment = &value[start..end];
            let color = {
                let trimmed = segment.trim();
                if trimmed.is_empty() {
                    colors.base
                } else if matches!(trimmed, "true" | "false") || trimmed.parse::<f64>().is_ok() {
                    colors.number
                } else {
                    colors.base
                }
            };
            job.append(segment, 0.0, egui::TextFormat::simple(font.clone(), color));
        }
    };
    while let Some((index, ch)) = chars.next() {
        match ch {
            '"' | '\'' => {
                flush_plain(job, plain_start, index);
                let quote = ch;
                let mut end = value.len();
                let mut escaped = false;
                for (i, c) in chars.by_ref() {
                    if quote == '"' && escaped {
                        escaped = false;
                        continue;
                    }
                    if quote == '"' && c == '\\' {
                        escaped = true;
                        continue;
                    }
                    if c == quote {
                        end = i + c.len_utf8();
                        break;
                    }
                }
                job.append(&value[index..end], 0.0, fmt(colors.string));
                plain_start = end;
            }
            '#' => {
                flush_plain(job, plain_start, index);
                job.append(&value[index..], 0.0, fmt(colors.comment));
                return;
            }
            '{' | '}' | '[' | ']' | ',' => {
                flush_plain(job, plain_start, index);
                let end = index + ch.len_utf8();
                job.append(&value[index..end], 0.0, fmt(colors.punct));
                plain_start = end;
            }
            _ => {}
        }
    }
    flush_plain(job, plain_start, value.len());
}

pub(crate) fn wheel_zoom(ctx: &egui::Context, canvas: egui::Rect) -> Option<(egui::Pos2, egui::Vec2)> {
    if egui::Popup::is_any_open(ctx) {
        return None;
    }
    ctx.input(|input| {
        let pointer = input.pointer.hover_pos()?;
        let pan = input.smooth_scroll_delta();
        (canvas.contains(pointer) && pan.y != 0.0).then_some((pointer, pan))
    })
}

