# Normalizza Civici – Manuale tecnico

Manuale per chi deve modificare `normalizza_civici.py`. Descrive l'architettura, l'ordine delle
regole e la logica di ogni funzione. Per l'uso dello strumento vedi `README.md`.

---

## 1. Architettura

Un unico file, tre livelli. Ognuno usa solo quelli sopra di sé nella tabella.

| Livello | Contenuto | Dipende da QGIS |
|---|---|---|
| 1. Lettura dei testi | `testo`, `chiave`, `leggi_civico`, `scrivi_civico`, `numero_nel_nome`, `leggi_via`, `sospetti` | no |
| 2. Regole per record | `normalizza(via, civico)` | no |
| 3. Algoritmo Processing | `NormalizzaCivici` | sì |

Usa solo `re` e `unicodedata`, oltre a QGIS. Non usa il database ANNCSU.

### Flusso

```
processAlgorithm
 ├─ lettura e controllo dei parametri, campi in uscita, sink
 ├─ per ogni record
 │    ├─ normalizza(via, civico) → dizionario r
 │    │    ├─ testo                      (via e civico)
 │    │    ├─ leggi_via
 │    │    │    ├─ leggi_civico          (sulla parte finale della via)
 │    │    │    └─ numero_nel_nome       → chiave
 │    │    ├─ leggi_civico               (sul campo civico)
 │    │    ├─ scelta della fonte, note, dubbi
 │    │    ├─ sospetti                   → chiave
 │    │    └─ scrivi_civico
 │    └─ senza raggruppamento: scrittura immediata
 │       con raggruppamento: aggiunta a gruppi[chiave]
 ├─ con raggruppamento: un record per gruppo, con conteggio e somma
 └─ riepilogo nel registro
```

---

## 2. Costanti

| Costante | Uso |
|---|---|
| `OK`, `CORRETTO`, `SNC`, `VUOTO`, `VERIFICA` | Valori di `c_civ_esito`. `VERIFICA` vale `DA_VERIFICARE`. |
| `ORDINE_ESITI` | Dal meno al più importante. Decide l'esito di un gruppo e l'ordine del riepilogo. |
| `_NUMERO` | Una serie di cifre. |
| `_ESPONENTE` | BIS, TER, QUATER, QUINQUIES o **una sola lettera**, attaccata o dopo `/`, `-`, spazio, `esp`. |
| `_SECONDO` | Secondo numero: `11/1`, `12-14`, `12 3`, `12, 3`. |
| `_SIGLA` | Scala, piano o interno **con valore**: `s A`, `p TERR`, `i 02`, `INT2`. |
| `_SIGLA_APERTA` | Sigla con il punto ma senza valore, in fondo: `… i.` |
| `_SNC`, `_INIZIO_SNC` | SNC, S.N.C., SN, `0SNC`, SENZA NUMERO. |
| `_PREFISSO_N` | `n.`, `n°`, `num`, `nr`, `civ` davanti al numero. |
| `_PIANI` | Uniforma i piani: TERR → T, PRIM → 1… |
| `_MESI` | Mesi, per non segnalare le date in `sospetti`. |
| `_STRADA` | Strade numerate: SS, SP, SC, SR o Strada Statale/Provinciale/Comunale/Regionale. |
| `_SOLO_TIPO` | La via è solo il tipo (`Via`, `Contrada`…): il numero che segue è il nome. |
| `_NUMERATO` | Parole dopo le quali il numero non è un civico: KM, TRAVERSA, LOTTO, MAP, RAGAZZI DEL. |
| `_VIA_ESP` | `VIA DI SOTTO, 100 esp`: l'esponente è nel campo civico. |
| `_ORDINALI` | Sovrani e papi, con l'ordinale massimo (EMANUELE 3, GIOVANNI 23…). |
| `CAMPI` | Campi in uscita: `(nome, chiave in r, tipo, lunghezza)`. |
| `CAMPO_CONTEGGIO` | `c_n_record`, aggiunto dopo `CAMPI` solo se si raggruppa. |

---

## 3. Strutture dati

### 3.1 Risultato di `leggi_civico`

