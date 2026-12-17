# -*- coding: utf-8 -*-
# =====================================================================================
# selezionaviaPerNome
# Versione: v. 4.00
#
# Confronta due elenchi di nomi di strade e seleziona nello stradario le corrispondenze, anche se 
# ci sono errori di battitura o abbreviazioni. Aggiorna tre campi dello stradario con i nomi trovati e il punteggio della corrispondenza.
# Stampa un riepilogo con il numero di vie trovate, le corrispondenze da controllare (punteggio < 1)
# e le vie dell'elenco non trovate nello stradario.
# =====================================================================================

import re
import time
import unicodedata

from qgis.PyQt.QtCore import QMetaType, QVariant
from qgis.core import (
    NULL,
    QgsFeatureRequest,
    QgsField,
    QgsProject,
    QgsVectorDataProvider,
)

# =====================================================================================
# CONFIGURAZIONE
# =====================================================================================

# ---- Layer e campi ------------------------------------------------------------------
# Layer A: stradario in cui cercare e selezionare le strade
nLayerA = "tbl_spz_stradario"
# campo di A con il nome della strada
nomeColA = "name"
# Layer B: elenco delle strade da cercare (es. tabella Excel caricata in QGIS)
nLayerB = "CTS-mec_ass"
# campo di B con il nome della strada
nomeColB = "via"
# campi di A in cui scrivere i risultati; vengono creati se non esistono
# ATTENZIONE: vengono riscritti a ogni lancio
# nomi di B trovati, separati da virgola (testo)
nomeColVerifica = "ck_nome"
# nomi di B trovati con il punteggio: "Via R. Anna (0.90), Via Anna (0.85)" (testo)
nomeColRating = "rating"
# punteggio piu' basso tra le corrispondenze del tratto (numero): serve per filtrare
nomeColRatingMin = "rating_min"

# ---- Tolleranza agli errori di battitura (taratura) ---------------------------------
# La similarita' tra due parole e':
#
#     similarita' = 1 - errori / lunghezza della parola piu' lunga
#
# dove "errori" e' la distanza di Damerau-Levenshtein: quante correzioni di una lettera
# servono per passare da una parola all'altra (lettera sbagliata, mancante, in piu', o
# due lettere vicine scambiate). 
# 
# SIMILARITA_MINIMA: similarita' minima perche' due parole siano considerate lo stesso
# nome scritto male. Valore tra 0 e 1:
#     1.00  ricerca degli errori di battitura disattivata
#     0.90  1 errore da 10 lettere, 2 da 20 (molto prudente)
#     0.85  1 errore da  7 lettere, 2 da 14
#     0.80  1 errore da  5 lettere, 2 da 10, 3 da 15 (consigliato)
#     0.75  1 errore da  4 lettere, 2 da  8, 3 da 12 (molti falsi positivi)
# Le parole piu' corte di MIN_LETTERE restano comunque escluse: con MIN_LETTERE = 5 le
# parole di 4 lettere devono essere identiche anche con 0.75.
# Per tararla: lancia lo script con un valore basso (0.75) e guarda nel riepilogo
# l'elenco "CORRISPONDENZE DA CONTROLLARE", solo le righe con l'unico motivo
# [errore di battitura]: li' il punteggio e' la similarita' delle parole. Trova il falso
# positivo con il punteggio piu' ALTO e imposta la soglia appena sopra (si perdono anche
# le corrispondenze giuste con punteggio piu' basso).
SIMILARITA_MINIMA = 0.80

# MIN_LETTERE: le parole piu' corte di cosi' devono essere identiche (nessun errore
# ammesso). Le parole corte si confondono facilmente: ROSI/ROSSI, ORTI/ORTO.
MIN_LETTERE = 5

# STESSA_INIZIALE: se True due parole possono essere considerate un errore di battitura
# solo se iniziano con la stessa lettera. Riduce i falsi positivi (MORETTI/PORETTI).
STESSA_INIZIALE = True

# ESCLUDI_SOLO_ULTIMA_LETTERA: se True due parole che differiscono solo nell'ultima
# lettera NON sono un errore di battitura: in italiano sono quasi sempre nomi diversi
# (ROSSI/ROSSO, PAOLO/PAOLA, MARIO/MARIA, MARINI/MARINO).
ESCLUDI_SOLO_ULTIMA_LETTERA = True

# MAX_ERRORI_PAROLA: limite tecnico al numero di errori cercati in una parola, anche
# se la soglia ne permetterebbe di piu'. Alzarlo rallenta molto la ricerca.
MAX_ERRORI_PAROLA = 3

# ---- Punteggio delle corrispondenze --------------------------------------------------
# Ogni corrispondenza riceve un punteggio da 0 a 1, scritto nei campi rating e
# rating_min e stampato nel riepilogo. Si calcola in due passi:
#
#  a) PAROLE: vale la differenza PEGGIORE (il valore piu' basso):
#     1.00   stesse parole
#     PUNTEGGIO_ABBREVIAZIONE    una parola e' abbreviata (VIA R. ANNA / VIA RITA ANNA)
#     PUNTEGGIO_PAROLE_MANCANTI  il nome dell'elenco ha meno parole di quello dello
#                                stradario (VIA ANNA / VIA RITA ANNA)
#     similarita' della parola   errore di battitura (VIA LIQUERIZIA -> 0.90)
#  b) TIPO DI STRADA: se il tipo e' diverso o manca da una delle due parti (accettato
#     solo quando non esistono vie dello stesso tipo) il punteggio delle parole viene
#     MOLTIPLICATO per PUNTEGGIO_TIPO_DIVERSO.
#
# Esempi:  VIA F. FONTANNA / VIA FILIPPO FONTANA -> abbreviazione 0.90 e errore di
#          battitura 0.88 -> 0.88
#          VICO FONTANA / VIA FILIPPO FONTANA (nessun VICOLO FONTANA nello stradario)
#          -> parole mancanti 0.85 x tipo diverso 0.95 -> 0.81
# I valori servono solo a ordinare e a valutare le corrispondenze: non escludono nulla.
PUNTEGGIO_ABBREVIAZIONE = 0.90
PUNTEGGIO_PAROLE_MANCANTI = 0.85
PUNTEGGIO_TIPO_DIVERSO = 0.95

