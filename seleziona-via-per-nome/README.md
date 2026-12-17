# selezionaviaPerNome

**Versione 4.00**

Script Python per la console di **QGIS** che cerca in uno stradario le strade di un elenco, per esempio una tabella Excel. Il confronto tollera le differenze di scrittura più comuni: abbreviazioni, articoli, numeri romani o in lettere, forme di "santo", errori di battitura e testo tra parentesi.

Per ogni tratto dello stradario lo script scrive quali nomi dell'elenco gli corrispondono e con quale punteggio. Poi seleziona i tratti trovati e stampa un riepilogo delle corrispondenze da ricontrollare e delle vie non trovate.

---

## Indice

- [Cosa fa](#cosa-fa)
- [Requisiti](#requisiti)
- [Uso](#uso)
- [Campi scritti nello stradario](#campi-scritti-nello-stradario)
- [Come funziona il confronto](#come-funziona-il-confronto)
- [Punteggio](#punteggio)
- [Configurazione](#configurazione)
- [Taratura degli errori di battitura](#taratura-degli-errori-di-battitura)
- [Riepilogo in console](#riepilogo-in-console)
- [Limiti e avvertenze](#limiti-e-avvertenze)
- [Novità della versione 4.00](#novità-della-versione-400)

---

## Cosa fa

Lavora su due layer caricati nel progetto QGIS:

| Layer | Ruolo | Esempio |
|---|---|---|
| **A** - stradario | layer in cui cercare e selezionare i tratti | `tbl_spz_stradario`, campo `name` |
| **B** - elenco | strade da cercare, per esempio un file Excel caricato in QGIS | `CTS-mec_ass`, campo `via` |

Esempi di corrispondenze trovate:

| Elenco (B) | Stradario (A) | Punteggio | Motivo |
|---|---|---|---|
| `Via Roma` | `VIA ROMA` | 1.00 | uguali |
| `Via della Liquirizia` | `VIA LIQUIRIZIA` | 1.00 | articoli e preposizioni ignorati |
| `V.le Europa` | `VIALE EUROPA` | 1.00 | tipo di strada abbreviato |
| `Vico Fontana` | `VICOLO FONTANA` | 1.00 | sinonimo del tipo di strada |
| `Via Venticinque Aprile` | `VIA 25 APRILE` | 1.00 | numero in lettere |
| `Via Pio IX` | `VIA PIO 9` | 1.00 | numero romano |
| `Via Sant'Anna`, `Via S. Anna`, `Via Santa Anna` | `VIA SAN ANNA` | 1.00 / 0.90 | forme di "santo" |
| `VIA V. RANALLI (CASE POPOLARI)` | `VIA VINCENZO RANALLI` | 0.90 | abbreviazione; la parentesi è ignorata |
| `Via F. Fontana` | `VIA FILIPPO FONTANA` | 0.90 | abbreviazione |
| `Via Fontana` | `VIA FILIPPO FONTANA` | 0.85 | parole mancanti |
| `Via Liquerizia` | `VIA LIQUIRIZIA` | 0.90 | errore di battitura |
| `Via Garibaldi` | `PIAZZA GARIBALDI` | 0.95 | tipo di strada diverso, accettato solo se non esiste `VIA GARIBALDI` |

Un tratto può corrispondere a **più nomi** dell'elenco. Per esempio `VIA FILIPPO FONTANA` può ricevere sia `Via F. Fontana` sia `Via Fontana`, e lo script li registra tutti.

---

## Requisiti

- **QGIS 3.x**, con la console Python integrata. Non servono librerie esterne.
- I due layer caricati nel progetto con i nomi indicati nella configurazione.
- Lo stradario deve essere **modificabile**: lo script scrive tre campi e, se mancano, li crea.

Formati dello stradario:
- **GeoPackage** e **PostGIS** funzionano senza accorgimenti.
- **Shapefile**: i campi di testo vengono creati da 254 caratteri. Se un valore è più lungo, lo script lo segnala.

---

## Uso

1. Apri il progetto QGIS con i due layer caricati.
2. Apri la console Python: **Plugin > Console Python** (`Ctrl+Alt+P`).
3. Clicca **Mostra editor** e apri `selezionaviaPerNome.py`.
4. Nella sezione `CONFIGURAZIONE`, all'inizio del file, imposta i nomi dei layer e dei campi:
   ```python
   nLayerA = "tbl_spz_stradario"   # stradario
   nomeColA = "name"               # campo con il nome della strada
   nLayerB = "CTS-mec_ass"         # elenco da cercare
   nomeColB = "via"                # campo con il nome della strada
   ```
5. Esegui lo script con il pulsante **Esegui script**.
6. Leggi il riepilogo in console. Per rivedere i tratti incerti, filtra lo stradario con:
   ```
   "rating_min" < 1
   ```

> **Attenzione:** i campi `ck_nome`, `rating` e `rating_min` vengono **riscritti a ogni lancio**, quindi i valori dei lanci precedenti si perdono. Se il layer è già in modifica, lo script scrive nel buffer di modifica e il salvataggio resta a te. Altrimenti scrive direttamente nella sorgente dati.

---

## Campi scritti nello stradario

| Campo | Tipo | Contenuto | Esempio |
|---|---|---|---|
| `ck_nome` | testo | nomi dell'elenco trovati, così come sono scritti nell'elenco | `Via R. Anna, Via Anna` |
| `rating` | testo | gli stessi nomi, ciascuno con il suo punteggio | `Via R. Anna (0.90), Via Anna (0.85)` |
| `rating_min` | numero | il punteggio più basso del tratto | `0.85` |

I nomi sono ordinati dal punteggio più alto al più basso. I tratti senza corrispondenze restano con i campi vuoti (NULL).

Filtri utili in QGIS:

```
"rating_min" < 1        -- tutte le corrispondenze non esatte
"rating_min" < 0.9      -- solo le più incerte
"ck_nome" IS NULL       -- tratti non associati a nessun nome dell'elenco
```

---

## Come funziona il confronto

### 1. Normalizzazione dei nomi

Ogni nome, sia dello stradario sia dell'elenco, viene scomposto in due parti:

- **Tipo di strada**: la prima parola, se è un tipo noto, ricondotta alla forma piena (`P.ZZA` → `PIAZZA`, `VICO` → `VICOLO`, `V.LE` → `VIALE`). Se il nome ha una sola parola o la prima parola non è un tipo noto, il tipo manca.
- **Parole**: le parole che restano, trasformate così:
  - il testo tra parentesi tonde o quadre viene tolto (`VIA ROMA (CENTRO)` → `VIA ROMA`);
  - tutto in maiuscolo e senza accenti (`Località` → `LOCALITA`);
  - punteggiatura e apostrofi, compresi quelli tipografici, diventano spazi (`dell'Acqua` → `ACQUA`);
  - articoli, preposizioni e congiunzioni vengono eliminati (`LA`, `DELLA`, `DEI`, `E`, …);
  - le forme di "santo" vengono unificate: `SAN`, `SANT'`, `SANTA`, `SANTO` → `SAN`; `SANTI`, `SS.`, `SANTISSIMA` → `SS`;
  - i numeri in lettere diventano cifre (`VENTICINQUE` → `25`, da 1 a 9999);
  - gli ordinali diventano cifre (`PRIMO MAGGIO` → `1 MAGGIO`). All'inizio del nome un ordinale si converte solo se è seguito da un mese, quindi `Via Primo Levi` resta com'è;
  - i numeri romani validi diventano cifre (`XXV` → `25`). Le sequenze non valide (`IIII`, `IC`) restano testo.

Le parole formano un **insieme**, quindi l'ordine non conta: `VIA ANNA RITA` corrisponde a `VIA RITA ANNA`.

### 2. Prima passata: parole uguali o abbreviate

Per ogni nome dell'elenco lo script cerca nello stradario:

- **corrispondenze piene**: tutte le parole del nome dell'elenco sono nel nome dello stradario (`VIA FONTANA` → `VIA FILIPPO FONTANA`);
- **corrispondenze per abbreviazione**: le parole che mancano sono abbreviazioni puntate di parole dello stradario (`VIA F. FONTANA` → `VIA FILIPPO FONTANA`).

Per essere veloce, lo script confronta solo i nomi che hanno almeno una parola in comune, usando un indice parola → nomi.

### 3. Seconda passata: errori di battitura

Solo per i nomi dell'elenco non trovati nella prima passata, lo script cerca parole scritte male (`LIQUERIZIA` → `LIQUIRIZIA`). La somiglianza si misura con la distanza di **Damerau-Levenshtein**, cioè quante lettere bisogna correggere per passare da una parola all'altra (lettera sbagliata, mancante, in più o scambiata con la vicina):

```
similarità = 1 - errori / lunghezza della parola più lunga
```

Due parole sono considerate la stessa parola scritta male se la similarità è almeno `SIMILARITA_MINIMA`. Per non confrontare ogni parola con tutte le altre, la ricerca usa un indice delle cancellazioni (tecnica *SymSpell*).

### 4. Tipo di strada

In entrambe le passate, se un nome dell'elenco trova vie **dello stesso tipo**, lo script tiene solo quelle: `VIA ROMA` corrisponde a `VIA ROMA`, non a `PIAZZA ROMA`. Solo se non trova nessuna via dello stesso tipo accetta vie di tipo diverso o senza tipo, con un punteggio ridotto.

---

## Punteggio

Ogni corrispondenza riceve un punteggio da 0 a 1, calcolato in due passi.

**a) Parole.** Vale la differenza peggiore, cioè il valore più basso tra:

| Situazione | Punteggio | Esempio |
|---|---|---|
| stesse parole | 1.00 | `VIA ROMA` / `VIA ROMA` |
| una parola abbreviata | `PUNTEGGIO_ABBREVIAZIONE` (0.90) | `VIA R. ANNA` / `VIA RITA ANNA` |
| il nome dell'elenco ha meno parole | `PUNTEGGIO_PAROLE_MANCANTI` (0.85) | `VIA ANNA` / `VIA RITA ANNA` |
| errore di battitura | similarità della parola | `LIQUERIZIA` / `LIQUIRIZIA` → 0.90 |

**b) Tipo di strada.** Se il tipo è diverso o manca da una delle due parti, il punteggio delle parole viene **moltiplicato** per `PUNTEGGIO_TIPO_DIVERSO` (0.95).

Esempi:
- `VIA F. FONTANNA` / `VIA FILIPPO FONTANA`: abbreviazione 0.90 ed errore di battitura 0.88 → **0.88**
- `VICO FONTANA` / `VIA FILIPPO FONTANA`, se nello stradario non esiste `VICOLO FONTANA`: parole mancanti 0.85 × tipo diverso 0.95 → **0.81**

Il punteggio serve a ordinare e valutare le corrispondenze: **non ne esclude nessuna**.

---

## Configurazione

Tutti i parametri sono nella sezione `CONFIGURAZIONE`, all'inizio del file. La parte dopo `DA QUI IN POI NON MODIFICARE` non va modificata.

### Layer e campi

| Parametro | Predefinito | Descrizione |
|---|---|---|
| `nLayerA` | `"tbl_spz_stradario"` | nome del layer dello stradario |
| `nomeColA` | `"name"` | campo dello stradario con il nome della strada |
| `nLayerB` | `"CTS-mec_ass"` | nome del layer dell'elenco |
| `nomeColB` | `"via"` | campo dell'elenco con il nome della strada |
| `nomeColVerifica` | `"ck_nome"` | campo di output con i nomi trovati |
| `nomeColRating` | `"rating"` | campo di output con nomi e punteggi |
| `nomeColRatingMin` | `"rating_min"` | campo di output con il punteggio minimo |

### Errori di battitura

| Parametro | Predefinito | Descrizione |
|---|---|---|
| `SIMILARITA_MINIMA` | `0.80` | similarità minima tra due parole (vedi la [taratura](#taratura-degli-errori-di-battitura)). `1.00` disattiva la ricerca |
| `MIN_LETTERE` | `5` | le parole più corte devono essere identiche (`ROSI`/`ROSSI`, `ORTI`/`ORTO`) |
| `STESSA_INIZIALE` | `True` | ammette l'errore solo tra parole con la stessa iniziale (evita `MORETTI`/`PORETTI`) |
| `ESCLUDI_SOLO_ULTIMA_LETTERA` | `True` | non considera errore la sola ultima lettera diversa (`ROSSI`/`ROSSO`, `PAOLO`/`PAOLA`) |
| `MAX_ERRORI_PAROLA` | `3` | limite tecnico agli errori cercati in una parola: alzarlo rallenta molto |

#### Tolleranza agli errori di battitura (taratura)

La similarita' tra due parole e':

similarita' = 1 - errori / lunghezza della parola piu' lunga

dove "errori" e' la distanza di Damerau-Levenshtein: quante correzioni di una lettera
servono per passare da una parola all'altra (lettera sbagliata, mancante, in piu', o
due lettere vicine scambiate). Esempi:
     LIQUERIZIA / LIQUIRIZIA   1 errore su 10 lettere -> 0.90
     GARIBLADI  / GARIBALDI    1 errore su  9 lettere -> 0.89 (lettere scambiate)
     MANZONNI   / MANZONI      1 errore su  8 lettere -> 0.88
     ROSSI      / ROSAI        1 errore su  5 lettere -> 0.80

SIMILARITA_MINIMA: similarita' minima perche' due parole siano considerate lo stesso
nome scritto male. Valore tra 0 e 1:
     1.00  ricerca degli errori di battitura disattivata
     0.90  1 errore da 10 lettere, 2 da 20 (molto prudente)
     0.85  1 errore da  7 lettere, 2 da 14
     0.80  1 errore da  5 lettere, 2 da 10, 3 da 15 (consigliato)
     0.75  1 errore da  4 lettere, 2 da  8, 3 da 12 (molti falsi positivi)
Le parole piu' corte di `MIN_LETTERE` restano comunque escluse: con `MIN_LETTERE = 5` le
parole di 4 lettere devono essere identiche anche con 0.75.

Per tararla segui la [procedura consigliata](#taratura-degli-errori-di-battitura).

### Punteggi

| Parametro | Predefinito | Descrizione |
|---|---|---|
| `PUNTEGGIO_ABBREVIAZIONE` | `0.90` | una parola dell'elenco è un'abbreviazione puntata |
| `PUNTEGGIO_PAROLE_MANCANTI` | `0.85` | il nome dell'elenco ha meno parole di quello dello stradario |
| `PUNTEGGIO_TIPO_DIVERSO` | `0.95` | moltiplicatore se il tipo di strada è diverso o manca |

### Altre opzioni

| Parametro | Predefinito | Descrizione |
|---|---|---|
| `TOGLI_TESTO_TRA_PARENTESI` | `True` | ignora nel confronto il testo tra parentesi tonde o quadre. In `ck_nome` resta il nome originale completo |

### Liste modificabili

- **`PAROLE_DA_ELIMINARE`**: articoli, preposizioni e congiunzioni ignorati nel confronto, solo se sono parole intere. Sono esclusi di proposito perché ambigui: `I` (anche numero romano: `VIA UMBERTO I`), `UNO` (anche numero) e `COL` (anche nome di luogo: `VIA COL DI LANA`).
- **`TIPI_STRADA`**: tipi di strada riconosciuti come prima parola, con abbreviazioni e sinonimi. Il formato è `'TIPO': ['abbreviazione', 'sinonimo', ...]`, e tutte le forme di una riga valgono come lo stesso tipo. Le forme si scrivono senza punti (`P.ZZA` → `'PZZA'`). Aggiungi qui le abbreviazioni usate nei tuoi dati:
  ```python
  'PIAZZA': ['PZZA', 'PZA', 'P'],
  'VICOLO': ['VICO', 'VLO', 'VIC'],
  ```
- **`SANTI`**: forme di "santo" ricondotte a una sola parola (`SAN` oppure `SS`).

---

## Taratura degli errori di battitura

Esempi di similarità:

| Parole | Errori | Similarità |
|---|---|---|
| `LIQUERIZIA` / `LIQUIRIZIA` | 1 su 10 lettere | 0.90 |
| `GARIBLADI` / `GARIBALDI` | 1 su 9 (lettere scambiate) | 0.89 |
| `MANZONNI` / `MANZONI` | 1 su 8 | 0.88 |
| `ROSSI` / `ROSAI` | 1 su 5 | 0.80 |

Errori ammessi con i diversi valori di `SIMILARITA_MINIMA`:

| Valore | Errori ammessi | Note |
|---|---|---|
| `1.00` | nessuno | ricerca disattivata |
| `0.90` | 1 da 10 lettere, 2 da 20 | molto prudente |
| `0.85` | 1 da 7 lettere, 2 da 14 | |
| `0.80` | 1 da 5 lettere, 2 da 10, 3 da 15 | **consigliato** |
| `0.75` | 1 da 4 lettere, 2 da 8, 3 da 12 | molti falsi positivi. Con `MIN_LETTERE = 5` le parole di 4 lettere restano escluse |

**Procedura consigliata:**
1. Lancia lo script con un valore basso, per esempio `0.75`.
2. Nel riepilogo, guarda in `CORRISPONDENZE DA CONTROLLARE` le righe con il solo motivo `[errore di battitura]`: lì il punteggio è la similarità delle parole. Se ci sono altri motivi, il punteggio può essere più basso.
3. Trova il falso positivo con il punteggio **più alto** e imposta la soglia appena sopra. Si perdono anche le corrispondenze giuste con un punteggio più basso.

---

## Riepilogo in console

Esempio di output:

```
Errori di battitura: similarita' minima 0.80, parole da 5 lettere, stessa iniziale, esclusa solo ultima lettera
Punteggi: abbreviazione 0.90, parole mancanti 0.85, tipo diverso x0.95
Tratti con ck_nome, rating, rating_min modificati: 42
Vie distinte nell'elenco: 120 - trovate: 117
Tratti dello stradario selezionati: 315

CORRISPONDENZE DA CONTROLLARE (punteggio < 1): 12
  punteggio  stradario  <-  elenco  [motivo]
  0.81  VIA FILIPPO FONTANA  <-  Vico Fontana  [parole mancanti, tipo diverso]
  0.85  VIA FILIPPO FONTANA  <-  Via Fontana  [parole mancanti]
  0.90  VIA LIQUIRIZIA  <-  Via Liquerizia  [errore di battitura]
  0.90  VIA VINCENZO RANALLI  <-  VIA V. RANALLI (CASE POPOLARI)  [abbreviazione]
  ...
  Per filtrare i tratti in QGIS:  "rating_min" < 1  (o la soglia voluta)

TOTALE VIE NON TROVATE: 3
  Via Inesistente
  ...

OPERAZIONE CONCLUSA in 0.3 s
```

I motivi possibili sono `abbreviazione`, `parole mancanti`, `errore di battitura`, `tipo diverso` e `tipo mancante`.

---

## Limiti e avvertenze

- **Corrispondenze da verificare.** Abbreviazioni e parole mancanti possono collegare vie diverse: `VIA ANNA` corrisponde sia a `VIA RITA ANNA` sia a `VIA ANNA MARIA`. Controlla le righe con `rating_min` < 1.
- **Parole in più nell'elenco.** Se il nome dell'elenco contiene parole che non sono nello stradario (né uguali, né abbreviate, né scritte male), la corrispondenza non viene trovata.
- **Nomi di una sola parola.** Il tipo di strada si riconosce solo se il nome ha almeno due parole: `Piazza` da sola resta una parola del nome.
- **Nome tutto tra parentesi.** Se togliendo la parentesi non resta nulla, per esempio `(Case Popolari)`, lo script usa il contenuto della parentesi.
- **Shapefile.** I campi di testo sono limitati a 254 caratteri, e i valori più lunghi vengono troncati dal formato. Lo script lo segnala in console.
- **Sovrascrittura.** I tre campi di output vengono riscritti a ogni esecuzione. Se ti servono i risultati precedenti, fai prima una copia del layer.

---

## Novità della versione 4.00

Rispetto alla 3.0.1:

- **Molto più veloce**: l'elenco viene letto e normalizzato una volta sola, lo stradario viene raggruppato per nome, si confrontano solo i nomi con parole in comune e la scrittura avviene in un'unica operazione.
- **Nuovi campi** `rating` e `rating_min`, con il punteggio di ogni corrispondenza.
- **Tipo di strada** riconosciuto e usato nel confronto, con abbreviazioni e sinonimi configurabili.
- **Errori di battitura** gestiti con una similarità e parametri tarabili.
- **Numeri in lettere e ordinali** convertiti in cifre.
- **Forme di "santo"** unificate: `SAN`, `SANT'`, `SANTA`, `S.`, `SS.`.
- **Testo tra parentesi** ignorato nel confronto.
- **Tutte le corrispondenze** vengono registrate, non solo la prima.
- **Errori corretti**:
  - le parole da eliminare venivano tolte anche dentro altre parole;
  - alcune parole venivano scambiate per numeri romani;
  - la prima parola veniva tolta anche quando non era un tipo di strada;
  - il confronto delle abbreviazioni si interrompeva alla prima coppia.
- **Nessuna dipendenza da numpy.**
