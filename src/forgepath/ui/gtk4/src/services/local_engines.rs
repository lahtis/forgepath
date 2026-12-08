use serde::Deserialize;

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum EngineProtocol {
    Ollama,
    OpenAiCompatible,
}

#[derive(Clone, Copy)]
pub enum ProbeError {
    InvalidAddress,
    Unreachable,
    AuthenticationRequired,
    UnexpectedResponse,
}

#[derive(Deserialize)]
struct OllamaModels {
    models: Vec<OllamaModel>,
}

#[derive(Deserialize)]
struct OllamaModel {
    name: String,
}

#[derive(Deserialize)]
struct CompatibleModels {
    data: Vec<CompatibleModel>,
}

#[derive(Deserialize)]
struct CompatibleModel {
    id: String,
}

fn parse_models(protocol: EngineProtocol, body: &str) -> Result<Vec<String>, ProbeError> {
    let ids: Vec<String> = match protocol {
        EngineProtocol::Ollama => serde_json::from_str::<OllamaModels>(body)
            .map(|body| body.models.into_iter().map(|model| model.name).collect()),
        EngineProtocol::OpenAiCompatible => serde_json::from_str::<CompatibleModels>(body)
            .map(|body| body.data.into_iter().map(|model| model.id).collect()),
    }
    .map_err(|_| ProbeError::UnexpectedResponse)?;
    Ok(super::provider_catalog::merge_models(ids, []))
}

#[cfg(feature = "gui")]
pub fn endpoint(value: &str, protocol: EngineProtocol) -> Result<(String, String), ProbeError> {
    use gtk4::glib::{Uri, UriFlags};
    use std::net::IpAddr;

    let value = value.trim().trim_end_matches('/');
    let uri = Uri::parse(value, UriFlags::NONE).map_err(|_| ProbeError::InvalidAddress)?;
    let host = uri.host().ok_or(ProbeError::InvalidAddress)?;
    if !matches!(uri.scheme().as_str(), "http" | "https")
        || !(host.eq_ignore_ascii_case("localhost")
            || host.parse::<IpAddr>().is_ok_and(|ip| ip.is_loopback()))
        || uri.userinfo().is_some()
        || uri.query().is_some()
        || uri.fragment().is_some()
    {
        return Err(ProbeError::InvalidAddress);
    }

    match protocol {
        EngineProtocol::Ollama => {
            let base = value
                .strip_suffix("/v1")
                .or_else(|| value.strip_suffix("/api"))
                .unwrap_or(value);
            Ok((base.into(), format!("{base}/api/tags")))
        }
        EngineProtocol::OpenAiCompatible => {
            let base = if value.ends_with("/v1") {
                value.into()
            } else {
                format!("{value}/v1")
            };
            let models = format!("{base}/models");
            Ok((base, models))
        }
    }
}

#[cfg(feature = "gui")]
pub async fn probe(
    endpoint: &str,
    protocol: EngineProtocol,
    timeout_seconds: u32,
) -> Result<Vec<String>, ProbeError> {
    use gtk4::gio::{Subprocess, SubprocessFlags};
    use std::ffi::OsStr;

    // Both the address and redirects are constrained to the local probe.
    let timeout = timeout_seconds.to_string();
    let args = [
        "curl",
        "--disable",
        "--noproxy",
        "*",
        "--proto",
        "=http,https",
        "--silent",
        "--max-time",
        &timeout,
        "--max-filesize",
        "1048576",
        "--write-out",
        "\n%{http_code}",
        "--globoff",
        "--",
        endpoint,
    ];
    let argv: Vec<_> = args.iter().map(OsStr::new).collect();
    let process = Subprocess::newv(&argv, SubprocessFlags::STDOUT_PIPE)
        .map_err(|_| ProbeError::Unreachable)?;
    let (stdout, _) = process
        .communicate_utf8_future(None)
        .await
        .map_err(|_| ProbeError::Unreachable)?;
    if !process.is_successful() {
        return Err(ProbeError::Unreachable);
    }
    let (body, code) = stdout
        .as_deref()
        .and_then(|output| output.rsplit_once('\n'))
        .ok_or(ProbeError::UnexpectedResponse)?;
    match code {
        "200" => parse_models(protocol, body),
        "401" | "403" => Err(ProbeError::AuthenticationRequired),
        _ => Err(ProbeError::UnexpectedResponse),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[cfg(feature = "gui")]
    #[test]
    fn resolves_only_local_probe_urls() {
        let ollama = endpoint("http://127.0.0.1:11434/v1", EngineProtocol::Ollama)
            .ok()
            .unwrap();
        assert_eq!(ollama.1, "http://127.0.0.1:11434/api/tags");
        let generic = endpoint("http://[::1]:8000", EngineProtocol::OpenAiCompatible)
            .ok()
            .unwrap();
        assert_eq!(generic.1, "http://[::1]:8000/v1/models");
        assert!(endpoint("https://example.test", EngineProtocol::Ollama).is_err());
        assert!(endpoint("http://secret@localhost", EngineProtocol::Ollama).is_err());
    }

    #[test]
    fn recognizes_both_local_model_lists_and_rejects_a_generic_response() {
        assert_eq!(
            parse_models(
                EngineProtocol::Ollama,
                r#"{"models":[{"name":"from-ollama"}]}"#
            )
            .ok()
            .unwrap(),
            ["from-ollama"]
        );
        assert_eq!(
            parse_models(
                EngineProtocol::OpenAiCompatible,
                r#"{"data":[{"id":"local-model"}]}"#
            )
            .ok()
            .unwrap(),
            ["local-model"]
        );
        assert!(parse_models(EngineProtocol::Ollama, r#"{"status":"ok"}"#).is_err());
    }
}