# ---- Testo tra parentesi -------------------------------------------------------------
# TOGLI_TESTO_TRA_PARENTESI: se True il testo tra parentesi tonde o quadre viene
# ignorato nel confronto, quindi "VIA V. RANALLI (CASE POPOLARI)" viene cercata come
# "VIA V. RANALLI". Nei campi ck_nome e rating resta scritto il nome originale completo.
# Se False le parole tra parentesi partecipano al confronto come le altre.
TOGLI_TESTO_TRA_PARENTESI = True

# ---- Liste modificabili --------------------------------------------------------------
# Parole eliminate prima del confronto (solo se parole intere): articoli, preposizioni,
# congiunzioni. "VIA DELLA LIQUIRIZIA" e "VIA LIQUIRIZIA" diventano uguali.
# Esclusi di proposito perche' ambigui:
#     I    e' anche il numero romano 1 (VIA UMBERTO I)
#     UNO  e' anche il numero 1
#     COL  e' anche un nome di luogo (VIA COL DI LANA diventerebbe uguale a VIA LANA)
PAROLE_DA_ELIMINARE = {
    'IL', 'LO', 'LA', 'L', 'GLI', 'LE', 'UN', 'UNA',
    'D', 'AL', 'DAI', 'DALLO', 'DELLO', 'NEGLI', 'COI',
    'DI', 'A', 'DA', 'IN', 'CON', 'SU', 'PER', 'TRA', 'FRA', 'DALLA', 'DAL', 'DALL',
    'DAGLI', 'DALLE', 'DEGLI', 'DELLA', 'DEI', 'DELLE', 'DEL', 'AI', 'ALLO', 'ALLA',
    'ALLE', 'AGLI', 'NEL', 'NELLO', 'NELLA', 'NEI', 'NELLE', 'SUL', 'SULLO', 'SULLA',
    'SUI', 'SUGLI', 'SULLE', 'NELL', 'SULL', 'ALL', 'DELL', 'E', 'ED',
}

# Tipi di strada riconosciuti come PRIMA parola del nome (se non e' l'unica).
# Formato:  'TIPO': ['abbreviazione', 'sinonimo', ...]
# Tutte le forme di una riga sono considerate lo STESSO tipo (P.ZZA = PIAZZA,
# VICO = VICOLO). Si scrivono senza punti.
# Aggiungi qui le abbreviazioni usate nei tuoi dati; per rendere due tipi equivalenti
# metti uno tra le forme dell'altro.
TIPI_STRADA = {
    'VIA': ['V'],
    'VIALE': ['VLE'],
    'VIALETTO': [],
    'PIAZZA': ['PZZA', 'PZA', 'P'],
    'PIAZZALE': ['PLE'],
    'PIAZZETTA': ['PTTA'],
    'PIAZZOLA': [],
    'CORSO': ['CSO'],
    'LARGO': ['LGO'],
    'VICOLO': ['VICO', 'VLO', 'VIC'],
    'VICOLETTO': [],
    'VIUZZA': [],
    'STRADA': ['STR', 'SDA'],
    'STRADELLA': [],
    'STRADONE': [],
    'CONTRADA': ['CDA'],
    'LOCALITA': ['LOC'],
    'FRAZIONE': ['FRAZ'],
    'BORGO': ['BGO'],
    'SALITA': [],
    'DISCESA': [],
    'RAMPA': [],
    'GALLERIA': [],
    'PASSAGGIO': [],
    'TRAVERSA': ['TRAV'],
    'CALLE': [],
    'ROTONDA': [],
    'CIRCONVALLAZIONE': [],
    'SOTTOPASSO': [],
    'CAVALCAVIA': [],
    'SCALINATA': [],
    'LUNGOMARE': [],
    'LUNGOLAGO': [],
    'VIOTTOLO': [],
}

# Forme di "santo" ricondotte a una sola parola: SAN = SANT' = SANTA = SANTO,
# SS = SANTI = SANTISSIMA. "S." resta un'abbreviazione: corrisponde a SAN come
# prefisso, cosi' "S. PERTINI" continua a corrispondere anche a "SANDRO PERTINI".
SANTI = {
    'SAN': 'SAN', 'SANT': 'SAN', 'SANTA': 'SAN', 'SANTO': 'SAN',
    'SANTI': 'SS', 'SANTE': 'SS', 'SS': 'SS', 'SS.': 'SS', 'SANTISSIMA': 'SS',
    'SANTISSIMO': 'SS', 'SANTISSIMI': 'SS', 'SANTISSIME': 'SS',
}

# =====================================================================================
# DA QUI IN POI NON MODIFICARE
# =====================================================================================

# ---- Tipi di strada -------------------------------------------------------------------
# forma senza punti -> tipo (PZZA -> PIAZZA, VICO -> VICOLO), costruito da TIPI_STRADA
TIPO_PER_FORMA = {}
for _tipo, _forme in TIPI_STRADA.items():
    for _forma in [_tipo] + list(_forme):
        TIPO_PER_FORMA[_forma.replace('.', '').upper()] = _tipo

# ---- Numeri romani e in lettere -------------------------------------------------------
# numero romano valido (I..MMMMCMXCIX); le sequenze non valide (IIII, IC) non passano
ROMANO = re.compile(r'^M{0,4}(CM|CD|D?C{0,3})(XC|XL|L?X{0,3})(IX|IV|V?I{0,3})$')
VALORI_ROMANI = {'I': 1, 'V': 5, 'X': 10, 'L': 50, 'C': 100, 'D': 500, 'M': 1000}

# un ordinale all'inizio del nome viene convertito solo se seguito da un mese
MESI = {'GENNAIO', 'FEBBRAIO', 'MARZO', 'APRILE', 'MAGGIO', 'GIUGNO', 'LUGLIO',
        'AGOSTO', 'SETTEMBRE', 'OTTOBRE', 'NOVEMBRE', 'DICEMBRE'}

_UNITA = ['', 'UNO', 'DUE', 'TRE', 'QUATTRO', 'CINQUE', 'SEI', 'SETTE', 'OTTO', 'NOVE',
          'DIECI', 'UNDICI', 'DODICI', 'TREDICI', 'QUATTORDICI', 'QUINDICI', 'SEDICI',
          'DICIASSETTE', 'DICIOTTO', 'DICIANNOVE']
