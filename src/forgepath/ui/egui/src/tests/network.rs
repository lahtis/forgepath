    use super::*;

    #[test]
    fn benchmark_step_and_fast_play_advance_the_recorded_route() {
        let ctx = egui::Context::default();
        let trace = b"{\"event\":\"provider_cooldown_skip\",\"provider\":\"groq\",\"model\":\"test\"}\n{\"provider\":\"ollama\",\"model\":\"test\",\"http_status\":200,\"outcome\":\"success\"}\n";
        let mut network = Network {
            benchmark_selected: true,
            simulation_speed: 4.0,
            ..Network::default()
        };
        network.benchmark.events = benchmark::parse(&trace[..]).unwrap();
        network.step_benchmark();
        assert_eq!(network.benchmark_event().unwrap().result, "Cooldown skip");

        network.benchmark.playing = true;
        network.playback = Some((Instant::now() - Duration::from_secs(1), 0.0));
        network.animation_progress(&ctx);
        assert!(network.benchmark_event().unwrap().success);

        network.playback = Some((Instant::now() - Duration::from_secs(1), 0.0));
        network.animation_progress(&ctx);
        assert!(!network.benchmark.playing);
        assert!(network.benchmark_event().unwrap().success);
    }

    #[test]
    fn reads_latest_complete_provider_record_and_ignores_other_events() {
        let bytes = b"partial header\n\
            {\"provider\":\"groq\",\"model\":\"test\",\"outcome\":\"failover\",\"http_status\":429,\"error_code\":\"RATE_LIMIT_EXCEEDED\",\"meta\":{\"response_http_status\":200,\"error_rule\":\"limit\"}}\n\
            {\"event\":\"circuit_open\"}\n\
            {\"provider\":";
        let record = latest_complete_record(bytes, true).unwrap();
        assert_eq!(
            record.summary(),
            "groq · test · failover · HTTP 200 · RATE_LIMIT_EXCEEDED"
        );
        assert_eq!(record.meta.error_rule.as_deref(), Some("limit"));
        assert!(latest_complete_record(b"partial header\n", true).is_none());
    }

