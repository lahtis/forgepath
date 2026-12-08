use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, PartialEq, Eq, Serialize)]
pub struct CloudProfile {
    pub preset: String,
    #[serde(default)]
    pub local_engine: bool,
    pub name: String,
    pub base_url: String,
    pub api_format: String,
    pub authentication: String,
    pub key_source: Option<String>,
    pub env_file: Option<String>,
    pub key_reference: Option<String>,
    pub models: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub primary_model: Option<String>,
    #[serde(
        default,
        alias = "fallback_model",
        deserialize_with = "read_fallback_models",
        skip_serializing_if = "Vec::is_empty"
    )]
    pub fallback_models: Vec<String>,
    pub discover_models: bool,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub discovered_models: Vec<String>,
    pub message_sharing: String,
}

fn read_fallback_models<'de, D>(deserializer: D) -> Result<Vec<String>, D::Error>
where
    D: serde::Deserializer<'de>,
{
    #[derive(Deserialize)]
    #[serde(untagged)]
    enum FallbackModels {
        Models(Vec<String>),
        LegacyModel(String),
    }
    Ok(match FallbackModels::deserialize(deserializer)? {
        FallbackModels::Models(models) => models,
        FallbackModels::LegacyModel(model) => vec![model],
    })
}

pub fn save_profile(profiles: &mut Vec<CloudProfile>, profile: CloudProfile) {
    profiles.retain(|saved| saved.name != profile.name);
    profiles.push(profile);
}

pub fn update_profile(
    profiles: &mut Vec<CloudProfile>,
    active: &mut Option<String>,
    profile: CloudProfile,
    original_name: Option<&str>,
    activate_new: bool,
) -> std::io::Result<()> {
    if original_name != Some(&profile.name)
        && profiles.iter().any(|saved| saved.name == profile.name)
    {
        return Err(std::io::Error::new(
            std::io::ErrorKind::AlreadyExists,
            "Provider name already exists",
        ));
    }
    if let Some(original) = original_name {
        let saved = profiles
            .iter_mut()
            .find(|saved| saved.name == original)
            .ok_or_else(|| {
                std::io::Error::new(
                    std::io::ErrorKind::NotFound,
                    "Provider profile no longer exists",
                )
            })?;
        if active.as_deref() == Some(original) || activate_new {
            *active = Some(profile.name.clone());
        }
        *saved = profile;
    } else {
        if activate_new {
            *active = Some(profile.name.clone());
        }
        profiles.push(profile);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::services::settings::{load_settings, save_settings};

    #[test]
    fn loads_a_legacy_fallback_model_as_the_first_in_the_list() {
        let config = r#"
            [[cloud_profiles]]
            preset = "custom"
            name = "Example"
            base_url = "https://example.test"
            api_format = "openai_compatible"
            authentication = "none"
            models = []
            primary_model = "primary"
            fallback_model = "previous"
            discover_models = false
            message_sharing = "ask_each_chat"
        "#;
        let settings: crate::services::settings::UiSettings = toml::from_str(config).unwrap();
        assert_eq!(settings.cloud_profiles[0].fallback_models, ["previous"]);
    }

    #[test]
    fn cloud_profiles_round_trip_without_replacing_local_model_settings() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("settings.toml");
        std::fs::write(&path, "language = \"en\"\nchat_model = \"local:latest\"\n").unwrap();
        let mut settings = load_settings(&path);
        let mut profile = CloudProfile {
            preset: "custom".into(),
            local_engine: false,
            name: "Example".into(),
            base_url: "https://example.test/v1".into(),
            api_format: "openai_compatible".into(),
            authentication: "bearer_token".into(),
            key_source: Some("env_file".into()),
            env_file: Some("/tmp/provider.env".into()),
            key_reference: Some("EXAMPLE_API_KEY".into()),
            models: vec!["example-model".into(), "fallback-model".into()],
            primary_model: Some("example-model".into()),
            fallback_models: ["first", "second", "third", "fourth"]
                .map(str::to_owned)
                .into(),
            discover_models: false,
            discovered_models: vec!["discovered-model".into()],
            message_sharing: "ask_each_chat".into(),
        };
        save_profile(&mut settings.cloud_profiles, profile.clone());
        profile.message_sharing = "allow_all_chats".into();
        save_profile(&mut settings.cloud_profiles, profile.clone());
        save_settings(&path, &settings).unwrap();

        let mut settings = load_settings(&path);
        assert_eq!(settings.chat_model.as_deref(), Some("local:latest"));
        assert_eq!(settings.cloud_profiles, [profile.clone()]);
        settings.active_provider_profile = Some(profile.name.clone());
        let mut renamed = profile.clone();
        renamed.name = "Renamed".into();
        update_profile(
            &mut settings.cloud_profiles,
            &mut settings.active_provider_profile,
            renamed.clone(),
            Some(&profile.name),
            false,
        )
        .unwrap();
        assert_eq!(settings.active_profile(), Some(&renamed));
        assert_eq!(settings.cloud_profiles, [renamed.clone()]);
        assert!(update_profile(
            &mut settings.cloud_profiles,
            &mut settings.active_provider_profile,
            renamed,
            None,
            true,
        )
        .is_err());
        assert_eq!(settings.cloud_profiles.len(), 1);
    }
}
