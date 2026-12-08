//! Discover locally installed Ollama models that support text generation.

#[cfg(feature = "gui")]
const OLLAMA_COMMAND: &str = "ollama";

#[cfg(feature = "gui")]
pub fn ollama_is_installed() -> bool {
    gtk4::glib::find_program_in_path(OLLAMA_COMMAND).is_some()
}

#[cfg(feature = "gui")]
pub async fn ollama_is_ready(host: Option<&str>, timeout: u32) -> bool {
    if ollama_is_installed() {
        return ollama_output(&["list"], host).await.is_ok();
    }
    http_models(host, timeout).await.is_ok()
}

#[cfg(feature = "gui")]
async fn http_models(host: Option<&str>, timeout: u32) -> Result<Vec<String>, String> {
    use super::local_engines::{self, EngineProtocol};
    let address = host.ok_or("Ollama address not configured")?;
    let (_, endpoint) = local_engines::endpoint(address, EngineProtocol::Ollama)
        .map_err(|_| "Invalid local Ollama address")?;
    local_engines::probe(&endpoint, EngineProtocol::Ollama, timeout)
        .await
        .map_err(|_| "Could not read the Ollama model list".into())
}

#[derive(Clone)]
pub struct InstalledModel {
    pub name: String,
    pub size: Option<String>,
    pub digest: Option<String>,
    pub supports_chat: Option<bool>,
    pub supports_images: bool,
}

impl InstalledModel {
    pub fn from_name(name: String) -> Self {
        Self {
            name,
            size: None,
            digest: None,
            supports_chat: None,
            supports_images: false,
        }
    }
}

#[cfg(feature = "gui")]
pub async fn installed_chat_models(
    host: Option<&str>,
    timeout: u32,
) -> Result<Vec<String>, String> {
    Ok(installed_models(host, timeout)
        .await?
        .into_iter()
        .filter(|model| model.supports_chat != Some(false))
        .map(|model| model.name)
        .collect())
}

#[cfg(feature = "gui")]
pub async fn installed_models(
    host: Option<&str>,
    timeout: u32,
) -> Result<Vec<InstalledModel>, String> {
    if !ollama_is_installed() {
        return Ok(http_models(host, timeout)
            .await?
            .into_iter()
            .map(InstalledModel::from_name)
            .collect());
    }
    let output = ollama_output(&["list"], host).await?;
    let mut models = parse_installed_models(&output);
    for model in &mut models {
        if let Ok(details) = ollama_output(&["show", "--", &model.name], host).await {
            model.supports_chat = Some(supports_chat(&details));
            model.supports_images = capabilities(&details).any(|capability| capability == "vision");
        }
    }
    models.sort_by(|first, second| first.name.cmp(&second.name));
    models.dedup_by(|first, second| first.name == second.name);
    Ok(models)
}

#[cfg(feature = "gui")]
pub fn change_ollama_model(
    model: &str,
    remove: bool,
    host: Option<&str>,
) -> Result<gtk4::gio::Subprocess, gtk4::glib::Error> {
    let verb = if remove { "rm" } else { "pull" };
    let flags =
        gtk4::gio::SubprocessFlags::STDOUT_SILENCE | gtk4::gio::SubprocessFlags::STDERR_SILENCE;
    launch_ollama(&[verb, "--", model], host, flags)
}

#[cfg(feature = "gui")]
fn launch_ollama(
    args: &[&str],
    host: Option<&str>,
    flags: gtk4::gio::SubprocessFlags,
) -> Result<gtk4::gio::Subprocess, gtk4::glib::Error> {
    use gtk4::gio::SubprocessLauncher;
    use std::ffi::OsStr;
    let argv: Vec<_> = std::iter::once(OLLAMA_COMMAND)
        .chain(args.iter().copied())
        .map(OsStr::new)
        .collect();
    let launcher = SubprocessLauncher::new(flags);
    if let Some(host) = host {
        launcher.setenv("OLLAMA_HOST", host, true);
    }
    launcher.spawn(&argv)
}

