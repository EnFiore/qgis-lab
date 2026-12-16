"""
Geocodifica di indirizzi (via, civico, comune in campi separati) usando il
database dei civici ANNCSU.

E' un algoritmo Processing di QGIS. Il database dei civici deve stare in
anncsu_dati/db_civici_anncsu.sqlite, nella stessa cartella dello script.
"""

import difflib
import math
import os
import re
import sqlite3
import unicodedata
from collections import defaultdict

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsFeatureSink,
    QgsField,
    QgsFields,
    QgsGeometry,
    QgsPointXY,
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterCrs,
    QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterNumber,
    QgsProject,
    QgsWkbTypes,
)
from qgis.PyQt.QtCore import QVariant
from qgis.PyQt.QtGui import QIcon


# ===========================================================================
# IMPOSTAZIONI
# ===========================================================================
TABELLA_CIVICI = "tbl_anncsu_civici"
# Il database sta nella cartella 'anncsu_dati' che accompagna lo script
CARTELLA_DATI = "anncsu_dati"
NOME_DB = "db_civici_anncsu.sqlite"
NOME_ICONA = "icona_anncsu.svg"
try:
    CARTELLA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
except NameError:   # eseguito dall'Editor di script di Processing: __file__ non esiste
    CARTELLA_SCRIPT = None


def percorso_db():
    """
    Cerca anncsu_dati/db_civici_anncsu.sqlite: prima accanto allo script, poi
    nella cartella del progetto QGIS. Restituisce (percorso | None, cartelle_cercate).
    """
    cercati = []
    for base in (CARTELLA_SCRIPT, QgsProject.instance().homePath()):
        if not base:
            continue
        p = os.path.join(base, CARTELLA_DATI, NOME_DB)
        if p not in cercati:
            cercati.append(p)
        if os.path.isfile(p):
            return p, cercati
    return None, cercati

# Punteggio di affidabilita' per ogni esito (0-100)
PUNTI = {
    "OK": 100,
    "ESPONENTE_DIVERSO": 90,
    "INTERPOLATO": 75,
    "CIVICO_VICINO": 60,
    "INIZIO_VIA": 50,
    "FINE_VIA": 50,
    "SOLO_VIA": 40,
    "SOLO_COMUNE": 10,
    "NON_TROVATO": 0,
}
# Penalita' applicata quando la via e' stata trovata in modo approssimato
# (l'ordine conta: e' anche la priorita' tra comuni omonimi)
PENALITA_VIA = {"esatta": 0, "parole": 5, "fuzzy": 15, "ambigua": 0, "solo_nome": 0}
# Modi di ricerca della via che rendono il risultato "da rivedere" e punteggio massimo
DA_RIVEDERE = {"ambigua", "solo_nome"}
PUNTI_MAX_DA_RIVEDERE = 50

# Tipi di strada (DUG) e relative abbreviazioni -> forma estesa ANNCSU
ABBREVIAZIONI = {
    "V": "VIA", "VA": "VIA",
    "VLE": "VIALE", "VL": "VIALE",
    "P": "PIAZZA", "PZA": "PIAZZA", "PZZA": "PIAZZA", "PIAZ": "PIAZZA", "PZ": "PIAZZA",
    "PLE": "PIAZZALE", "PZLE": "PIAZZALE", "PZALE": "PIAZZALE",
    "PTTA": "PIAZZETTA", "PZTTA": "PIAZZETTA",
    "C": "CORSO", "CSO": "CORSO", "CS": "CORSO",
    "VC": "VICOLO", "VCLO": "VICOLO", "VICO": "VICOLO",
    "LGO": "LARGO", "LG": "LARGO",
    "LUNGOT": "LUNGOTEVERE",
    "STR": "STRADA", "SDA": "STRADA",
    # chiavi senza punti: il testo arriva gia' normalizzato ('Loc.ta' -> 'LOCTA')
    "LOC": "LOCALITA", "LOCAL": "LOCALITA", "LOCTA": "LOCALITA",
    "FRAZ": "FRAZIONE", "FR": "FRAZIONE",
    "CASC": "CASCINA", "CNA": "CASCINA",
    "BGO": "BORGO", "SAL": "SALITA", "VCO": "VICOLO",
    "CTRADA": "CONTRADA", "CDA": "CONTRADA",
    "TRAV": "TRAVERSA", "VILL": "VILLAGGIO",
    # "SS" non e' qui: e' gestito in normalizza_via (strada statale solo se seguito
    # da un numero, Santissima se scritto "SS.")
    "SP": "STRADA PROVINCIALE", "SC": "STRADA COMUNALE",
}
# SS seguito da un numero (SS 9, SS9, S.S. 36, SS. 36) -> STRADA STATALE
_SS_STATALE = re.compile(r"(?<![A-Z])S\s*\.?\s*S\s*\.?\s*(?=\d)", re.IGNORECASE)
# "SS." (con il punto, non seguito da un numero) -> SANTISSIMA
_SS_SANTISSIMA = re.compile(r"(?<![A-Z])SS\.(?!\s*\d)", re.IGNORECASE)
# forme di "santissimo" ridotte a una sola, cosi' 'SS. Crocifisso' trova
# 'SANTISSIMO CROCIFISSO' e 'SS. Trinita'' trova 'SANTISSIMA TRINITA''
SANTISSIMO = {"SANTISSIMA", "SANTISSIMO", "SANTISSIMI", "SANTISSIME"}
# Parole iniziali considerate "tipo di strada" (rimosse per il confronto "senza DUG")
DUG = {
    "VIA", "VIALE", "PIAZZA", "PIAZZALE", "PIAZZETTA", "CORSO", "VICOLO", "LARGO",
    "LUNGOTEVERE", "LUNGOMARE", "LUNGOLAGO", "LUNGARNO", "STRADA", "STRADONE",
    "STRADELLA", "LOCALITA", "FRAZIONE", "CASCINA", "BORGO", "SALITA", "DISCESA",
    "CONTRADA", "TRAVERSA", "VILLAGGIO", "RIONE", "QUARTIERE", "VIOTTOLO",
    "PASSAGGIO", "GALLERIA", "PORTICO", "RAMPA", "SCALINATA", "ROTONDA", "CALLE",
    "FONDAMENTA", "CAMPO", "CAMPIELLO", "SESTIERE", "CORTE", "CORTILE", "VIOTTOLA",
    "STATALE", "PROVINCIALE", "COMUNALE", "VICINALE", "PRIVATA", "VIALETTO",
    "ALZAIA", "BALUARDO", "BASTIONI", "CIRCONVALLAZIONE", "TANGENZIALE",
    "SOTTOPASSO", "PONTE", "MOLO", "BANCHINA", "CALATA", "PARCO", "ZONA", "NUCLEO",
    "LOGGIA", "VIA", "STRADELLO", "VIUZZA", "ANDRONA", "CARRARA", "VARCO",
}
# Parole che non contano nel confronto per parole (articoli/preposizioni)
PAROLE_VUOTE = {"DI", "DEL", "DELLO", "DELLA", "DEI", "DEGLI", "DELLE", "D",
                "DA", "DAL", "DALLA", "E", "ED", "IL", "LO", "LA", "I", "GLI", "LE",
                "L", "A", "AL", "ALLA", "AI", "AGLI", "ALLE", "IN", "SU",
                "DELL", "DALL", "ALL", "SULL", "NELL", "DEGL", "SUL"}
# Valori del campo civico che significano "senza numero"
SENZA_NUMERO = {"", "SNC", "SN", "SENZA NUMERO", "0", "NULL", "NONE"}


# ===========================================================================
# NORMALIZZAZIONE TESTI (funzioni pure, senza QGIS: testabili da sole)
# ===========================================================================
def testo_base(s):
    """Maiuscolo, senza accenti, punteggiatura -> spazio, spazi compattati."""
    # campo NULL di QGIS / None di Python -> testo vuoto
    if s is None:
        return ""
    s = str(s).strip()
    # il valore NULL a volte arriva come testo 'NULL' o 'None': anche questo e' vuoto
    if s.upper() in ("NULL", "NONE"):
        return ""
    # NFKD separa la lettera dal suo accento ('E'' -> 'E' + accento):
    # scartando gli accenti (combining) resta la lettera semplice, poi tutto maiuscolo
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).upper()
    # tutto cio' che non e' lettera o cifra (apostrofi, punti, trattini...) diventa spazio
    s = re.sub(r"[^A-Z0-9]+", " ", s)
    # spazi multipli ridotti a uno solo e tolti quelli in testa e in coda
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------------------
# NUMERI NEI NOMI DI VIA
# ANNCSU li scrive in modi diversi anche nello stesso comune:
#   'PIAZZA XX SETTEMBRE' / 'VIA VENTI SETTEMBRE', 'VITTORIO EMANUELE II' /
#   'VITTORIO EMANUELE SECONDO', 'UMBERTO PRIMO', 'QUATTRO NOVEMBRE'.
# Romani, cifre, numeri in lettere e ordinali vengono tutti ridotti alla
# forma '#20', sia nell'indirizzo cercato sia nel DB, cosi' si confrontano.
# ---------------------------------------------------------------------------
def _numeri_in_lettere():
    unita = ["", "UNO", "DUE", "TRE", "QUATTRO", "CINQUE", "SEI", "SETTE", "OTTO", "NOVE"]
    speciali = ["DIECI", "UNDICI", "DODICI", "TREDICI", "QUATTORDICI", "QUINDICI",
                "SEDICI", "DICIASSETTE", "DICIOTTO", "DICIANNOVE"]
    decine = {20: "VENTI", 30: "TRENTA", 40: "QUARANTA", 50: "CINQUANTA",
              60: "SESSANTA", 70: "SETTANTA", 80: "OTTANTA", 90: "NOVANTA"}
    d = {w: i for i, w in enumerate(unita) if w}
    d.update({w: 10 + i for i, w in enumerate(speciali)})
    for n, w in decine.items():
        d[w] = n
        for u in range(1, 10):
            parola = w + unita[u]
            if u in (1, 8):                 # VENTUNO, VENTOTTO: cade la vocale
                parola = w[:-1] + unita[u]
            d[parola] = n + u
    d.update({"CENTO": 100, "MILLE": 1000})
    ordinali = ["PRIMO", "SECONDO", "TERZO", "QUARTO", "QUINTO", "SESTO", "SETTIMO",
                "OTTAVO", "NONO", "DECIMO", "UNDICESIMO", "DODICESIMO", "TREDICESIMO",
                "QUATTORDICESIMO", "QUINDICESIMO", "SEDICESIMO", "DICIASSETTESIMO",
                "DICIOTTESIMO", "DICIANNOVESIMO", "VENTESIMO"]
    for i, w in enumerate(ordinali, 1):
        d[w] = i
        d[w[:-1] + "A"] = i                # PRIMA, SECONDA, TERZA...
    return d


