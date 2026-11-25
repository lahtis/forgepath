# Lähdekoodi

Python 3.11+ -paketin asennus ja komentorivin käynnistyspiste määritellään [pyproject.tomlissa](../pyproject.toml).

| Osa | Vastuu |
| --- | --- |
| [CLI](coding_agent/cli/main.py) | Jäsentää komennot ja asetukset, käynnistää ajon ja tulostaa tapahtumat. |
| [Agentin moottori](coding_agent/core/engine.py) ja [orkestrointi](coding_agent/core/orchestrator.py) | Kokoavat kontekstin ja ohjaavat diff-, edit- ja työkalupolkuja. |
| [Konteksti](coding_agent/core/context.py) ja [semanttinen indeksi](coding_agent/core/semantic_index.py) | Kartoittavat repon ja hakevat tehtävän kannalta olennaisen aineiston. |
| [Konfiguraatio](coding_agent/core/config.py), [reititys](coding_agent/core/router.py) ja [solmupooli](coding_agent/core/pool.py) | Lukevat asetukset ja valitsevat tarjoajan, mallin tai varamallin. |
| [Tarjoajasovitin](coding_agent/core/providers/openai_compat.py), [virheet](coding_agent/core/errors/) ja [HTTP-apurit](coding_agent/core/utils/) | Tekevät mallipyynnöt ja normalisoivat virheet reititystä varten. |
| [Työkalut](coding_agent/core/tools/) ja [Git-operaatiot](coding_agent/core/git_ops.py) | Hakevat tietoa, validoivat muutokset ja käsittelevät patchit. |
| [Trace](coding_agent/core/observability.py), [audit](coding_agent/core/audit.py) ja [tilatietokanta](coding_agent/core/state_db.py) | Kirjaavat tapahtumia sekä säilyttävät tarjoajien ja solmujen tilaa ja mallitilastoja. |

[Arkkitehtuuri](../docs/fi/arkkitehtuuri.md) · [Testit](../tests/README.md)