_DECINE = ['', '', 'VENTI', 'TRENTA', 'QUARANTA', 'CINQUANTA', 'SESSANTA', 'SETTANTA',
           'OTTANTA', 'NOVANTA']
_ORDINALI = {'PRIMO': 1, 'SECONDO': 2, 'TERZO': 3, 'QUARTO': 4, 'QUINTO': 5, 'SESTO': 6,
             'SETTIMO': 7, 'OTTAVO': 8, 'NONO': 9, 'DECIMO': 10}


def _numeroInLettere(n):
    """Tutte le grafie italiane del numero n (1..9999), maiuscole e senza accenti.
    Esempi: 21 -> VENTUNO, 23 -> VENTITRE, 180 -> CENTOTTANTA e CENTOOTTANTA."""
    if n < 20:
        return [_UNITA[n]]
    if n < 100:
        d, u = divmod(n, 10)
        if u == 0:
            return [_DECINE[d]]
        # VENTI + UNO -> VENTUNO, VENTI + OTTO -> VENTOTTO
        decina = _DECINE[d][:-1] if u in (1, 8) else _DECINE[d]
        return [decina + _UNITA[u]]
    if n < 1000:
        c, r = divmod(n, 100)
        cento = 'CENTO' if c == 1 else _UNITA[c] + 'CENTO'
        if r == 0:
            return [cento]
        varianti = []
        for resto in _numeroInLettere(r):
            varianti.append(cento + resto)
            if resto.startswith('OTT'):          # CENTOTTANTA oltre a CENTOOTTANTA
                varianti.append(cento[:-1] + resto)
        return varianti
    m, r = divmod(n, 1000)
    migliaia = ['MILLE'] if m == 1 else [p + 'MILA' for p in _numeroInLettere(m)]
    if r == 0:
        return migliaia
    return [a + b for a in migliaia for b in _numeroInLettere(r)]


def _creaNumeriInLettere():
    """Costruisce una volta sola i dizionari parola -> numero:
    CARDINALI (VENTICINQUE -> 25) e ORDINALI (VENTITREESIMO -> 23)."""
    cardinali, ordinali = {}, dict(_ORDINALI)
    for n in range(1, 10000):
        for parola in _numeroInLettere(n):
            cardinali[parola] = n
            if n > 10:
                # ordinale: VENTITRE -> VENTITREESIMO, VENTISEI -> VENTISEIESIMO,
                # UNDICI -> UNDICESIMO
                radice = parola if parola.endswith(('TRE', 'SEI')) else parola[:-1]
                ordinali[radice + 'ESIMO'] = n
    return cardinali, ordinali


CARDINALI, ORDINALI = _creaNumeriInLettere()


def romanoToInt(numRomano):
    """Converte un numero romano valido in intero (XXIII -> 23)."""
    totale = 0
    for i, c in enumerate(numRomano):
        v = VALORI_ROMANI[c]
        if i + 1 < len(numRomano) and VALORI_ROMANI[numRomano[i + 1]] > v:
            totale -= v
        else:
            totale += v
    return totale


# ---- Normalizzazione ------------------------------------------------------------------
def togliParentesi(testo):
    """Toglie le parentesi tonde o quadre e il loro contenuto, anche annidate o non
    chiuse: "VIA V. RANALLI (CASE POPOLARI)" -> "VIA V. RANALLI";
    "VIA ROMA (LOC. X" -> "VIA ROMA". Se togliendole non resta nulla (il nome e' tutto
    tra parentesi) restituisce il testo originale, per non perdere il nome."""
    risultato = testo
    precedente = None
    while precedente != risultato:            # parentesi annidate: dall'interno
        precedente = risultato
        risultato = re.sub(r'\([^()]*\)|\[[^\[\]]*\]', ' ', risultato)
    risultato = re.sub(r'[(\[].*$', ' ', risultato)   # parentesi aperta e non chiusa
    risultato = re.sub(r'[)\]]', ' ', risultato)       # parentesi chiusa senza apertura
    return risultato if risultato.strip() else testo


def normalizeAddress(address):
    """Solo le parole di analizzaIndirizzo (frozenset), senza il tipo di strada."""
    return analizzaIndirizzo(address)[1]