NUMERI_IN_LETTERE = _numeri_in_lettere()
MESI = {"GENNAIO", "FEBBRAIO", "MARZO", "APRILE", "MAGGIO", "GIUGNO", "LUGLIO",
        "AGOSTO", "SETTEMBRE", "OTTOBRE", "NOVEMBRE", "DICEMBRE"}
# romano "stretto" con le sole lettere I V X L (1-89): esclude parole come DI, MI, CI
_ROMANO = re.compile(r"^L?X{0,3}(IX|IV|V?I{0,3})$")
_VALORI_ROMANI = {"I": 1, "V": 5, "X": 10, "L": 50}


def romano_a_intero(s):
    """'XX' -> 20, 'IV' -> 4; None se s non e' un numero romano valido."""
    # la parola deve rispettare lo schema dei romani (es. 'DI' o 'MILANO' non passano)
    if not s or not _ROMANO.match(s):
        return None
    tot = 0
    # ogni lettera confrontata con la successiva (dopo l'ultima c'e' uno spazio):
    # se la successiva vale di piu' la lettera si sottrae (IV = -1 + 5), altrimenti si somma
    for a, b in zip(s, s[1:] + " "):
        v = _VALORI_ROMANI[a]
        tot += -v if _VALORI_ROMANI.get(b, 0) > v else v
    # stringa vuota (lo schema la accetta) -> 0 -> None
    return tot or None


def converti_numeri(parole):
    """
    ['VIA', 'XX', 'SETTEMBRE'] -> ['VIA', '#20', 'SETTEMBRE'];
    ['VIA', 'VITTORIO', 'EMANUELE', 'SECONDO'] -> [..., '#2'].
    Una lettera singola (I, V, X, L) e' considerata numero romano solo se e'
    l'ultima parola ('CARLO V', 'PIO X') o se precede un mese ('I MAGGIO'):
    altrimenti e' l'iniziale di un nome ('VIA V. ALFIERI').
    """
    out = []
    for i, w in enumerate(parole):
        n = None                                          # numero riconosciuto (None = parola normale)
        if w.isdigit():                                   # cifre: '20'
            n = int(w)
        elif w in NUMERI_IN_LETTERE:                      # in lettere: 'VENTI', 'SECONDO'
            n = NUMERI_IN_LETTERE[w]
        elif re.fullmatch(r"\d+(O|A|MO|MA)", w):          # ordinali: 1O (1°), 2A, 1MO
            n = int(re.match(r"\d+", w).group())
        elif i > 0 or len(parole) > 1:
            # numeri romani: mai se il nome e' una parola sola ('VIA' 'DI'... non sono numeri)
            if len(w) > 1:
                n = romano_a_intero(w)                    # 'XX', 'IV', 'II'
            elif i > 0 and (i == len(parole) - 1 or parole[i + 1] in MESI):
                # lettera singola: romano solo in fondo ('CARLO V') o prima di un mese
                # ('I MAGGIO'); altrimenti e' un'iniziale ('VIA V. ALFIERI')
                n = romano_a_intero(w)
        # numero riconosciuto -> forma comune '#20', altrimenti la parola resta com'e'
        out.append(f"#{n}" if n else w)
    return out


def normalizza_comune(nome):
    """'Sant'Angelo Lodigiano' -> 'SANT ANGELO LODIGIANO'; 'S. Colombano' -> 'SAN COLOMBANO'."""
    # maiuscole, senza accenti e punteggiatura, diviso in parole
    t = testo_base(nome).split()
    # 'S.' iniziale abbreviato (diventato 'S' dopo testo_base) -> 'SAN'
    # (solo se seguito da altre parole: un comune che si chiama 'S' non esiste)
    if t and t[0] == "S" and len(t) > 1:
        t[0] = "SAN"
    # parole riunite con uno spazio: e' la chiave usata in self.comuni
    return " ".join(t)


def distanza_refusi(a, b):
    """
    Numero minimo di correzioni per passare da a a b: lettera sbagliata,
    mancante, in piu' o due lettere vicine scambiate (distanza di Damerau-Levenshtein).
    'BOLGONA' -> 'BOLOGNA' = 1 (scambio);  'BOLOGNANO' -> 'BOLOGNA' = 2.
    """
    # nomi identici: nessuna correzione (evita il calcolo)
    if a == b:
        return 0
    # Si riempie una tabella riga per riga: la cella [i][j] e' il numero di
    # correzioni per trasformare le prime i lettere di a nelle prime j lettere di b.
    # Servono solo la riga corrente (cur), la precedente (prec) e quella prima
    # ancora (prec2, per lo scambio di due lettere).
    # Prima riga: da a vuoto alle prime j lettere di b servono j lettere aggiunte.
    prec2, prec = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        # prima colonna: dalle prime i lettere di a a b vuoto servono i cancellazioni
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            # stessa lettera nella stessa posizione: nessun costo; diversa: 1 sostituzione
            costo = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prec[j] + 1,            # lettera in piu'
                         cur[j - 1] + 1,         # lettera mancante
                         prec[j - 1] + costo)    # lettera sbagliata
            # due lettere vicine invertite ('GO' al posto di 'OG'): conta 1 sola correzione
            if (i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]):
                cur[j] = min(cur[j], prec2[j - 2] + 1)   # lettere scambiate
        # si scorre di una riga
        prec2, prec = prec, cur
    # ultima cella: correzioni per trasformare tutta a in tutta b
    return prec[-1]


def refusi_ammessi(nome):
    """
    Quante correzioni accettare per considerare un nome di comune un refuso:
    nessuna sotto le 5 lettere (Rho, Bra, Ala... troppo facili da confondere),
    1 fino a 9 lettere, 2 per i nomi piu' lunghi.
    """
    # si contano solo le lettere, non gli spazi ('SAN DONA' = 7 lettere)
    n = len(nome.replace(" ", ""))
    # nome corto: anche 1 lettera diversa porta spesso a un altro comune reale
    if n < 5:
        return 0
    # nome medio: 1 correzione; nome lungo: 2 (piu' lettere = piu' occasioni di refuso)
    return 1 if n <= 9 else 2


def normalizza_via(via):
    """
    Restituisce (completo, senza_dug, parole):
      completo   'VIALE PIETRO NENNI'   (abbreviazioni del tipo strada espanse)
      senza_dug  'PIETRO NENNI'
      parole     ['PIETRO', 'NENNI']    (senza articoli/preposizioni)
    """
    # campo NULL -> testo vuoto; si lavora prima sul testo originale (con i punti),
    # perche' i punti servono a riconoscere le abbreviazioni
    raw = "" if via is None else str(via).strip()
    # SS: prima la strada statale (seguito da numero), poi "SS." = Santissima
    raw = _SS_STATALE.sub("STRADA STATALE ", raw)
    raw = _SS_SANTISSIMA.sub("SANTISSIMA ", raw)
    # abbreviazione puntata in prima posizione: 'P.zza', 'V.le', 'C.so' -> 'PZZA', 'VLE', 'CSO'
    # (senza questo passaggio 'P.zza' diventerebbe 'P ZZA', due parole)
    primo, _, resto_raw = raw.partition(" ")
    primo_compatto = testo_base(primo).replace(" ", "")
    if "." in primo and primo_compatto in ABBREVIAZIONI:
        raw = primo_compatto + " " + resto_raw
    # ora il testo viene normalizzato (maiuscole, niente accenti/punti) e diviso in parole
    t = testo_base(raw).split()
    # via vuota: le tre forme sono vuote
    if not t:
        return "", "", []
    # espande l'abbreviazione del tipo strada (solo in prima posizione)
    if t[0] in ABBREVIAZIONI:
        t = ABBREVIAZIONI[t[0]].split() + t[1:]
    # SANTISSIMO/A/I/E ridotti a una sola forma
    t = ["SANTISSIMA" if w in SANTISSIMO else w for w in t]
    # numeri romani, in lettere, ordinali -> '#20'
    t = converti_numeri(t)
    # forma 1: nome completo, tipo strada compreso
    completo = " ".join(t)
    # salta le parole iniziali che sono tipi di strada ('STRADA STATALE ...'),
    # lasciando sempre almeno una parola ('VIA PIAZZA' -> 'PIAZZA')
    i = 0
    while i < len(t) - 1 and t[i] in DUG:
        i += 1
    resto = t[i:]
    # forma 2: solo il nome, senza tipo strada
    senza_dug = " ".join(resto)
    # forma 3: parole significative del nome (senza 'DI', 'DEL', 'LA'...)
    parole = [w for w in resto if w not in PAROLE_VUOTE]
    return completo, senza_dug, parole


def tipo_strada(via):
    """
    Tipo di strada (l'ultima parola DUG, la piu' specifica):
    'V.le Roma' -> 'VIALE'; 'Via Loggia V. E. II' -> 'LOGGIA'; 'Roma' -> ''.
    """
    completo, senza_dug, _ = normalizza_via(via)
    # il tipo strada e' la parte iniziale di 'completo' che manca in 'senza_dug':
    # 'VIALE ROMA' meno 'ROMA' -> 'VIALE'
    prefisso = completo[: len(completo) - len(senza_dug)].split()
    # piu' tipi di seguito ('VIA LOGGIA ...'): conta l'ultimo; nessun tipo -> ''
    return prefisso[-1] if prefisso else ""


def separa_civico(valore):
    """
    '12' -> (12, '');  '12/A' '12 a' '12A' -> (12, 'A');  '12 bis' -> (12, 'BIS')
    'SNC' / vuoto -> (None, '').  Restituisce sempre (numero|None, esponente).
    """
    # campo civico NULL: nessun numero
    if valore is None:
        return None, ""
    # campo numerico letto come decimale (12.0): diventa 12, altrimenti '12 0'
    if isinstance(valore, float) and valore.is_integer():
        valore = int(valore)
    # '12/a' -> '12 A' (maiuscolo, il separatore diventa spazio)
    s = testo_base(valore)
    # valori che significano "senza numero" (SNC, 0, vuoto...)
    if s in SENZA_NUMERO:
        return None, ""
    # il testo deve iniziare con delle cifre: le cifre sono il numero,
    # tutto il resto (se c'e') e' l'esponente
    m = re.match(r"^(\d+)\s*(.*)$", s)
    if not m:
        return None, ""
    num = int(m.group(1))
    # esponente senza spazi: '12 A' -> 'A', '12 BIS' -> 'BIS'
    esp = m.group(2).replace(" ", "")
    # numero 0 (es. '0A') = senza numero
    return (num if num > 0 else None), esp


