# Testit

Aja testit repon tai puretun lähdekoodipaketin juuressa. Asenna ensin tarvittaessa kehitysriippuvuudet komennolla `python3 -m pip install -e '.[dev]'`. Osassa testeistä tarvitaan Git.

```bash
PYTHONPATH=src python3 -m pytest -q
```

## Orkestroinnin perustesti

`test_greet_review_repairs_failed_candidate` luo väliaikaisen Git-repon ja varmistaa, että Tester havaitsee rikkinäisen ehdotuksen ja tarkistaa korjatun version ennen toista katselmointia. Testi käyttää simuloituja mallivastauksia.

Voit ajaa saman tehtävän oikealla mallilla. Valitse tiedosto, jossa Planner, Coder ja Reviewer käyttävät haluamaasi tarjoajaa. Live-testi ottaa Testerin käyttöön automaattisesti. Muuttujan puuttuessa live-testi ohitetaan.

```bash
CODING_AGENT_GREET_CONFIG=./inference.toml \
  python3 -m pytest -q tests/test_tester_orchestration.py::test_live_greet_orchestration
```

## Sisällysluettelo

- CLI ja asetukset: [test_cli_config.py](test_cli_config.py), [test_cli_confirm.py](test_cli_confirm.py), [test_config.py](test_config.py)
- Ajopolut ja Git: [test_engine.py](test_engine.py), [test_orchestrator_edit_mode.py](test_orchestrator_edit_mode.py), [test_orchestrator_apply_check.py](test_orchestrator_apply_check.py), [test_integration.py](test_integration.py), [test_git_ops.py](test_git_ops.py)
- Tarjoajat ja virheet: [test_router.py](test_router.py), [test_router_j4.py](test_router_j4.py), [test_pool.py](test_pool.py), [test_errors.py](test_errors.py), [test_safe_http_common.py](test_safe_http_common.py)
- Konteksti ja työkalut: [test_context.py](test_context.py), [test_code_intel.py](test_code_intel.py), [test_semantic_index.py](test_semantic_index.py), [test_tools.py](test_tools.py), [test_tools_policy.py](test_tools_policy.py)
- Havainnointi ja tila: [test_audit.py](test_audit.py), [test_trace_reporting.py](test_trace_reporting.py), [test_state_db.py](test_state_db.py)

[Kehitysohjeet](../docs/fi/kehitys.md) · [Malliajojen vertailuraportit](../docs/compare-runs/README.md)
