use serde::{Deserialize, Serialize};

#[derive(Clone, Debug, Deserialize, PartialEq, Eq, Serialize)]
pub struct CloudProfile {
    pub preset: String,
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
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fallback_model: Option<String>,
    pub discover_models: bool,
    pub message_sharing: String,
}

pub fn save_profile(profiles: &mut Vec<CloudProfile>, profile: CloudProfile) {
    profiles.retain(|saved| saved.name != profile.name);
    profiles.push(profile);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::services::settings::{load_settings, save_settings};

    #[test]
    fn cloud_profiles_round_trip_without_replacing_local_model_settings() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("settings.toml");
        std::fs::write(&path, "language = \"en\"\nchat_model = \"local:latest\"\n").unwrap();
        let mut settings = load_settings(&path);
        let mut profile = CloudProfile {
            preset: "custom".into(),
            name: "Example".into(),
            base_url: "https://example.test/v1".into(),
            api_format: "openai_compatible".into(),
            authentication: "bearer_token".into(),
            key_source: Some("env_file".into()),
            env_file: Some("/tmp/provider.env".into()),
            key_reference: Some("EXAMPLE_API_KEY".into()),
            models: vec!["example-model".into(), "fallback-model".into()],
            primary_model: Some("example-model".into()),
            fallback_model: Some("fallback-model".into()),
            discover_models: false,
            message_sharing: "ask_each_chat".into(),
        };
        save_profile(&mut settings.cloud_profiles, profile.clone());
        profile.message_sharing = "allow_all_chats".into();
        save_profile(&mut settings.cloud_profiles, profile.clone());
        save_settings(&path, &settings).unwrap();

        let settings = load_settings(&path);
        assert_eq!(settings.chat_model.as_deref(), Some("local:latest"));
        assert_eq!(settings.cloud_profiles, [profile]);
    }
}
