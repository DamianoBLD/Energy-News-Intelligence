# Linee guida per le etichette (schema v2)

Queste regole valgono sia per il modello sia per chi verifica a mano. Se cambiano, cambia anche la versione dello schema (`SCHEMA_VERSION` in `processing/annotator.py`): le etichette già salvate restano legate alla versione con cui sono nate.

## Campi

### Commodity principale

La commodity il cui mercato è toccato più direttamente. Una sola, obbligatoria.

| Valore | Quando |
|---|---|
| `CRUDE_OIL` | Produzione di greggio, OPEC+, prezzi, commercio e scorte di greggio, petroliere |
| `REFINED_PRODUCTS` | Benzina, diesel, jet fuel, olio combustibile, raffinerie e margini di raffinazione |
| `NATURAL_GAS` | Gas via tubo, prezzi, stoccaggi, produzione |
| `LNG` | Gas naturale liquefatto: carichi, terminali, spedizioni |
| `ELECTRICITY` | Prezzi dell'elettricità, reti, trasmissione, mix di generazione, accumuli per la rete |
| `COAL` | Estrazione, commercio, centrali a carbone |
| `NUCLEAR` | Fissione, fusione, uranio. Il nucleare **non** è rinnovabile |
| `RENEWABLES` | Eolico, solare, idroelettrico, geotermico |
| `NOT_RELEVANT` | Non riguarda un mercato delle commodity energetiche: eventi, visite istituzionali, casa, dichiarazioni politiche generiche, note di metodo statistico |

### Altre commodity

Le altre commodity i cui mercati sono toccati, anche nessuna. Sostituiscono la vecchia categoria `MULTIPLE`.

### Direzione

L'effetto atteso sul prezzo **della commodity principale** nei giorni o nelle settimane successive, come lo leggerebbe un operatore il giorno in cui la notizia esce.

- `BULLISH`: il prezzo tende a salire (meno offerta o più domanda).
- `BEARISH`: il prezzo tende a scendere (più offerta o meno domanda).
- `NEUTRAL`: nessun effetto chiaro a breve, solo effetti di lungo periodo, oppure forze opposte che si bilanciano.

Due regole:

1. **Conta l'effetto sul mercato, non il tono.** Un incendio in raffineria è una brutta notizia ma è `BULLISH` per i prodotti raffinati.
2. **La direzione vale per la commodity principale.** Lo stesso incendio è `BEARISH` per il greggio, perché la raffineria ferma ne compra meno: se la commodity principale è il greggio, la direzione cambia.

### Intensità

`0` nessuna, `1` moderata o locale, `2` forte o globale. `NEUTRAL` ha sempre intensità 0; `BULLISH` e `BEARISH` hanno almeno 1.

### Tipo di evento

| Valore | Quando |
|---|---|
| `SUPPLY_DISRUPTION` | Guasti, attacchi, incidenti, scioperi |
| `PRODUCTION_POLICY` | Decisioni di produzione di OPEC+ o delle aziende |
| `GEOPOLITICS` | Conflitti, sanzioni, diplomazia |
| `DATA_RELEASE` | Statistiche, scorte, rapporti |
| `PRICE_MOVE` | Cronaca dei movimenti di prezzo |
| `REGULATION` | Leggi, regole, politiche dei governi |
| `INVESTMENT` | Progetti, prestiti, acquisizioni |
| `WEATHER` | Meteo e clima che toccano domanda o offerta |
| `OTHER` | Nessuno dei precedenti |

### Paesi

Codici ISO a due lettere dei paesi direttamente coinvolti, separati da virgola (`IR,OM`). Anche nessuno.

### Certezza

- `FACT`: è già successo o è stato deciso ufficialmente.
- `CLAIM_OR_FORECAST`: dichiarazioni non verificate, indiscrezioni, previsioni, opinioni.

## Esempi dai nostri articoli

| Articolo | Commodity | Direzione | Intensità | Evento | Certezza |
|---|---|---|---|---|---|
| Iran Claims Three More Tankers Hit Mines in Hormuz | CRUDE_OIL | BULLISH | 2 | SUPPLY_DISRUPTION | CLAIM_OR_FORECAST |
| Oil Prices Tumble as Demand Fears Overshadow Hormuz Risks | CRUDE_OIL | BEARISH | 1 | PRICE_MOVE | FACT |
| Energy Department Announces $2.8 Billion Loan to Strengthen Grid Reliability in Wyoming | ELECTRICITY | NEUTRAL | 0 | INVESTMENT | FACT |
| Renewables Hit Record 65.4% Share of Germany's Power Generation | RENEWABLES | NEUTRAL | 0 | DATA_RELEASE | FACT |
| Mark your calendars: European Sustainable Energy Week 23-25 June 2027 | NOT_RELEVANT | NEUTRAL | 0 | OTHER | FACT |

## Come verificare

1. **Le prime 50 alla cieca.** Etichetta senza guardare la risposta del modello e segna `verified_blind = true`. Se parti dalla risposta del modello tendi a dargli ragione, e non misuri più quanto sbaglia.
2. **Le altre con la risposta del modello davanti**, `verified_blind = false`. Correggi solo dove non sei d'accordo, ma compila comunque tutti i campi `verified_*`.
3. **Casi ambigui.** Se nemmeno tu sai decidere, metti `verified_ambiguous = true` e spiega in `verification_note`. Vanno contati a parte, non forzati.
4. **Le colonne del modello non si toccano mai.** Le tue etichette vanno solo nelle colonne `verified_*`.
5. **Rileggi questo file** ogni tanto mentre etichetti: dopo cento articoli il criterio tende a spostarsi senza che te ne accorga.