#[cfg(feature = "gui")]
async fn ollama_output(args: &[&str], host: Option<&str>) -> Result<String, String> {
    use gtk4::gio::SubprocessFlags;
    let process = launch_ollama(
        args,
        host,
        SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE,
    )
    .map_err(|err| err.to_string())?;
    let (stdout, stderr) = process
        .communicate_utf8_future(None)
        .await
        .map_err(|err| err.to_string())?;
    if !process.is_successful() {
        let detail = stderr.as_deref().unwrap_or("").trim();
        return Err(if detail.is_empty() {
            "Ollama command failed".into()
        } else {
            detail.into()
        });
    }
    Ok(stdout.map(|output| output.to_string()).unwrap_or_default())
}

fn parse_installed_models(output: &str) -> Vec<InstalledModel> {
    output
        .lines()
        .skip(1)
        .filter_map(|line| {
            let mut fields = line.split_whitespace();
            let name = fields.next()?.to_owned();
            let digest = fields.next().map(str::to_owned);
            let size = fields
                .next()
                .zip(fields.next())
                .map(|(value, unit)| format!("{value} {unit}"));
            Some(InstalledModel {
                name,
                size,
                digest,
                supports_chat: None,
                supports_images: false,
            })
        })
        .collect()
}

pub fn split_tag(model_id: &str) -> (&str, Option<&str>) {
    let last_segment = model_id.rsplit('/').next().unwrap_or(model_id);
    if let Some((_, tag)) = last_segment.rsplit_once(':') {
        if !tag.is_empty() {
            return (&model_id[..model_id.len() - tag.len() - 1], Some(tag));
        }
    }
    (model_id, None)
}

fn supports_chat(details: &str) -> bool {
    capabilities(details).any(|capability| capability == "completion")
}

fn capabilities(details: &str) -> impl Iterator<Item = &str> {
    details
        .lines()
        .skip_while(|line| line.trim() != "Capabilities")
        .skip(1)
        .map(str::trim)
        .take_while(|line| !line.is_empty())
}

#[cfg(feature = "gui")]
pub async fn model_placement(
    model: &InstalledModel,
    host: Option<&str>,
) -> Result<Option<String>, String> {
    let output = ollama_output(&["ps"], host).await?;
    Ok(parse_placement(&output, model).map(str::to_owned))
}

fn parse_placement<'a>(output: &'a str, model: &InstalledModel) -> Option<&'a str> {
    output.lines().skip(1).find_map(|line| {
        let mut columns = line
            .split("  ")
            .map(str::trim)
            .filter(|column| !column.is_empty());
        let name = columns.next()?;
        let digest = columns.next()?;
        if name != model.name && model.digest.as_deref() != Some(digest) {
            return None;
        }
        columns.nth(1)
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_ollama_processor_placement_for_the_requested_model() {
        let processes = "NAME    ID    SIZE    PROCESSOR    CONTEXT    RUNNER    UNTIL\n                       qwen:7b    abc    5 GB    60%/40% CPU/GPU    4096    native    5 minutes";
        let running = InstalledModel::from_name("qwen:7b".into());
        assert_eq!(
            parse_placement(processes, &running),
            Some("60%/40% CPU/GPU")
        );
        let mut alias = InstalledModel::from_name("qwen:latest".into());
        assert_eq!(parse_placement(processes, &alias), None);
        alias.digest = Some("abc".into());
        assert_eq!(parse_placement(processes, &alias), Some("60%/40% CPU/GPU"));
    }

    #[test]
    fn splits_model_tags_after_the_registry_path() {
        assert_eq!(
            split_tag("qwen2.5-coder:latest"),
            ("qwen2.5-coder", Some("latest"))
        );
        assert_eq!(
            split_tag("registry.test:5000/team/model:3b"),
            ("registry.test:5000/team/model", Some("3b"))
        );
        assert_eq!(
            split_tag("registry.test:5000/team/model"),
            ("registry.test:5000/team/model", None)
        );
    }

    #[test]
    fn parses_installed_names_and_chat_capability() {
        let table = "NAME   ID   SIZE   MODIFIED\nministral-3:14b   abc   8 GB   1 day ago\n";
        let models = parse_installed_models(table);
        assert_eq!(models[0].name, "ministral-3:14b");
        assert_eq!(models[0].size.as_deref(), Some("8 GB"));
        assert!(supports_chat(
            "  Capabilities\n    completion  \n    vision\n\n  Parameters\n"
        ));
        assert!(!supports_chat(
            "  Capabilities\n    embedding\n\n  License\n    completion\n"
        ));
    }
}
