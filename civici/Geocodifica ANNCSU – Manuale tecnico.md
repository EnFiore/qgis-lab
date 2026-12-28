# Geocodifica ANNCSU – Manuale tecnico

Manuale per chi deve modificare `geocodifica_anncsu.py`. Descrive l'architettura, il
flusso delle chiamate e la logica di ogni funzione. Per l'uso dello strumento vedi
`README.md`, comune a tutti gli script della cartella `Civici`.

In QGIS l'algoritmo è nel gruppo **CIVICI**, insieme a "Normalizza Civici", che può preparare i
campi via e civico (vedi [§9](#9-uso-dopo-normalizza-civici)).

---

## 1. Architettura

Lo script è un unico file organizzato in quattro livelli. Ognuno usa solo quelli sotto.

| Livello | Contenuto | Dipende da QGIS |
|---|---|---|
| 1. Normalizzazione testi | funzioni pure su stringhe: `testo_base`, `normalizza_via`, `normalizza_comune`, `separa_civico`, `estrai_civico_da_via`, `converti_numeri`, `distanza_refusi`… | no |
| 2. Indice in memoria | classi `Via` e `Comune`, funzioni `trova_civico`, `scegli_via`, `sposta_lungo_via`, `civico_centrale` | no |
| 3. Accesso al DB | classe `DbCivici` (sqlite3 in sola lettura) | no |
| 4. Orchestrazione | `geocodifica()` (un indirizzo) e `GeocodificaAnncsu` (algoritmo Processing) | solo `GeocodificaAnncsu` e `percorso_db` |

I livelli 1–3 e `geocodifica()` non usano QGIS: si possono testare con Python puro
(vedi [§8](#8-test-fuori-da-qgis)).

### Dipendenze

Solo librerie standard: `difflib` (somiglianza), `math`, `os`, `re`, `sqlite3`,
`unicodedata` (rimozione accenti), `collections.defaultdict`. Da QGIS servono le classi
`Qgs*` di Processing, `QVariant` e `QIcon`.

### Flusso di un'esecuzione

```
processAlgorithm
 ├─ lettura parametri, percorso_db(), creazione dei sink
 ├─ DbCivici(percorso)                 carica l'elenco dei comuni (SELECT DISTINCT)
 ├─ ordina le feature per comune normalizzato
 ├─ per ogni feature
 │    ├─ cambio comune → db.cache.clear()  (libera la memoria del comune precedente)
 │    ├─ geocodifica(db, via, civico, comune, istat, …)  → dizionario r
 │    ├─ statistiche (comuni assenti/ambigui/corretti, vie non trovate)
 │    └─ scrittura feature in OUTPUT (+ NON_TROVATI se serve)
 ├─ db.chiudi()
 └─ riepilogo e avvisi nel registro
```

---

## 2. Costanti di configurazione

| Costante | Uso |
|---|---|
| `TABELLA_CIVICI`, `CARTELLA_DATI`, `NOME_DB`, `NOME_ICONA` | Nome della tabella e percorsi relativi di DB e icona. |
| `CARTELLA_SCRIPT` | Cartella del file `.py`; è `None` se lo script gira dall'Editor di Processing (non esiste `__file__`). |
| `PUNTI` | Punteggio base per stato. **L'ordine delle chiavi** è anche l'ordine del riepilogo, e le chiavi sono l'elenco degli stati validi (`cercati = sum(conteggio[s] for s in PUNTI)`). |
| `PENALITA_VIA` | Penalità per modo di ricerca della via. **L'ordine delle chiavi è il rango**: `list(PENALITA_VIA).index(modo)`, più basso = più preciso (`esatta` < `parole` < `fuzzy` < `ambigua` < `solo_nome`). Aggiungendo un modo, va inserito nella posizione giusta. |
| `DA_RIVEDERE`, `PUNTI_MAX_DA_RIVEDERE` | Modi che rendono il risultato "da rivedere" e il loro tetto di punteggio (50). |
| `ABBREVIAZIONI` | Abbreviazione del tipo strada (DUG) → forma estesa, applicata solo alla prima parola. Le chiavi sono già normalizzate (senza punti). |
| `DUG` | Parole considerate tipo strada (tolte per ottenere `senza_dug`). |
| `PAROLE_VUOTE` | Articoli/preposizioni ignorati nel confronto per parole. |
| `SANTISSIMO` | Varianti di "santissimo", ridotte a `SANTISSIMA`. |
| `SENZA_NUMERO` | Valori del civico che significano "senza numero". |
| `NUMERI_IN_LETTERE`, `MESI`, `_ROMANO`, `_VALORI_ROMANI` | Tabelle per `converti_numeri`. `NUMERI_IN_LETTERE` è generata una volta al caricamento da `_numeri_in_lettere()` (UNO…NOVANTANOVE → 1…99, con elisione VENTUNO/VENTOTTO). |
| `_SS_STATALE`, `_SS_SANTISSIMA`, `_STRADA_NUMERATA` | Regex per `SS 9` (strada statale), `SS.` (Santissima) e strade numerate (il numero non è un civico). |
| `METRI_PER_GRADO` | 111320 m: conversione gradi ↔ metri in `sposta_lungo_via`. |
| `CAMPI_GEO` | Campi di output `(nome, QVariant, lunghezza)`. **L'ordine deve coincidere** con la lista `attrs` costruita in `processAlgorithm`. |

---

## 3. Grafo delle chiamate

### Chi chiama chi

```
GeocodificaAnncsu.processAlgorithm
 ├─ percorso_db
 ├─ DbCivici.__init__ ──────────────── normalizza_comune
 ├─ normalizza_comune                  (ordinamento e cambio comune)
 ├─ geocodifica
 │   ├─ separa_civico ──────────────── testo_base
 │   ├─ estrai_civico_da_via           (_STRADA_NUMERATA)
 │   ├─ DbCivici.risolvi_comune
 │   │   ├─ normalizza_comune ──────── testo_base
 │   │   ├─ refusi_ammessi
 │   │   ├─ distanza_refusi
 │   │   └─ DbCivici.nomi_simili ───── difflib.get_close_matches
 │   ├─ DbCivici.carica
 │   │   ├─ normalizza_istat
 │   │   ├─ separa_civico
 │   │   ├─ testo_base                 (esponente)
 │   │   └─ Comune.aggiungi
 │   │       ├─ normalizza_via
 │   │       └─ Via.aggiungi
 │   ├─ normalizza_istat
 │   ├─ Comune.trova_via
 │   │   ├─ normalizza_via
 │   │   ├─ tipo_strada ────────────── normalizza_via
 │   │   ├─ parole_compatibili
 │   │   └─ difflib.get_close_matches / SequenceMatcher
 │   ├─ scegli_via
 │   ├─ Comune.vie_simili              (solo se la via non è trovata)
 │   │   ├─ normalizza_via
 │   │   └─ difflib.SequenceMatcher / get_close_matches
 │   ├─ civico_centrale                (SOLO_COMUNE)
 │   ├─ trova_civico
 │   │   ├─ civico_preferito
 │   │   └─ sposta_lungo_via ───────── civico_preferito
 │   └─ Via.centro ─────────────────── civico_centrale   (SOLO_VIA)
 │       └─ sposta_lungo_via
 ├─ DbCivici.risolvi_comune            (di nuovo, per le statistiche: risultato in cache)
 ├─ DbCivici.nomi_simili               (riepilogo comuni assenti)
 └─ DbCivici.chiudi

normalizza_via
 ├─ testo_base
 └─ converti_numeri ────────────────── romano_a_intero

GeocodificaAnncsu.shortHelpString / initAlgorithm / icon   (solo interfaccia QGIS)
```

### Chi è chiamato da chi (funzioni condivise)

| Funzione | Chiamata da |
|---|---|
| `testo_base` | `normalizza_comune`, `normalizza_via`, `separa_civico`, `DbCivici.carica` |
| `normalizza_via` | `tipo_strada`, `Comune.aggiungi`, `Comune.trova_via`, `Comune.vie_simili`, `geocodifica` |
| `normalizza_comune` | `DbCivici.__init__`, `DbCivici.risolvi_comune`, `processAlgorithm` |
| `separa_civico` | `geocodifica`, `DbCivici.carica` |
| `normalizza_istat` | `geocodifica`, `DbCivici.carica` |
| `civico_centrale` | `Via.centro`, `geocodifica` |
| `civico_preferito` | `trova_civico`, `sposta_lungo_via` |
| `sposta_lungo_via` | `trova_civico`, `geocodifica` |

---

## 4. Strutture dati

### 4.1 `DbCivici`

| Attributo | Tipo | Contenuto | Durata |
|---|---|---|---|
| `con` | `sqlite3.Connection` | connessione in sola lettura (`?mode=ro`) | tutta l'esecuzione |
| `comuni` | `defaultdict(list)` | nome normalizzato → `[nome ANNCSU, …]` | tutta l'esecuzione |
| `cache` | `dict` | nome ANNCSU → `{istat: Comune}` (risultato di `carica`) | **svuotata a ogni cambio di comune** da `processAlgorithm` |
| `cache_refusi` | `dict` | nome normalizzato → esito di `risolvi_comune` (solo nomi non esatti) | tutta l'esecuzione |

La lista in `comuni` ha più elementi solo se due grafie ANNCSU diverse si normalizzano
uguali. `risolvi_comune` usa sempre la prima.

### 4.2 `Comune`

Un oggetto per ogni **codice ISTAT**: i comuni omonimi in province diverse sono oggetti
distinti con lo stesso `nome`.

| Attributo | Contenuto |
|---|---|
| `nome`, `istat` | Nome ANNCSU e codice ISTAT a 6 cifre. |
| `vie` | odonimo ANNCSU → `Via` |
| `per_completo` | `normalizza_via(...)[0]` (es. `VIA ROMA`) → `[Via]` |
| `per_senza_dug` | `normalizza_via(...)[1]` (es. `ROMA`) → `[Via]` (VIA ROMA e PIAZZA ROMA hanno la stessa chiave) |
| `parole` | odonimo ANNCSU → `normalizza_via(...)[2]` (es. `['ROMA']`) |
| `tutti` | tutti i civici del comune `(num, esp, lon, lat, id_acc)`, per il centro del comune |
| `cache_simili` | `senza_dug` cercato → risultato di `vie_simili` |

### 4.3 `Via`

`__slots__` per risparmiare memoria (una grande città ha decine di migliaia di vie).

| Attributo | Contenuto |
|---|---|
| `nome`, `id_via` | Odonimo ANNCSU e `progressivo_nazionale`. |
| `civici` | lista `(num, esp, lon, lat, id_acc)`, compresi quelli senza numero |
| `per_numero` | `num` → `[(esp, lon, lat, id_acc)]`, solo civici con numero |

### 4.4 Esito di `geocodifica` (dizionario `r`)

| Chiave | Tipo | Note |
|---|---|---|
| `stato` | str | una chiave di `PUNTI` |
| `punti` | int | 0–100 |
| `via`, `id_via` | str, int | via scelta |
| `civico`, `esp`, `id_acc` | int, str, int | civico usato (`id_acc` è `None` se interpolato) |
| `comune`, `istat` | str | comune scelto (anche se la via non è trovata, purché univoco) |
| `lon`, `lat` | float | WGS84; `None` = nessun punto |
| `note` | list[str] | unite con `"; "` e tagliate a 254 caratteri in output |
| `rivedere` | bool | → `geo_rivedere = 'SI'` |
| `via_non_trovata`, `vie_simili` | str, list | solo per il riepilogo, non scritte in output |

---

## 5. Logiche principali

### 5.1 Normalizzazione

Testo in input e dati ANNCSU passano per **le stesse funzioni**, così si confrontano
stringhe nella stessa forma.

- `testo_base`: maiuscolo, niente accenti (NFKD + scarto dei combining), punteggiatura
  → spazio, spazi compattati.
- Via: `normalizza_via` produce tre forme. Ogni passo di `trova_via` usa quella adatta:
  - `completo`: `VIALE PIETRO NENNI`
  - `senza_dug`: `PIETRO NENNI`
  - `parole`: `['PIETRO', 'NENNI']`
- Numeri: romani, cifre, numeri in lettere e ordinali diventano il token `#n`
  (`XX` = `VENTI` = `20` → `#20`).

### 5.2 Ricerca del comune (a cascata)

`risolvi_comune`:
1. vuoto → nota "Il campo Comune ha un valore vuoto o nullo";
2. corrispondenza esatta sul nome normalizzato;
3. altrimenti cerca un refuso con `distanza_refusi` (Damerau-Levenshtein). Condizioni:
   - limite di correzioni da `refusi_ammessi`;
   - lunghezza che differisce al massimo di 1;
   - **candidato unico** alla distanza minima;
4. se non trova nulla, il comune è assente: nota con `nomi_simili` (solo suggerimento).

La regola sulla lunghezza impedisce Bolognano → Bologna. Senza un candidato unico non
si assegna nulla.

**Limite noto:** un comune assente dal DB viene sostituito se ne esiste uno solo con una
lettera diversa: `Picciano` → `Cicciano`. Il codice ISTAT non lo impedisce: `geocodifica`
aggiunge la nota "codice ISTAT … non corrisponde" ma prosegue con il comune sostituito.

### 5.3 Ricerca della via (a cascata)

`Comune.trova_via`, dal più preciso al meno preciso. Il primo passo che trova qualcosa
esce con `return`.

| Passo | Chiave | Modo restituito |
|---|---|---|
| a | `per_completo[completo]` | `esatta` |
| b | `per_senza_dug[senza_dug]`, filtrato per stesso tipo strada | `esatta`, oppure `solo_nome` se nessuna ha lo stesso tipo |
| c | `parole_compatibili` su tutte le vie; vince chi ha meno parole | `parole`, `ambigua` (pari merito) o `solo_nome` |
| d | `difflib.get_close_matches(senza_dug, …, cutoff=soglia)` | `fuzzy` o `solo_nome` |

`geocodifica` gestisce inoltre le **varianti della via**:
- campo civico compilato e via che termina con un numero: cerca `[via, via_senza_numero]`
  e tiene il rango migliore; a parità vince la via com'è scritta;
- campo civico vuoto, SNC o 0: la via viene sostituita da quella senza numero e il numero
  diventa il civico. Vale anche per i numeri che fanno parte del nome: `Viale 7 Giugno 1981`
  senza civico viene cercato come civico 1981.

### 5.4 Comuni omonimi

`carica` restituisce `{istat: Comune}`. Il codice ISTAT in input, se presente, filtra
il dizionario. Altrimenti la via viene cercata in tutti gli omonimi:
- vince il rango migliore;
- a pari rango vince il comune che ha il civico (`ha_civico`);
- se restano più candidati a pari rango, `comune_ambiguo = True`, quindi
  `rivedere` e tetto di 50 punti.

### 5.5 Ricerca del civico

`trova_civico`, in ordine:

| Caso | Stato |
|---|---|
| numero ed esponente uguali | `OK` |
| stesso numero, esponente diverso (preferisce quello senza esponente) | `ESPONENTE_DIVERSO` |
| tra due civici dello stesso lato (parità), se `sopra − sotto ≤ 2 × tolleranza`; interpolazione lineare | `INTERPOLATO` |
| civico più vicino (prima stesso lato, poi qualsiasi), entro la tolleranza | `CIVICO_VICINO` |
| numero oltre l'ultimo / prima del primo | `FINE_VIA` / `INIZIO_VIA` |
| altrimenti | `None`: `geocodifica` passa a `SOLO_VIA` (se `fallback_via`) o resta senza punto |

Gli stati che si appoggiano a un civico esistente (`CIVICO_VICINO`, `INIZIO_VIA`,
`FINE_VIA`, `SOLO_VIA`) vengono spostati di `spostamento` metri con `sposta_lungo_via`.

### 5.6 Punteggio

```
punti = max(PUNTI[stato] − PENALITA_VIA[modo], 1)
se modo ∈ DA_RIVEDERE oppure comune_ambiguo:  rivedere = True, punti = min(punti, 50)
```

`NON_TROVATO` resta a 0 (si esce prima del calcolo). `SOLO_COMUNE` vale 10 fissi
(impostato direttamente nel ramo "via non trovata").

### 5.7 Memoria e prestazioni

- **Ordinamento per comune** in `processAlgorithm`: ogni comune viene letto dal DB una
  volta (`carica` + `cache`) e liberato al cambio (`db.cache.clear()`). In memoria c'è
  un solo comune alla volta.
- **Conseguenza:** tutto ciò che serve dopo il cambio di comune va copiato durante il
  ciclo. Per questo `vie_simili` viene salvato in `r` e poi in `vie_non_trovate`.
  `Comune.cache_simili` muore con il `Comune`.
- `cache_refusi`: il calcolo dei refusi (confronto con ~5.500 nomi) viene fatto una
  volta per nome errato.
- `vie_simili`:
  - confronta ogni parola cercata con le **parole distinte** del comune una sola volta
    (`SequenceMatcher` con `set_seq2` fisso);
  - scarta con `quick_ratio()` prima di calcolare `ratio()`;
  - tempo misurato: circa 0,1 s per una via non trovata a Roma (~20.000 vie).
- Query DB: `SELECT DISTINCT nome_comune` all'avvio (serve l'indice su `nome_comune`)
  e un `SELECT … WHERE nome_comune = ?` per comune.

---

## 6. Riferimento funzioni

Per ogni funzione: cosa fa, parametri essenziali, valore restituito, punti delicati.

### 6.1 Configurazione

#### `percorso_db() -> (str | None, list[str])`
Cerca `anncsu_dati/db_civici_anncsu.sqlite` prima in `CARTELLA_SCRIPT`, poi nella
cartella del progetto (`QgsProject.instance().homePath()`). Restituisce il percorso
trovato (o `None`) e l'elenco dei percorsi provati, per il messaggio di errore.

### 6.2 Normalizzazione testi

#### `testo_base(s) -> str`
- **s**: qualsiasi valore. `None`, `'NULL'` e `'None'` danno `''`.
- Base di tutte le normalizzazioni. Rimuove gli accenti con `unicodedata.normalize("NFKD")`
  e sostituisce ogni carattere non `[A-Z0-9]` con uno spazio.

#### `romano_a_intero(s) -> int | None`
- **s**: parola maiuscola.
- Accetta solo romani 1–89 con I V X L (regex `_ROMANO`), così esclude parole comuni
  come `DI`, `MI`, `CI`. Ogni lettera si sottrae se la successiva vale di più.

#### `converti_numeri(parole) -> list[str]`
- **parole**: lista di parole già normalizzate.
- Sostituisce cifre, numeri in lettere, ordinali (`1O`, `2A`) e romani con `#n`.
- Regole sui romani:
  - mai se il nome è una sola parola;
  - una lettera singola è un romano solo se è l'ultima parola (`CARLO V`) o se precede
    un mese (`I MAGGIO`); altrimenti è un'iniziale (`V. ALFIERI`).

#### `normalizza_comune(nome) -> str`
`testo_base` + `S` iniziale → `SAN`. Il risultato è la chiave di `DbCivici.comuni`.

#### `distanza_refusi(a, b) -> int`
- **a, b**: stringhe normalizzate.
- Distanza di Damerau-Levenshtein (variante *optimal string alignment*): conta
  sostituzioni, inserimenti, cancellazioni e scambi di due lettere adiacenti.
- Programmazione dinamica su tre righe (`prec2`, `prec`, `cur`), memoria O(len(b)).

#### `refusi_ammessi(nome) -> int`
Lettere (senza spazi) < 5 → 0; ≤ 9 → 1; oltre → 2. **È qui che si regola la tolleranza
sui nomi dei comuni.**

#### `normalizza_via(via) -> (completo, senza_dug, parole)`
- **via**: testo originale (servono i punti per riconoscere `P.zza`).
- Passi, in ordine:
  1. `SS`+numero → `STRADA STATALE`; `SS.` → `SANTISSIMA` (sul testo grezzo);
  2. abbreviazione puntata in prima posizione compattata (`P.zza` → `PZZA`);
  3. `testo_base` e divisione in parole;
  4. espansione di `ABBREVIAZIONI` sulla prima parola;
  5. `SANTISSIMO/…` → `SANTISSIMA`;
  6. `converti_numeri`.
- `senza_dug`: salta le parole iniziali in `DUG`, ma ne lascia sempre almeno una.
- `parole`: `senza_dug` senza `PAROLE_VUOTE`.
- **Va applicata identica a input e DB**: ogni modifica cambia anche le chiavi di
  `Comune.per_*`.

#### `tipo_strada(via) -> str`
Ultima parola DUG in testa al nome (`completo` meno `senza_dug`). `''` se il tipo non è
indicato.

#### `separa_civico(valore) -> (int | None, str)`
- **valore**: testo o numero (gestisce `12.0` dei campi numerici).
- Le cifre iniziali sono il numero, il resto (senza spazi) è l'esponente.
- Valori in `SENZA_NUMERO` o numero 0 → `(None, '')`.

#### `normalizza_istat(valore) -> str`
Codice a 6 cifre con zeri iniziali (`15146.0` → `'015146'`). `''` se non è valido.

#### `estrai_civico_da_via(via) -> (via, civico_testo)`
- Regex: `^(.*?\S)[\s,]+(\d+ esponente?)\s*$`.
- Il gruppo 1 è il più corto possibile, quindi separa solo l'ultimo numero
  (`Viale 7 Giugno 1981 11` → `Viale 7 Giugno 1981` + `11`).
- Non separa se il nome finisce con SS/SP/SC o Strada Statale/Provinciale/Comunale
  (`_STRADA_NUMERATA`).
- Senza numero finale restituisce `(via, '')`.

#### `parole_compatibili(input_parole, db_parole) -> bool`
- Vero se ogni parola cercata compare **nello stesso ordine** tra quelle del DB.
- Le parole del DB in più sono ammesse.
- Una lettera singola vale come iniziale (`G` ~ `GUGLIELMO`), ma non per l'ultima
  parola cercata, che deve coincidere esattamente.

### 6.3 Indice in memoria

#### `Via.aggiungi(num, esp, lon, lat, id_acc)`
Aggiunge l'accesso a `civici` e, se `num` non è `None`, a `per_numero[num]`.

#### `Via.centro()` / `civico_centrale(civici)`
Civico reale più vicino al baricentro (distanza euclidea in gradi). Restituisce la tupla
`(num, esp, lon, lat, id_acc)`, oppure `None` se la lista è vuota.

#### `Comune.aggiungi(odonimo, id_via, num, esp, lon, lat, id_acc)`
Alla prima occorrenza della via crea l'oggetto `Via` e la indicizza nelle tre forme di
`normalizza_via`. Poi aggiunge il civico alla via e a `tutti`.

#### `Comune.trova_via(via_input, soglia) -> (list[Via], modo | None, nota)`
- **soglia**: cutoff del passo d (parametro utente "Somiglianza minima").
- Logica: vedi [§5.3](#53-ricerca-della-via-a-cascata). Lista vuota = via non trovata.
- Con più vie restituite, la scelta finale la fa `scegli_via`.
- Funzioni interne:
  - `stesso_tipo(vie)`: filtra per `tipo_strada`; lista vuota se il tipo cercato manca;
  - `solo_nome(vie, nota)`: costruisce l'esito `solo_nome` con la nota che spiega il
    tipo diverso e le alternative.

#### `Comune.vie_simili(via_input, n=5, cutoff=0.7) -> list[str]`
Suggerimenti per le vie non trovate: non assegna nulla.
- Punteggio per parole:
  - somiglianza parola cercata ↔ parola DB = 1 se uguali, 0.9 se la parola cercata
    (≥ 3 lettere) è un prefisso (abbreviazione), altrimenti `ratio()`;
  - `cop_in`: media sulle parole cercate della migliore somiglianza nella via;
  - `cop_db`: media sulle parole della via della migliore somiglianza nella via cercata;
  - punteggio = `max(cop_in, (cop_in + cop_db) / 2)`. Il secondo termine serve quando la
    via cercata ha parole in più (`Garibaldi Giusepe` → `VIA GARIBALDI`).
- Si aggiunge il confronto del nome intero `senza_dug` con `get_close_matches`.
- Risultato: i primi `n` per punteggio decrescente, poi in ordine alfabetico.
- Cache su `senza_dug`.

#### `scegli_via(vie, num, esp) -> Via`
`max` sulla tupla:
1. ha numero ed esponente;
2. ha il numero;
3. numero di civici.

#### `civico_preferito(via, n) -> (esp, lon, lat, id_acc)`
Tra gli accessi con numero `n` preferisce quello senza esponente.

#### `sposta_lungo_via(via, n, lon, lat, verso, metri) -> (lon, lat, metri_effettivi)`
- **verso**: > 0 verso i numeri più alti, < 0 verso quelli più bassi (`num − n`).
- **metri**: valore del parametro "Spostamento"; 0 disattiva.
- Direzione:
  1. verso il primo civico, nel verso richiesto, con posizione diversa (> 0,5 m);
     lo spostamento si ferma a metà distanza;
  2. se non c'è, nella direzione opposta al civico dall'altra parte;
  3. se la via ha un solo civico, verso nord-est.
- Funzione interna `primo_distinto(numeri)`: scorre i civici della lista e restituisce
  `(dx, dy, distanza)` in metri del primo con posizione distante > 0,5 m dal punto
  di partenza, oppure `None`. Usata per i passi 1 e 2.
- Conversione metri ↔ gradi con `METRI_PER_GRADO` e `cos(lat)` per la longitudine.

#### `trova_civico(via, num, esp, tolleranza, spostamento=0.0) -> tupla | None`
- Tupla restituita: `(stato, lon, lat, num_usato, esp_usato, id_acc, nota)`.
- **tolleranza**: distanza massima di numero per `CIVICO_VICINO`; il limite per
  `INTERPOLATO` è `2 × tolleranza`.
- Logica: vedi [§5.5](#55-ricerca-del-civico).
- La funzione interna `esito()` applica lo spostamento agli stati appoggiati a un civico
  esistente.

### 6.4 Accesso al DB

#### `DbCivici.__init__(percorso)`
Apre il DB in sola lettura (URI `file:…?mode=ro`) e costruisce `comuni` con
`SELECT DISTINCT nome_comune`. Solleva `FileNotFoundError` se il file non esiste.

#### `DbCivici.risolvi_comune(comune_input) -> (nome ANNCSU | None, nota)`
Logica: vedi [§5.2](#52-ricerca-del-comune-a-cascata).
- Le note sono testi fissi letti anche da `processAlgorithm`, che distingue i casi
  cercando `"refuso ambiguo"` nella nota. **Se cambi il testo, aggiorna anche quel
  controllo.**
- I risultati non esatti vanno in `cache_refusi`.

#### `DbCivici.nomi_simili(k, n=5, cutoff=0.7) -> list[str]`
- **k**: nome già normalizzato.
- Usa `get_close_matches` sulle chiavi di `comuni` e restituisce i nomi ANNCSU.
- Usata in `risolvi_comune` (nota) e nel riepilogo. Lavora solo in memoria, quindi
  funziona anche dopo `chiudi()`.

#### `DbCivici.carica(nome_comune) -> {istat: Comune}`
- **nome_comune**: nome **ANNCSU** (non normalizzato), come restituito da
  `risolvi_comune`.
- Legge i civici con coordinate e li raggruppa per ISTAT (`normalizza_istat`).
- Normalizza il civico con `separa_civico` e l'esponente con `testo_base`.
- Il risultato va in `cache`.

#### `DbCivici.chiudi()`
Chiude la connessione. Viene chiamata nel `finally` di `processAlgorithm`.

### 6.5 Orchestrazione

#### `geocodifica(db, via_in, civico_in, comune_in, istat_in=None, soglia=0.8, tolleranza=10, fallback_via=True, fallback_comune=False, spostamento=5.0) -> dict`
Geocodifica un indirizzo. Non usa QGIS. Parametri essenziali:

| Parametro | Ruolo |
|---|---|
| `db` | istanza di `DbCivici` |
| `via_in`, `civico_in`, `comune_in` | valori grezzi dei campi; `civico_in` può essere `None` o vuoto |
| `istat_in` | facoltativo: filtra gli omonimi |
| `soglia` | passa a `trova_via` (passo fuzzy) |
| `tolleranza`, `spostamento` | passano a `trova_civico` / `sposta_lungo_via` |
| `fallback_via`, `fallback_comune` | abilitano `SOLO_VIA` e `SOLO_COMUNE` |

Blocchi, ognuno può uscire anticipatamente con `return r`:

0. **Civico e via**: `separa_civico`, `estrai_civico_da_via`, costruzione di
   `varianti_via`.
1. **Comune**: `risolvi_comune`, `carica`, filtro ISTAT.
2. **Via**: per ogni comune e variante chiama `trova_via` e tiene il rango migliore, poi
   `scegli_via`. Sceglie tra gli omonimi. Se la via non è trovata: `vie_simili`, e
   `SOLO_COMUNE` se abilitato.
3. **Civico**: `trova_civico`, altrimenti `SOLO_VIA` con `Via.centro` + `sposta_lungo_via`.
4. **Punteggio**: vedi [§5.6](#56-punteggio).

#### `GeocodificaAnncsu` (sottoclasse di `QgsProcessingAlgorithm`)

| Metodo | Ruolo |
|---|---|
| `name`, `displayName`, `group`, `groupId`, `icon`, `createInstance` | Identità dell'algoritmo in Processing. `name()` (`geocodifica_anncsu`) è l'id usato da modelli e script: non cambiarlo. |
| `shortHelpString` | HTML del pannello di aiuto, costruito con la funzione interna `parametro(nome, info, descrizione)`. |
| `initAlgorithm` | Definizione dei parametri. Tutti obbligatori tranne il campo ISTAT e il sink `NON_TROVATI`. |
| `processAlgorithm` | Vedi sotto. |

#### `processAlgorithm(parameters, context, feedback)`
1. Legge i parametri e cerca il DB (`percorso_db`). Se manca, solleva
   `QgsProcessingException` con l'elenco dei percorsi provati.
2. Costruisce i campi di output (originali + `CAMPI_GEO`, con prefisso `_` in caso di
   conflitto) e crea due sink: `MultiPoint` e `NoGeometry`.
3. Apre `DbCivici` e prepara la trasformazione WGS84 → SR di output (solo se diverso).
4. Ordina le feature per `normalizza_comune(f[f_com])` e le scorre:
   - al cambio di comune svuota `db.cache`;
   - chiama `geocodifica`;
   - aggiorna le statistiche: `conteggio`, `comuni_assenti`, `comuni_ambigui`,
     `comuni_corretti`, `righe_senza_comune`, `vie_non_trovate`;
   - scrive gli attributi nell'ordine di `CAMPI_GEO`, poi la geometria se `lon` non è
     `None`;
   - copia nella tabella di controllo le righe non trovate, da rivedere o
     `SOLO_COMUNE`.
5. Nel `finally` chiama `db.chiudi()`.
6. Riepilogo:
   - totali (cercati / trovati / non trovati), con base = righe elaborate;
   - dettaglio per stato;
   - avvisi con `feedback.pushWarning`, oppure `reportError` su QGIS < 3.16.

---

## 7. Punti delicati per chi modifica

| Tema | Attenzione |
|---|---|
| Ordine di `PENALITA_VIA` | È il rango dei modi: cambiarlo cambia quale ricerca vince tra varianti e omonimi. |
| Ordine di `CAMPI_GEO` | Deve coincidere con `attrs` in `processAlgorithm`. |
| Testi delle note | `processAlgorithm` cerca `"refuso ambiguo"` nella nota del comune; il README e il testo di aiuto citano le note testualmente. |
| `normalizza_via` | Le chiavi degli indici del DB dipendono da questa funzione: ogni modifica vale per input e DB insieme. |
| Cache per comune | I dati di un `Comune` spariscono al cambio di comune: copiare durante il ciclo ciò che serve al riepilogo. |
| Valori NULL di QGIS | `f[campo]` può essere un `NULL` di QGIS: `testo_base` lo tratta come vuoto perché il suo `str()` è `'NULL'`. |
| `CARTELLA_SCRIPT = None` | Eseguendo dall'Editor di script non esiste `__file__`: il DB si cerca solo nel progetto. |
| Civico assente e via con numero finale | `estrai_civico_da_via` esclude solo le strade numerate, non anni o altri nomi (vedi [§5.3](#53-ricerca-della-via-a-cascata)). |
| Comuni assenti dal DB | Possono essere sostituiti da un nome quasi uguale (vedi [§5.2](#52-ricerca-del-comune-a-cascata)). |
| Campo ISTAT facoltativo | `f_ist` può essere `''`: si legge `f[f_ist] if f_ist else None`. |
| Versione QGIS | `pushWarning` esiste da 3.16: si usa `getattr(feedback, "pushWarning", feedback.reportError)`. |
| Coordinate | Calcoli in gradi WGS84; lo spostamento in metri usa un'approssimazione locale (valida per pochi metri). |

---

## 8. Test fuori da QGIS

I livelli 1–3 e `geocodifica()` si provano senza QGIS sostituendo i moduli `qgis.*` con
oggetti fittizi prima di caricare lo script:

```python
import sys, types

class Meta(type):
    def __getattr__(c, n): return c
class Any(metaclass=Meta):
    def __init__(s, *a, **k): pass
class Mod(types.ModuleType):
    def __getattr__(s, n): return Any

for m in ["qgis", "qgis.core", "qgis.PyQt", "qgis.PyQt.QtCore", "qgis.PyQt.QtGui"]:
    sys.modules[m] = Mod(m)

g = {"__name__": "test", "__file__": "geocodifica_anncsu.py"}
exec(compile(open("geocodifica_anncsu.py", encoding="utf-8").read(),
             "geocodifica_anncsu.py", "exec"), g)

db = g["DbCivici"]("anncsu_dati/db_civici_anncsu.sqlite")
print(db.risolvi_comune("Bolognano"))
print(g["geocodifica"](db, "Via Rizzoli 1", "1", "Bologna"))
```

Per `processAlgorithm` servono in più oggetti fittizi per `source` (con
`getFeatures()`), `feedback` (`pushInfo`, `pushWarning`, `isCanceled`…) e per i sink
(`addFeature`), sostituendo sull'istanza i metodi `parameterAs*`.

Casi di prova utili, verificati il 23/12/2026 sul database del 21/12/2026 (5.509 comuni):

| Input | Atteso |
|---|---|
| comune `Bolognano` | non presente; nomi simili Bologna, Bognanco… |
| comune `Bolgona` | Bologna (refuso) |
| comune `Picciano` | Cicciano (sostituzione errata: Picciano non è nel DB) |
| comune `Romano` | refuso ambiguo (Comano, Romana, Romeno, Somano) |
| `Via Rizzoli 1` + civico `1`, Bologna | OK, 95 punti, nota "tolto il numero '1' dal campo via" |
| `Viale 7 Giugno 1981` + `11`, Mazara del Vallo | via esatta (il numero fa parte del nome), `ESPONENTE_DIVERSO` (esistono solo 11/A e 11/B) |
| `Viale 7 Giugno 1981` senza civico, Mazara del Vallo | `FINE_VIA`: 1981 letto come civico |
| `VIALE J. F. KENNEDY` + `103/3`, Pescara | OK, esponente 3 |
| `Via Rizoli`, Bologna | non trovata; vie simili VIA FRANCESCO RIZZOLI… |
| `Via mons. Proserpio`, Varese | non trovata; vie simili VIA MONSIGNORE ALESSANDRO PROSERPIO |

---

## 9. Uso dopo "Normalizza Civici"

`normalizza_civici.py` produce `c_via_norm` e `c_civico_norm`, da usare come campo via e campo
civico. I due script sono indipendenti: nessuno importa l'altro.

| Valore di `c_civico_norm` | Risultato di `separa_civico` |
|---|---|
| `12` | `(12, '')` |
| `12/A` | `(12, 'A')` |
| `110/BIS` | `(110, 'BIS')` |
| `12/3` | `(12, '3')` |
| `SNC` o NULL | `(None, '')` |

L'esponente viene confrontato con quello ANNCSU nella stessa forma (maiuscolo, senza
spazi). Modificando `separa_civico` verifica che questi formati restino leggibili.