def analizzaIndirizzo(address):
    """FUNZIONE CHIAVE. Scompone un nome di strada in (tipo, parole):
      - tipo: il tipo di strada della prima parola, nella forma piena di TIPI_STRADA
        (P.ZZA -> PIAZZA, VICO -> VICOLO); None se la prima parola non e' un tipo noto
        o se e' l'unica parola
      - parole: l'insieme (frozenset) delle parole significative, cosi' che grafie
        diverse dello stesso nome diventino uguali; None se non resta nessuna parola.

    Passaggi, nell'ordine:
      0. tolto il testo tra parentesi, se TOGLI_TESTO_TRA_PARENTESI
         (VIA V. RANALLI (CASE POPOLARI) -> VIA V. RANALLI)
      1. apostrofi tipografici -> spazio; 1º / 1° -> 1
      2. lettere accentate -> senza accento, tutto maiuscolo
      3. la prima parola, se e' un tipo di strada (TIPI_STRADA), diventa il tipo e
         viene tolta dalle parole
      4. apostrofi, parentesi, trattini, virgole... -> spazio
      5. S.TA / S.TO -> SAN, SS.MA -> SS; punto attaccato separato (G.ROSSI -> G. ROSSI)
      6. tolte le PAROLE_DA_ELIMINARE; forme di santo unificate (SANTI)
      7. numeri in lettere -> cifre (VENTICINQUE -> 25)
      8. ordinali -> cifre (SECONDO -> 2), solo se non sono la prima parola o se sono
         seguiti da un mese: PRIMO MAGGIO -> 1 MAGGIO, ma PRIMO LEVI resta com'e'
      9. numeri romani -> cifre (XXV -> 25, anche II. con il punto), solo se la parola
         intera e' un numero romano valido: LIVIA o CIVILE restano parole

    Esempi: "Via dell'Acqua" -> (VIA, {ACQUA});  "P.zza Vittorio Emanuele II" ->
    (PIAZZA, {VITTORIO, EMANUELE, 2});  "Vico S.ta Anna" -> (VICOLO, {SAN, ANNA});
    "Garibaldi" -> (None, {GARIBALDI})."""
    if not address:
        return None, None
    s = str(address)
    if TOGLI_TESTO_TRA_PARENTESI:
        s = togliParentesi(s)
    # apostrofi tipografici -> spazio e simboli di ordinale tolti (1º, 1°) prima della
    # conversione in ASCII, che altrimenti li cancellerebbe o trasformerebbe º in O
    s = re.sub(r"[’‘`´]", ' ', s)
    s = re.sub(r'(?<=\d)\s*[º°ª]', '', s)
    # lettere accentate -> lettere senza accenti, tutto maiuscolo
    s = unicodedata.normalize('NFKD', s).encode('ASCII', 'ignore').decode('ASCII').upper()
    parole = s.split()
    # la prima parola, se e' un tipo di strada e non e' l'unica, diventa il tipo
    tipo = None
    if len(parole) > 1 and parole[0].replace('.', '') in TIPO_PER_FORMA:
        tipo = TIPO_PER_FORMA[parole[0].replace('.', '')]
        parole = parole[1:]
    s = ' '.join(parole)
    # apostrofi, parentesi e separatori diventano spazi
    s = re.sub(r"[’'`´\"()\[\],;:/\\\-]", ' ', s)
    # abbreviazioni con il punto in mezzo: S.TA / S.TO -> SAN, SS.MA / SS.MO -> SS
    s = re.sub(r'\bS\.\s*(TA|TO)\b\.?', 'SAN ', s)
    s = re.sub(r'\bSS\.\s*(MA|MO|ME|MI)\b\.?', 'SS ', s)
    # un punto attaccato alla parola successiva la separa: G.GARIBALDI -> G. GARIBALDI
    s = re.sub(r'\.(?=\S)', '. ', s)
    parole = [SANTI.get(p, p) for p in s.split() if p not in PAROLE_DA_ELIMINARE]
    risultato = []
    for i, p in enumerate(parole):
        # numero in lettere: VENTICINQUE -> 25
        if p in CARDINALI:
            p = str(CARDINALI[p])
        # ordinale (PRIMO, SECONDO, VENTITREESIMO...): anche nome proprio (Primo Levi),
        # quindi convertito solo se seguito da un mese o se non e' la prima parola
        elif p in ORDINALI and (i > 0 or (i + 1 < len(parole) and parole[i + 1] in MESI)):
            p = str(ORDINALI[p])
        # numero romano solo se la parola intera e' un numero romano valido
        # (p non e' mai vuota: deriva da split())
        if ROMANO.match(p):
            p = str(romanoToInt(p))
        # numero romano seguito dal punto (EMANUELE II.): solo con 2 o piu' lettere,
        # perche' una lettera sola col punto e' un'iniziale (C. COLOMBO, V. VENETO)
        elif p.endswith('.') and len(p) > 2 and ROMANO.match(p[:-1]):
            p = str(romanoToInt(p[:-1]))
        risultato.append(p)
    return tipo, (frozenset(risultato) if risultato else None)


# ---- 1a passata: corrispondenze piene e abbreviazioni -----------------------------------
def abbreviazioneCompatibile(pa, pb):
    """Vero se una delle due parole e' un'abbreviazione puntata dell'altra, cioe' se
    almeno una contiene un punto e, tolti i punti, una e' l'inizio dell'altra.
    G. / GIUSEPPE -> vero;  GIUS. / GIUSEPPE -> vero;  A. / GIUSEPPE -> falso."""
    if '.' not in pa and '.' not in pb:
        return False
    a = pa.replace('.', '')
    b = pb.replace('.', '')
    if not a or not b:
        return False
    return a.startswith(b) or b.startswith(a)


def corrispondenzaAbbreviata(normA, normB):
    """Vero se ogni parola di B che non e' in A e' l'abbreviazione di una parola di A
    (o viceversa). Si usa solo tra nomi che hanno almeno una parola in comune."""
    diffB = normB - normA
    diffA = normA - normB
    return all(any(abbreviazioneCompatibile(pa, pb) for pa in diffA) for pb in diffB)


def trovaCorrispondenze(normA, indice):
    """FUNZIONE CHIAVE della 1a passata. Dato un nome normalizzato dello stradario,
    restituisce (piene, abbreviate): i nomi normalizzati di B che gli corrispondono.
      - piene: tutte le parole di B sono in A (le parole in piu' di A non contano)
      - abbreviate: le parole di B mancanti in A sono abbreviazioni di parole di A
    Vengono tenute tutte: VIA FILIPPO FONTANA riceve VIA FONTANA e VIA F. FONTANA.
    Il tipo di strada qui non conta: VICO FONTANA e' un candidato, ma scegliPerTipo lo
    tiene solo se non corrisponde a nessun VICOLO. 'indice' (parola -> nomi di B che la contengono) limita il
    confronto ai nomi di B con almeno una parola in comune."""
    candidati = set()
    for parola in normA:
        candidati |= indice.get(parola, set())
    piene = [nb for nb in candidati if nb <= normA]
    abbreviate = [nb for nb in candidati
                  if not nb <= normA and corrispondenzaAbbreviata(normA, nb)]
    return piene, abbreviate


