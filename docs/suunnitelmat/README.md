# Kehityssuunnitelmat

[Toteutusbacklogissa](../../BACKLOG.md) seurataan vaiheita ja avoimia töitä. Alla ovat niitä taustoittavat suunnitelmat.

## Sisällysluettelo

| Suunnitelma | Sisältö ja tila |
| --- | --- |
| [Malli- ja palvelukohtainen thinking ja lämpötila](malli-ja-palvelukohtainen-thinking.md) | Palvelun oletus, manuaalinen ohitus ja rajattu automaattinen vaihto. |
| [Painotettu kiintiöreititys](painotettu-kiintioreititys.md) | Mallikohtaiset pyyntöikkunat ja jaettu painotettu tokenibudjetti. |
| [Pilvimallien käyttötarkoitukset, hintatasot ja reititys](pilvimallien-kayttotarkoitukset-ja-reititys.md) | Mallikatalogin soveltuvuus- ja hintatiedot, projektin mallivalinta ja myöhempi jakaminen. |
| [Mallikohtainen kontekstibudjetti](mallikohtainen-kontekstibudjetti.md) | Plannerin ja Coderin kontekstin keruu, repokartan rajaus ja verkoton hyväksymistesti. |
| [Suunnitelma-ajon jäljitettävyys GTK4:ssä](gtk4-suunnitelma-ajon-jaljitettavyys.md) | Suunnitelma yhdistää tehtävän, diffin ja tarkistustuloksen ja näyttää mallivalinnan sekä pysähtymisen syyn chatissa. |
| [Tarjoajakohtaiset pyyntöparametrit ja virheluokittelu](provider-extra-body-ja-fallback.md) | Virheluokittelu/failover ja `extra_body` (reserved-key guard, redaktio) toteutettu; katso suunnitelma yksityiskohdista. |
| [Mallien auto-sync ja reititysehdotukset](model-auto-sync-ja-reititysehdotus.md) | Suunnitelma opt-in `suggest/apply` -mallikorjauksille ja `model_stats`/benchmark-dataan perustuville reititysehdotuksille. |
| [Inferenssipalvelimien yhteensopivuus ja arviointi](provider-interoperability-and-evaluation.md) | Suunnitelma kattaa paikalliset inferenssipalvelimet, mallien ominaisuustiedot, Cerebrasin arvioinnin ja diff/edit-regressiovertailut. |
| [Mistral AI:n provider-integraatio](mistral-provider.md) | Virheiden, kiintiöiden ja reitityksen käsittely on toteutettu ja testattu offline. Live-varmennus odottaa Studio-avainta. |
| [Valinnainen MCP-integraatio ja projektimuisti](mcp-integraatio.md) | Suunnitelma kuvaa MCP-työkalujen tarvelatauksen, yhteisen muistirajapinnan ja ulkoisten muistipalvelujen liittämisen. |
| [UI-kerros ja vaihdettava käyttöliittymä](ui-kerros.md) | Suunnitelma erottaa core/CLI:n ja vaihdettavat UI-kerrokset; ydin tarjoaa vakaan sopimuksen, UI on asiakas. |
| [GTK4-asetuspaneeli](gtk4.md) | Suunnitelma tarjoajatasojen, käyttörajojen ja laatupisteytyksen muokkaamiseen. |
| [Moniajo pilvi- ja LAN-malleille (worktree-eristys)](moniajo-worktree.md) | Suunnitelma rinnakkaiselle worker-ajolle: git worktree -eristys, lock/handoff, provider/LAN concurrency, merge/review-gate. |
| [Valinnainen kehoteinjektioiden tarkistus](kehoteinjektioiden-tarkistus.md) | FPP-pakettien esitarkistus, käyttäjäsyötteen ja ulkoisen kontekstin varoitukset sekä valinnainen verkkohakutulosten suodatus. |
| [Provider Package & Blueprint Editor](provider-package-and-blueprint-editor.md) | Suunnitelma parseriprofiileille, turvalliselle .fpp-paketinhallinnalle, yhteiselle editorille ja simulaatiolle. |
| [Provider-registry ja probe (data-ohjattu)](provider-registry-probe.md) | Suunnitelma data-ohjatulle provider-registrylle ja opt-in probe-työkalulle; uusi provider pääosin JSON-datana, ei `if provider == ...`. |
| [Palveluntarjoajakatalogin kartoitus](palveluntarjoajakatalogin-kartoitus.md) | 60 dokumentoitua LLM-rajapintaa Euroopasta, Amerikasta ja Aasiasta tulevien profiilien pohjaksi. |

- [Nykyinen arkkitehtuuri](../fi/arkkitehtuuri.md)
- [Tallennetut vertailuajot](../compare-runs/README.md)
- [Dokumentaation etusivu](../README.md)