def normalizza_istat(valore):
    """
    Codice ISTAT comune a 6 cifre: 15146 / 15146.0 / '15146.0' / '015146' -> '015146'.
    Restituisce '' se il valore e' vuoto o non numerico.
    """
    if valore is None:
        return ""
    # campo numerico decimale: 15146.0 -> 15146; un decimale vero (15146.5) non e' un codice
    if isinstance(valore, float):
        if not valore.is_integer():
            return ""
        valore = int(valore)
    s = str(valore).strip()
    if s.upper() in ("", "NULL", "NONE"):
        return ""
    # solo cifre, eventualmente seguite da '.0' (codice letto come testo da un decimale)
    m = re.fullmatch(r"(\d+)(?:\.0+)?", s)
    # zfill(6) rimette gli zeri iniziali persi nei campi numerici: 15146 -> '015146'
    return m.group(1).zfill(6) if m else ""


# strade numerate: il numero che segue e' il numero della strada, non il civico
# (SS 9, S.S. 36, SP 415, SC 12, Strada Statale 9, Strada Provinciale 415)
_STRADA_NUMERATA = re.compile(
    r"(?:^|[\s,])(?:S\s*\.?\s*[SPC]\s*\.?|STRADA\s+(?:STATALE|PROVINCIALE|COMUNALE))\s*$",
    re.IGNORECASE)


def estrai_civico_da_via(via):
    """
    'Via Roma 12/A' -> ('Via Roma', '12/A'). Se non c'e' un numero finale -> (via, '').
    Il numero dopo SS / SP / SC (o Strada Statale/Provinciale/Comunale) non e' un
    civico: 'SS 9' -> ('SS 9', '').
    """
    if not via:
        return via, ""
    # gruppo 1: il nome della via (il piu' corto possibile, puo' finire anche con un
    #           numero: 'Viale 7 Giugno 1981 11' -> 'Viale 7 Giugno 1981' + '11')
    # separatore: spazi e/o virgola
    # gruppo 2: il civico in fondo = cifre + eventuale esponente
    #           ('12', '12/A', '12-b', '12 A', '12 BIS', '12 TER')
    m = re.match(r"^(.*?\S)[\s,]+(\d+\s*(?:[/\-]?\s*[A-Za-z]{1,3}|\s+BIS|\s+TER)?)\s*$",
                 str(via).strip(), re.IGNORECASE)
    # se il nome finisce con SS/SP/SC il numero e' quello della strada: non si separa
    if m and not _STRADA_NUMERATA.search(m.group(1)):
        return m.group(1).strip(" ,"), m.group(2)
    # nessun civico in fondo: la via resta invariata
    return via, ""


def parole_compatibili(input_parole, db_parole):
    """
    True se ogni parola cercata compare (in ordine) tra quelle della via in banca dati,
    accettando le iniziali: 'G MARCONI' ~ 'GUGLIELMO MARCONI', 'MARCONI' ~ idem,
    'S CHIARA' ~ 'SANTA CHIARA'.
    L'ultima parola cercata deve coincidere esattamente (di solito e' il cognome).
    """
    if not input_parole or not db_parole:
        return False
    # j = posizione nella via del DB; avanza soltanto, cosi' l'ordine delle parole
    # deve essere lo stesso ('MARCONI G' non e' compatibile con 'GUGLIELMO MARCONI')
    j = 0
    for k, w in enumerate(input_parole):
        ultima = k == len(input_parole) - 1
        trovato = False
        # cerca la parola w tra le parole del DB non ancora usate
        # (quelle saltate sono parole in piu' nel DB, es. il nome di battesimo)
        while j < len(db_parole):
            d = db_parole[j]
            j += 1
            # parola uguale, oppure iniziale ('G' ~ 'GUGLIELMO'), ma mai per l'ultima parola
            if d == w or (not ultima and len(w) == 1 and d.startswith(w)):
                trovato = True
                break
        # una parola cercata non c'e' nella via del DB: non compatibili
        if not trovato:
            return False
    # tutte le parole cercate trovate, nell'ordine
    return True


# ===========================================================================
# INDICE DEI CIVICI DI UN COMUNE
# ===========================================================================
class Via:
    """Tutti gli accessi di una via di un comune."""

    __slots__ = ("nome", "id_via", "civici", "per_numero", "lon", "lat")

    def __init__(self, nome, id_via):
        self.nome = nome
        self.id_via = id_via
        self.civici = []                         # (num, esp, lon, lat, id_acc)
        self.per_numero = defaultdict(list)      # num -> [(esp, lon, lat, id_acc)]

    def aggiungi(self, num, esp, lon, lat, id_acc):
        # elenco completo degli accessi (anche quelli senza numero, es. SNC)
        self.civici.append((num, esp, lon, lat, id_acc))
        # indice per numero civico: uno stesso numero puo' avere piu' accessi
        # (12, 12/A, 12/B...), quindi ogni numero ha una lista
        if num is not None:
            self.per_numero[num].append((esp, lon, lat, id_acc))

    def centro(self):
        """Il civico reale piu' vicino al baricentro dei civici della via."""
        return civico_centrale(self.civici)


def civico_centrale(civici):
    """Il civico piu' vicino al baricentro: (num, esp, lon, lat, id_acc)."""
    if not civici:
        return None
    # baricentro = media delle coordinate di tutti i civici
    mx = sum(c[2] for c in civici) / len(civici)
    my = sum(c[3] for c in civici) / len(civici)
    # si restituisce un civico reale, non il baricentro: il baricentro di una via
    # curva (o di un comune) puo' cadere fuori dalla strada o in un campo
    return min(civici, key=lambda c: (c[2] - mx) ** 2 + (c[3] - my) ** 2)


