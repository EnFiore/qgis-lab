# Istruzioni d'uso - selezionaviaPerNome v. 4.00

Questa guida spiega passo per passo come usare lo script in QGIS. Per capire come funziona il confronto dei nomi e come si calcola il punteggio, leggi il [README](README.md).

---

## 1. Prepara i dati

### Elenco delle vie (layer B)

1. Prepara il file Excel (`.xlsx`) o CSV con **una colonna** che contiene i nomi delle vie, per esempio `via`.
   - Non serve pulire i nomi: maiuscole, accenti, abbreviazioni (`V.le`, `P.zza`, `S.`), articoli e testo tra parentesi vengono gestiti dallo script.
   - Le righe vuote vengono ignorate, e così pure i nomi ripetuti.
2. In QGIS trascina il file nel progetto, oppure usa **Layer > Aggiungi layer > Aggiungi layer vettore**.
3. Annota il **nome del layer** come compare nel pannello Layer (per esempio `CTS-mec_ass`) e il **nome della colonna** (per esempio `via`).

### Stradario (layer A)

1. Carica lo stradario nel progetto, per esempio `tbl_spz_stradario`.
2. Annota il nome del layer e il nome del campo con il nome della strada (per esempio `name`).
3. Controlla che il layer sia **modificabile**: GeoPackage, Shapefile e PostGIS con permessi di scrittura vanno bene.
4. **Fai una copia di sicurezza** del layer se ti servono i risultati di lanci precedenti: i campi `ck_nome`, `rating` e `rating_min` vengono riscritti a ogni esecuzione.

> Il nome di ciascun layer deve essere **unico** nel progetto. Se ci sono due layer con lo stesso nome, lo script usa il primo e lo segnala in console.

---

## 2. Apri lo script

1. Apri la console Python: **Plugin > Console Python** oppure `Ctrl+Alt+P`.
2. Nella console clicca l'icona **Mostra editor** (foglio con matita).
3. Nell'editor clicca **Apri script…** (cartella) e scegli `selezionaviaPerNome.py`.

---

## 3. Imposta la configurazione

All'inizio del file, nella sezione `CONFIGURAZIONE`, modifica **solo** i valori tra virgolette:

```python
nLayerA = "tbl_spz_stradario"   # nome del layer stradario
nomeColA = "name"               # campo dello stradario con il nome della via
nLayerB = "CTS-mec_ass"         # nome del layer con l'elenco da cercare
nomeColB = "via"                # campo dell'elenco con il nome della via
```

I nomi devono essere scritti **esattamente** come in QGIS, rispettando maiuscole, minuscole e spazi.

Se vuoi, puoi cambiare anche i nomi dei campi di output. Se non esistono, lo script li crea:

```python
nomeColVerifica = "ck_nome"
nomeColRating = "rating"
nomeColRatingMin = "rating_min"
```

