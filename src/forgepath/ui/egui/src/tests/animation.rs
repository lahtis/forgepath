    use super::*;

    #[test]
    fn progresses_by_distance_across_wires_and_stops_at_the_last_port() {
        let points = [
            egui::pos2(0.0, 0.0),
            egui::pos2(0.0, 20.0),
            egui::pos2(60.0, 20.0),
        ];
        assert_eq!(at_distance(&points, 0.5), Some(egui::pos2(20.0, 20.0)));
        assert_eq!(at_distance(&points, 1.0), points.last().copied());
    }

    #[test]
    fn uses_actual_graph_links_and_distinguishes_cooldown_from_failure() {
        let graph = crate::graph::build(&crate::EXAMPLE.parse().unwrap());
        let mut outcome = Outcome {
            success_status: None,
            rule_id: Some("http-method-not-allowed".into()),
            code: Some("METHOD_NOT_ALLOWED".into()),
            cooldown: Some("none".into()),
        };
        let route = Route::from_outcome(&graph, &outcome).unwrap();
        assert_eq!(route.ports.len(), 4);
        assert_eq!(route.arrival, RED);
        outcome.cooldown = Some("transient".into());
        assert_eq!(arrival_color(&outcome), YELLOW);
        outcome.success_status = Some(200);
        assert_eq!(arrival_color(&outcome), GREEN);
    }