class Comune:
    """Civici di un comune, organizzati per via con chiavi normalizzate."""

    def __init__(self, nome, istat):
        self.nome = nome
        self.istat = istat
        self.vie = {}                          # nome ANNCSU -> Via
        self.per_completo = defaultdict(list)  # 'VIA ROMA' -> [Via]
        self.per_senza_dug = defaultdict(list) # 'ROMA'     -> [Via]
        self.parole = {}                       # nome ANNCSU -> ['ROMA']
        self.tutti = []
        self.cache_simili = {}                 # via cercata normalizzata -> vie_simili()

    def aggiungi(self, odonimo, id_via, num, esp, lon, lat, id_acc):
        v = self.vie.get(odonimo)
        if v is None:
            # prima volta che si incontra questa via: la si crea e la si inserisce
            # negli indici di ricerca, una volta sola per via (non per ogni civico)
            v = self.vie[odonimo] = Via(odonimo, id_via)
            completo, senza_dug, parole = normalizza_via(odonimo)
            # liste: vie diverse possono avere la stessa chiave
            # (VIA ROMA e PIAZZA ROMA hanno entrambe 'ROMA' in per_senza_dug)
            self.per_completo[completo].append(v)
            self.per_senza_dug[senza_dug].append(v)
            self.parole[odonimo] = parole
        # il civico va nella sua via e nell'elenco di tutto il comune
        # (quest'ultimo serve per il "centro del comune")
        v.aggiungi(num, esp, lon, lat, id_acc)
        self.tutti.append((num, esp, lon, lat, id_acc))

    def trova_via(self, via_input, soglia):
        """
        Restituisce (lista_vie, modo, nota); lista vuota se non trova nulla.
        Modi "sicuri" (stesso tipo di strada):  esatta, parole, fuzzy
        Modi "da rivedere":
          ambigua    piu' vie dello stesso tipo compatibili (VIA G. MARCONI / VIA M. MARCONI)
          solo_nome  coincide solo il nome: tipo non indicato ('CAVOUR') o diverso
                     da quelli presenti ('CORSO CAVOUR' con VIA e PIAZZA CAVOUR)
        Con piu' vie in lista, la scelta finale la fa geocodifica() in base al civico.
        """
        # la via cercata nelle tre forme (completo / senza tipo / parole)
        completo, senza_dug, parole = normalizza_via(via_input)
        # campo via vuoto o NULL: inutile cercare
        if not completo:
            return [], None, "via vuota"
        # tipo strada cercato ('VIALE'), '' se non indicato
        tipo_in = tipo_strada(via_input)

        # tiene solo le vie con lo stesso tipo strada di quella cercata
        # (lista vuota se il tipo non e' indicato)
        def stesso_tipo(vie):
            return [v for v in vie if tipo_in and tipo_strada(v.nome) == tipo_in]

        # risultato "da rivedere": il nome coincide ma il tipo strada no (o manca);
        # la nota spiega perche' e, se le vie sono piu' di una, le elenca
        def solo_nome(vie, nota=""):
            note = [nota] if nota else []
            if tipo_in:
                tipi = sorted({tipo_strada(v.nome) or "-" for v in vie})
                note.append(f"tipo strada diverso: cercato {tipo_in}, presenti {'/'.join(tipi)}")
            else:
                note.append("tipo strada non indicato")
            if len(vie) > 1:
                note.append("alternative: " + " / ".join(v.nome for v in vie[:5]))
            return vie, "solo_nome", "; ".join(note)

        # Come in risolvi_comune: ogni passaggio che trova qualcosa esce con return,
        # i successivi (meno precisi) vengono provati solo se il precedente fallisce.

        # a) nome completo identico (tipo + nome): vince su tutto il resto
        c = self.per_completo.get(completo)
        if c:
            return c, "esatta", ""
        # b) stesso nome, tipo diverso o assente
        c = self.per_senza_dug.get(senza_dug)
        if c:
            # tra le vie con quel nome, quelle dello stesso tipo sono una corrispondenza
            # esatta ('V.le Roma' -> 'VIALE ROMA'); se nessuna ha lo stesso tipo
            # ('Corso Roma' con solo 'VIA ROMA') il risultato e' da rivedere
            s = stesso_tipo(c)
            return (s, "esatta", "") if s else solo_nome(c)
        # c) compatibilita' per parole (iniziali, nomi propri mancanti)
        cand = [self.vie[n] for n, p in self.parole.items() if parole_compatibili(parole, p)]
        if cand:
            # piu' una via del DB ha parole in piu' rispetto a quella cercata, meno e'
            # probabile che sia lei: si ordinano dalla piu' corta alla piu' lunga
            cand.sort(key=lambda v: len(self.parole[v.nome]))   # meno parole in piu' prima
            s = stesso_tipo(cand)
            if not s:
                return solo_nome(cand)
            # restano le vie col minor numero di parole: se e' una sola e' il risultato,
            # se sono piu' d'una a pari merito ('VIA G. MARCONI' e 'VIA M. MARCONI'
            # per 'Via Marconi') la via e' ambigua
            n_min = len(self.parole[s[0].nome])
            migliori = [v for v in s if len(self.parole[v.nome]) == n_min]
            if len(migliori) == 1:
                return migliori, "parole", ""
            return migliori, "ambigua", "via ambigua: " + " / ".join(v.nome for v in migliori[:5])
        # d) confronto approssimato (refusi)
        # get_close_matches restituisce una lista: il nome (senza tipo) piu' simile
        # con somiglianza >= soglia, oppure lista vuota
        m = difflib.get_close_matches(senza_dug, list(self.per_senza_dug), n=1, cutoff=soglia)
        if m:
            vie = self.per_senza_dug[m[0]]
            # somiglianza ricalcolata solo per scriverla nella nota ('via simile a ... (86%)')
            r = difflib.SequenceMatcher(None, senza_dug, m[0]).ratio()
            nota = f"via simile a '{vie[0].nome}' ({r:.0%})"
            s = stesso_tipo(vie)
            return (s, "fuzzy", nota) if s else solo_nome(vie, nota)
        # nessuno dei passaggi ha trovato una via
        return [], None, "via non trovata"

    def vie_simili(self, via_input, n=5, cutoff=0.7):
        """
        Fino a n odonimi del comune simili alla via cercata, dal piu' simile:
        'Via mons. Proserpio' -> ['VIA MONSIGNORE ALESSANDRO PROSERPIO', ...].
        Solo suggerimenti per l'utente (vie non trovate): la via NON viene assegnata.
        Somiglianza di ogni via = la migliore tra:
          - confronto per parole: per ogni parola cercata, la parola piu' simile
            della via (uguale = 1, abbreviazione 'MONS' di 'MONSIGNORE' = 0.9,
            altrimenti somiglianza tra le lettere), poi la media. Non conta l'ordine
            ne' le parole in piu' nel DB: 'Rizoli' ~ 'VIA FRANCESCO RIZZOLI';
          - confronto del nome intero senza tipo strada ('INDIPENDENA' ~ 'INDIPENDENZA').
        """
        completo, senza_dug, parole = normalizza_via(via_input)
        if not completo:
            return []
        # stessa via cercata piu' volte (piu' civici): calcolo una volta sola
        if senza_dug in self.cache_simili:
            return self.cache_simili[senza_dug]

        # 1. somiglianza di ogni parola cercata con ogni parola distinta del comune,
        #    calcolata una volta sola (a Roma ~20.000 vie ma molte parole ripetute)
        uniche = {d for p in self.parole.values() for d in p}
        sim = {}                               # parola cercata -> {parola DB: somiglianza}
        for w in set(parole):
            # w come seconda sequenza: SequenceMatcher la analizza una volta sola,
            # poi cambia solo la prima (la parola del DB)
            sm = difflib.SequenceMatcher(None)
            sm.set_seq2(w)
            punti = {}
            for d in uniche:
                if d == w:
                    r = 1.0
                elif len(w) >= 3 and d.startswith(w):
                    r = 0.9                    # abbreviazione: MONS -> MONSIGNORE
                else:
                    sm.set_seq1(d)
                    # quick_ratio e' un limite superiore veloce: scarta subito le parole
                    # che non possono superare la soglia
                    r = sm.ratio() if sm.quick_ratio() >= cutoff else 0.0
                if r >= cutoff:
                    punti[d] = r
            sim[w] = punti

        # 2. punteggio per parole di ogni via del comune, in due versi:
        #    - copertura della via cercata: media, sulle parole cercate, della parola
        #      piu' simile presente nella via ('Rizoli' in 'VIA FRANCESCO RIZZOLI' = 0.92)
        #    - media tra questa e la copertura della via del DB (parole del DB ritrovate
        #      in quella cercata): serve quando la via cercata ha parole in piu'
        #      ('Via Garibaldi Giusepe' -> 'VIA GARIBALDI' = (0.5 + 1) / 2 = 0.75)
        #    vale il migliore dei due
        punteggio = {}                         # nome ANNCSU -> somiglianza
        if parole:
            for nome, par in self.parole.items():
                if not par:
                    continue
                cop_in = sum(max(sim[w].get(d, 0.0) for d in par)
                             for w in parole) / len(parole)
                cop_db = sum(max(sim[w].get(d, 0.0) for w in parole)
                             for d in par) / len(par)
                r = max(cop_in, (cop_in + cop_db) / 2)
                if r >= cutoff:
                    punteggio[nome] = r

        # 3. confronto del nome intero (senza tipo strada): get_close_matches restituisce
        #    i nomi sopra la soglia; per ognuno si tiene il punteggio migliore tra i due
        for k in difflib.get_close_matches(senza_dug, list(self.per_senza_dug), n=n,
                                           cutoff=cutoff):
            r = difflib.SequenceMatcher(None, senza_dug, k).ratio()
            for v in self.per_senza_dug[k]:
                punteggio[v.nome] = max(punteggio.get(v.nome, 0.0), r)

        # 4. i primi n, dal piu' simile (a parita', in ordine alfabetico)
        migliori = sorted(punteggio.items(), key=lambda x: (-x[1], x[0]))[:n]
        esito = [nome for nome, _ in migliori]
        self.cache_simili[senza_dug] = esito
        return esito


def scegli_via(vie, num, esp):
    """Tra piu' vie candidate preferisce quella che ha il civico cercato."""
    # Punteggio di ogni via, confrontato voce per voce (la prima decide, le altre
    # servono solo a parita'):
    #   1. la via ha il civico con lo stesso esponente (12/A cercato, 12/A presente)
    #   2. la via ha almeno il numero civico (12 presente, anche con altro esponente)
    #   3. la via ha piu' civici (a parita', la via principale)
    def chiave(v):
        lista = v.per_numero.get(num, []) if num is not None else []
        return (any((e or "") == esp for e, *_ in lista), bool(lista), len(v.civici))
    # max = la via con il punteggio piu' alto
    return max(vie, key=chiave)


METRI_PER_GRADO = 111320.0   # metri in un grado di latitudine (approssimato)


def civico_preferito(via, n):
    """Tra gli accessi con numero n preferisce quello senza esponente: (esp, lon, lat, id_acc)."""
    # chiave di ordinamento: False (senza esponente) viene prima di True (con esponente)
    return sorted(via.per_numero[n], key=lambda x: (x[0] or "") != "")[0]


def sposta_lungo_via(via, n, lon, lat, verso, metri):
    """
    Sposta il punto (lon, lat) del civico n di 'metri' lungo la via, nel verso
    della numerazione (verso > 0: verso i numeri piu' alti, < 0: piu' bassi).
    La direzione e' quella del civico vicino in quel verso; se non ce n'e'
    (n e' il primo/ultimo) si prosegue oltre, allontanandosi dal civico dall'altra parte.
    Verso un civico esistente il punto si ferma a meta' strada, per non scavalcarlo.
    Restituisce (lon, lat, metri_effettivi); metri_effettivi = 0 se non spostato.
    """
    # spostamento disattivato (0 m) o civico cercato uguale a quello usato: punto invariato
    if metri <= 0 or verso == 0:
        return lon, lat, 0
    # le coordinate sono in gradi: per lavorare in metri si moltiplica per questi
    # fattori (un grado di longitudine si accorcia salendo di latitudine)
    kx = METRI_PER_GRADO * math.cos(math.radians(lat))   # metri per grado di longitudine
    ky = METRI_PER_GRADO

    def primo_distinto(numeri):
        # primo civico della lista con una posizione diversa da quella del civico n
        for k in numeri:
            _, x, y, _ = civico_preferito(via, k)
            dx, dy = (x - lon) * kx, (y - lat) * ky
            d = math.hypot(dx, dy)
            if d > 0.5:
                return dx, dy, d
        return None

    # civico senza numero (es. SNC): nessun verso di numerazione -> spostamento fisso
    numeri = sorted(via.per_numero) if n is not None else []
    avanti = [k for k in numeri if (k - n) * verso > 0]       # nel verso cercato
    indietro = [k for k in numeri if (k - n) * verso < 0]     # dalla parte opposta
    avanti.sort(key=lambda k: abs(k - n))
    indietro.sort(key=lambda k: abs(k - n))

    # direzione dello spostamento: (dx, dy) in metri, d = lunghezza
    v = primo_distinto(avanti)
    if v:
        dx, dy, d = v
        passo = min(metri, d / 2)          # verso un civico reale: al massimo a meta'
    else:
        v = primo_distinto(indietro)
        if not v:
            # unico civico della via (o senza numero): spostamento fisso verso nord-est
            dx, dy, d = 1.0, 1.0, math.sqrt(2)
        else:
            dx, dy, d = v
            dx, dy = -dx, -dy              # si allontana dal civico dall'altra parte
        passo = metri
    # dx/d, dy/d = direzione di lunghezza 1; moltiplicata per 'passo' metri e
    # riconvertita in gradi (/ kx, / ky) si somma alle coordinate di partenza
    return (lon + dx / d * passo / kx, lat + dy / d * passo / ky, passo)


