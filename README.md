# Sopp og sånt 🍄

**Live: <https://ragnhild.github.io/soppenogsant/>**

Finn ut hvor arter faktisk er observert i Norge — for eksempel hvor det er meldt inn
kantarell i Nordland — uten å slite deg ut i grensesnittet til
[artsobservasjoner.no](https://artsobservasjoner.no/).

Artsobservasjoner har ikke noe eget åpent API, men observasjonene publiseres videre
gjennom **Artskart** hos Artsdatabanken. Dette prosjektet er to ting oppå det API-et:

* **et nettsted** (`docs/`) — søk på art, artsgruppe, fylke og kommune, se treffene i
  kart, liste, stedstopp og artstopp, og last ned CSV eller GeoJSON;
* **en Python-pakke med kommandolinjeverktøy** (`src/soppenogsant/`) for de samme
  søkene i terminalen eller i et script.

Ingen innlogging, ingen API-nøkkel, ingen server å holde i live — nettstedet snakker
rett med Artskart fra nettleseren.

## Nettstedet

| | |
| --- | --- |
| **Art** | Skriv norsk eller vitenskapelig navn, med forslag mens du skriver |
| **Artsgruppe** | Sopper, lav, karplanter, fugler … alle 58 gruppene i Artskart |
| **Fylke / kommune** | Alle 15 fylker og 357 kommuner, kommunelisten følger fylket du velger |
| **Kartutsnitt** | «Søk i dette kartutsnittet» avgrenser til området du ser på |
| **Stedsnøyaktighet** | Bare funn stedfestet innenfor 10, 100 eller 1000 meter |
| **Sesong** | Fra/til måned uansett år — «hva finnes her i august?» |
| **Tidsrom** | Siste 7/30/90 dager, i år, eller egendefinerte datoer |
| **Rødliste** | Alle rødlistede, kun truede (CR/EN/VU), eller én kategori av gangen |
| **Funnsted** | Fritekst mot lokalitets- og kommunenavn |
| **Kart** | Klyngekart med popup per funn, rødlistede arter i rødt |
| **Liste** | Sorterbar tabell med dato, art, kommune, sted, antall, nøyaktighet og kilde |
| **Steder** | Topplisten over kommuner — eller over funnsteder når du har valgt kommune |
| **Arter** | Hva er egentlig funnet her? Klikk en art for å søke videre på den |
| **Del** | Adressen husker filtrene dine, så et søk kan sendes videre eller bokmerkes |

Eksempel: <https://ragnhild.github.io/soppenogsant/?art=kantarell&fylke=18&presisjon=100>

Stedsnøyaktighet er verdt å merke seg: av 250 kantarellfunn i Nordland er bare 173
stedfestet innenfor 100 meter, og 112 innenfor 10 meter. Resten er så upresise at de
ikke hjelper deg i skogen.

Kjør det lokalt med `python -m http.server 8000 --directory docs` og åpne
<http://localhost:8000>.

## Kommandolinja

```bash
pip install -e .

sopp taxa kantarell                                   # finn arten
sopp obs --name kantarell --county Nordland --limit 20
sopp obs --name kantarell --kommune Bodø --from 2020-01-01 --csv kantarell.csv
sopp obs --group 9 --kommune 1804 --count             # antall soppfunn i Bodø
sopp stats --name kantarell --county Nordland --by municipality --top 10
sopp obs --name "Vulpes lagopus" --bbox 10.6,59.8,10.9,60.0 --geojson fjellrev.geojson
sopp obs --name kantarell --county Nordland --precision 100   # bare presise funn
sopp obs --group 9 --county Nordland --status threatened      # truet sopp
sopp obs --name kantarell --county Nordland --from-month 8 --to-month 9
sopp counties                                         # fylkesnummer
sopp kommuner bodø                                    # kommunenummer
sopp groups                                           # artsgrupper
```

Filtre på `obs` og `stats`: `--name`, `--taxon`, `--group`, `--county`, `--kommune`,
`--from`, `--to`, `--from-month`, `--to-month`, `--bbox`, `--wkt`, `--status`,
`--precision`, `--images-only`, `--no-children`, `--limit`.

`--precision` tar 10, 100 eller 1000 meter. `--status` tar enten en enkelt kategori
(`VU`, `NT` …) eller snarveiene `threatened` (CR, EN, VU) og `redlisted` (i tillegg
NT og DD). `--from-month`/`--to-month` gjelder uansett år, og tåler sesonger som går
over nyttår (`--from-month 11 --to-month 2`).

## Python

```python
from soppenogsant import ArtskartClient, ObservationFilter

client = ArtskartClient()
filters = ObservationFilter(
    taxon_ids=[client.resolve_taxon_id("kantarell")],
    areas=["Bodø"],              # kommune
    from_date="2020-01-01",
)

print(client.count(filters))
for observation in client.iter_observations(filters, limit=50):
    print(observation.date, observation.locality, observation.latitude, observation.longitude)
```

`iter_observations` blar seg gjennom API-et etter hvert som du leser, så store søk
trenger ikke lastes ned i sin helhet først.

## Hvorfor et lag oppå API-et?

Artskart-API-et har noen feller. Alle er håndtert her, i både nettstedet og pakken:

| Slik oppfører API-et seg | Hva prosjektet gjør |
| --- | --- |
| `filter.bounds.leftBottom` / `rightTop` blir **ignorert** | Geografiske søk sendes alltid som `filter.wktPolygon` |
| Geometri tolkes som **UTM33 (EPSG:32633)** uansett hva `filter.crs` sier — WGS84 inn gir null treff | `--bbox` / `--wkt` reprojiseres til UTM33 for deg |
| Koordinater kommer som tekst med komma som desimalskille | Tolkes til tall |
| Datoer kommer som `dd.MM.yyyy` | Tolkes til dato, vises som ISO |
| Samme funn returneres én gang per overlappende område (Svalbard, gamle fylker) | Duplikater fjernes under paginering |
| Navnefelt kan inneholde HTML | Fjernes |
| `/api/lookup/county` returnerer `null` | Fylkes- og kommunenumre følger med prosjektet |
| Fylkesnumre finnes i to generasjoner (dagens SSB-numre og de sammenslåtte fra 2018–2024) | Begge godtas; navn slår opp dagens numre |
| `filter.precision` er ikke meter, men bøtter: 0 = eksakt, 1 = 0–10 m, 2 = 10–100 m, 3 = 100–1000 m, 4 = over 1000 m | `--precision 100` sendes som bøttene 0, 1 og 2 |
| `filter.includeChildTaxons` gjør **ingen forskjell** — barnetaksa er med uansett | Ikke bygget noe rundt det |
| `filter.sourceDatabases` gir HTTP 500 | Brukes ikke |
| Det finnes ikke noe måneds- eller sesongfilter, bare absolutte datoer | Sesong filtreres lokalt, både i nettstedet og i `--from-month`/`--to-month` |

Kommuner filtreres med `filter.areas` og kommunenummer fra SSB — verifisert mot
API-et, ikke gjettet. Det samme gjelder presisjonsbøttene og rødlistekategoriene:
de er probet mot det kjørende API-et, ikke lest ut av dokumentasjonen.

## Utvikling

```bash
pip install -e ".[dev]"
pytest                                   # 32 tester, ingen nettverkskall
python scripts/update_reference_data.py  # oppdater fylke-, kommune- og gruppelister
```

Testene dekker blant annet projeksjonen (verifisert mot pyproj, avvik under en
nanometer), parsing av de norske tall- og datoformatene, duplikathåndtering og
oppslag av fylkes- og kommunenavn.

Referansedataene kommer fra Kartverkets Kommuneinfo-API (fylker og kommuner) og fra
Artskart (artsgrupper).

## Data og lisens

Data hentes fra <https://artskart.artsdatabanken.no/publicapi>
(Swagger: `/swagger`, spesifikasjon på `/swagger/docs/v1`).
Observasjonene er publisert av Artsdatabanken under CC BY 4.0 — oppgi Artsdatabanken
og det underliggende datasettet når du bruker dem. Skal du hente store mengder data,
bruk heller GBIF-kopien: datasett `b124e1e0-4755-430f-9eab-894f25a9b59c`.

Vær oppmerksom på at funnsteder for sårbare arter kan være skjult eller upresise i
kildedataene. Og sjekk alltid selv før du plukker og spiser noe — en observasjon i en
database er ingen artsbestemmelse av det du står med i hånda.

Koden her er MIT-lisensiert. Prosjektet er ikke tilknyttet Artsdatabanken.
