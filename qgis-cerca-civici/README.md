# Geocodifica indirizzi (ANNCSU) v1

Algoritmo di Processing per QGIS (`geocodifica_anncsu.py`) che assegna le coordinate
a una tabella di indirizzi cercandoli nel database dei numeri civici **ANNCSU**
(Archivio Nazionale dei Numeri Civici e delle Strade Urbane).

La tabella deve avere **via, numero civico e comune in tre campi separati**.

Per ogni indirizzo restituisce un punto e un esito (`geo_stato`) con un punteggio di
affidabilità da 0 a 100, così si capisce subito quali risultati sono sicuri e quali
vanno controllati. A fine elaborazione il registro elenca comuni e vie non trovati,
con i nomi simili presenti nel database, per correggere i refusi.

---

## Requisiti

- **QGIS 3.x** con Processing attivo (lo script usa solo librerie già incluse in QGIS:
  `sqlite3`, `difflib`, `unicodedata`).
- **Database dei civici ANNCSU** in formato SQLite/Spatialite, creato con
  `load_civici.py`. Deve contenere la tabella `tbl_anncsu_civici` con almeno questi campi:

  | Campo | Contenuto |
  |---|---|
  | `nome_comune` | nome del comune |
  | `codice_istat` | codice ISTAT del comune |
  | `odonimo` | nome della via (es. `VIA ROMA`) |
  | `progressivo_nazionale` | identificativo della via |
  | `civico` | numero civico |
  | `esponente` | esponente (A, B, BIS…) |
  | `longitude`, `latitude` | coordinate WGS84 dell'accesso |
  | `progressivo_accesso` | identificativo dell'accesso |

  Per velocizzare la lettura conviene un indice su `nome_comune`.

Il database non si sceglie nei parametri: lo script lo cerca in
`anncsu_dati/db_civici_anncsu.sqlite` nella cartella dello script e, se non lo trova,
nella cartella del progetto QGIS.

```
<cartella dello script>/
├── geocodifica_anncsu.py
└── anncsu_dati/
    ├── db_civici_anncsu.sqlite
    └── icona_anncsu.svg        (icona dell'algoritmo; se manca si usa quella standard)
```

---

## Installazione

1. Tieni `geocodifica_anncsu.py` e la cartella `anncsu_dati` nella stessa cartella
   (vedi lo schema in **Requisiti**).
2. In QGIS apri **Impostazioni → Opzioni → Processing → Script → Cartelle degli script**,
   clicca sui tre puntini, poi su **Aggiungi** e seleziona la cartella che contiene lo script.
   Conferma con **OK**.
3. L'algoritmo compare in **Strumenti di Processing → Script → ANNCSU →
   Geocodifica indirizzi con ANNCSU (Spatialite)**.

> **Non usare "Aggiungi script agli strumenti…"**: quel comando copia il file `.py`
> nella cartella degli script del profilo QGIS, lontano da `anncsu_dati`, e lo script
> non trova più il database (a meno che `anncsu_dati` non sia nella cartella del progetto QGIS).
>
> Anche eseguendo lo script dall'**Editor di script di Processing** (pulsante **Esegui**)
> QGIS non conosce la posizione del file: in quel caso il database viene cercato solo
> in `anncsu_dati` dentro la cartella del progetto QGIS.

Dopo aver modificato lo script, ricaricalo in Processing (o riavvia QGIS) per vedere le
modifiche.

---

## Preparare i dati

La tabella degli indirizzi deve avere **tre campi separati**: via, numero civico e
comune. Il codice ISTAT del comune, in un quarto campo, è facoltativo ma consigliato.

| via | civico | comune | istat |
|---|---|---|---|
| Via Rizzoli | 1 | Bologna | 037006 |
| V.le Masini | 13/A | Bologna | 037006 |
| Strada Maggiore | 20 bis | Bologna | 037006 |
| Via Roma | SNC | Ferrara | 038008 |

**Perché il civico va nel suo campo:** con la via senza numero la ricerca della via è
esatta. `Via Rizzoli 1` in un campo solo viene confrontato con gli odonimi ANNCSU
insieme al numero e può essere riconosciuto solo in modo approssimato (punteggio più
basso) o non essere riconosciuto affatto.

Se il campo via contiene comunque anche il numero, lo script lo gestisce così:

| Campo via | Campo civico | Cosa succede | Nota in `geo_note` |
|---|---|---|---|
| `Via Rizzoli 1` | `1` | La via viene cercata con e senza il numero finale e vince la ricerca più precisa. | `tolto il numero '1' dal campo via` |
| `Via Ugo Bassi 7` | `9` | Come sopra; i numeri sono diversi e vale il campo civico (9). | `tolto il numero '7' dal campo via (diverso dal civico 9: usato il campo civico)` |
| `Via del Pratello 12` | vuoto | Il numero finale della via viene usato come civico. | `civico letto dal campo via` |
| `Viale 7 Giugno 1981` | `11` | Il numero fa parte del nome: la via com'è scritta è la ricerca più precisa e viene tenuta. | – |

Il numero dopo `SS`, `SP`, `SC` (o `Strada Statale/Provinciale/Comunale`) è il numero
della strada, non un civico: `SS 9` resta `SS 9`.

---

## Parametri

La descrizione dei parametri, le impostazioni consigliate e il contenuto del
[riepilogo nel registro](#riepilogo-nel-registro) compaiono anche in QGIS, nel pannello
di aiuto a destra del dialogo dell'algoritmo.

| Parametro | Obbligatorio | Default | Descrizione |
|---|---|---|---|
| **Tabella/layer degli indirizzi** | sì | – | Layer o tabella (anche senza geometria: CSV, Excel, ecc.) che contiene gli indirizzi. |
| **Campo via** | sì | – | Campo con il nome della via, **senza numero civico**. Accetta abbreviazioni (`V.le`, `P.zza`, `C.so`, `mons.`…) e nomi incompleti (`Via Marconi` → `VIA GUGLIELMO MARCONI`). |
| **Campo civico** | sì | – | Campo con il numero civico, eventualmente con l'esponente (`12`, `12/A`, `12 bis`). Può essere di testo o numerico. `SNC`, `0` o vuoto equivalgono a "senza numero": in quel caso il punto va al centro della via (se l'opzione è attiva). |
| **Campo comune** | sì | – | Campo con il nome del comune. Vengono corretti solo i refusi: 1 lettera sbagliata, mancante, in più o scambiata (2 per i nomi oltre 9 lettere, nessuna sotto le 5), e solo se il comune candidato è uno solo. Un comune assente dal database non viene sostituito da uno dal nome simile (es. Bolognano non diventa Bologna): il record finisce tra i non trovati. |
| **Campo codice ISTAT comune** | no | – | Codice ISTAT del comune (`15146`, `015146`, `15146.0` vanno tutti bene). Serve a distinguere i comuni omonimi in province diverse. |
| **Somiglianza minima per nomi di via con refusi (0–1)** | sì | `0.80` | Soglia del confronto approssimato sui nomi delle vie. Con un valore più alto si trovano meno vie ma con meno errori, con uno più basso il contrario. Valori ammessi: da 0.5 a 1.0. |
| **Massima differenza di numero civico accettata** | sì | `10` | Fino a quanti numeri di distanza si accetta un civico vicino (CIVICO_VICINO) o si interpola tra due civici (INTERPOLATO, se i civici che racchiudono quello cercato distano al massimo il doppio). |
| **Spostamento dei punti … dal civico usato (metri)** | sì | `5` | Per CIVICO_VICINO, INIZIO_VIA, FINE_VIA e SOLO_VIA il punto viene spostato di questi metri lungo la via, così non si sovrappone al civico reale. `0` = nessuno spostamento. Massimo 100. |
| **Se il civico manca, posiziona al centro della via** | – | ✔ attivo | Se la via esiste ma il civico non si trova, mette il punto al centro della via (SOLO_VIA). |
| **Se la via manca, posiziona al centro del comune** | – | ✘ disattivo | Se la via non si trova, mette il punto al centro del comune (SOLO_COMUNE). |
| **Sistema di riferimento dell'output** | sì | `EPSG:4326` | SR del layer in uscita (es. `EPSG:32632`, `EPSG:3003`). Le coordinate `geo_lon` e `geo_lat` restano comunque in WGS84. |
| **Indirizzi geocodificati** | sì | layer temporaneo | Output principale, di tipo MultiPoint. |
| **Indirizzi non trovati o da rivedere** | no | layer temporaneo | Tabella di controllo senza geometria. Se non ti serve, disattiva la creazione. |

### Impostazioni consigliate

- **Primo passaggio:** lascia i valori di default e indica il **codice ISTAT** se è
  disponibile (elimina il problema dei comuni omonimi).
