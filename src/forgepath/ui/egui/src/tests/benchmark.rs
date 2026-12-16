    use super::*;

    #[test]
    #[ignore = "requires the local raw trace from benchmark 1.48"]
    fn replays_the_actual_benchmark_trace() {
        let events = load(&default_path()).unwrap();
        assert_eq!(events.len(), 52);
        let start = events
            .iter()
            .position(|event| event.result == "Cooldown · 390 s")
            .unwrap();
        assert_eq!(events[start + 1].label, "HTTP 429");
        assert!(events[start + 1].source.contains("Retry-After 390 s"));
        assert_eq!(events[start + 2].result, "Cooldown skip");
        assert_eq!(events[start + 3].result, "Rate limit skip");
        assert!(events[start + 6].success);
        let graph = crate::graph::benchmark_graph(&events);
        let route_count = graph
            .nodes()
            .filter(|node| matches!(node, crate::graph::PolicyNode::Rule { .. }))
            .count();
        assert_eq!(route_count, 5);
        for event in &events {
            assert!(graph.nodes().any(|node| matches!(node, crate::graph::PolicyNode::Rule { id, .. } if id == &event.route_id())));
            assert!(crate::animation::Route::from_outcome(&graph, &event.outcome()).is_some());
        }
    }

    #[test]
    fn keeps_logged_order_and_ignores_diagnostics() {
        let trace = br#"
{"event":"model_call_started","provider":"groq","model":"test"}
{"event":"circuit_open","provider":"groq","model":"test","cooldown_seconds":390,"timestamp":11}
{"provider":"groq","model":"test","http_status":429,"error_code":"RATE_LIMIT_EXCEEDED","outcome":"failover","timestamp":10,"latency_ms":1100,"meta":{"retry_after":390}}
{"event":"provider_cooldown_skip","provider":"codestral","model":"test"}
{"event":"provider_rate_limit_skip","provider":"openrouter","model":"test"}
{"provider":"ollama","model":"test","http_status":200,"outcome":"success"}
"#;
        let events = parse(&trace[..]).unwrap();
        assert_eq!(
            events
                .iter()
                .map(|event| event.result.as_str())
                .collect::<Vec<_>>(),
            [
                "Cooldown · 390 s",
                "RATE_LIMIT_EXCEEDED",
                "Cooldown skip",
                "Rate limit skip",
                "Success"
            ]
        );
        assert!(events[0].cooldown);
        assert!(events[1].source.contains("Retry-After 390 s"));
        assert_eq!(events[1].time, Some(11.1));
        assert!(events[2].time.is_none());
        assert!(events[4].success);
    }