def punteggioCorrispondenza(normA, normB, similiParola=None):
    """FUNZIONE CHIAVE del punteggio. Verifica che il nome B corrisponda al nome A e
    calcola il punteggio.
    Confronta solo le PAROLE: il tipo di strada e' gestito da scegliPerTipo.
    Restituisce (punteggio, usaRefusi, motivi) oppure None se B non corrisponde ad A.
      - usaRefusi: True se la corrispondenza richiede almeno un errore di battitura
      - motivi: insieme dei motivi per cui il punteggio e' sotto 1 ('abbreviazione',
        'errore di battitura', 'parole mancanti'), stampati nel riepilogo

    Ogni parola di B deve trovare in A, nell'ordine di preferenza:
      1. la stessa parola                                -> 1.00
      2. una parola simile (errore di battitura)         -> similarita' della parola
         solo se e' passato similiParola: {parola B: {parola A: similarita'}}
      3. una parola di cui e' l'abbreviazione o viceversa -> PUNTEGGIO_ABBREVIAZIONE
    Se poi restano parole di A non usate da nessuna parola di B
    -> PUNTEGGIO_PAROLE_MANCANTI.
    Il punteggio finale e' il piu' basso tra quelli incontrati."""
    punteggio = 1.0
    usaRefusi = False
    motivi = set()
    usateA = set()
    for pb in normB:
        if pb in normA:
            usateA.add(pb)
            continue
        simili_pb = similiParola.get(pb, {}) if similiParola else {}
        refusi = [(s, pa) for pa, s in simili_pb.items() if pa in normA]
        if refusi:
            s, pa = max(refusi)
            usateA.add(pa)
            punteggio = min(punteggio, s)
            usaRefusi = True
            motivi.add('errore di battitura')
            continue
        abbreviate = [pa for pa in normA if abbreviazioneCompatibile(pa, pb)]
        if abbreviate:
            usateA.update(abbreviate)
            punteggio = min(punteggio, PUNTEGGIO_ABBREVIAZIONE)
            motivi.add('abbreviazione')
            continue
        return None          # parola di B senza corrispondenza in A
    if normA - usateA:
        punteggio = min(punteggio, PUNTEGGIO_PAROLE_MANCANTI)
        motivi.add('parole mancanti')
    return punteggio, usaRefusi, motivi


def scegliPerTipo(candidati):
    """FUNZIONE CHIAVE del controllo sul tipo di strada.
    candidati: {chiaveB: [(chiaveA, punteggio, motivi), ...]}, dove una chiave e'
    (tipo, parole) come restituito da analizzaIndirizzo.
    Per ogni nome di B:
      - se tra i candidati ci sono vie dello STESSO tipo (o senza tipo in entrambi i
        nomi) tiene solo quelle, con il loro punteggio
      - altrimenti tiene tutti i candidati, con il punteggio moltiplicato per
        PUNTEGGIO_TIPO_DIVERSO e il motivo 'tipo diverso' o 'tipo mancante'
    Esempio: VIA ROMA con nello stradario VIA ROMA e PIAZZA ROMA -> solo VIA ROMA;
    VIA GARIBALDI con nello stradario solo PIAZZA GARIBALDI -> PIAZZA GARIBALDI (0.95).
    Restituisce {chiaveB: [(chiaveA, punteggio, motivi), ...]} con le scelte."""
    scelti = {}
    for chiaveB, lista in candidati.items():
        stessoTipo = [c for c in lista if c[0][0] == chiaveB[0]]
        if stessoTipo:
            scelti[chiaveB] = stessoTipo
        else:
            scelti[chiaveB] = [
                (chiaveA, punteggio * PUNTEGGIO_TIPO_DIVERSO,
                 motivi | {'tipo mancante' if chiaveA[0] is None or chiaveB[0] is None
                           else 'tipo diverso'})
                for chiaveA, punteggio, motivi in lista]
    return scelti


def valoriRisultato(punteggiPerNome):
    """Valori dei tre campi di un tratto a partire da {nome di B: punteggio}, con i nomi
    ordinati dal punteggio piu' alto:
        ck_nome     "Via R. Anna, Via Anna"
        rating      "Via R. Anna (0.90), Via Anna (0.85)"
        rating_min  0.85"""
    ordinati = sorted(punteggiPerNome.items(), key=lambda x: (-x[1], x[0]))
    ckNome = ', '.join(nome for nome, p in ordinati)
    rating = ', '.join('%s (%.2f)' % (nome, p) for nome, p in ordinati)
    return ckNome, rating, round(min(punteggiPerNome.values()), 2)


# ---- 2a passata: errori di battitura -----------------------------------------------------
def distanza(a, b, limite):
    """Distanza di Damerau-Levenshtein tra due parole: numero minimo di correzioni di una
    lettera (sbagliata, mancante, in piu', due lettere vicine scambiate) per passare da
    a a b. Per velocita' si ferma appena supera 'limite' e restituisce limite + 1."""
    if abs(len(a) - len(b)) > limite:
        return limite + 1
    prec2 = None
    prec = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        corr = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            costo = 0 if a[i - 1] == b[j - 1] else 1
            corr[j] = min(prec[j] + 1, corr[j - 1] + 1, prec[j - 1] + costo)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                corr[j] = min(corr[j], prec2[j - 2] + 1)
        if min(corr) > limite:
            return limite + 1
        prec2, prec = prec, corr
    return prec[-1]


def erroriAmmessi(lunghezza):
    """Numero massimo di errori ammessi tra due parole, data la lunghezza della piu'
    lunga: il massimo che mantiene la similarita' >= SIMILARITA_MINIMA, entro
    MAX_ERRORI_PAROLA. Con 0.80: 5-9 lettere -> 1, 10-14 -> 2, 15 e oltre -> 3."""
    return min(MAX_ERRORI_PAROLA, int((1 - SIMILARITA_MINIMA) * lunghezza + 1e-9))


def cancellazioniDaIndicizzare(lunghezza):
    """Quante lettere togliere al massimo da una parola lunga 'lunghezza' per costruire
    l'indice di ricerca veloce (vedi trovaRefusi). Deve coprire il caso peggiore, in cui
    l'altra parola e' piu' lunga di quanti sono gli errori: con e errori la parola piu'
    lunga misura al massimo lunghezza + e, quindi e <= (1 - S) * lunghezza / S."""
    return min(MAX_ERRORI_PAROLA,
               int((1 - SIMILARITA_MINIMA) * lunghezza / SIMILARITA_MINIMA + 1e-9))


def refusoPossibile(parola):
    """Vero se la parola puo' contenere un errore di battitura: solo lettere (mai numeri
    o iniziali puntate) e almeno MIN_LETTERE lettere."""
    return parola.isalpha() and len(parola) >= MIN_LETTERE


