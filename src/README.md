# Lähdekoodi

Python 3.11+ -paketin asennus ja komentorivin käynnistyspiste määritellään [pyproject.tomlissa](../pyproject.toml).

| Osa | Vastuu |
| --- | --- |
| [CLI](forgepath/cli/main.py) | Jäsentää komennot ja asetukset, käynnistää ajon ja tulostaa tapahtumat. |
| [Agentin moottori](forgepath/core/engine.py) ja [orkestrointi](forgepath/core/orchestrator.py) | Kokoavat kontekstin ja ohjaavat diff-, edit- ja työkalupolkuja. |
| [Konteksti](forgepath/core/context.py) ja [semanttinen indeksi](forgepath/core/semantic_index.py) | Kartoittavat repon ja hakevat tehtävän kannalta olennaisen aineiston. |
| [Konfiguraatio](forgepath/core/config.py), [reititys](forgepath/core/router.py) ja [solmupooli](forgepath/core/pool.py) | Lukevat asetukset ja valitsevat tarjoajan, mallin tai varamallin. |
| [Tarjoajasovitin](forgepath/core/providers/openai_compat.py), [virheet](forgepath/core/errors/) ja [HTTP-apurit](forgepath/core/utils/) | Tekevät mallipyynnöt ja normalisoivat virheet reititystä varten. |
| [Työkalut](forgepath/core/tools/) ja [Git-operaatiot](forgepath/core/git_ops.py) | Hakevat tietoa, validoivat muutokset ja käsittelevät patchit. |
| [API-budjetit](forgepath/core/api_budgets.py) ja [kontekstibudjetti](forgepath/core/context_budget.py) | Hallitsevat projektin reittikohtaista käyttöbudjettia ja malliyrityksen syöte- ja vastausrajoja. |
| [Tarjoajapaketit](forgepath/core/provider_packages.py), [virhesäännöt](forgepath/core/error_rules.py) ja [reitityssimulaatio](forgepath/core/routing_simulation.py) | Käsittelevät FPP-paketteja, arvioivat virhesääntöjä ja toistavat reititysskenaarioita virtuaaliajassa. |
| [MCP](forgepath/core/mcp/), [muisti](forgepath/core/memory/) ja [taidot](forgepath/core/skills.py) | Liittävät ajoon konfiguroidut palvelut, projektimuistin ja roolikohtaiset ohjeet. |
| [GTK4](forgepath/ui/gtk4/README.md), [egui](forgepath/ui/egui/README.md) ja [terminaalinäkymät](forgepath/ui/terminal/) | Tarjoavat suunnitteluchatin ja ajonhallinnan, virhesääntöeditorin ja simulaation sekä päätteen seurantanäkymät. |
| [Trace](forgepath/core/observability.py), [audit](forgepath/core/audit.py) ja [tilatietokanta](forgepath/core/state_db.py) | Kirjaavat tapahtumia sekä säilyttävät tarjoajien ja solmujen tilaa ja mallitilastoja. |

[Arkkitehtuuri](../docs/fi/arkkitehtuuri.md) · [Testit](../tests/README.md)
