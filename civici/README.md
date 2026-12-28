# Civici – Script QGIS

Due algoritmi di Processing per lavorare con gli indirizzi. In QGIS si trovano in
**Strumenti di Processing → Script → CIVICI**.

| Algoritmo | File | A cosa serve |
|---|---|---|
| **Normalizza Civici** | `normalizza_civici.py` | Pulisce i numeri civici: li separa da scala, piano e interno, o li ricava dalla via. |
| **Geocodifica indirizzi con DatabaseANNCSU** | `geocodifica_anncsu.py` | Trasforma via, civico e comune in punti sulla mappa, usando i civici ANNCSU. |

Si possono usare da soli o in sequenza: prima si puliscono i civici, poi si geocodifica.

```
elenco indirizzi  →  Normalizza Civici  →  controllo DA_VERIFICARE  →  Geocodifica  →  punti
```

**Contenuto della cartella**

```
Civici/
├── README.md                                 questo file
├── normalizza_civici.py
├── Normalizza Civici – Manuale tecnico.md    per chi modifica lo script
├── geocodifica_anncsu.py
├── Geocodifica ANNCSU – Manuale tecnico.md   per chi modifica lo script
└── anncsu_dati/
    ├── db_civici_anncsu.sqlite               database dei civici (circa 5 GB)
    └── icona_anncsu.svg
```

`anncsu_dati` deve restare accanto a `geocodifica_anncsu.py`. "Normalizza Civici" non usa il
database.

---

## 1. Uso in sequenza

1. Lancia **Normalizza Civici** sull'elenco degli indirizzi.
2. Apri la tabella in uscita, filtra `c_civ_esito = 'DA_VERIFICARE'` e correggi dove serve
   `c_via_norm` e `c_civico_norm`.
3. Lancia **Geocodifica** sul risultato, scegliendo:

   | Parametro | Campo |
   |---|---|
   | Campo via | `c_via_norm` |
   | Campo civico | `c_civico_norm` |
   | Campo comune | il campo comune originale |

4. Controlla la tabella "Indirizzi non trovati o da rivedere".

---

## 2. Normalizza Civici

Il layer di partenza non viene modificato: il risultato è un nuovo layer con tutti i campi
originali più quattro campi nuovi (cinque se si raggruppa).

### Esempi

| Via | Civico | `c_via_norm` | `c_civico_norm` | `c_civ_esito` |
|---|---|---|---|---|
| Via Roma | 12 | Via Roma | 12 | OK |
| Via Roma | 71A | Via Roma | 71/A | CORRETTO |
| Via Roma | 14 i 02 | Via Roma | 14 | CORRETTO |
| Via Roma | 16 p TERR i 2 | Via Roma | 16 | CORRETTO |
| Via Roma | 11/1 | Via Roma | 11/1 | DA_VERIFICARE |
| Via Roma | snc | Via Roma | SNC | SNC |
| Via Roma | | Via Roma | | VUOTO |
| VIA RAIALE, 110 BIS | | VIA RAIALE | 110/BIS | CORRETTO |
| Piazza Del popolo n. 14 | | Piazza Del popolo | 14 | CORRETTO |
| via emanuele 2 34 | | via emanuele 2 | 34 | CORRETTO |
| via roma 12 3 | | via roma | 12/3 | DA_VERIFICARE |
| viale 7 giugno 1981 | | viale 7 giugno 1981 | | DA_VERIFICARE |

### Regole principali

- Il civico è il **primo numero**, più l'eventuale esponente, scritto sempre
  **civico/esponente** (`12/A`, `110/BIS`, `12/3`).
- Le sigle `s` (scala), `p` (piano) e `i` (interno) seguite da un valore vengono tolte dal
  civico e riportate nella nota. `8/C` è il civico 8/C; `8 i C` è il civico 8, interno C.
- Se il civico manca, è `snc` o è 0, lo script lo cerca **in fondo alla via**.
- I numeri che fanno parte del nome (`SP 539`, `Via 25 Aprile`, `Viale XXII Maggio 1944`)
  restano nella via.
- Se via e civico contengono due numeri diversi vale il campo civico, e il record è
  DA_VERIFICARE.

### Parametri