def trova_civico(via, num, esp, tolleranza, spostamento=0.0):
    """
    Cerca il civico sulla via. Restituisce (stato, lon, lat, num, esp, id_acc, nota)
    oppure None se non c'e' nulla entro la tolleranza.
    Per CIVICO_VICINO, INIZIO_VIA e FINE_VIA (e SOLO_VIA, in geocodifica) il punto e' spostato di
    'spostamento' metri dal civico usato (0 = nessuno spostamento).
    """
    # senza numero civico non c'e' niente da cercare (decide il chiamante: centro via)
    if num is None:
        return None
    # tutti gli accessi della via con quel numero (12, 12/A, 12/B...); None se nessuno
    lista = via.per_numero.get(num)
    if lista:
        # numero e esponente uguali ('' = nessun esponente, anche se nel DB e' NULL)
        for e, lon, lat, ida in lista:
            if (e or "") == esp:
                return "OK", lon, lat, num, e, ida, ""
        # stesso numero, esponente diverso: preferisce quello senza esponente
        lista_ord = sorted(lista, key=lambda x: (x[0] or "") != "")
        e, lon, lat, ida = lista_ord[0]
        nota = f"esponente richiesto '{esp or '-'}', trovato '{e or '-'}'"
        return "ESPONENTE_DIVERSO", lon, lat, num, e, ida, nota

    # Da qui il numero cercato non esiste sulla via: si usano i civici vicini.
    # numeri civici presenti sulla via, in ordine crescente
    numeri = sorted(via.per_numero)
    # via con soli accessi senza numero (SNC): nessun riferimento utilizzabile
    if not numeri:
        return None
    # stesso lato della strada = stessa parita' (pari con pari, dispari con dispari)
    stesso_lato = [n for n in numeri if n % 2 == num % 2]
    sotto = [n for n in stesso_lato if n < num]
    sopra = [n for n in stesso_lato if n > num]

    # interpolazione tra i due civici dello stesso lato che lo racchiudono
    # (sotto[-1] = il piu' alto sotto, sopra[0] = il piu' basso sopra), solo se non
    # sono troppo distanti come numerazione: oltre, la posizione stimata sarebbe incerta
    if sotto and sopra and (sopra[0] - sotto[-1]) <= 2 * tolleranza:
        a, b = sotto[-1], sopra[0]
        # estremi: l'accesso senza esponente (di solito quello principale sul fronte strada)
        _, xa, ya, _ = civico_preferito(via, a)
        _, xb, yb, _ = civico_preferito(via, b)
        # frazione del percorso tra a e b: per il 15 tra 11 e 21 -> 0.4;
        # il punto sta al 40% del segmento che unisce i due civici
        f = (num - a) / (b - a)
        return ("INTERPOLATO", xa + f * (xb - xa), ya + f * (yb - ya), num, esp, None,
                f"interpolato tra il {a} e il {b}")

    # Nei casi seguenti il punto si appoggia a un civico esistente: viene spostato
    # di 'spostamento' metri lungo la via, verso il civico cercato, per non
    # sovrapporsi al punto del civico reale.
    def esito(stato, n, nota):
        e, lon, lat, ida = civico_preferito(via, n)
        lon, lat, spostato = sposta_lungo_via(via, n, lon, lat, num - n, spostamento)
        if spostato:
            nota += f" (spostato di {spostato:.0f} m)"
        return stato, lon, lat, n, e, ida, nota

    # civico piu' vicino (prima lo stesso lato, poi qualsiasi), purche' la differenza
    # di numero non superi la tolleranza
    for gruppo in (stesso_lato, numeri):
        if gruppo:
            n = min(gruppo, key=lambda x: abs(x - num))
            if abs(n - num) <= tolleranza:
                return esito("CIVICO_VICINO", n, f"usato il civico {n}")

    # civico oltre l'ultimo della via (es. VIA ROMA 999 con ultimo civico 120):
    # il punto va dopo il civico con il numero maggiore, cioe' alla fine della via
    if num > numeri[-1]:
        n = numeri[-1]
        return esito("FINE_VIA", n,
                     f"civico {num} oltre l'ultimo della via ({n}): posizionato a fine via")
    # civico prima del primo della via (es. VIA ROMA 1 con primo civico 40):
    # il punto va prima del civico con il numero minore, cioe' all'inizio della via
    if num < numeri[0]:
        n = numeri[0]
        return esito("INIZIO_VIA", n,
                     f"civico {num} prima del primo della via ({n}): posizionato a inizio via")
    # numero dentro la numerazione della via ma lontano da tutti i civici esistenti
    return None


# ===========================================================================
# ACCESSO AL DATABASE
# ===========================================================================
class DbCivici:
    """Legge il DB ANNCSU con sqlite3 (piu' veloce di OGR, non serve Spatialite)."""

    def __init__(self, percorso):
        if not os.path.isfile(percorso):
            raise FileNotFoundError(percorso)
        # apertura in sola lettura (mode=ro): lo script non puo' modificare il DB
        uri = "file:" + percorso.replace("\\", "/") + "?mode=ro"
        self.con = sqlite3.connect(uri, uri=True)
        self.cache = {}                    # nome ANNCSU -> civici gia' caricati (vedi carica)
        self.cache_refusi = {}             # nome normalizzato -> esito di risolvi_comune
        # nomi dei comuni presenti (usa l'indice su NOME_COMUNE: < 1 s)
        # Chiave = nome normalizzato, cosi' 'Sant'Angelo' in input e 'SANT ANGELO'
        # coincidono; valore = lista dei nomi come scritti in ANNCSU, che servono
        # poi per interrogare il DB (piu' nomi solo se si normalizzano uguali)
        self.comuni = defaultdict(list)    # nome normalizzato -> [nome ANNCSU]
        for (nome,) in self.con.execute(
                f'SELECT DISTINCT nome_comune FROM "{TABELLA_CIVICI}"'):
            if nome:
                self.comuni[normalizza_comune(nome)].append(nome)

    def chiudi(self):
        self.con.close()

    def risolvi_comune(self, comune_input):
        """
        Restituisce (nome ANNCSU | None, nota).
        Se il nome non c'e' identico, accetta solo un refuso: poche lettere
        sbagliate, mancanti, in piu' o scambiate (vedi refusi_ammessi), lunghezza
        quasi uguale e un solo comune candidato. Un comune assente dal DB non
        viene cosi' scambiato con uno dal nome simile (Bolognano -> Bologna).
        """
        # I controlli sono in cascata: il primo che si verifica chiude la funzione
        # con return, quelli successivi vengono eseguiti solo se i precedenti falliscono.

        # 1. nome normalizzato: 'Sant'Angelo' -> 'SANT ANGELO' (stessa forma delle chiavi di self.comuni)
        k = normalizza_comune(comune_input)
        # 2. campo vuoto, NULL o solo simboli: k e' '' (vale "falso") -> nessun comune
        if not k:
            return None, "Il campo Comune ha un valore vuoto o nullo"
        # 3. corrispondenza esatta: si restituisce il nome come scritto in ANNCSU;
        #    nota vuota ("") perche' non c'e' niente da segnalare
        if k in self.comuni:
            return self.comuni[k][0], ""
        # 4. nome gia' cercato in un record precedente: si riusa l'esito senza ricalcolare
        if k in self.cache_refusi:
            return self.cache_refusi[k]
        # 5. ricerca dei refusi: quante correzioni si accettano per questo nome (0 = nessuna)
        max_d = refusi_ammessi(k)
        trovati = []                     # (distanza, chiave)
        if max_d:
            # confronto con ogni comune del DB
            for c in self.comuni:
                # refuso = lunghezza quasi uguale (al massimo una lettera in piu' o in meno);
                # e' questo controllo che esclude BOLOGNANO -> BOLOGNA (2 lettere in piu')
                if abs(len(c) - len(k)) > 1:
                    continue
                # numero di correzioni: entro il limite il comune e' un candidato
                d = distanza_refusi(k, c)
                if d <= max_d:
                    trovati.append((d, c))
        # esito predefinito, se non ci sono candidati: nessun comune, ma la nota
        # propone fino a 5 nomi simili presenti nel DB (solo suggerimenti, non usati)
        esito = (None, "comune non presente nella banca dati ANNCSU")
        simili = self.nomi_simili(k)
        if simili:
            esito = (None, "comune non presente nella banca dati ANNCSU "
                           f"(nomi simili: {', '.join(simili)})")
        if trovati:
            # 6. i candidati migliori sono quelli con meno correzioni
            d_min = min(d for d, _ in trovati)
            migliori = sorted(c for d, c in trovati if d == d_min)
            if len(migliori) == 1:
                # un solo candidato: e' il comune con il refuso corretto
                nome = self.comuni[migliori[0]][0]
                esito = (nome, f"comune con refuso, usato '{nome}'")
            else:
                # piu' candidati a pari merito: impossibile scegliere, nessun comune
                nomi = ", ".join(self.comuni[c][0] for c in migliori)
                esito = (None, f"comune non presente nella banca dati ANNCSU "
                               f"(refuso ambiguo: {nomi})")
        # 7. esito memorizzato per i record successivi con lo stesso nome
        self.cache_refusi[k] = esito
        return esito

    def nomi_simili(self, k, n=5, cutoff=0.7):
        """
        Fino a n nomi di comuni del DB simili al nome normalizzato k, dal piu' simile,
        come scritti in ANNCSU: 'BOLOGNANO' -> ['Bologna', 'Bognanco', ...].
        Servono solo come suggerimento per l'utente: il comune NON viene assegnato.
        """
        # get_close_matches: nomi con somiglianza >= cutoff, ordinati dal piu' simile;
        # sotto 0.7 compaiono nomi senza attinenza
        chiavi = difflib.get_close_matches(k, list(self.comuni), n=n, cutoff=cutoff)
        # chiave normalizzata -> nome originale ANNCSU (piu' leggibile per l'utente)
        return [self.comuni[c][0] for c in chiavi]

    def carica(self, nome_comune):
        """Restituisce {codice_istat: Comune} (piu' voci se esistono comuni omonimi)."""
        # comune gia' caricato: si evita di rileggere il DB
        if nome_comune in self.cache:
            return self.cache[nome_comune]
        out = {}
        # tutti i civici del comune con coordinate (quelli senza non sono utilizzabili);
        # il '?' viene sostituito da nome_comune in modo sicuro (anche con apostrofi)
        sql = (f'SELECT codice_istat, odonimo, progressivo_nazionale, civico, esponente, '
               f'longitude, latitude, progressivo_accesso '
               f'FROM "{TABELLA_CIVICI}" WHERE nome_comune = ? AND longitude IS NOT NULL')
        for istat, odo, idv, num, esp, lon, lat, ida in self.con.execute(sql, (nome_comune,)):
            # stessa forma usata per il codice in input (testo a 6 cifre)
            istat = normalizza_istat(istat) or str(istat)
            # un oggetto Comune per ogni codice ISTAT: due comuni omonimi in
            # province diverse restano separati anche se hanno lo stesso nome
            c = out.get(istat)
            if c is None:
                c = out[istat] = Comune(nome_comune, istat)
            # civico ed esponente nella stessa forma usata per l'indirizzo cercato
            n, e = separa_civico(num)
            c.aggiungi(odo or "", idv, n, testo_base(esp).replace(" ", ""), lon, lat, ida)
        self.cache[nome_comune] = out
        return out


