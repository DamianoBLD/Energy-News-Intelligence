# Labelling guidelines (schema v3)

These rules apply both to the model and to whoever verifies by hand. If they change, bump the schema version (`SCHEMA_VERSION` in `processing/annotator.py`): labels already saved stay tied to the version they were created with.

## Fields

### Main commodity

The commodity whose market is most directly affected. Exactly one, required.

| Value | When |
|---|---|
| `CRUDE_OIL` | Crude production, OPEC+, crude prices, trade and inventories, tankers carrying crude |
| `REFINED_PRODUCTS` | Gasoline, diesel, jet fuel, fuel oil, refineries and refining margins |
| `NATURAL_GAS` | Pipeline gas, gas prices, storage, production |
| `LNG` | Liquefied natural gas: cargoes, terminals, shipments |
| `ELECTRICITY` | Power prices, grids, transmission, generation mix, batteries used for grid storage |
| `COAL` | Mining, trade, coal-fired generation |
| `NUCLEAR` | Fission, fusion, uranium. Nuclear is **not** renewable |
| `RENEWABLES` | Wind, solar, hydropower, geothermal, tidal and wave power |
| `NOT_RELEVANT` | Not about an energy commodity market: events, institutional visits, housing, generic policy statements, statistics methodology, battery manufacturing, lithium and other critical minerals |

### Other commodities

Other commodities whose markets are also affected. Can be empty. Replaces the old `MULTIPLE` category.

### Direction

The expected effect on the price **of the main commodity** over the following days or weeks, as a market participant would read the news on the day it is published.

- `BULLISH`: the price is likely to rise (less supply or more demand).
- `BEARISH`: the price is likely to fall (more supply or less demand).
- `NEUTRAL`: no clear short-term effect, only long-term effects, or opposite forces that balance out.

Four rules:

1. **Judge the market effect, not the tone.** A refinery fire is bad news but `BULLISH` for refined products.
2. **Direction refers to the main commodity.** The same fire is `BEARISH` for crude, because the idle refinery buys less of it: if the main commodity is crude, the direction flips.
3. **Effects more than a year away are neutral.** A pipeline due in 2030 or a long-term target does not move this year's price.
4. **Renewables have no traded price**, so their direction is always `NEUTRAL`. News that moves power prices belongs to `ELECTRICITY`.

From schema v3 the model does not choose the direction directly: it explains what the news does to supply or demand, names that effect (less supply, more supply, more demand, less demand, price rose, price fell, mixed, none) and its horizon, and the code derives the direction with the rules above. Hand labels still give the direction directly.

### Intensity

`0` none, `1` moderate or local, `2` strong: the news can move the benchmark price (Brent, WTI, TTF, Henry Hub) on the day it comes out, as attacks on major routes, OPEC+ decisions or outages at large facilities do. `NEUTRAL` always has intensity 0; `BULLISH` and `BEARISH` have at least 1.

### Event type

| Value | When |
|---|---|
| `SUPPLY_DISRUPTION` | Outages, attacks, accidents, strikes |
| `PRODUCTION_POLICY` | Output decisions by OPEC+ or by companies |
| `GEOPOLITICS` | Conflicts, sanctions, diplomacy |
| `DATA_RELEASE` | Statistics, inventories, reports |
| `PRICE_MOVE` | Reports on price changes |
| `REGULATION` | Laws, rules, government policy |
| `INVESTMENT` | Projects, loans, deals |
| `WEATHER` | Weather and climate affecting supply or demand |
| `OTHER` | None of the above |

### Countries

ISO alpha-2 codes of the countries directly involved, comma-separated (`IR,OM`). Can be empty.

### Certainty

- `FACT`: it already happened or was officially decided.
- `CLAIM_OR_FORECAST`: unverified claims, unconfirmed reports, forecasts, opinions.

## Examples from our articles

| Article | Commodity | Direction | Intensity | Event | Certainty |
|---|---|---|---|---|---|
| Iran Claims Three More Tankers Hit Mines in Hormuz | CRUDE_OIL | BULLISH | 2 | SUPPLY_DISRUPTION | CLAIM_OR_FORECAST |
| Oil Prices Tumble as Demand Fears Overshadow Hormuz Risks | CRUDE_OIL | BEARISH | 1 | PRICE_MOVE | FACT |
| Energy Department Announces $2.8 Billion Loan to Strengthen Grid Reliability in Wyoming | ELECTRICITY | NEUTRAL | 0 | INVESTMENT | FACT |
| Renewables Hit Record 65.4% Share of Germany's Power Generation | RENEWABLES | NEUTRAL | 0 | DATA_RELEASE | FACT |
| Can an Underwater Kite Finally Make Tidal Power Commercially Viable? | RENEWABLES | NEUTRAL | 0 | OTHER | CLAIM_OR_FORECAST |
| MIT Lithium Method Tops 95% Extraction Across 17 Rock Types | NOT_RELEVANT | NEUTRAL | 0 | OTHER | FACT |
| Mark your calendars: European Sustainable Energy Week 23-25 June 2027 | NOT_RELEVANT | NEUTRAL | 0 | OTHER | FACT |

## How to label

Use the Label tab of the dashboard. Labels go to their own table (`human_labels`), one per article, so every model run is measured against the same labels and the model's output is never touched.

1. **Blind first.** The Label tab hides the model's answer by default and saves the label as blind. If you start from the model's answer you tend to agree with it, and you no longer measure how often it is wrong. Only blind labels count towards the accuracy figures.
2. **With the model's answer in view** only after the blind set: switch on "Show the model's labels"; those labels are saved as not blind.
3. **Ambiguous cases.** If you cannot decide either, tick "Ambiguous" and explain in the note. They are counted apart, not forced.
4. **Articles come in a fixed shuffled order**, so the labelled sample is not just the oldest or the newest news.
5. **Reread this file** now and then while labelling: after a hundred articles your criteria tend to drift without you noticing.

Then run `python -m evaluation.annotations`: it writes the accuracy of every run to `docs/results/annotation_evaluation.md`.
