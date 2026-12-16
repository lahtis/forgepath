    use super::*;

    #[test]
    fn adds_http_400_when_the_policy_table_is_missing() {
        let source = "schema_version = 1\nrule = []\n";
        let mut rule = DraftRule::new(Template::Http);
        rule.status = "400".into();
        rule.code = "INVALID_REQUEST".into();
        let (updated, _) = rule.insert(source).unwrap();
        let policy: toml::Value = updated.parse().unwrap();
        assert_eq!(policy["rule"][0]["when"]["status"].as_integer(), Some(400));
        assert_eq!(policy["rule"][0]["code"].as_str(), Some("INVALID_REQUEST"));
        assert!(policy["policy"]["INVALID_REQUEST"].is_table());

        let used = source.to_owned() + "[policy.INVALID_REQUEST]\n";
        let empty: toml::Value = remove_policy(&used, "INVALID_REQUEST")
            .unwrap()
            .parse()
            .unwrap();
        assert!(empty["policy"].as_table().unwrap().is_empty());
    }

    #[test]
    fn only_unused_classifications_can_be_removed() {
        assert!(remove_policy(crate::EXAMPLE, "UNKNOWN_ERROR").is_err());
        let source = remove_fallback(crate::EXAMPLE).unwrap();
        let updated: toml::Value = remove_policy(&source, "UNKNOWN_ERROR")
            .unwrap()
            .parse()
            .unwrap();
        assert!(updated["policy"].get("UNKNOWN_ERROR").is_none());
        assert!(updated["policy"].get("METHOD_NOT_ALLOWED").is_some());
    }

    #[test]
    fn saved_form_keeps_its_fields_and_updates_the_existing_rule() {
        let mut draft = DraftRule::new(Template::Http);
        draft.status = "500".into();
        draft.code = "UNKNOWN_ERROR".into();
        let (source, id) = draft.insert(crate::EXAMPLE).unwrap();
        let mut form = SavedForm::new(draft, &source, &id).unwrap();
        assert_eq!(form.draft.status, "500");
        assert_eq!(form.draft.code, "UNKNOWN_ERROR");

        form.draft.status = "503".into();
        let source = form.apply(&source).unwrap();
        form.mark_applied(&source).unwrap();
        form.draft.status = "504".into();
        let updated: toml::Value = form.apply(&source).unwrap().parse().unwrap();
        let rules = updated["rule"].as_array().unwrap();
        assert_eq!(rules.len(), 2);
        assert_eq!(rules[1]["id"].as_str(), Some(id.as_str()));
        assert_eq!(rules[1]["when"]["status"].as_integer(), Some(504));
    }

    #[test]
    fn editing_preserves_order_comments_and_untouched_conditions() {
        let source = r#"schema_version = 1

[[rule]]
id = "existing"
code = "AUTH_FAILED"
[rule.when]
# Keep this comment.
status = 401
body_code_in = ["bad_key", "revoked"]

[[rule]]
id = "second"
when = { status = 403 }
code = "AUTH_FAILED"

[policy.AUTH_FAILED]
"#;
        let mut edit = RuleEdit::open(source, "existing").unwrap();
        edit.fields.provider = "my-provider".into();
        edit.fields.code = "ACCESS_DENIED".into();
        let updated = edit.apply(source).unwrap();
        let parsed: toml::Value = updated.parse().unwrap();
        assert_eq!(parsed["rule"][0]["id"].as_str(), Some("existing"));
        assert_eq!(parsed["rule"][0]["provider"].as_str(), Some("my-provider"));
        assert_eq!(parsed["rule"][0]["code"].as_str(), Some("ACCESS_DENIED"));
        assert_eq!(parsed["rule"][1]["id"].as_str(), Some("second"));
        assert!(updated.contains("# Keep this comment."));
        assert!(parsed["policy"].get("ACCESS_DENIED").is_some());
        assert!(edit.apply(&updated).unwrap_err().contains("changed"));
    }

    #[test]
    fn editing_an_inline_rule_replaces_its_condition() {
        let source = r#"schema_version = 1
rule = [{ id = "existing", when = { status = 401 }, code = "AUTH_FAILED" }]
policy = { AUTH_FAILED = {} }
"#;
        let mut edit = RuleEdit::open(source, "existing").unwrap();
        edit.fields.condition = r#"{ status_in = [401, 403], text_contains = "invalid" }"#.into();
        let updated = edit.apply(source).unwrap();
        let parsed: toml::Value = updated.parse().unwrap();
        assert_eq!(
            parsed["rule"][0]["when"]["status_in"][1].as_integer(),
            Some(403)
        );
        assert_eq!(
            parsed["rule"][0]["when"]["text_contains"].as_str(),
            Some("invalid")
        );
    }

    #[test]
    fn new_templates_emit_supported_match_conditions() {
        for (template, input, status, expected) in [
            (
                Template::MessageContains,
                "endpoint is unavailable",
                "422",
                r#"{ status = 422, text_contains = "endpoint is unavailable" }"#,
            ),
            (
                Template::HttpStatusSet,
                "500, 502, 503",
                "",
                "{ status_in = [500, 502, 503] }",
            ),
            (
                Template::ProviderCodeSet,
                "insufficient_quota\ncredit_balance_exhausted",
                "",
                r#"{ body_code_in = ["insufficient_quota", "credit_balance_exhausted"] }"#,
            ),
        ] {
            let mut draft = DraftRule::new(template);
            draft.condition_values = input.into();
            draft.status = status.into();
            draft.code = "SERVICE_UNAVAILABLE".into();
            let (updated, _) = draft.insert(crate::EXAMPLE).unwrap();
            let value: toml::Value = updated.parse().unwrap();
            let reference: toml::Value = format!("when = {expected}").parse().unwrap();
            assert_eq!(
                value["rule"].as_array().unwrap().last().unwrap()["when"],
                reference["when"]
            );
        }
        let mut invalid = DraftRule::new(Template::HttpStatusSet);
        invalid.condition_values = "503, abc".into();
        assert!(
            invalid
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("comma-separated")
        );
    }

    #[test]
    fn inserts_specific_array_table_before_general_rule_with_comments_intact() {
        let source = r#"schema_version = 1

[[rule]]
id = "auth"
when = { status = 401 }
code = "AUTH_FAILED"

# Broad status match
[[rule]]
id = "generic-429"
code = "RATE_LIMIT_EXCEEDED"
[rule.when]
status = 429

[policy.AUTH_FAILED]
[policy.RATE_LIMIT_EXCEEDED]
"#;
        let mut draft = DraftRule::new(Template::HttpAndBodyCode);
        draft.status = "429".into();
        draft.body_code = "insufficient_quota".into();
        draft.provider = "my-provider".into();
        draft.code = "QUOTA_EXCEEDED".into();
        draft.before = Some((1, "generic-429".into()));
        let (updated, id) = draft.insert(source).unwrap();

        let value: toml::Value = updated.parse().unwrap();
        let rules = value["rule"].as_array().unwrap();
        assert_eq!(rules[0]["id"].as_str(), Some("auth"));
        assert_eq!(rules[1]["id"].as_str(), Some(id.as_str()));
        assert_eq!(rules[1]["provider"].as_str(), Some("my-provider"));
        assert_eq!(
            rules[1]["when"]["body_code"].as_str(),
            Some("insufficient_quota")
        );
        assert_eq!(rules[2]["id"].as_str(), Some("generic-429"));
        assert_eq!(rules[2]["when"]["status"].as_integer(), Some(429));
        assert_eq!(
            value["policy"]["QUOTA_EXCEEDED"]["cooldown"].as_str(),
            Some("max")
        );
        assert!(updated.contains("# Broad status match\n[[rule]]\nid = \"generic-429\""));
    }

    #[test]
    fn inserts_into_empty_inline_rule_array_and_keeps_custom_policy() {
        let source = "schema_version = 1\nrule = []\npolicy = { SERVICE_UNAVAILABLE = { cooldown = \"none\" } }\n";
        let mut draft = DraftRule::new(Template::Http);
        draft.status = "503".into();
        draft.code = "SERVICE_UNAVAILABLE".into();
        let (updated, _) = draft.insert(source).unwrap();
        let value: toml::Value = updated.parse().unwrap();
        assert_eq!(value["rule"][0]["when"]["status"].as_integer(), Some(503));
        assert_eq!(
            value["policy"]["SERVICE_UNAVAILABLE"]["cooldown"].as_str(),
            Some("none")
        );
    }

    #[test]
    fn requires_a_real_body_code_and_rejects_duplicate_ids() {
        let mut draft = DraftRule::new(Template::BodyCode);
        draft.code = "AUTH_FAILED".into();
        assert!(
            draft
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("provider error code")
        );
        draft.body_code = "invalid_api_key".into();
        draft.id = "http-method-not-allowed".into();
        assert!(
            draft
                .insert(crate::EXAMPLE)
                .unwrap_err()
                .contains("already exists")
        );
    }