# ===========================================================================
# GEOCODIFICA DI UN INDIRIZZO (senza QGIS)
# ===========================================================================
def geocodifica(db, via_in, civico_in, comune_in, istat_in=None, soglia=0.8,
                tolleranza=10, fallback_via=True, fallback_comune=False, spostamento=5.0):
    """Restituisce un dizionario con l'esito (chiavi = campi geo_*)."""
    # esito di partenza: NON_TROVATO; viene aggiornato man mano che si trova qualcosa.
    # Ogni "return r" anticipato restituisce quanto trovato fino a quel punto.
    r = dict(stato="NON_TROVATO", punti=0, via="", civico=None, esp="", comune="",
             istat="", id_via=None, id_acc=None, lon=None, lat=None, note=[],
             rivedere=False, via_non_trovata="", vie_simili=[])

    # --- 0. CIVICO E VIA ---
    # Il civico va nel suo campo. Se il campo via termina con un numero ("Via Roma 12"):
    #   - campo civico vuoto: il numero viene usato come civico e tolto dalla via;
    #   - campo civico compilato: il numero nella via e' probabilmente un civico
    #     ripetuto, ma potrebbe anche far parte del nome ('Traversa 2'): la via viene
    #     cercata in entrambe le forme e vince la ricerca piu' precisa (vedi sotto).
    num, esp = separa_civico(civico_in)
    via_senza_num, civ_in_via = estrai_civico_da_via(via_in)
    varianti_via = [via_in]                  # forme della via da cercare, in ordine
    if num is None and civ_in_via:
        via_in = via_senza_num
        varianti_via = [via_in]
        num, esp = separa_civico(civ_in_via)
        r["note"].append("civico letto dal campo via")
    elif civ_in_via:
        varianti_via.append(via_senza_num)
    if num is None:
        r["note"].append("civico mancante")

    # --- 1. COMUNE ---
    # nome ANNCSU del comune (None se non trovato) e nota da riportare
    nome, nota = db.risolvi_comune(comune_in)
    if nota:
        r["note"].append(nota)
    # comune non trovato: inutile cercare la via, esito NON_TROVATO
    if not nome:
        return r
    # civici del comune, divisi per codice ISTAT (piu' voci = comuni omonimi)
    comuni = db.carica(nome)
    ist = normalizza_istat(istat_in)
    if ist:
        # codice ISTAT in input: tiene solo il comune con quel codice
        if ist in comuni:
            comuni = {ist: comuni[ist]}
        else:
            # codice non coerente con il nome: si segnala e si cerca in tutti gli omonimi
            r["note"].append(f"codice ISTAT {ist} non corrisponde a '{nome}'")
    elif len(comuni) > 1:
        r["note"].append(f"comune omonimo in {len(comuni)} province")

    # --- 2. VIA ---
    # cerca la via in ognuno dei comuni candidati (piu' di uno solo se omonimi)
    candidati = []                       # (rango, comune, via, modo, nota)
    ultima_nota = "via non trovata"
    for c in comuni.values():
        # ogni forma della via (con e senza numero finale): si tiene la ricerca
        # con il rango migliore; a parita' vince la prima, cioe' la via com'e' scritta
        trovata = None                   # (rango, vie, modo, nota)
        for k, via_k in enumerate(varianti_via):
            vie, modo, nota_via = c.trova_via(via_k, soglia)
            if not vie:
                ultima_nota = nota_via
                continue
            # rango = posizione del modo in PENALITA_VIA: piu' basso = ricerca piu' precisa
            rango = list(PENALITA_VIA).index(modo)
            if k > 0:
                # trovata togliendo il numero finale dal campo via: lo si segnala
                n_via, _ = separa_civico(civ_in_via)
                extra = (f" (diverso dal civico {num}{esp}: usato il campo civico)"
                         if n_via != num else "")
                nota_k = f"tolto il numero '{civ_in_via}' dal campo via{extra}"
                nota_via = "; ".join(x for x in (nota_k, nota_via) if x)
            if trovata is None or rango < trovata[0]:
                trovata = (rango, vie, modo, nota_via)
        if trovata:
            rango, vie, modo, nota_via = trovata
            # piu' vie possibili: si sceglie quella che ha il civico cercato
            v = scegli_via(vie, num, esp)
            candidati.append((rango, c, v, modo, nota_via))
    migliore = None
    comune_ambiguo = False
    if candidati:
        # si tengono i candidati trovati con il modo piu' preciso
        rango_min = min(x[0] for x in candidati)
        pari = [x for x in candidati if x[0] == rango_min]
        # a parita' di qualita' della via preferisce il comune dove esiste il civico cercato
        def ha_civico(x):
            lista = x[2].per_numero.get(num, []) if num is not None else []
            return (any((e or "") == esp for e, *_ in lista), bool(lista))
        migliore = max(pari, key=ha_civico)   # a parita', vince il primo trovato
        if len(pari) > 1:
            # la stessa via esiste in piu' comuni omonimi: il punto va controllato
            comune_ambiguo = True
            r["note"].append("via presente in piu' comuni omonimi (ISTAT "
                             + " / ".join(x[1].istat for x in pari) + ")")
    # via non trovata in nessun comune
    if migliore is None:
        r["note"].append(ultima_nota if comuni else "nessun civico per il comune")
        # via scritta ma non trovata: si propongono fino a 5 odonimi simili del comune
        # (di tutti gli omonimi, se sono piu' d'uno), per scoprire eventuali refusi
        if comuni and normalizza_via(via_in)[0]:
            simili = []
            for cm in comuni.values():
                # confronto con la via senza l'eventuale numero finale (l'ultima forma)
                simili += [s for s in cm.vie_simili(varianti_via[-1]) if s not in simili]
            r["via_non_trovata"] = str(via_in).strip()
            r["vie_simili"] = simili[:5]
            if simili:
                r["note"].append("vie simili: " + ", ".join(simili[:5]))
        c = next(iter(comuni.values()), None)
        # comune univoco: lo si scrive comunque nei campi geo_comune / geo_istat
        if c and len(comuni) == 1:
            r.update(comune=c.nome, istat=c.istat)
        # opzione "centro del comune": punto sul civico centrale del comune
        # (non con gli omonimi: non si saprebbe in quale comune metterlo)
        if c and fallback_comune and len(comuni) == 1:
            cc = civico_centrale(c.tutti)
            r.update(stato="SOLO_COMUNE", comune=c.nome, istat=c.istat, lon=cc[2], lat=cc[3])
            r["punti"] = PUNTI["SOLO_COMUNE"]
        return r

    # via trovata: si registrano comune e via scelti
    _, c, v, modo, nota_via = migliore
    if nota_via:
        r["note"].append(nota_via)
    r.update(comune=c.nome, istat=c.istat, via=v.nome, id_via=v.id_via)

    # --- 3. CIVICO ---
    trovato = trova_civico(v, num, esp, tolleranza, spostamento)
    if trovato:
        # civico esatto, con esponente diverso, interpolato, vicino o a inizio/fine via
        stato, lon, lat, n, e, ida, nota_civ = trovato
        r.update(stato=stato, lon=lon, lat=lat, civico=n, esp=e or "", id_acc=ida)
        if nota_civ:
            r["note"].append(nota_civ)
    elif fallback_via:
        # civico non trovato (o mancante) e opzione "centro della via" attiva
        cc = v.centro()
        # spostato dal civico centrale verso il civico cercato (se manca: verso i
        # numeri piu' alti), per non sovrapporsi al punto del civico reale
        n_c = cc[0]
        verso = (num - n_c) if (num is not None and n_c is not None) else 1
        lon, lat, sp = sposta_lungo_via(v, n_c, cc[2], cc[3], verso, spostamento)
        r.update(stato="SOLO_VIA", lon=lon, lat=lat)
        if num is not None:
            r["note"].append(f"civico {num}{esp} non trovato sulla via")
        if sp:
            r["note"].append(f"centro della via, spostato di {sp:.0f} m")
    else:
        # civico non trovato e nessun ripiego: il record resta senza punto
        r["note"].append("civico non trovato")
        return r

    # --- 4. PUNTEGGIO ---
    # punti dell'esito del civico meno la penalita' per come e' stata trovata la via
    # (minimo 1: un punto trovato non vale mai come NON_TROVATO)
    r["punti"] = max(PUNTI[r["stato"]] - PENALITA_VIA[modo], 1)
    # coincidenza solo sul nome o via ambigua: il punto c'e', ma va controllato
    if modo in DA_RIVEDERE or comune_ambiguo:
        r["rivedere"] = True
        r["punti"] = min(r["punti"], PUNTI_MAX_DA_RIVEDERE)
    return r


# ===========================================================================
# ALGORITMO PROCESSING
# ===========================================================================
CAMPI_GEO = [
    ("geo_stato", QVariant.String, 20),
    ("geo_punti", QVariant.Int, 0),
    ("geo_via", QVariant.String, 120),
    ("geo_civico", QVariant.Int, 0),
    ("geo_esp", QVariant.String, 10),
    ("geo_comune", QVariant.String, 80),
    ("geo_istat", QVariant.String, 6),
    ("geo_id_via", QVariant.LongLong, 0),
    ("geo_id_acc", QVariant.LongLong, 0),
    ("geo_lon", QVariant.Double, 0),
    ("geo_lat", QVariant.Double, 0),
    ("geo_rivedere", QVariant.String, 2),
    ("geo_note", QVariant.String, 254),
]