def similaritaRefuso(a, b):
    """FUNZIONE CHIAVE della 2a passata. Restituisce la similarita' (0..1) se a e b
    possono essere la stessa parola scritta con un errore di battitura, altrimenti None.

        similarita' = 1 - errori / lunghezza della parola piu' lunga

    Condizioni, tutte necessarie (vedi i parametri in CONFIGURAZIONE):
      - parole diverse, entrambe di sole lettere e lunghe almeno MIN_LETTERE
      - stessa iniziale, se STESSA_INIZIALE
      - non differiscono solo nell'ultima lettera, se ESCLUDI_SOLO_ULTIMA_LETTERA
      - similarita' >= SIMILARITA_MINIMA
      - non piu' di MAX_ERRORI_PAROLA errori"""
    if a == b or not refusoPossibile(a) or not refusoPossibile(b):
        return None
    if STESSA_INIZIALE and a[0] != b[0]:
        return None
    if ESCLUDI_SOLO_ULTIMA_LETTERA and len(a) == len(b) and a[:-1] == b[:-1]:
        return None
    lunghezza = max(len(a), len(b))
    limite = erroriAmmessi(lunghezza)
    if limite == 0:
        return None
    errori = distanza(a, b, limite)
    if errori > limite:
        return None
    return 1 - errori / lunghezza


def _cancellazioni(parola, n):
    """La parola e tutte le sue varianti con fino a n lettere tolte.
    Due parole con al massimo n errori hanno sempre almeno una variante in comune:
    e' cio' che permette di trovare le parole simili senza confrontarle tutte."""
    varianti = {parola}
    livello = {parola}
    for _ in range(n):
        livello = {v[:i] + v[i + 1:] for v in livello for i in range(len(v))}
        varianti |= livello
    return varianti


def trovaRefusi(normBDaCercare, normAs):
    """FUNZIONE CHIAVE della 2a passata. Per i nomi di B non trovati nella 1a passata
    cerca i nomi dello stradario uguali a meno di errori di battitura.
    Restituisce {normA: [(normB, punteggio, motivi), ...]}. Confronta solo le parole:
    il tipo di strada viene valutato dopo, da scegliPerTipo.

    Un nome di B corrisponde a un nome di A se ogni parola di B:
      - e' presente in A, oppure
      - e' simile a una parola di A (similaritaRefuso), oppure
      - e' un'abbreviazione di una parola di A,
    e almeno una parola e' simile (altrimenti sarebbe stato trovato nella 1a passata).
    Il punteggio del nome e' calcolato da punteggioCorrispondenza.

    Per velocita' non confronta ogni parola con ogni altra: indicizza le varianti per
    cancellazione delle parole di B (_cancellazioni) e confronta con distanza() solo le
    parole di A che hanno una variante in comune."""
    # indice: variante per cancellazione -> parole di B da cui deriva
    indiceVarianti = {}
    for nb in normBDaCercare:
        for pb in nb:
            if refusoPossibile(pb):
                for v in _cancellazioni(pb, cancellazioniDaIndicizzare(len(pb))):
                    indiceVarianti.setdefault(v, set()).add(pb)
    # parola di A -> nomi di A che la contengono
    indiceA = {}
    for na in normAs:
        for pa in na:
            indiceA.setdefault(pa, set()).add(na)
    # parola di B -> {parola di A simile: similarita'}
    similiA = {}
    for pa in indiceA:
        if not refusoPossibile(pa):
            continue
        for v in _cancellazioni(pa, cancellazioniDaIndicizzare(len(pa))):
            for pb in indiceVarianti.get(v, ()):
                punteggio = similaritaRefuso(pa, pb)
                if punteggio is not None:
                    similiA.setdefault(pb, {})[pa] = punteggio
    # confronto dei nomi interi
    risultato = {}
    for nb in normBDaCercare:
        candidati = set()
        for pb in nb:
            candidati |= indiceA.get(pb, set())
            for pa in similiA.get(pb, {}):
                candidati |= indiceA[pa]
        for na in candidati:
            esito = punteggioCorrispondenza(na, nb, similiA)
            # tenuto solo se usa almeno un errore di battitura: gli altri casi sono
            # gia' stati valutati nella 1a passata
            if esito and esito[1]:
                risultato.setdefault(na, []).append((nb, esito[0], esito[2]))
    return risultato

# ---- QGIS -----------------------------------------------------------------------------
def creaCampo(nome, numerico=False, lunghezza=0, precisione=0):
    """Campo di testo o numerico (decimale), compatibile con QGIS prima e dopo la 3.38.
    lunghezza 0 = senza limite (dove il formato lo permette)."""
    try:
        tipo = QMetaType.Type.Double if numerico else QMetaType.Type.QString
    except AttributeError:
        tipo = None
    if tipo is not None:
        try:
            return QgsField(nome, tipo, '', lunghezza, precisione)
        except TypeError:
            pass
    return QgsField(nome, QVariant.Double if numerico else QVariant.String, '',
                    lunghezza, precisione)


def trovaLayer(nome):
    """Layer del progetto con quel nome (il primo, se ce ne sono piu' d'uno)."""
    layers = QgsProject.instance().mapLayersByName(nome)
    if not layers:
        print('ERRORE - Layer non trovato: ' + nome)
        return None
    if len(layers) > 1:
        print('ATTENZIONE - Piu\' layer chiamati "' + nome + '": uso il primo')
    return layers[0]


def controllaParametri():
    """Verifica i parametri di taratura prima di iniziare."""
    errori = []
    if not 0 < SIMILARITA_MINIMA <= 1:
        errori.append('SIMILARITA_MINIMA deve essere tra 0 (escluso) e 1')
    if MIN_LETTERE < 1:
        errori.append('MIN_LETTERE deve essere almeno 1')
    for nome, valore in (('PUNTEGGIO_ABBREVIAZIONE', PUNTEGGIO_ABBREVIAZIONE),
                         ('PUNTEGGIO_PAROLE_MANCANTI', PUNTEGGIO_PAROLE_MANCANTI),
                         ('PUNTEGGIO_TIPO_DIVERSO', PUNTEGGIO_TIPO_DIVERSO)):
        if not 0 <= valore <= 1:
            errori.append(nome + ' deve essere tra 0 e 1')
    if MAX_ERRORI_PAROLA < 1:
        errori.append('MAX_ERRORI_PAROLA deve essere almeno 1')
    if len({nomeColVerifica, nomeColRating, nomeColRatingMin}) < 3:
        errori.append('nomeColVerifica, nomeColRating e nomeColRatingMin devono essere diversi')
    for e in errori:
        print('ERRORE - ' + e)
    return not errori