| Chiave | Contenuto |
|---|---|
| `num` | Numero intero, o `None` (assente o 0). |
| `esp` | Esponente in maiuscolo, `''` se assente. |
| `scala`, `piano`, `interno` | Valore della sigla, `''` se assente. |
| `snc` | Vero se il testo dice "senza numero" o se il numero è 0. |
| `due_numeri` | Vero se l'esponente è un secondo numero (`11/1`). |
| `aperta` | `scala`, `piano` o `interno` rimasto senza valore. |
| `resto` | Testo finale non riconosciuto. |

### 3.2 Risultato di `normalizza`

`via_norm`, `civico`, `civ_num`, `civ_esp`, `scala`, `piano`, `interno`, `civ_fonte`
(`CIVICO` / `VIA`), `civ_esito`, `civ_nota`.

In uscita vanno solo i quattro elencati in `CAMPI`. **Per riaverne un altro basta aggiungere
una riga a `CAMPI`**, per esempio `("c_interno", "interno", QVariant.String, 20)`.

---

## 4. Logica

### 4.1 Lettura del civico (`leggi_civico`)

1. legge `\` come `/` (`5\7` = `5/7`) e toglie `n.`, `civ.` ecc.;
2. se inizia con SNC → `snc`;
3. altrimenti prende le cifre iniziali. Se il testo non inizia con una cifra (`B2`), prende
   il primo numero e mette tutto in `resto`;
4. cerca l'esponente, **ma prima controlla se segue una sigla con valore**: così `8 i C` è
   l'interno C e non l'esponente I. Dopo una barra vale sempre l'esponente (`40/I`);
5. senza esponente cerca un secondo numero (`due_numeri`);
6. legge le sigle, in qualunque ordine;
7. quello che avanza va in `resto`.

Interno o scala 0 equivalgono ad assente; il piano 0 diventa `T`.

### 4.2 Lettura della via (`leggi_via`)

Restituisce `(via pulita, civico o None, note, dubbio)`. Il primo caso valido chiude la
funzione.

| Passo | Caso | Esempio |
|---|---|---|
| 0 | Toglie virgole e lo `0` finale; via vuota o solo `0` → via mancante | `Trieste 0` |
| 1 | `n.` + numero | `Piazza Del popolo n. 14` |
| 2 | SNC, anche dopo `/` o `\` | `Contrada Garifoli /SNC` |
| 3 | Numero in fondo | `VIA RAIALE, 110 BIS` |

Nel passo 3 prova i numeri **da sinistra** e si ferma al primo dopo il quale tutto è
riconosciuto (`resto` vuoto). Per questo `Via 25 Aprile 3/A` dà 3/A: dopo il 25 resta
"Aprile", quindi si passa oltre. Poi decide `numero_nel_nome`:

| Motivo | Condizione | Un solo numero | Due numeri |
|---|---|---|---|
| `strada` | dopo SS, SP… | nessun civico | il secondo è il civico |
| `anno` | tra 1800 e 2030 | nessun civico, dubbio | il secondo è il civico |
| `nome` | dopo il solo tipo di via, KM, LOTTO… | nessun civico, dubbio | il secondo è il civico |
| `sovrano` | dopo Emanuele, Umberto… entro l'ordinale massimo, non dopo SAN | civico, dubbio | il secondo è il civico |
| nessuno | – | civico | `primo/secondo`, dubbio |

Con una barra (`12/3`, `12\3`) o un trattino i due numeri sono sempre un civico solo.

Tra la via e il civico `\` vale come `/` in tutti i passi.

### 4.3 Scelta della fonte (`normalizza`)

In ordine, vale il primo caso che si verifica:

| # | Caso | Risultato |
|---|---|---|
| 1 | Via con `N esp` ed esponente nel campo civico | `103 esp` + `3` → 103/3 |
| 2 | Numero nella via, civico che inizia con una lettera e contiene un numero | `… 154` + `B2` → 154, dubbio |
| 3 | Sigla senza valore in fondo alla via | `/snc i.` + `5` → SNC, interno 5 |
| 4 | Civico senza numero, numero o SNC nella via | valore della via; dubbio se il campo civico non era vuoto |
| 5 | Nessun numero da nessuna parte | SNC o VUOTO |
| 6 | Numero in entrambi | vale il campo civico; se sono diversi, dubbio e via invariata |

Nel caso 6 un numero che può far parte del nome (`Via Emanuele 2` + `34`) non genera dubbi,
a meno che coincida con il civico.

### 4.4 Esito

- Un qualsiasi **dubbio** porta a `DA_VERIFICARE`: due numeri, testo non riconosciuto, sigla
  senza valore, valori sospetti, via mancante, casi dubbi di 4.2 e 4.3.
- Altrimenti `SNC`, `VUOTO`, `OK` (via e civico identici all'originale) o `CORRETTO`.
- Il confronto usa il testo con gli spazi già compattati: spazi doppi non danno `CORRETTO`.

### 4.5 Raggruppamento

Chiave del gruppo: `chiave(via_norm)`, `civico`, più il testo in maiuscolo di ogni attributo
scelto. Si calcola sui valori **normalizzati**.

- Il record in uscita è il primo del gruppo, con il numero di record uniti in `c_n_record`.
- Se almeno due record sono stati uniti, il registro avvisa quando manca il campo da sommare
  ed elenca i campi non scelti, che riportano il valore del primo record.
- Il campo da sommare è facoltativo. Ogni NULL vale `VALORE_VUOTI` (default 1); uno 0 scritto
  resta 0. Con `VALORE_VUOTI = 0` un gruppo di soli NULL resta NULL, per distinguere "dato
  assente" da 0. Il registro indica quanti record avevano il campo vuoto.
- Esito e nota sono quelli del record con l'esito più alto in `ORDINE_ESITI`.
- I record restano in memoria fino alla fine: serve per conteggio e somma.

---

## 5. Riferimento funzioni

| Funzione | Restituisce | Note |
|---|---|---|
| `testo(valore)` | str | NULL e None → `''`; `12.0` → `'12'`; spazi compattati. |
| `chiave(s)` | str | Maiuscolo, senza accenti né punteggiatura. Solo per confronti, mai in uscita. |
| `leggi_civico(s)` | dict | Vedi §3.1 e §4.1. |
| `scrivi_civico(num, esp)` | str | `12/A` o `12`. **Unico punto in cui si decide il formato.** |
| `sospetti(via, num)` | list[str] | Civico oltre 9999, `39 psnc` rimasto nella via, civico uguale al numero della strada. |
| `numero_nel_nome(prefisso, n)` | str | Vedi §4.2. |
| `leggi_via(via)` | tuple | Vedi §4.2. |
| `normalizza(via_in, civico_in)` | dict | Vedi §3.2, §4.3 e §4.4. |

`_campo_sigla` e `_valore_sigla` traducono la sigla nel nome del campo e ne uniformano il
valore.

### `NormalizzaCivici`

| Metodo | Ruolo |
|---|---|
| `name`, `displayName`, `group`, `groupId`, `createInstance` | Identità. `name()` (`normalizza_civici`) è l'id usato dai modelli: non cambiarlo. |
| `shortHelpString` | Testo di aiuto del dialogo (HTML). |
| `initAlgorithm` | Parametri: `INPUT`, `CAMPO_VIA`, `CAMPO_CIVICO`, `RAGGRUPPA`, `CAMPI_GRUPPO`, `CAMPO_SOMMA`, `VALORE_VUOTI`, `OUTPUT`. |
| `processAlgorithm` | Vedi §1. Si ferma con un errore se il campo da sommare è anche tra gli attributi di raggruppamento. |
| `_feature` | Crea il record in uscita: attributi originali + `CAMPI` + `extra` (il conteggio). |

---

## 6. Punti delicati per chi modifica

| Tema | Attenzione |
|---|---|
| Ordine in `leggi_civico` | Le sigle vanno controllate prima dell'esponente, altrimenti `8 i C` diventa 8/I. |
| Ordine dei casi in `normalizza` | È la priorità delle regole: spostarne uno cambia i risultati. |
| `[A-Z]` in `_ESPONENTE` | Una lettera sola. `134TRA` resta non riconosciuto ed è voluto. |
| Nuovi casi particolari | Prima prova ad aggiungere una parola a `_NUMERATO`, `_STRADA` o `_ORDINALI`. |
| Troncamento della nota | `c_civ_nota` è tagliata a 254 caratteri. |
| Campi già presenti | A un nome già usato si aggiunge `_` davanti: rilanciando lo script sul suo risultato si ottengono `_c_via_norm`… |
| Legame con la geocodifica | `separa_civico` in `geocodifica_anncsu.py` legge `12/A`, `12/3` e `SNC`: se cambi il formato in `scrivi_civico`, verifica anche quella. |

---

## 7. Test fuori da QGIS

I livelli 1 e 2 si provano con Python puro, sostituendo i moduli `qgis.*` con oggetti fittizi:

```python
import sys, types