| Parametro | Obbligatorio | Note |
|---|---|---|
| Tabella/layer degli indirizzi | sì | Anche senza geometria (CSV, Excel…). |
| Campo via (o indirizzo completo) | sì | Solo la via, oppure l'indirizzo intero (`Via Roma n. 12`). |
| Campo civico | no | Se manca, tutti i civici vengono letti dalla via. |
| Raggruppa per via e civico normalizzati | no (disattivo) | Vedi sotto. |
| Raggruppamento: altri attributi da distinguere | no | Anche più di uno (comune, tipo utenza…). |
| Raggruppamento: campo da sommare | no | Un campo numerico, es. `ud` o `mq.` Senza, si ottiene solo il conteggio. |
| Raggruppamento: quanto vale un record con il campo da sommare vuoto | no (1) | 1 per `ud`; **0 per le superfici** (`mq.`). |
| Civici estratti | sì | Layer in uscita (temporaneo se non indicato). |

### Campi in uscita

| Campo | Contenuto |
|---|---|
| `c_via_norm` | Via senza civico. |
| `c_civico_norm` | Civico normalizzato, `SNC` oppure NULL. |
| `c_civ_esito` | Vedi la tabella degli esiti. |
| `c_civ_nota` | Cosa è stato corretto o perché va verificato; scala, piano e interno tolti dal civico. |
| `c_n_record` | Numero di record uniti. Presente solo se si raggruppa. |

Se il layer contiene già un campo con lo stesso nome, a quello nuovo si aggiunge `_` davanti.

| Esito | Significato |
|---|---|
| `OK` | Via e civico erano già corretti. |
| `CORRETTO` | Civico o via sono stati ripuliti. Nessun dubbio. |
| `SNC` | Senza numero civico. |
| `VUOTO` | Il civico non c'è, né nel suo campo né nella via. |
| `DA_VERIFICARE` | Caso dubbio: leggi `c_civ_nota` e controlla. |

### Raggruppamento

Avviene **dopo** la normalizzazione: unisce i record con gli stessi `c_via_norm` e
`c_civico_norm` (senza distinguere maiuscole e minuscole). Se scegli altri attributi, unisce
solo i record che hanno uguali anche quelli.

- **`c_n_record`** riporta sempre quanti record sono stati uniti.
- **Il campo da sommare è facoltativo.** Ogni valore vuoto vale 1, cioè una utenza; uno 0
  scritto resta 0.

  | Record uniti | `ud` risultante | `c_n_record` |
  |---|---|---|
  | via roma 2 (ud 3) + via roma 2 (ud vuoto) | 4 | 2 |
  | via roma 3 (ud vuoto) + via roma 3 (ud vuoto) | 2 | 2 |

- **Se sommi una superficie (`mq.`) imposta a 0 il valore dei vuoti**, altrimenti ogni dato
  mancante aggiunge 1 mq. Con 0, un gruppo tutto vuoto resta vuoto.
- Senza raggruppamento i valori vuoti restano vuoti.

- **Con più comuni nello stesso layer scegli sempre il campo comune**, altrimenti vengono
  unite vie omonime di comuni diversi.
- Gli attributi non scelti e la geometria sono quelli del **primo record** del gruppo.
  Il registro avvisa ed elenca questi campi.
- Senza campo da sommare non viene sommato nulla: `ud` riporta il valore del primo record,
  non il totale. Anche questo è segnalato nel registro.
- Vale l'esito più critico del gruppo, con la sua nota: gli interni degli altri record non
  vengono riportati.
- Anche i record `SNC` o senza civico della stessa via vengono uniti tra loro.

### Limiti

- `11/1` può essere un esponente o un interno: viene tenuto come civico e segnalato.
- `via emanuele 2` può essere "Emanuele II" o il civico 2: vale come civico 2, segnalato.
- Vie come `VICO 4 VENTI` risultano DA_VERIFICARE anche se il civico è giusto.

---

## 3. Geocodifica indirizzi con DatabaseANNCSU

Cerca ogni indirizzo tra i civici ANNCSU e crea un punto. Tollera abbreviazioni (`V.le`,
`P.zza`), nomi incompleti (`Via Marconi` → `VIA GUGLIELMO MARCONI`) e piccoli refusi.

### Parametri