Gli altri parametri, cioè tolleranza agli errori, punteggi e liste, hanno già valori consigliati. Vedi [Regolazioni facoltative](#7-regolazioni-facoltative).

> Non modificare nulla sotto la riga `DA QUI IN POI NON MODIFICARE`.

Salva lo script con `Ctrl+S`.

---

## 4. Esegui

1. Clicca **Esegui script** (triangolo verde) nella barra dell'editor.
2. Attendi il messaggio finale `OPERAZIONE CONCLUSA in … s`. Di solito bastano pochi secondi.

Al termine:
- i tratti dello stradario che corrispondono all'elenco sono **selezionati** (evidenziati in giallo);
- nella tabella attributi dello stradario sono compilati i campi `ck_nome`, `rating` e `rating_min`;
- in console compare il **riepilogo**.

> **Se lo stradario era già in modifica** (matita attiva), i valori vengono scritti nel buffer di modifica. Ricordati di **salvare le modifiche** del layer. Negli altri casi i valori vengono salvati direttamente.

---

## 5. Leggi il riepilogo

```
Vie distinte nell'elenco: 120 - trovate: 117
Tratti dello stradario selezionati: 315

CORRISPONDENZE DA CONTROLLARE (punteggio < 1): 12
  punteggio  stradario  <-  elenco  [motivo]
  0.81  VIA FILIPPO FONTANA  <-  Vico Fontana  [parole mancanti, tipo diverso]
  0.90  VIA LIQUIRIZIA  <-  Via Liquerizia  [errore di battitura]
  ...

TOTALE VIE NON TROVATE: 3
  Via Inesistente
```

- **Corrispondenze da controllare**: abbinamenti non esatti, ordinati dal più incerto. Il motivo dice perché il nome è stato abbinato:

  | Motivo | Significato |
  |---|---|
  | `abbreviazione` | una parola è abbreviata (`F.` per `FILIPPO`) |
  | `parole mancanti` | il nome dell'elenco ha meno parole di quello dello stradario |
  | `errore di battitura` | una parola è scritta in modo simile ma non uguale |
  | `tipo diverso` | il tipo di strada non coincide (`VIA` / `PIAZZA`) |
  | `tipo mancante` | una delle due parti non indica il tipo di strada |

- **Vie non trovate**: nomi dell'elenco che non corrispondono a nessun tratto. Controllali a mano: potrebbero mancare nello stradario o essere scritti in modo molto diverso.

---

## 6. Verifica i risultati in QGIS

Apri la **tabella attributi** dello stradario e usa **Seleziona/filtra elementi usando un'espressione**, oppure il filtro in basso a sinistra.

| Cosa vuoi vedere | Espressione |
|---|---|
| tutte le corrispondenze non esatte | `"rating_min" < 1` |
| solo le più incerte | `"rating_min" < 0.9` |
| i tratti trovati | `"ck_nome" IS NOT NULL` |
| i tratti non associati | `"ck_nome" IS NULL` |
| i tratti associati a una certa via dell'elenco | `"ck_nome" LIKE '%Fontana%'` |

Significato dei campi:

| Campo | Esempio | Uso |
|---|---|---|
| `ck_nome` | `Via R. Anna, Via Anna` | nomi dell'elenco abbinati al tratto, scritti come nell'elenco |
| `rating` | `Via R. Anna (0.90), Via Anna (0.85)` | gli stessi nomi con il punteggio di ciascuno |
| `rating_min` | `0.85` | punteggio più basso del tratto: usalo per filtrare |

Punteggio **1.00** significa corrispondenza esatta, a parte maiuscole, articoli, numeri, abbreviazioni del tipo di strada e parentesi. Più il valore è basso, più l'abbinamento va controllato.

Per correggere un abbinamento sbagliato, modifica a mano i campi del tratto oppure correggi il nome nell'elenco e rilancia lo script.

---

## 7. Regolazioni facoltative

Tutti i parametri sono nella sezione `CONFIGURAZIONE`.

### Troppi o troppo pochi errori di battitura riconosciuti

Modifica `SIMILARITA_MINIMA`:

| Valore | Effetto |
|---|---|
| `1.00` | disattiva la ricerca degli errori di battitura |
| `0.90` | molto prudente: 1 errore solo in parole di almeno 10 lettere |
| `0.80` | **consigliato**: 1 errore da 5 lettere, 2 da 10 |
| `0.75` | permissivo: più abbinamenti, ma anche più falsi positivi |

Per trovare il valore giusto:
1. lancia lo script con `0.75`;
2. nel riepilogo guarda le righe con il solo motivo `[errore di battitura]`;
3. trova l'abbinamento sbagliato con il punteggio **più alto** e imposta la soglia appena sopra. Si perdono anche gli abbinamenti giusti con un punteggio più basso.

### Un'abbreviazione del tipo di strada non viene riconosciuta

Aggiungila in `TIPI_STRADA`, **senza punti**. Per esempio, per riconoscere `P.TTA` come `PIAZZETTA`:

```python
'PIAZZETTA': ['PTTA'],
```

Per riconoscere un nuovo tipo, aggiungi una riga:

```python
'CALATA': [],
```

### Una parola andrebbe ignorata nel confronto

Aggiungila a `PAROLE_DA_ELIMINARE`, in maiuscolo e senza accenti.

### Il testo tra parentesi deve contare nel confronto

```python
TOGLI_TESTO_TRA_PARENTESI = False
```

### Cambiare il peso dei punteggi

| Parametro | Predefinito | Quando abbassarlo |
|---|---|---|
| `PUNTEGGIO_ABBREVIAZIONE` | `0.90` | per far risaltare di più le abbreviazioni da verificare |
| `PUNTEGGIO_PAROLE_MANCANTI` | `0.85` | per far risaltare di più i nomi incompleti |
| `PUNTEGGIO_TIPO_DIVERSO` | `0.95` | per penalizzare di più `VIA` abbinata a `PIAZZA` |

I punteggi non escludono nessun abbinamento: cambiano solo l'ordine e il valore di `rating_min`.

---

## 8. Messaggi di errore

| Messaggio | Causa | Soluzione |
|---|---|---|
| `ERRORE - Layer non trovato: …` | il nome del layer non corrisponde | controlla `nLayerA` / `nLayerB`: devono essere identici al pannello Layer |
| `ERRORE - Controlla i nomi delle colonne: …` | il campo indicato non esiste | controlla `nomeColA` / `nomeColB` nella tabella attributi |
| `ATTENZIONE - Piu' layer chiamati …` | due layer con lo stesso nome | rinomina o rimuovi il duplicato |
| `LAYER … NON EDITABILE` | lo stradario è in sola lettura | usa una copia modificabile, per esempio GeoPackage |
| `IMPOSSIBILE AGGIUNGERE I CAMPI …` | il formato non permette di aggiungere campi | crea i campi a mano o converti il layer in GeoPackage |
| `ATTENZIONE - … superano la lunghezza del campo` | testo troppo lungo per il campo (Shapefile: massimo 254 caratteri) | usa un GeoPackage oppure allunga il campo |
| `ERRORE - …` relativo ai parametri | un parametro di configurazione ha un valore non valido | correggi il valore indicato nel messaggio |

---

## 9. Riepilogo rapido

1. Carica in QGIS lo stradario e l'elenco delle vie.
2. Apri `selezionaviaPerNome.py` nell'editor della console Python.
3. Imposta `nLayerA`, `nomeColA`, `nLayerB` e `nomeColB`.
4. Esegui lo script.
5. Leggi il riepilogo in console.
6. Filtra lo stradario con `"rating_min" < 1` e controlla gli abbinamenti incerti.
7. Se lo stradario era in modifica, salva.