class Meta(type):
    def __getattr__(c, n): return c
class Any(metaclass=Meta):
    def __init__(s, *a, **k): pass
class Mod(types.ModuleType):
    def __getattr__(s, n): return Any

for m in ["qgis", "qgis.core", "qgis.PyQt", "qgis.PyQt.QtCore"]:
    sys.modules[m] = Mod(m)

g = {"__name__": "test"}
exec(compile(open("normalizza_civici.py", encoding="utf-8").read(),
             "normalizza_civici.py", "exec"), g)

print(g["normalizza"]("VIA RAIALE, 110 BIS", None))
```

Casi da riprovare dopo ogni modifica (oltre agli esempi del `README.md`):

| Via | Civico | `c_via_norm` | `c_civico_norm` | `c_civ_esito` |
|---|---|---|---|---|
| X | 13/A p T | X | 13/A | CORRETTO |
| X | 8/BIS i 1 | X | 8/BIS | CORRETTO |
| X | 8 i C | X | 8 | CORRETTO |
| X | 40/I | X | 40/I | OK |
| X | 5\A | X | 5/A | CORRETTO |
| X | 5\7 | X | 5/7 | DA_VERIFICARE |
| Via Roma 5\A | | Via Roma | 5/A | CORRETTO |
| Via Roma \snc | | Via Roma | SNC | SNC |
| Via Roma \5 | | Via Roma | 5 | CORRETTO |
| Via Roma \ 5 | | Via Roma | 5 | CORRETTO |
| Via Roma \n. 5 | | Via Roma | 5 | CORRETTO |
| via emanuele 2\3 | | via emanuele | 2/3 | DA_VERIFICARE |
| X | 29INT2 | X | 29 | CORRETTO |
| X | 0SNC | X | SNC | SNC |
| X | 134TRA | X | 134 | DA_VERIFICARE |
| SP 539 12 | | SP 539 | 12 | CORRETTO |
| SP 539 | | SP 539 | | VUOTO |
| Via 25 Aprile 3/A | | Via 25 Aprile | 3/A | CORRETTO |
| viale 7 giugno 1981 11 | | viale 7 giugno 1981 | 11 | CORRETTO |
| via emanuele 2 | | via emanuele | 2 | DA_VERIFICARE |
| Via Emanuele 2 | 34 | Via Emanuele 2 | 34 | OK |
| Via Roma 12 | 15 | Via Roma 12 | 15 | DA_VERIFICARE |
| Localita' Passolanciano /snc i. | 5 | Localita' Passolanciano | SNC | SNC |
| VIALE J. F. KENNEDY 103 esp | 3 | VIALE J. F. KENNEDY | 103/3 | DA_VERIFICARE |
| STRADA COLLE RENAZZO 154 | B2 | STRADA COLLE RENAZZO | 154 | DA_VERIFICARE |
| VIA RAGAZZI DEL 99 | 6 | VIA RAGAZZI DEL 99 | 6 | OK |
| VIA LAGO DI CAMPOTOSTO 39 psnc | 18 | VIA LAGO DI CAMPOTOSTO 39 psnc | 18 | DA_VERIFICARE |

Sui layer completi conviene controllare anche che:
- senza raggruppamento il numero di record resti uguale;
- raggruppando, la somma del campo (`ud`, `mq.`) sia quella di partenza più
  `VALORE_VUOTI` × numero di record con il campo vuoto;
- la somma di `c_n_record` sia uguale al numero di record di partenza;
- i campi originali siano invariati (senza raggruppamento).
