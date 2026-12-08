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

#[cfg(feature = "gui")]
pub async fn installed_chat_models(
    host: Option<&str>,
    timeout: u32,
) -> Result<Vec<String>, String> {
    if !ollama_is_installed() {
        return http_models(host, timeout).await;
    }
    let output = ollama_output(&["list"], host).await?;
    let mut models = Vec::new();
    for model in listed_names(&output) {
        let details = ollama_output(&["show", "--", model], host).await?;
        if supports_chat(&details) {
            models.push(model.to_owned());
        }
    }
    models.sort_unstable();
    models.dedup();
    Ok(models)
}

#[cfg(feature = "gui")]
async fn ollama_output(args: &[&str], host: Option<&str>) -> Result<String, String> {
    use gtk4::gio::{SubprocessFlags, SubprocessLauncher};
    use std::ffi::OsStr;

    let argv: Vec<_> = std::iter::once(OLLAMA_COMMAND)
        .chain(args.iter().copied())
        .map(OsStr::new)
        .collect();
    let launcher =
        SubprocessLauncher::new(SubprocessFlags::STDOUT_PIPE | SubprocessFlags::STDERR_PIPE);
    if let Some(host) = host {
        launcher.setenv("OLLAMA_HOST", host, true);
    }
    let process = launcher.spawn(&argv).map_err(|err| err.to_string())?;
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

fn listed_names(output: &str) -> impl Iterator<Item = &str> {
    output
        .lines()
        .filter(|line| !line.trim().is_empty())
        .skip(1)
        .filter_map(|line| line.split_whitespace().next())
}

fn supports_chat(details: &str) -> bool {
    details
        .lines()
        .skip_while(|line| line.trim() != "Capabilities")
        .skip(1)
        .take_while(|line| !line.trim().is_empty())
        .any(|line| line.trim() == "completion")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_installed_names_and_chat_capability() {
        let table = "NAME   ID   SIZE   MODIFIED\nministral-3:14b   abc   8 GB   1 day ago\n";
        assert_eq!(listed_names(table).collect::<Vec<_>>(), ["ministral-3:14b"]);
        assert!(supports_chat(
            "  Capabilities\n    completion  \n    vision\n\n  Parameters\n"
        ));
        assert!(!supports_chat(
            "  Capabilities\n    embedding\n\n  License\n    completion\n"
        ));
    }
}