- **Dati molto sporchi** (tanti refusi): abbassa la somiglianza a `0.70–0.75` e poi
  controlla le righe con nota "via simile a…".
- **Precisione prima di tutto:** alza la somiglianza a `0.90`, metti la tolleranza a
  `2–4` e disattiva i due "posiziona al centro".

---

## Come funziona la ricerca

Per ogni indirizzo:

1. **Civico e via**: il civico viene letto dal suo campo (`12/a` → civico 12,
   esponente A). Se il campo via termina con un numero, vedi
   [Preparare i dati](#preparare-i-dati).
2. **Comune**: confronta il nome normalizzato (maiuscolo, senza accenti né apostrofi,
   `S.` → `SAN`). Se non lo trova, corregge **solo i refusi**:
   - al massimo 1 lettera sbagliata, mancante, in più o due lettere vicine scambiate
     (2 correzioni per i nomi oltre 9 lettere, nessuna sotto le 5: `Rho`, `Bra`, `Ala`
     si confondono troppo facilmente);
   - la lunghezza può differire al massimo di una lettera;
   - il comune candidato deve essere uno solo: se più comuni sono ugualmente vicini
     (es. `Romano` → Comano, Romana, Romeno, Somano) non ne sceglie nessuno.

   Esempi: `Bolgona`, `Bolgna`, `Bolognaa` → Bologna; `Ferarra` → Ferrara;
   `Bolognano` (non presente nel database) resta **non trovato** e non diventa Bologna.
   Per i comuni non trovati vengono **proposti fino a 5 nomi simili** presenti nel
   database (somiglianza almeno 70%), nella nota e nel registro: sono solo suggerimenti,
   il comune non viene assegnato.
   Il codice ISTAT, se c'è, sceglie tra i comuni omonimi.
3. **Via**, in quest'ordine:
   1. nome completo identico (`VIA ROMA`);
   2. stesso nome senza tipo di strada (`ROMA`, `V.LE ROMA`): vale solo la via dello
      stesso tipo, se esiste;
   3. parole compatibili (`VIA MARCONI` o `VIA G. MARCONI` → `VIA GUGLIELMO MARCONI`);
   4. confronto approssimato (refusi), con la soglia impostata.

   I numeri nei nomi vengono uniformati: `XX SETTEMBRE` = `VENTI SETTEMBRE` =
   `20 SETTEMBRE`, `VITTORIO EMANUELE II` = `… SECONDO`. `SS 9` diventa
   `STRADA STATALE 9` e `SS. Trinità` diventa `SANTISSIMA TRINITA`.

   Se la via non viene trovata, vengono **proposti fino a 5 odonimi simili** dello
   stesso comune, nella nota e nel registro. Sono solo suggerimenti, la via non viene
   assegnata. Il confronto avviene parola per parola, quindi riconosce anche abbreviazioni
   e parole mancanti: `Via Rizoli` → `VIA FRANCESCO RIZZOLI`, `Via mons. Proserpio` →
   `VIA MONSIGNORE ALESSANDRO PROSERPIO`, `Via Garibaldi Giusepe` → `VIA GARIBALDI`.
   Vengono proposti solo gli odonimi simili almeno al 70%.
4. **Civico**, in quest'ordine:
   1. civico ed esponente identici;
   2. stesso civico con esponente diverso o mancante;
   3. interpolazione tra i civici vicini dello stesso lato (pari/dispari);
   4. civico più vicino sulla stessa via, entro la tolleranza;
   5. civico oltre l'ultimo della via → fine via; prima del primo → inizio via;
   6. centro della via (se l'opzione è attiva).

Il "centro" di una via o di un comune è il **civico reale più vicino al baricentro**:
così il punto cade sempre su un accesso esistente.

---

## Campi in uscita

Ogni riga riporta i campi originali più i seguenti. Se un nome esiste già nella tabella
di input, gli viene aggiunto il prefisso `_`.

| Campo | Descrizione |
|---|---|
| `geo_stato` | Esito della ricerca (vedi tabella sotto). |
| `geo_punti` | Affidabilità da 0 a 100. |
| `geo_via` | Nome della via trovata in ANNCSU. |
| `geo_civico`, `geo_esp` | Civico ed esponente del civico usato. |
| `geo_comune`, `geo_istat` | Comune trovato e suo codice ISTAT (6 cifre). |
| `geo_id_via` | `progressivo_nazionale` della via. |
| `geo_id_acc` | `progressivo_accesso` del civico (vuoto se il punto è interpolato). |
| `geo_lon`, `geo_lat` | Coordinate WGS84 del punto. |
| `geo_rivedere` | `SI` se il risultato va controllato a mano. |
| `geo_note` | Spiegazione dell'esito (vedi le tabelle delle note qui sotto). |

### Note su civico e via in `geo_note`

| Nota | Significato |
|---|---|
| `civico mancante` | Il campo civico è vuoto, `SNC` o `0` e la via non termina con un numero. |
| `civico letto dal campo via` | Campo civico vuoto: è stato usato il numero finale del campo via. |
| `tolto il numero '…' dal campo via` | Campo civico compilato e numero ripetuto nella via: la via è stata trovata senza quel numero. Se i due numeri sono diversi la nota lo dice: vale il campo civico. |
| `via simile a '…' (86%)` | Via trovata con il confronto approssimato: conviene verificarla. |
| `tipo strada diverso: …` / `tipo strada non indicato` | Coincide solo il nome della via (risultato da rivedere). |
| `via ambigua: …` | Più vie dello stesso tipo sono compatibili (risultato da rivedere). |
| `via non trovata; vie simili: …` | La via non c'è nel comune: seguono fino a 5 odonimi simili (se ce ne sono). |
| `esponente richiesto '…', trovato '…'` | Civico trovato con esponente diverso. |
| `interpolato tra il … e il …`, `usato il civico …` | Civico non presente: punto calcolato dai civici vicini. |

### Note sul comune in `geo_note`

| Nota | Significato |
|---|---|
| `Il campo Comune ha un valore vuoto o nullo` | Il campo comune della riga è vuoto, NULL o contiene solo spazi/simboli. |
| `comune con refuso, usato '…'` | Il nome conteneva un refuso ed è stato corretto nel comune indicato: conviene verificarlo. |
| `comune non presente nella banca dati ANNCSU (nomi simili: …)` | Nessun comune del database ha quel nome, nemmeno con un refuso. Tra parentesi fino a 5 comuni del database con nome simile, dal più simile (es. `Regio nellEmilia` → `nomi simili: Reggio nell'Emilia`); se non ce ne sono, la parentesi non compare. |
| `comune non presente nella banca dati ANNCSU (refuso ambiguo: …)` | Il nome è a un refuso di distanza da più comuni: nessuno viene scelto. |
| `comune omonimo in N province` | Lo stesso nome esiste in più province e manca il codice ISTAT. |
| `codice ISTAT … non corrisponde a '…'` | Il codice ISTAT indicato non è quello del comune trovato. |

### Valori di `geo_stato`

| Stato | Punti | Significato |
|---|---|---|
| `OK` | 100 | Civico ed esponente trovati esattamente. |
| `ESPONENTE_DIVERSO` | 90 | Civico trovato, esponente diverso o mancante. |
| `INTERPOLATO` | 75 | Punto calcolato tra due civici dello stesso lato. |
| `CIVICO_VICINO` | 60 | Usato il civico più vicino, entro la tolleranza. |
| `INIZIO_VIA` / `FINE_VIA` | 50 | Civico fuori dalla numerazione della via: punto all'inizio o alla fine della via. |
| `SOLO_VIA` | 40 | Via trovata, civico no: punto al centro della via. |
| `SOLO_COMUNE` | 10 | Via non trovata: punto al centro del comune. |
| `NON_TROVATO` | 0 | Nessun punto: la riga viene scritta senza geometria. |

**Penalità:** −5 punti se la via è stata trovata "per parole", −15 se trovata con il
confronto approssimato.

**Da rivedere** (`geo_rivedere = SI`, punteggio massimo 50):
- coincide solo il nome della via, con tipo di strada assente o diverso
  (es. `Cavour` o `Corso Cavour` quando esistono solo `VIA CAVOUR` e `PIAZZA CAVOUR`);
- più vie dello stesso tipo sono compatibili (es. `VIA G. MARCONI` / `VIA M. MARCONI`);
- la stessa via esiste in più comuni omonimi e manca il codice ISTAT.

Nessuna riga va persa: le righe non trovate, quelle SOLO_COMUNE e quelle da rivedere
finiscono anche nella tabella **Indirizzi non trovati o da rivedere**.

---

## Riepilogo nel registro

A fine elaborazione il registro di Processing mostra prima i totali:
- **Indirizzi cercati**: righe elaborate;
- **Trovati**: righe con un punto (tutti gli esiti tranne `NON_TROVATO`, compresi
  `SOLO_VIA` e `SOLO_COMUNE`);
- **Non trovati**: righe `NON_TROVATO`, senza punto.

Segue il dettaglio di quante righe hanno avuto ciascun esito, con la percentuale.
La voce `DA_RIVEDERE` è un conteggio già incluso negli stati sopra, non un esito a parte.

Dopo il riepilogo compaiono, evidenziati come avvisi:
- l'elenco dei **comuni non presenti nella banca dati ANNCSU**, con il numero di righe
  di ciascuno e fino a 5 nomi simili presenti nel database;
- i comuni non riconosciuti per **refuso ambiguo**, con i comuni possibili;
- il numero di righe con il **campo Comune vuoto o nullo**;
- l'elenco delle **vie non trovate**: per ogni comune e via cercata, il numero di righe
  e fino a 5 odonimi simili del comune, per scoprire i refusi di scrittura.

Segue, come semplice informazione, l'elenco dei **comuni con refuso corretti**
(es. `Bolgona -> Bologna  (3 righe)`), da verificare.

```
=== RIEPILOGO ===
Indirizzi cercati     1741
Trovati               1726  ( 99.1%)
Non trovati             15  (  0.9%)

Dettaglio per esito:
OK                    1520  ( 87.3%)
...
COMUNI NON PRESENTI NELLA BANCA DATI ANNCSU (2 comuni, 15 righe NON_TROVATO):
  Bolognano  (12 righe) - nomi simili: Bologna, Bognanco, Solignano, Bolognola, Pognano
  Regio nellEmilia  (3 righe) - nomi simili: Reggio nell'Emilia
  ANNCSU non contiene ancora i civici di tutti i comuni; se il nome e' scritto male, correggilo nel layer di input.

VIE NON TROVATE (3 vie, 4 righe), con fino a 5 odonimi simili del comune:
  Bologna - Via Inesistente  (1 riga) -> nessun odonimo simile
  Bologna - Via Rizoli  (2 righe) -> VIA FRANCESCO RIZZOLI, VIA FRANCESCO ORIOLI, VIA RIZZOLA LEVANTE, VIA GIUSEPPE ROLLI
  Varese - Via mons. Proserpio  (1 riga) -> VIA MONSIGNORE ALESSANDRO PROSERPIO
  Se la via cercata corrisponde a uno degli odonimi proposti, correggila nel layer di input o abbassa la somiglianza minima.
```

Le stesse informazioni sono riportate riga per riga nel campo `geo_note`.

---

## Problemi frequenti

| Problema | Causa / soluzione |
|---|---|
| "Database dei civici non trovato" | Manca `anncsu_dati/db_civici_anncsu.sqlite` accanto allo script (il messaggio elenca i percorsi cercati). |
| "Impossibile aprire il database" | Il file `.sqlite` è danneggiato oppure è aperto in scrittura da un altro programma. |
| La tabella non ha un campo civico | Il campo civico è obbligatorio. Se via e civico sono nello stesso campo, separali prima (es. con il Calcolatore di campi), oppure scegli come campo civico un campo vuoto: il numero verrà letto dal campo via. |
| Molte note "tolto il numero … dal campo via" | Il civico è scritto anche nel campo via. Il risultato è corretto, ma conviene ripulire il campo via. |
| Tutte le righe `NON_TROVATO` con nota "comune non presente nella banca dati ANNCSU" | Il database non contiene quei comuni: ANNCSU non ha ancora i civici di tutti i comuni italiani (es. Bolognano, PE). Se il nome è scritto male in più punti (più di un refuso), correggilo nella tabella di input. |
| Nota "refuso ambiguo" | Il nome è vicino a più comuni: correggilo nella tabella di input oppure aggiungi il codice ISTAT. |
| Nota "Il campo Comune ha un valore vuoto o nullo" | Riga senza comune: compila il campo nella tabella di input. |
| Molte righe "via non trovata" | Controlla nel registro l'elenco **VIE NON TROVATE**: se gli odonimi proposti corrispondono alla via cercata, si tratta di refusi o abbreviazioni da correggere nel layer di input (oppure abbassa la somiglianza minima). |
| Molte righe `SOLO_VIA` | Civici mancanti in ANNCSU oppure tolleranza troppo bassa. |
| Punti nel comune sbagliato | Comuni omonimi: aggiungi il campo del codice ISTAT. |
| `geo_note` troncato | Il campo è limitato a 254 caratteri. |
