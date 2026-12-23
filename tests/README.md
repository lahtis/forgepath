# Testit

Aja testit repon juuressa. Asenna tarvittaessa ensin kehitysriippuvuudet komennolla `python3 -m pip install -e '.[dev]'`.

```bash
PYTHONPATH=src python3 -m pytest -q
```

## Sisällysluettelo

- CLI ja asetukset: [test_cli_config.py](test_cli_config.py), [test_cli_confirm.py](test_cli_confirm.py), [test_config.py](test_config.py)
- Ajopolut ja Git: [test_engine.py](test_engine.py), [test_orchestrator_edit_mode.py](test_orchestrator_edit_mode.py), [test_orchestrator_apply_check.py](test_orchestrator_apply_check.py), [test_integration.py](test_integration.py), [test_git_ops.py](test_git_ops.py)
- Tarjoajat ja virheet: [test_router.py](test_router.py), [test_router_j4.py](test_router_j4.py), [test_pool.py](test_pool.py), [test_errors.py](test_errors.py), [test_safe_http_common.py](test_safe_http_common.py)
- Konteksti ja työkalut: [test_context.py](test_context.py), [test_code_intel.py](test_code_intel.py), [test_semantic_index.py](test_semantic_index.py), [test_tools.py](test_tools.py), [test_tools_policy.py](test_tools_policy.py)
- Budjetit: [API-budjetit](test_api_budgets.py), [malliyritysten kontekstibudjetti](test_context_budget_acceptance.py)
- Tarjoajapaketit ja simulaatio: [FPP](test_provider_packages.py), [virtuaaliajan reititys](test_routing_simulation.py), [simulaatioarkisto](test_simulation_archive.py)
- Havainnointi ja tila: [test_audit.py](test_audit.py), [test_trace_reporting.py](test_trace_reporting.py), [test_state_db.py](test_state_db.py)

[Kehitysohjeet](../docs/fi/kehitys.md) · [Malliajojen vertailuraportit](../docs/compare-runs/README.md)