def main():
    """Esegue tutto: lettura dei layer, 1a e 2a passata con il controllo sul tipo di
    strada, scrittura di ck_nome / rating / rating_min, selezione e riepilogo."""
    t0 = time.time()
    if not controllaParametri():
        return
    layerA = trovaLayer(nLayerA)
    layerB = trovaLayer(nLayerB)
    if not layerA or not layerB:
        return
    idxA = layerA.fields().indexFromName(nomeColA)
    idxB = layerB.fields().indexFromName(nomeColB)
    if idxA == -1 or idxB == -1:
        print('ERRORE - Controlla i nomi delle colonne: "' + nomeColA + '" in ' + nLayerA +
              ', "' + nomeColB + '" in ' + nLayerB)
        return
    if SIMILARITA_MINIMA < 1:
        print('Errori di battitura: similarita\' minima %.2f, parole da %d lettere%s%s'
              % (SIMILARITA_MINIMA, MIN_LETTERE,
                 ', stessa iniziale' if STESSA_INIZIALE else '',
                 ', esclusa solo ultima lettera' if ESCLUDI_SOLO_ULTIMA_LETTERA else ''))
    else:
        print('Errori di battitura: ricerca disattivata (SIMILARITA_MINIMA = 1)')
    print('Punteggi: abbreviazione %.2f, parole mancanti %.2f, tipo diverso x%.2f'
          % (PUNTEGGIO_ABBREVIAZIONE, PUNTEGGIO_PAROLE_MANCANTI, PUNTEGGIO_TIPO_DIVERSO))

    # Una "chiave" e' la coppia (tipo, parole) restituita da analizzaIndirizzo: nomi con
    # la stessa chiave sono uguali ai fini del confronto e vengono valutati una volta sola.

    # ---- elenco B: valori distinti, analizzati una sola volta
    nomiB = set()
    for fb in layerB.getFeatures(QgsFeatureRequest()
                                 .setFlags(QgsFeatureRequest.NoGeometry)
                                 .setSubsetOfAttributes([idxB])):
        v = fb[idxB]
        if v:
            nomiB.add(str(v).strip())
    perChiaveB = {}          # chiave -> nomi originali di B
    nonNormalizzabili = []
    for nome in nomiB:
        tipo, parole = analizzaIndirizzo(nome)
        if parole:
            perChiaveB.setdefault((tipo, parole), []).append(nome)
        else:
            nonNormalizzabili.append(nome)
    chiaviBPerParole = {}    # parole -> chiavi di B con quelle parole (tipi diversi)
    for chiave in perChiaveB:
        chiaviBPerParole.setdefault(chiave[1], []).append(chiave)
    indice = {}              # parola -> insiemi di parole di B che la contengono
    for nb in chiaviBPerParole:
        for parola in nb:
            indice.setdefault(parola, set()).add(nb)

    # ---- stradario: tratti raggruppati per nome, con i valori attuali dei tre campi
    campi = [nomeColVerifica, nomeColRating, nomeColRatingMin]
    idxCampi = [layerA.fields().indexFromName(c) for c in campi]
    attributi = [idxA] + [i for i in idxCampi if i != -1]
    fidsPerNome = {}         # nome originale -> id dei tratti { "Via Roma": [100, 101],"Via Milano": [102]}
    valoriAttuali = {}       # id tratto -> (ck_nome, rating, rating_min) attuali
    for fa in layerA.getFeatures(QgsFeatureRequest()
                                 .setFlags(QgsFeatureRequest.NoGeometry) #esclude campo geometria
                                 .setSubsetOfAttributes(attributi)): # legge solo i campi necessari
        fidsPerNome.setdefault(fa[idxA], []).append(fa.id()) 
        valoriAttuali[fa.id()] = tuple(fa[i] if i != -1 else None for i in idxCampi) # memorizza i valori attuali dei tre campi (None se il campo non esiste)
    perChiaveA = {}          # chiave -> nomi originali dello stradario
    for nomeA in fidsPerNome:
        tipo, parole = analizzaIndirizzo(nomeA)
        if parole:
            perChiaveA.setdefault((tipo, parole), []).append(nomeA)
    chiaviAPerParole = {}    # parole -> chiavi dello stradario con quelle parole
    for chiave in perChiaveA:
        chiaviAPerParole.setdefault(chiave[1], []).append(chiave)

    trovati = {}             # chiave A -> {chiave B: (punteggio, motivi)}
    chiaviBTrovate = set()

    def registra(candidati):
        """Applica il controllo sul tipo (scegliPerTipo) e registra le corrispondenze."""
        for chiaveB, scelte in scegliPerTipo(candidati).items():
            for chiaveA, punteggio, motivi in scelte:
                trovati.setdefault(chiaveA, {})[chiaveB] = (punteggio, motivi)
            chiaviBTrovate.add(chiaveB)

    # ---- 1a passata: corrispondenze piene e abbreviazioni, una volta per insieme di parole.
    # Confronto solo sulle parole; il tipo di strada e' valutato dopo, da registra()
    candidati = {}           # chiave B -> [(chiave A, punteggio, motivi)]
    for normA, chiaviA in chiaviAPerParole.items():
        piene, abbreviate = trovaCorrispondenze(normA, indice)
        for nb in piene + abbreviate:
            esito = punteggioCorrispondenza(normA, nb)
            if not esito:
                continue
            for chiaveB in chiaviBPerParole[nb]:
                candidati.setdefault(chiaveB, []).extend(
                    (chiaveA, esito[0], esito[2]) for chiaveA in chiaviA)
    registra(candidati)

    # ---- 2a passata: errori di battitura, solo per i nomi di B non ancora trovati.
    # Confronto solo sulle parole; il tipo di strada e' valutato dopo, da registra()
    if SIMILARITA_MINIMA < 1:
        daCercare = {chiave[1] for chiave in perChiaveB if chiave not in chiaviBTrovate}
        candidati = {}
        for normA, refusi in trovaRefusi(list(daCercare), chiaviAPerParole).items():
            for nb, punteggio, motivi in refusi:
                for chiaveB in chiaviBPerParole[nb]:
                    if chiaveB in chiaviBTrovate:
                        continue
                    candidati.setdefault(chiaveB, []).extend(
                        (chiaveA, punteggio, motivi) for chiaveA in chiaviAPerParole[normA])
        registra(candidati)

    # ---- valori dei tre campi e tratti da selezionare
    nuoviValori = {}         # id tratto -> (ck_nome, rating, rating_min)
    ids = []
    daControllare = []       # (punteggio, nome stradario, nome B, motivi) per il riepilogo
    for chiaveA, corrispondenze in trovati.items():
        punteggiPerNome = {}     # nome originale di B -> punteggio
        motiviPerNome = {}
        for chiaveB, (punteggio, motivi) in corrispondenze.items():
            for nomeB in perChiaveB[chiaveB]:
                punteggiPerNome[nomeB] = punteggio
                motiviPerNome[nomeB] = motivi
        valori = valoriRisultato(punteggiPerNome)
        for nomeA in perChiaveA[chiaveA]:
            for nomeB, punteggio in punteggiPerNome.items():
                if round(punteggio, 2) < 1:
                    daControllare.append((punteggio, nomeA, nomeB, motiviPerNome[nomeB]))
            for fid in fidsPerNome[nomeA]:
                nuoviValori[fid] = valori
                ids.append(fid)

    # ---- scrittura dei tre campi
    caps = layerA.dataProvider().capabilities()
    mancanti = [c for c, i in zip(campi, idxCampi) if i == -1]
    if not caps & QgsVectorDataProvider.ChangeAttributeValues:
        print('LAYER ' + nLayerA + ' NON EDITABILE: campi non aggiornati')
    elif mancanti and not caps & QgsVectorDataProvider.AddAttributes:
        print('IMPOSSIBILE AGGIUNGERE I CAMPI ' + ', '.join(mancanti) + ': campi non aggiornati')
    else:
        if mancanti:
            # shapefile: senza lunghezza esplicita un campo di testo sarebbe di 80 caratteri
            shapefile = layerA.dataProvider().storageType() == 'ESRI Shapefile'
            nuoviCampi = []
            for c in mancanti:
                if c == nomeColRatingMin:
                    nuoviCampi.append(creaCampo(c, numerico=True, lunghezza=5, precisione=2))
                else:
                    nuoviCampi.append(creaCampo(c, lunghezza=254 if shapefile else 0))
            layerA.dataProvider().addAttributes(nuoviCampi)
            layerA.updateFields()
            idxCampi = [layerA.fields().indexFromName(c) for c in campi]
        # i testi possono superare la lunghezza del campo (es. shapefile: max 254 caratteri)
        for posizione in (0, 1):
            lunghezza = layerA.fields()[idxCampi[posizione]].length()
            troppoLunghi = {v[posizione] for v in nuoviValori.values()
                            if lunghezza > 0 and len(v[posizione]) > lunghezza}
            if troppoLunghi:
                print('ATTENZIONE - ' + str(len(troppoLunghi)) + ' valori di ' + campi[posizione] +
                      ' superano la lunghezza del campo (' + str(lunghezza) +
                      ' caratteri) e saranno troncati. Esempio: ' + max(troppoLunghi, key=len))
        # riscrive i tre campi: valori nuovi per le vie trovate, vuoti per le altre;
        # si scrivono solo i tratti in cui almeno un valore cambia
        vuoti = (NULL, NULL, NULL)
        modifiche = {}
        for fids in fidsPerNome.values():
            for fid in fids:
                nuovi = nuoviValori.get(fid, vuoti)
                attuali = valoriAttuali.get(fid, (None, None, None))
                if any((n if n not in ('', None) else None) != (a if a not in ('', None) else None)
                       for n, a in zip(nuovi, attuali)):
                    modifiche[fid] = dict(zip(idxCampi, nuovi))
        if layerA.isEditable():
            # modifica in corso: scrivo nel buffer senza salvare le modifiche dell'utente
            for fid, attr in modifiche.items():
                for idx, valore in attr.items():
                    layerA.changeAttributeValue(fid, idx, valore)
            print('Il layer ' + nLayerA + ' era in modifica: campi aggiornati nel buffer, ' +
                  'ricordati di salvare')
        elif modifiche:
            layerA.dataProvider().changeAttributeValues(modifiche)
            layerA.reload()
        print('Tratti con ' + ', '.join(campi) + ' modificati: ' + str(len(modifiche)))

    layerA.selectByIds(ids)
    layerA.triggerRepaint()

    # ---- riepilogo
    chiaviNonTrovate = [c for c in perChiaveB if c not in chiaviBTrovate]
    nonTrovate = sorted(set(nonNormalizzabili) |
                        {n for c in chiaviNonTrovate for n in perChiaveB[c]})
    print('Vie distinte nell\'elenco: ' + str(len(nomiB)) +
          ' - trovate: ' + str(len(nomiB) - len(nonTrovate)))
    print('Tratti dello stradario selezionati: ' + str(len(ids)))
    if daControllare:
        # ordinate dal punteggio piu' basso: le corrispondenze meno sicure sono in cima
        print('\nCORRISPONDENZE DA CONTROLLARE (punteggio < 1): ' + str(len(daControllare)))
        print('  punteggio  stradario  <-  elenco  [motivo]')
        for punteggio, nomeA, nomeB, motivi in sorted(
                daControllare, key=lambda x: (x[0], str(x[1]), x[2])):
            print('  %.2f  %s  <-  %s  [%s]' % (punteggio, nomeA, nomeB, ', '.join(sorted(motivi))))
        print('  Per filtrare i tratti in QGIS:  "' + nomeColRatingMin + '" < 1  (o la soglia voluta)')
    print('\nTOTALE VIE NON TROVATE: ' + str(len(nonTrovate)))
    for nt in nonTrovate:
        print('  ' + nt)
    print('\nOPERAZIONE CONCLUSA in %.1f s' % (time.time() - t0))


main()