class GeocodificaAnncsu(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    CAMPO_VIA = "CAMPO_VIA"
    CAMPO_CIVICO = "CAMPO_CIVICO"
    CAMPO_COMUNE = "CAMPO_COMUNE"
    CAMPO_ISTAT = "CAMPO_ISTAT"
    SOGLIA = "SOGLIA"
    TOLLERANZA = "TOLLERANZA"
    SPOSTAMENTO = "SPOSTAMENTO"
    FALLBACK_VIA = "FALLBACK_VIA"
    FALLBACK_COMUNE = "FALLBACK_COMUNE"
    CRS = "CRS"
    OUTPUT = "OUTPUT"
    NON_TROVATI = "NON_TROVATI"

    def name(self):
        return "geocodifica_anncsu"

    def displayName(self):
        return "Geocodifica indirizzi con DatabaseANNCSU"

    def group(self):
        return "CERCA INDIRIZZI"

    def groupId(self):
        return "cerca_indirizzi"

    def icon(self):
        # icona in anncsu_dati accanto allo script; se manca, quella standard
        if CARTELLA_SCRIPT:
            p = os.path.join(CARTELLA_SCRIPT, CARTELLA_DATI, NOME_ICONA)
            if os.path.isfile(p):
                return QIcon(p)
        return super().icon()

    def shortHelpString(self):
        # testo del pannello di aiuto a destra del dialogo: QGIS lo mostra come HTML
        def parametro(nome, info, descrizione):
            return f"<p><b>{nome}</b> <i>({info})</i><br>{descrizione}</p>"

        return (
            "<p>Geocodifica indirizzi con via, civico e comune in campi separati "
            "usando il database dei civici ANNCSU (Spatialite). </p>"

            "<h3>Prima di iniziare</h3>"
            "<p>La tabella degli indirizzi da cercare deve avere <b>via, numero civico e comune in tre campi "
            "separati</b>. Con il civico nel suo campo la via viene riconosciuta in modo "
            "esatto: <i>Via Rizzoli</i> + <i>1</i> è meglio di <i>Via Rizzoli 1</i> "
            "in un campo solo.</p>"
            "<p>Se il campo via contiene comunque anche il numero, lo script lo gestisce.</p>"

            "<h3>Parametri</h3>"
            + parametro(
                "Tabella/layer degli indirizzi", "obbligatorio",
                "Layer o tabella (anche senza geometria: CSV, Excel, ecc.) che contiene "
                "gli indirizzi.")
            + parametro(
                "Campo via", "obbligatorio",
                "Campo con il nome della via, senza numero civico. Accetta abbreviazioni "
                "(V.le, P.zza, C.so, mons.…) e nomi incompleti (Via Marconi → VIA "
                "GUGLIELMO MARCONI).")
            + parametro(
                "Campo civico", "obbligatorio",
                "Campo con il numero civico, eventualmente con l'esponente "
                "(12, 12/A, 12 bis). Può essere di testo o numerico. SNC, 0 o vuoto "
                "equivalgono a \"senza numero\": in quel caso il punto va al centro della "
                "via (se l'opzione è attiva).")
            + parametro(
                "Campo comune", "obbligatorio",
                "Campo con il nome del comune. Vengono corretti solo i refusi: 1 lettera "
                "sbagliata, mancante, in più o scambiata (2 per i nomi oltre 9 lettere, "
                "nessuna sotto le 5), e solo se il comune candidato è uno solo. Un comune "
                "assente dal database non viene sostituito da uno dal nome simile "
                "(es. Bolognano non diventa Bologna): il record finisce tra i non trovati.")
            + parametro(
                "Campo codice ISTAT comune", "facoltativo",
                "Codice ISTAT del comune (15146, 015146, 15146.0 vanno tutti bene). "
                "Serve a distinguere i comuni omonimi in province diverse.")
            + parametro(
                "Somiglianza minima per nomi di via con refusi (0-1)",
                "obbligatorio, default 0.80",
                "Soglia del confronto approssimato sui nomi delle vie. Con un valore più "
                "alto si trovano meno vie ma con meno errori, con uno più basso il "
                "contrario. Valori ammessi: da 0.5 a 1.0.")
            + parametro(
                "Massima differenza di numero civico accettata",
                "obbligatorio, default 10",
                "Fino a quanti numeri di distanza si accetta un civico vicino "
                "(CIVICO_VICINO) o si interpola tra due civici (INTERPOLATO, se i civici "
                "che racchiudono quello cercato distano al massimo il doppio).")
            + parametro(
                "Spostamento dei punti CIVICO_VICINO / INIZIO_VIA / FINE_VIA / SOLO_VIA "
                "dal civico usato (metri)", "obbligatorio, default 5",
                "Per CIVICO_VICINO, INIZIO_VIA, FINE_VIA e SOLO_VIA il punto viene "
                "spostato di questi metri lungo la via, così non si sovrappone al civico "
                "reale. 0 = nessuno spostamento. Massimo 100.")
            + parametro(
                "Se il civico manca, posiziona al centro della via", "default attivo",
                "Se la via esiste ma il civico non si trova, mette il punto al centro "
                "della via (SOLO_VIA).")
            + parametro(
                "Se la via manca, posiziona al centro del comune", "default disattivo",
                "Se la via non si trova, mette il punto al centro del comune "
                "(SOLO_COMUNE).")
            + parametro(
                "Sistema di riferimento dell'output", "obbligatorio, default EPSG:4326",
                "SR del layer in uscita (es. EPSG:32632, EPSG:3003). Le coordinate "
                "geo_lon e geo_lat restano comunque in WGS84.")
            + parametro(
                "Indirizzi geocodificati", "obbligatorio, default layer temporaneo",
                "Output principale, di tipo MultiPoint.")
            + parametro(
                "Indirizzi non trovati o da rivedere", "facoltativo, default layer temporaneo",
                "Tabella di controllo senza geometria. Se non ti serve, disattiva la "
                "creazione.")

            + "<h3>Impostazioni consigliate</h3><ul>"
            "<li><b>Primo passaggio:</b> lascia i valori di default e indica il codice "
            "ISTAT se è disponibile (elimina il problema dei comuni omonimi).</li>"
            "<li><b>Dati molto sporchi</b> (tanti refusi): abbassa la somiglianza a "
            "0.70–0.75 e poi controlla le righe con nota \"via simile a…\".</li>"
            "<li><b>Precisione prima di tutto:</b> alza la somiglianza a 0.90, metti la "
            "tolleranza a 2–4 e disattiva i due \"posiziona al centro\".</li></ul>"

            "<h3>Riepilogo nel registro</h3>"
            "<p>A fine elaborazione la scheda <i>Registro</i> mostra:</p><ul>"
            "<li><b>Indirizzi cercati / Trovati / Non trovati</b>, con le percentuali. "
            "Trovati = righe con un punto (tutti gli esiti tranne NON_TROVATO, compresi "
            "SOLO_VIA e SOLO_COMUNE); Non trovati = righe NON_TROVATO, senza punto.</li>"
            "<li><b>Dettaglio per esito</b>: quante righe per ogni valore di geo_stato "
            "(OK, ESPONENTE_DIVERSO, INTERPOLATO, CIVICO_VICINO, INIZIO_VIA/FINE_VIA, "
            "SOLO_VIA, SOLO_COMUNE, NON_TROVATO) e quante da rivedere (DA_RIVEDERE, "
            "già incluse negli esiti).</li>"
            "<li><b>Avvisi sui comuni</b>: l'elenco dei comuni non presenti nella banca "
            "dati ANNCSU, con il numero di righe e fino a 5 nomi simili presenti nel "
            "database (solo suggerimenti, il comune non viene assegnato); i comuni con "
            "refuso ambiguo; le righe con il campo Comune vuoto o nullo.</li>"
            "<li><b>Vie non trovate</b>: per ogni comune e via cercata, il numero di righe "
            "e fino a 5 odonimi simili del comune, per scoprire i refusi di scrittura "
            "(es. Via mons. Proserpio → VIA MONSIGNORE ALESSANDRO PROSERPIO). Sono solo "
            "suggerimenti: la via non viene assegnata.</li>"
            "<li><b>Comuni con refuso corretti</b> (es. Bolgona → Bologna), da verificare."
            "</li></ul>"
            "<p>Le stesse informazioni, riga per riga, sono nel campo <b>geo_note</b>.</p>"
        )

    def createInstance(self):
        return GeocodificaAnncsu()

    def initAlgorithm(self, config=None):
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.INPUT, "Tabella/layer degli indirizzi", [QgsProcessing.TypeVector]))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_VIA, "Campo via", parentLayerParameterName=self.INPUT))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_CIVICO, "Campo civico (puo' contenere anche l'esponente)",
            parentLayerParameterName=self.INPUT))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_COMUNE, "Campo comune", parentLayerParameterName=self.INPUT))
        self.addParameter(QgsProcessingParameterField(
            self.CAMPO_ISTAT, "Campo codice ISTAT comune (opzionale, risolve i comuni omonimi)",
            parentLayerParameterName=self.INPUT, optional=True))

        p = QgsProcessingParameterNumber(
            self.SOGLIA, "Somiglianza minima per nomi di via con refusi (0-1)",
            QgsProcessingParameterNumber.Double, 0.80, minValue=0.5, maxValue=1.0)
        self.addParameter(p)
        self.addParameter(QgsProcessingParameterNumber(
            self.TOLLERANZA, "Massima differenza di numero civico accettata",
            QgsProcessingParameterNumber.Integer, 10, minValue=0))
        self.addParameter(QgsProcessingParameterNumber(
            self.SPOSTAMENTO, "Spostamento dei punti CIVICO_VICINO / INIZIO_VIA / FINE_VIA / "
            "SOLO_VIA dal civico usato (metri, 0 = nessuno)",
            QgsProcessingParameterNumber.Double, 5.0, minValue=0.0, maxValue=100.0))
        self.addParameter(QgsProcessingParameterBoolean(
            self.FALLBACK_VIA, "Se il civico manca, posiziona al centro della via", True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.FALLBACK_COMUNE, "Se la via manca, posiziona al centro del comune", False))
        self.addParameter(QgsProcessingParameterCrs(
            self.CRS, "Sistema di riferimento dell'output", "EPSG:4326"))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.OUTPUT, "Indirizzi geocodificati", QgsProcessing.TypeVectorPoint))
        self.addParameter(QgsProcessingParameterFeatureSink(
            self.NON_TROVATI, "Indirizzi non trovati o da rivedere", QgsProcessing.TypeVector,
            optional=True, createByDefault=True))

    def processAlgorithm(self, parameters, context, feedback):
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException("Layer di input non valido")
        f_via = self.parameterAsString(parameters, self.CAMPO_VIA, context)
        f_civ = self.parameterAsString(parameters, self.CAMPO_CIVICO, context)
        f_com = self.parameterAsString(parameters, self.CAMPO_COMUNE, context)
        f_ist = self.parameterAsString(parameters, self.CAMPO_ISTAT, context)
        db_path, cercati = percorso_db()
        if db_path is None:
            raise QgsProcessingException(
                f"Database dei civici non trovato. Deve stare nella cartella "
                f"'{CARTELLA_DATI}' accanto allo script. Percorsi cercati:\n"
                + "\n".join(cercati))
        soglia = self.parameterAsDouble(parameters, self.SOGLIA, context)
        toll = self.parameterAsInt(parameters, self.TOLLERANZA, context)
        spost = self.parameterAsDouble(parameters, self.SPOSTAMENTO, context)
        fb_via = self.parameterAsBool(parameters, self.FALLBACK_VIA, context)
        fb_com = self.parameterAsBool(parameters, self.FALLBACK_COMUNE, context)
        crs_out = self.parameterAsCrs(parameters, self.CRS, context)

        # campi in uscita: originali + geo_* (rinomina in caso di conflitto)
        fields = QgsFields(source.fields())
        for nome, tipo, lung in CAMPI_GEO:
            n = nome
            # se il layer ha gia' un campo con quel nome si aggiunge '_' davanti
            # finche' il nome non e' libero (geo_via -> _geo_via)
            while fields.indexOf(n) >= 0:
                n = "_" + n
            fields.append(QgsField(n, tipo, len=lung))
        n_orig = source.fields().count()

        sink, dest = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                          QgsWkbTypes.MultiPoint, crs_out)
        if sink is None:
            raise QgsProcessingException("Impossibile creare l'output")
        sink_nt, dest_nt = self.parameterAsSink(parameters, self.NON_TROVATI, context,
                                                fields, QgsWkbTypes.NoGeometry)

        feedback.pushInfo(f"Apro il database: {db_path}")
        try:
            db = DbCivici(db_path)
        except Exception as e:
            raise QgsProcessingException(f"Impossibile aprire il database: {e}")
        feedback.pushInfo(f"Comuni presenti nel database: {len(db.comuni)}")

        # le coordinate ANNCSU sono in WGS84: trasformazione solo se l'output e' in un altro SR
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        xform = None
        if crs_out.isValid() and crs_out != wgs84:
            xform = QgsCoordinateTransform(wgs84, crs_out, context.transformContext())

        # ordina per comune: ogni comune viene caricato dal DB una volta sola
        feats = sorted(source.getFeatures(),
                       key=lambda f: normalizza_comune(f[f_com]) if f_com else "")
        totale = len(feats) or 1
        conteggio = defaultdict(int)
        errori_scrittura = 0
        ultimo_comune = None
        # esito della ricerca del comune, per l'avviso a fine elaborazione:
        # nome come scritto nel layer -> numero di righe
        comuni_assenti = defaultdict(int)      # non presenti nella banca dati ANNCSU
        comuni_ambigui = {}                    # nome -> [nota, righe]
        comuni_corretti = {}                   # nome -> [nome ANNCSU usato, righe]
        righe_senza_comune = 0
        # vie non trovate in un comune esistente: (comune, via cercata) -> [simili, righe]
        vie_non_trovate = {}

        try:
            for i, f in enumerate(feats):
                if feedback.isCanceled():
                    break
                comune_k = normalizza_comune(f[f_com])
                # i record sono ordinati per comune: quando il comune cambia, quello
                # precedente non servira' piu'
                if comune_k != ultimo_comune:
                    # libera la memoria del comune precedente
                    db.cache.clear()
                    ultimo_comune = comune_k
                    feedback.setProgressText(f"Comune: {f[f_com]}")

                r = geocodifica(db, f[f_via], f[f_civ], f[f_com],
                                f[f_ist] if f_ist else None, soglia, toll, fb_via, fb_com,
                                spost)
                conteggio[r["stato"]] += 1

                # esito del comune (gia' calcolato da geocodifica: qui viene letto
                # dalla cache o da un confronto esatto, quindi non rallenta)
                nome_in = str(f[f_com]).strip() if f[f_com] is not None else ""
                nome_db, nota_com = db.risolvi_comune(f[f_com])
                if not comune_k:
                    righe_senza_comune += 1
                elif nome_db is None and "refuso ambiguo" in nota_com:
                    comuni_ambigui.setdefault(nome_in, [nota_com, 0])[1] += 1
                elif nome_db is None:
                    comuni_assenti[nome_in] += 1
                elif nota_com:
                    comuni_corretti.setdefault(nome_in, [nome_db, 0])[1] += 1
                # via non trovata: gli odonimi simili vanno salvati ora, perche' i dati
                # del comune vengono liberati quando si passa al comune successivo
                if r["via_non_trovata"]:
                    chiave = (r["comune"] or nome_db or nome_in, r["via_non_trovata"])
                    vie_non_trovate.setdefault(chiave, [r["vie_simili"], 0])[1] += 1

                # record in uscita: attributi originali + campi geo_* nello stesso
                # ordine di CAMPI_GEO (le note sono tagliate a 254 caratteri)
                out = QgsFeature(fields)
                attrs = list(f.attributes())[:n_orig]
                attrs += [r["stato"], r["punti"], r["via"], r["civico"], r["esp"],
                          r["comune"], r["istat"], r["id_via"], r["id_acc"],
                          r["lon"], r["lat"], "SI" if r["rivedere"] else "",
                          "; ".join(r["note"])[:254]]
                out.setAttributes(attrs)

                # geometria solo se e' stato trovato un punto; i non trovati restano
                # nell'output senza geometria
                if r["lon"] is not None:
                    pt = QgsPointXY(r["lon"], r["lat"])
                    if xform:
                        pt = xform.transform(pt)
                    # output MultiPoint: ogni indirizzo e' un multipunto con un solo punto
                    out.setGeometry(QgsGeometry.fromMultiPointXY([pt]))
                # tabella di controllo: non trovati + solo comune + da rivedere
                if sink_nt is not None and (r["lon"] is None or r["rivedere"]
                                            or r["stato"] == "SOLO_COMUNE"):
                    # la tabella di controllo non ha geometria: copia senza il punto
                    f_nt = QgsFeature(out)
                    f_nt.clearGeometry()
                    if not sink_nt.addFeature(f_nt, QgsFeatureSink.FastInsert):
                        errori_scrittura += 1
                if r["rivedere"]:
                    conteggio["DA_RIVEDERE"] += 1
                if not sink.addFeature(out, QgsFeatureSink.FastInsert):
                    errori_scrittura += 1
                feedback.setProgress(100.0 * (i + 1) / totale)
        finally:
            db.chiudi()

        # riepilogo
        feedback.pushInfo("\n=== RIEPILOGO ===")
        # totali: righe elaborate (meno di quelle del layer se l'utente annulla),
        # trovate = con un punto (qualsiasi stato tranne NON_TROVATO)
        cercati = sum(conteggio[s] for s in PUNTI)
        non_trovati = conteggio["NON_TROVATO"]
        trovati = cercati - non_trovati
        base = cercati or 1
        feedback.pushInfo(f"{'Indirizzi cercati':<18} {cercati:>7}")
        feedback.pushInfo(f"{'Trovati':<18} {trovati:>7}  ({100.0 * trovati / base:5.1f}%)")
        feedback.pushInfo(f"{'Non trovati':<18} {non_trovati:>7}  "
                          f"({100.0 * non_trovati / base:5.1f}%)")
        feedback.pushInfo("\nDettaglio per esito:")
        for stato in list(PUNTI) + ["DA_RIVEDERE"]:
            if conteggio[stato]:
                pct = 100.0 * conteggio[stato] / base
                feedback.pushInfo(f"{stato:<18} {conteggio[stato]:>7}  ({pct:5.1f}%)")
        if errori_scrittura:
            feedback.reportError(f"{errori_scrittura} righe non sono state scritte "
                                 f"negli output (vedi il registro di Processing)")

        # avvisi sui comuni: evidenziati nel registro (pushWarning esiste da QGIS 3.16;
        # nelle versioni precedenti si usa reportError, che li mostra in rosso)
        avviso = getattr(feedback, "pushWarning", feedback.reportError)

        def righe(n):
            return f"{n} riga" if n == 1 else f"{n} righe"

        if comuni_assenti:
            n_com = len(comuni_assenti)
            avviso(f"\nCOMUNI NON PRESENTI NELLA BANCA DATI ANNCSU "
                   f"({n_com} {'comune' if n_com == 1 else 'comuni'}, "
                   f"{righe(sum(comuni_assenti.values()))} NON_TROVATO):")
            for nome, n in sorted(comuni_assenti.items()):
                # suggerimenti: fino a 5 comuni del DB con nome simile
                simili = db.nomi_simili(normalizza_comune(nome))
                proposta = f" - nomi simili: {', '.join(simili)}" if simili else ""
                avviso(f"  {nome}  ({righe(n)}){proposta}")
            avviso("  ANNCSU non contiene ancora i civici di tutti i comuni; se il nome "
                   "e' scritto male, correggilo nel layer di input.")
        if comuni_ambigui:
            avviso(f"\nCOMUNI NON RICONOSCIUTI, REFUSO AMBIGUO ({len(comuni_ambigui)}):")
            for nome, (nota, n) in sorted(comuni_ambigui.items()):
                avviso(f"  {nome}  ({righe(n)}): {nota}")
        if righe_senza_comune:
            avviso(f"\n{righe(righe_senza_comune)} con il campo Comune vuoto o nullo")
        if vie_non_trovate:
            n_vie = len(vie_non_trovate)
            avviso(f"\nVIE NON TROVATE ({n_vie} {'via' if n_vie == 1 else 'vie'}, "
                   f"{righe(sum(x[1] for x in vie_non_trovate.values()))}), "
                   f"con fino a 5 odonimi simili del comune:")
            for (comune, via), (simili, n) in sorted(vie_non_trovate.items()):
                proposta = ", ".join(simili) if simili else "nessun odonimo simile"
                avviso(f"  {comune} - {via}  ({righe(n)}) -> {proposta}")
            avviso("  Se la via cercata corrisponde a uno degli odonimi proposti, "
                   "correggila nel layer di input o abbassa la somiglianza minima.")
        if comuni_corretti:
            feedback.pushInfo(f"\nComuni con refuso corretti ({len(comuni_corretti)}), "
                              f"da verificare:")
            for nome, (nome_db, n) in sorted(comuni_corretti.items()):
                feedback.pushInfo(f"  {nome} -> {nome_db}  ({righe(n)})")

        risultati = {self.OUTPUT: dest}
        if sink_nt is not None:
            risultati[self.NON_TROVATI] = dest_nt
        return risultati
