![Smart Spidslast- & Tarifvagt logo](assets/logo.png)

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?style=for-the-badge)](https://hacs.xyz/)
[![CI](https://img.shields.io/github/actions/workflow/status/MRDonnii/spidslast_vagt/ci.yml?branch=main&style=for-the-badge&label=CI)](https://github.com/MRDonnii/spidslast_vagt/actions/workflows/ci.yml)
[![GitHub Release](https://img.shields.io/github/v/release/MRDonnii/spidslast_vagt?include_prereleases&style=for-the-badge)](https://github.com/MRDonnii/spidslast_vagt/releases)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-Integration-18BCF2.svg?style=for-the-badge&logo=home-assistant&logoColor=white)](https://www.home-assistant.io/)

# Smart Spidslast- & Tarifvagt

**Smart Spidslast- & Tarifvagt** er en komplet, dansk Home Assistant-integration (HACS), der beskytter din hovedsikring mod overbelastning, holder strømkrævende apparater ude af de dyre kogespids-tariffer og automatisk finder de billigste timer.

---

## Hvad gør den & hvad bruges den til?

Når elbil, varmepumpe, tørretumbler, induktionskomfur og opvaskemaskine kører samtidig i tidsrummet 17–21, rammer både elregningen (kogespids-tarif) og hovedsikringen loftet.

- **Beskytter hovedsikringen automatisk:** Overvåger husets samlede forbrug og pauser fleksible belastninger i din valgte prioriteringsrækkefølge — med tidsforsinkelse og hysterese, så kortvarige spidser ignoreres.
- **Slut med dyr kogespids:** Blokerer eller udskyder udvalgte apparater automatisk i de dyreste tarif-timer og gendanner dem sikkert bagefter (inkl. tidligere `hvac_mode` på varmepumper).
- **Billigste sammenhængende vindue:** Finder automatisk dagens billigste timer til vask, opvask, varmt brugsvand eller opladning.
- **Hvem er den til?** Husstande med elbil, varmepumpe eller timeafregnet el, der vil spare penge og undgå sprungne sikringer.

## Tilhørende dashboard-kort

Integrationen har sit eget skræddersyede Lovelace-kort i kortpakken **[MRDonnii/ha-smart-home-cards](https://github.com/MRDonnii/ha-smart-home-cards)** (installeres nemt via HACS):

- **Dedikeret kort:** `custom:ha-spidslast-vagt-card` — viser live-status, nøgletal og hurtige betjeningsknapper i et gennemført, mobilvenligt design.
- **Samlet hus-overblik (`custom:ha-hus-helbred-card`):** Indgår også som en del af det samlede sundheds- og driftsoverblik i `ha-smart-home-cards`, så du kan se husets tilstand på ét kort.

---

## Funktioner

### 1. Spidslast- & hovedsikringsvagt
- Overvåger husets samlede effekt (`sensor.*` i **W** eller **kW** — konverteres automatisk) mod en konfigurerbar effektgrænse (fx 10.000 W / 16 A × 3).
- Indbygget **tidsforsinkelse** før neddrosling (standard 30 s), så korte spidser som en elkedel ignoreres.
- **Sikkerheds-hysterese** og genetableringsforsinkelse (standard 1.000 W og 120 s), så belastninger ikke klaprer frem og tilbage.
- **Prioriteret neddrosling:** Fleksible belastninger (`switch.*` og `climate.*`) pauses i din valgte rækkefølge (først i listen pauses først; ved genetablering kommer den vigtigste tilbage først).
- **Sikker genetablering:** Integrationen genetablerer **kun** enheder, den selv har pauset, og husker den tidligere `hvac_mode` på varmepumper/termostater (`climate.*`).

### 2. Tarif- & kogespids-vagt
- Konfigurerbart spids-tidsvindue (standard `17:00`–`21:00`, understøtter også vinduer over midnat).
- Valgfri **højpris-grænse** i kr/kWh (standard `3,00 kr/kWh`; `0` deaktiverer) ud fra din elpris-sensor.
- Kan automatisk pause fleksible belastninger under spidstarif og genetablere dem igen, når tarifen eller spidsprisen er forbi.
- Manuel tilsidesættelse (`switch.spidslast_vagt_midlertidig_tilsidesaettelse`) genetablerer øjeblikkeligt alle pausede belastninger og suspenderer neddrosling.

### 3. "Kør i billigste vindue"-planlægger
- Understøtter elpris-sensorer fra **Strømligning** (`prices`), **Nord Pool** (`raw_today` / `raw_tomorrow`) og **Energi Data Service** (`raw_today` / `raw_tomorrow`).
- Beregner løbende de billigste sammenhængende vinduer inden for de næste 24 timer for **1t, 2t, 3t og 4t**.
- Med servicen `spidslast_vagt.schedule_cheapest` kan du med ét klik lægge fx vaskemaskine, opvaskemaskine, poolpumpe eller elbil-lader i det billigste vindue inden for din valgte deadline.

## Installation via HACS

1. Åbn **HACS** i Home Assistant.
2. Vælg **Tilpassede arkiver (Custom repositories)** i menuen øverst til højre.
3. Tilføj `https://github.com/MRDonnii/spidslast_vagt` med kategori **Integration**.
4. Installér **Smart Spidslast- & Tarifvagt** og genstart Home Assistant.
5. Gå til **Indstillinger → Enheder og tjenester → Tilføj integration** og søg efter **Smart Spidslast- & Tarifvagt**.

## Entiteter

| Entitet | Type | Beskrivelse |
| --- | --- | --- |
| `binary_sensor.spidslast_vagt_spidslast_aktiv` | Binary Sensor | `on` når effektgrænsen er overskredet eller belastninger er pauset pga. overbelastning |
| `binary_sensor.spidslast_vagt_kogespids_aktiv` | Binary Sensor | `on` i spids-tidsvinduet eller når elprisen er over prisgrænsen |
| `binary_sensor.spidslast_vagt_belastning_pauset` | Binary Sensor | `on` når mindst én fleksibel belastning er pauset af integrationen |
| `sensor.spidslast_vagt_status` | Sensor (enum) | `ok`, `peak_tariff`, `overload_shedding` eller `manual_override` |
| `sensor.spidslast_vagt_effekt_udnyttelse` | Sensor (%) | Aktuel udnyttelse af effektgrænsen i procent samt restkapacitet i W |
| `sensor.spidslast_vagt_billigste_vindue_2t` | Sensor | Næste billigste sammenhængende 2-timers vindue (attributter indeholder 1t, 2t, 3t og 4t) |
| `sensor.spidslast_vagt_planlagte_jobs` | Sensor | Antal aktive planlagte jobs samt hele jobkøen i attributter |
| `switch.spidslast_vagt_auto_styring` | Switch | Slår automatisk neddrosling til eller fra |
| `switch.spidslast_vagt_midlertidig_tilsidesaettelse` | Switch | Genetablerer straks pausede belastninger og sætter auto-styring på pause |
| `number.spidslast_vagt_effektgraense` | Number (W) | Justér maksimal effektgrænse live |
| `number.spidslast_vagt_prisgraense` | Number (kr/kWh) | Justér højpris-grænse live (`0` deaktiverer) |

## Services

### `spidslast_vagt.schedule_cheapest`
Planlægger en entitet til at køre i det billigste sammenhængende vindue inden for en deadline.

```yaml
action: spidslast_vagt.schedule_cheapest
data:
  entity_id: switch.opvaskemaskine
  duration_hours: 2
  deadline_hours: 12
```

### `spidslast_vagt.cancel_job`
Annullerer et specifikt job (via `job_id`), alle jobs for en `entity_id`, eller alle aktive jobs hvis ingen felter angives.

```yaml
action: spidslast_vagt.cancel_job
data:
  entity_id: switch.opvaskemaskine
```

### `spidslast_vagt.restore_all`
Genetablerer øjeblikkeligt alle fleksible belastninger, som integrationen selv har pauset.

```yaml
action: spidslast_vagt.restore_all
```

## Licens

MIT — se [LICENSE](LICENSE).