| Parametro | Default | Note |
|---|---|---|
| Tabella/layer degli indirizzi | – | Anche senza geometria. |
| Campo via | – | Meglio senza numero civico. |
| Campo civico | – | `12`, `12/A`, `12 bis`. SNC, 0 o vuoto = senza numero. |
| Campo comune | – | Sono corretti solo i refusi con un unico comune candidato. |
| Campo codice ISTAT comune | facoltativo | Distingue i comuni omonimi di province diverse. |
| Somiglianza minima per nomi di via con refusi | 0.80 | Più alta = meno vie trovate, meno errori. |
| Massima differenza di numero civico accettata | 10 | Per usare un civico vicino o interpolare. |
| Spostamento dei punti (metri) | 5 | Evita di sovrapporsi al civico reale usato. 0 = nessuno. |
| Se il civico manca, posiziona al centro della via | attivo | Esito `SOLO_VIA`. |
| Se la via manca, posiziona al centro del comune | disattivo | Esito `SOLO_COMUNE`. |
| Sistema di riferimento dell'output | EPSG:4326 | Es. EPSG:32633. |

### Uscite

- **Indirizzi geocodificati** (punti): tutti i record, con i campi originali e i campi `geo_*`.
  Quelli non trovati restano senza geometria.
- **Indirizzi non trovati o da rivedere** (tabella): solo i record da controllare.

| Campo | Contenuto |
|---|---|
| `geo_stato` | Esito (tabella sotto). |
| `geo_punti` | Affidabilità da 0 a 100. |
| `geo_via`, `geo_civico`, `geo_esp` | Via, numero ed esponente ANNCSU usati. |
| `geo_comune`, `geo_istat` | Comune usato e suo codice ISTAT. |
| `geo_id_via`, `geo_id_acc` | Codici ANNCSU della via e dell'accesso. |
| `geo_lon`, `geo_lat` | Coordinate WGS84. |
| `geo_rivedere` | `SI` se via o comune sono incerti. |
| `geo_note` | Spiegazione dell'esito. |

| `geo_stato` | Punti | Significato |
|---|---|---|
| `OK` | 100 | Civico trovato, con lo stesso esponente. |
| `ESPONENTE_DIVERSO` | 90 | Numero trovato, esponente diverso. |
| `INTERPOLATO` | 75 | Posizione stimata tra due civici dello stesso lato. |
| `CIVICO_VICINO` | 60 | Usato un civico vicino. |
| `INIZIO_VIA`, `FINE_VIA` | 50 | Numero prima del primo o dopo l'ultimo della via. |
| `SOLO_VIA` | 40 | Centro della via. |
| `SOLO_COMUNE` | 10 | Centro del comune. |
| `NON_TROVATO` | 0 | Nessun punto. |

I punti diminuiscono se la via è stata trovata in modo approssimato (−5 nome incompleto,
−15 refuso) e non superano 50 se `geo_rivedere = SI`.

### Impostazioni consigliate

- **Primo passaggio:** valori predefiniti, più il codice ISTAT se disponibile.
- **Dati con molti refusi:** somiglianza 0.70–0.75, poi controlla le note "via simile a…".
- **Precisione prima di tutto:** somiglianza 0.90, differenza di civico 2–4, disattiva i due
  "posiziona al centro".

### Attenzione

- **Controlla sempre `geo_comune`.** Se un comune manca nel database, può essere scambiato
  per uno dal nome quasi uguale: **Picciano (PE) viene letto come Cicciano**. Il registro
  elenca le sostituzioni in "Comuni con refuso corretti" e `geo_note` riporta "comune con
  refuso". Il codice ISTAT aggiunge un avviso, ma non blocca la sostituzione.
- **Non tutti i comuni sono presenti in ANNCSU** (es. Farindola): il registro li elenca.
- **Vie che finiscono con un numero e civico SNC o vuoto:** il numero finale viene letto
  come civico (`Viale 7 Giugno 1981` senza civico → civico 1981). Controlla la nota
  "civico letto dal campo via".

---

## 4. Problemi frequenti

| Problema | Soluzione |
|---|---|
| Gli script non compaiono in QGIS | Chiudi QGIS, lancia "Aggiorna script QGIS" dal Desktop, riapri. |
| "Database dei civici non trovato" | Manca `anncsu_dati/db_civici_anncsu.sqlite` accanto allo script. Chiudi QGIS e lancia "Aggiorna script QGIS". |
| "Il campo … non puo' essere sia da sommare sia di raggruppamento" | Togli il campo da sommare dagli altri attributi. |
| Un vecchio modello non trova più un campo di Normalizza Civici | I campi in uscita sono ora solo quelli che iniziano con `c_`. |

## 5. Aggiornamento dei dati

Il database viene preparato con gli script di back end della cartella `Load civici ANNCUS`,
che non è distribuita a chi usa QGIS. Il file pronto va copiato in `Civici/anncsu_dati`.
