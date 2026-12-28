# -*- coding: utf-8 -*-
"""
Normalizza Civici: normalizza il numero civico di un elenco di indirizzi.

- toglie dal civico scala, piano e interno ('14 i 02' -> civico 14, interno 2);
- scrive l'esponente sempre come civico/esponente ('71A' -> '71/A');
- se il civico manca lo cerca in fondo alla via ('VIA RAIALE, 110 BIS').

Il layer di input non viene modificato.

COM'E' FATTO
  1. lettura dei testi   leggi_civico (campo civico), leggi_via (civico in fondo alla via)
  2. regole per record   normalizza: sceglie tra civico e via, scrive note ed esito
  3. algoritmo QGIS      NormalizzaCivici: parametri, campi in uscita, raggruppamento

DOVE INTERVENIRE
  altra sigla per scala, piano o interno     _SIGLA e _SIGLA_APERTA (conta la prima lettera)
  sigla di tipo nuovo (es. 'pal')            anche _campo_sigla, il dizionario r di
                                             leggi_civico e l'elenco 'tolti' in normalizza
  nuovo esponente (es. SEXIES)               _ESPONENTE
  altro modo di scrivere un piano            _PIANI
  altro modo di scrivere "senza numero"      _SNC
  numero che non e' un civico (es. 'BOX 3')  _NUMERATO
  nuovo tipo di via (es. SALITA)             _SOLO_TIPO
  nuovo sovrano o papa                       _ORDINALI
  formato del civico (12/A)                  scrivi_civico
  altri casi da segnalare                    sospetti
  campo in uscita da aggiungere o togliere   CAMPI
  parametro del dialogo                      initAlgorithm + processAlgorithm
Dopo ogni modifica riprovare i casi elencati nel manuale tecnico, paragrafo 7.
"""
import re
import unicodedata

from qgis.PyQt.QtCore import QVariant
from qgis.core import (
    QgsFeature, QgsFeatureSink, QgsField, QgsFields, QgsProcessing,
    QgsProcessingAlgorithm, QgsProcessingException,
    QgsProcessingParameterBoolean, QgsProcessingParameterFeatureSink,
    QgsProcessingParameterFeatureSource, QgsProcessingParameterField,
    QgsProcessingParameterNumber)

# valori del campo c_civ_esito
OK, CORRETTO, SNC, VUOTO, VERIFICA = "OK", "CORRETTO", "SNC", "VUOTO", "DA_VERIFICARE"
# dal meno al piu' importante: raggruppando i record vale l'esito piu' importante
ORDINE_ESITI = [OK, SNC, VUOTO, CORRETTO, VERIFICA]


# ===========================================================================
# FUNZIONI SUI TESTI (senza QGIS)
# ===========================================================================
def testo(valore):
    """
    Valore di un campo -> testo con spazi compattati; NULL / None -> ''.

        testo(' Via   Roma ') -> 'Via Roma'
        testo(12.0) -> '12'
        testo(None) -> ''
    """
    if valore is None:
        return ""
    # campo numerico: 12.0 -> 12
    if isinstance(valore, float) and valore.is_integer():
        valore = int(valore)
    s = re.sub(r"\s+", " ", str(valore)).strip()
    return "" if s.upper() in ("NULL", "NONE") else s


def chiave(s):
    """
    Forma per i confronti: maiuscolo, senza accenti ne' punteggiatura.

        chiave("Localita' Colle") -> 'LOCALITA COLLE'
        chiave('Località Colle') -> 'LOCALITA COLLE'
        chiave('V.le Europa') -> 'V LE EUROPA'
    """
    # NFKD separa la lettera dal suo accento; poi gli accenti si scartano
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


# --- espressioni regolari per leggere il civico -------------------------------
# Simboli usati piu' spesso:
#   \s* spazi facoltativi     \d+ una o piu' cifre     [/\-]? una barra o un trattino, facoltativi
#   (?:...) gruppo che non si estrae      (...) gruppo che si estrae con m.group(1)
#   (?=...) deve seguire      (?!...) non deve seguire
# re.I = maiuscole e minuscole indifferenti.
# (?![A-Z0-9]) in fondo = la parola deve finire li': 'A' va bene, 'AB' no.
#
_NUMERO = re.compile(r"(\d+)")
# esponente: bis/ter... o una lettera sola, attaccata o dopo '/', '-' o spazio.
_ESPONENTE = re.compile(r"\s*[/\-]?\s*(?:ESP\.?\s*)?(BIS|TER|QUATER|QUINQUIES|[A-Z])(?![A-Z0-9])", re.I)
# secondo numero: '11/1', '12-14', '12 3', '12, 3'
_SECONDO = re.compile(r"\s*[/\-,\s]\s*(\d+)(?![A-Z0-9])", re.I)
# sigla con il suo valore: 's A', 'p TERR', 'i 02', 'INT2'
_SIGLA = re.compile(
    r"[\s,/\-]*(SCALA|SC|S|PIANO|P|INTERNO|INT|I)(?:\.\s*|\s+|(?=\d))([A-Z0-9]+)(?![A-Z0-9])",
    re.I)
# sigla con il punto ma senza valore in fondo al testo: '... p. 1 i.'
_SIGLA_APERTA = re.compile(r"[\s,/\-]*\b(SCALA|SC|S|PIANO|P|INTERNO|INT|I)\.\s*$", re.I)
# senza numero: 'snc', 's.n.c.', 'sn', '0SNC', 'senza numero'.
# E' un testo e non un re.compile perche' viene riusato dentro altre espressioni.
_SNC = r"0?\s*(?:S\.?\s?N\.?\s?C\.?|S\.?N\.?|SENZA\s+NUMERO)"
_INIZIO_SNC = re.compile(r"[\s/]*" + _SNC + r"(?![A-Z0-9])", re.I)
# cio' che puo' precedere il numero: 'n. 4', 'n° 4', 'num 4', 'civ. 4', 'n 4'
_PREFISSO_N = re.compile(r"^\s*/?\s*(?:N\s*[.°º]|NUM\.?|NR\.?|CIV\.?|N(?=\s*\d))\s*", re.I)

# modi diversi di scrivere lo stesso piano -> valore unico; gli altri restano come sono
_PIANI = {"T": "T", "TERR": "T", "TERRA": "T", "PT": "T",
          "I": "1", "PRIM": "1", "PRIMO": "1", "II": "2", "SEC": "2", "SECONDO": "2",
          "III": "3", "TERZO": "3"}


def _campo_sigla(sigla):
    """
    'INT' -> 'interno': conta solo la prima lettera della sigla. Una sigla nuova che
    inizia con S, P o I (es. 'PAL') va quindi controllata prima, per intero.

        _campo_sigla('sc') -> 'scala'
        _campo_sigla('p') -> 'piano'
    """
    return {"S": "scala", "P": "piano", "I": "interno"}[sigla[0].upper()]


def _valore_sigla(campo, v):
    """
    Uniforma il valore di una sigla.

        _valore_sigla('interno', '02') -> '2'
        _valore_sigla('interno', '0') -> ''
        _valore_sigla('piano', '0') -> 'T'
        _valore_sigla('piano', 'terr') -> 'T'
    """
    v = v.upper()
    if v.isdigit():
        v = str(int(v))
        # interno o scala 0 = assente (il piano 0 e' il piano terra)
        if v == "0":
            return "T" if campo == "piano" else ""
    return _PIANI.get(v, v) if campo == "piano" else v


def leggi_civico(s):
    """
    Scompone un civico: dizionario con num, esp, scala, piano, interno, snc,
    due_numeri, aperta (sigla rimasta senza valore), resto (testo non riconosciuto).

    Esempi (sono indicati solo i valori presenti):
        leggi_civico('71A') -> dict(num=71, esp='A')
        leggi_civico('14 i 02') -> dict(num=14, interno='2')
        leggi_civico('16 p TERR i 2') -> dict(num=16, piano='T', interno='2')
        leggi_civico('11/1') -> dict(num=11, esp='1', due_numeri=True)
        leggi_civico('snc') -> dict(snc=True)
        leggi_civico('12 i.') -> dict(num=12, aperta='interno')
        leggi_civico('134TRA') -> dict(num=134, resto='TRA')
    """
    r = dict(num=None, esp="", scala="", piano="", interno="", snc=False,
             due_numeri=False, aperta="", resto="")
    # pos (piu' avanti) = punto di s fino a cui il testo e' stato riconosciuto:
    # ogni passaggio riparte da li' e lo sposta in avanti
    # '\' vale come '/': '5\7' -> '5/7'
    s = _PREFISSO_N.sub("", s.replace("\\", "/").strip())
    if not s:
        return r
    # A. senza numero
    m = _INIZIO_SNC.match(s)
    if m:
        r["snc"] = True
        pos = m.end()
    else:
        # B. numero: le cifre iniziali ('0' diventa None = senza numero)
        s = s.lstrip("/ ") #elimina / e spazi iniziali: ' / 12' -> '12'
        # cerca il numero all'inizio e crea oggetto m
        m = _NUMERO.match(s) 
        if not m:
            # 'B2': nessun numero all'inizio, si prende il primo che si trova
            m = _NUMERO.search(s)
            r["resto"] = s
            if m:
                #m.group(1) = primo gruppo catturato, cioe' il numero trovato
                r["num"] = int(m.group(1)) or None 
            return r
        r["num"] = int(m.group(1)) or None
        r["snc"] = r["num"] is None
        pos = m.end()
        # C. esponente
        # '8 i C' e' una sigla con valore, non l'esponente I: si controlla prima.
        # Dopo una barra ('40/I') la lettera e' sempre un esponente.
        sigla = _SIGLA.match(s, pos)
        aperta = _SIGLA_APERTA.match(s, pos)
        barra = re.match(r"\s*/", s[pos:])
        if barra or not (sigla or aperta):
            m = _ESPONENTE.match(s, pos)
            if m:
                r["esp"] = m.group(1).upper()
                pos = m.end()
            else:
                # nessuna lettera: forse un secondo numero ('11/1', '12 3')
                m = _SECONDO.match(s, pos)
                if m:
                    r["esp"] = str(int(m.group(1)))
                    r["due_numeri"] = True
                    pos = m.end()
    # D. scala, piano e interno
    # sigle in qualunque ordine
    while True:
        m = _SIGLA.match(s, pos)
        if not m:
            break
        campo = _campo_sigla(m.group(1))
        r[campo] = _valore_sigla(campo, m.group(2))
        pos = m.end()
    m = _SIGLA_APERTA.match(s, pos)
    if m:
        r["aperta"] = _campo_sigla(m.group(1))
        pos = m.end()
    # E. quello che avanza non e' stato capito: normalizza() lo segnala
    r["resto"] = s[pos:].strip(" ,.;")
    return r


def scrivi_civico(num, esp):
    """
    Numero ed esponente -> civico da scrivere in uscita.

        scrivi_civico(12, 'A') -> '12/A'
        scrivi_civico(12, '') -> '12'
    """
    return f"{num}/{esp}" if esp else str(num)


# --- controlli sui valori sospetti ------------------------------------------
def sospetti(via, num):
    """
    Note sui valori riconosciuti ma poco plausibili (elenco vuoto = tutto a posto).

        sospetti('Via Roma', 12) -> []
        sospetti('Via Roma', 12345) -> ['civico 12345 troppo grande']
        sospetti('VIA LAGO 39 psnc', 18) -> ["nella via resta '39 PSNC'"]
        sospetti('Strada Statale 602', 602) -> ["il civico e' uguale al numero della strada"]
    """
    note = []
    k = chiave(via)
    if num and num > 9999:
        note.append(f"civico {num} troppo grande")
    # 'VIA LAGO DI CAMPOTOSTO 39 psnc', 'STRADA CARLETTINI 17 cor 1'
    # un numero seguito da una parola corta che non e' un mese:
    m = re.match(r"^(.+?) (\d+) ([A-Z]{2,5})(?: \d+)?$", k)
    if m and not _SOLO_TIPO.match(m.group(1)) and not re.fullmatch(_MESI, m.group(3)):
        note.append(f"nella via resta '{m.group(2)} {m.group(3)}'")
    # 'Strada Statale 602' + '602': ripetuto il numero della strada
    m = re.match(r"^(.*) (\d+)$", k)
    if m and num == int(m.group(2)) and _STRADA.search(m.group(1)):
        note.append("il civico e' uguale al numero della strada")
    return note


# --- numeri che fanno parte del nome della via ------------------------------
_MESI = (r"GENNAIO|FEBBRAIO|MARZO|APRILE|MAGGIO|GIUGNO|LUGLIO|AGOSTO|SETTEMBRE|"
         r"OTTOBRE|NOVEMBRE|DICEMBRE")
# il testo prima del numero FINISCE con una strada numerata ($ = fine): 'SP', 'S S'...
# Tutti questi confronti usano chiave(): maiuscolo, punti e apostrofi diventano spazi,
# quindi 'V.le' va scritto 'V LE' e 'C.da' va scritto 'C DA'.
_STRADA = re.compile(r"(?:^| )(?:S ?[SPCR]|STRADA (?:STATALE|PROVINCIALE|COMUNALE|REGIONALE))$")
# il testo prima del numero e' SOLO il tipo di via: in 'Contrada 5' il 5 e' il nome
_SOLO_TIPO = re.compile(
    r"^(?:VIA|VIALE|V LE|PIAZZA|P ZZA|PIAZZALE|CORSO|C SO|STRADA|CONTRADA|C DA|CDA|"
    r"LOCALITA|LOC|VICOLO|LARGO|BORGO|TRAVERSA|FRAZIONE)?$")
# il testo prima del numero FINISCE con una di queste parole: il numero non e' un civico
# 'map 3' = mappale; 'Ragazzi del 99' = anno di nascita
_NUMERATO = re.compile(r"(?:^| )(?:KM|TRAVERSA|TRAV|LOTTO|MAP|MAPPALE|RAGAZZI DEL)$")
# 'VIA DI SOTTO, 100 esp' con l'esponente nel campo civico
_VIA_ESP = re.compile(r"^(.*?\S)[\s,/\\]+(\d+)\s*ESP\.?$", re.I)
# sovrani e papi -> ordinale massimo
_ORDINALI = {"EMANUELE": 3, "UMBERTO": 2, "PAOLO": 6, "GIOVANNI": 23, "PIO": 12,
             "LEONE": 14, "GREGORIO": 16, "BENEDETTO": 16, "FEDERICO": 2, "CARLO": 5}


def numero_nel_nome(prefisso, n):
    """
    Il numero n dopo 'prefisso' fa parte del nome della via? Restituisce il motivo:
    'strada', 'anno', 'nome', 'sovrano' (possibile, non certo) oppure ''.

        numero_nel_nome('SP', 539) -> 'strada'
        numero_nel_nome('viale 7 giugno', 1981) -> 'anno'
        numero_nel_nome('Contrada', 5) -> 'nome'
        numero_nel_nome('via emanuele', 2) -> 'sovrano'
        numero_nel_nome('via emanuele', 40) -> ''
        numero_nel_nome('Via San Giovanni', 12) -> ''
        numero_nel_nome('Via Roma', 12) -> ''
    """
    k = chiave(prefisso)
    if _STRADA.search(k):
        return "strada"
    if 1800 <= n <= 2030:
        return "anno"
    if _SOLO_TIPO.match(k) or _NUMERATO.search(k):
        return "nome"
    # ultima parola = nome di sovrano e numero plausibile ('Emanuele 2' si', 'Emanuele 40' no);
    # 'San Giovanni 12' e' escluso: li' il 12 e' il civico
    parole = k.split()
    if (n and n <= _ORDINALI.get(parole[-1], 0)
            and not (len(parole) > 1 and parole[-2] in ("SAN", "S"))):
        return "sovrano"
    return ""


def leggi_via(via):
    """
    Separa la via dal civico in fondo: (via pulita, civico letto o None, note, dubbio).

    Esempi (del civico sono indicati solo i valori presenti):
        leggi_via('VIA RAIALE, 110 BIS') -> ('VIA RAIALE', dict(num=110, esp='BIS'), [], False)
        leggi_via('Piazza Roma n. 14') -> ('Piazza Roma', dict(num=14), [], False)
        leggi_via('Via Roma /SNC') -> ('Via Roma', dict(snc=True), [], False)
        leggi_via('Via 25 Aprile 3') -> ('Via 25 Aprile', dict(num=3), [], False)
        leggi_via('via emanuele 2 34') -> ('via emanuele 2', dict(num=34), [], False)
        leggi_via('SP 539') -> ('SP 539', None, [], False)
    """
    via = via.strip(" ,;")
    # '0' superfluo in fondo: 'Trieste 0'
    via = re.sub(r"\s+0$", "", via).strip(" ,;")
    if not chiave(via).strip("0 "):
        return "", None, [], False

    # 1. 'n. 14' oppure '/SNC' ('\SNC'): il punto di separazione e' certo
    for m in re.finditer(r"[\s,/\\]+(?=(?:N\s*[.°º]|NUM\.?|NR\.?|CIV\.?|N\s)\s*\d)", via, re.I):
        c = leggi_civico(via[m.end():])
        if not c["resto"]:
            return via[:m.start()].strip(" ,/\\"), c, [], c["due_numeri"]
    m = re.search(r"(?:^|[\s,/\\]+)(?=" + _SNC + r"(?![A-Z0-9]))", via, re.I)
    if m:
        c = leggi_civico(via[m.end():])
        if not c["resto"]:
            nome = via[:m.start()].strip(" ,/\\")
            return ("" if nome == "0" else nome), c, [], False

    # 2. numero in fondo: il primo da sinistra dopo il quale tutto e' riconosciuto
    for m in re.finditer(r"[\s,/\\]+(?=\d)", via):
        nome, coda = via[:m.start()].strip(" ,/\\"), via[m.end():]
        # la parte finale deve essere capita per intero, altrimenti si prova col numero dopo:
        # '25 Aprile 3' lascia 'Aprile', poi '3' va bene
        c = leggi_civico(coda)
        if c["resto"] or not nome:
            continue
        # il numero fa parte del nome della via?
        n = int(_NUMERO.match(coda).group(1))
        motivo = numero_nel_nome(nome, n)
        if c["due_numeri"]:
            # 'via emanuele 2 34': il primo numero e' del nome, il civico e' il secondo.
            # Con la barra ('via roma 12/3' o '12\3') i due numeri sono un civico solo.
            barra = re.match(r"\d+\s*[/\\\-]", coda)
            if not barra and motivo:
                resto = coda[_NUMERO.match(coda).end():].strip(" ,")
                return f"{nome} {n}", leggi_civico(resto), [], False
            return nome, c, [], True
        # un secondo numero con esponente o sigla ('SP 539 12 A') non arriva qui:
        # il primo lascia un resto e si passa al numero successivo
        if motivo == "strada":
            return via, None, [], False
        if motivo in ("anno", "nome"):
            nota = "anno" if motivo == "anno" else "numero"
            return via, None, [f"{n} in fondo alla via: probabile {nota} del nome"], True
        if motivo == "sovrano":
            return nome, c, [f"{n} puo' essere il civico o parte del nome"], True
        return nome, c, [], False
    return via, None, [], False


def normalizza(via_in, civico_in):
    """
    Regole complete per un record: dizionario con i valori dei campi in uscita.

    Esempi (sono indicati solo via_norm, civico, civ_esito):
        normalizza('Via Roma', '12') -> ('Via Roma', '12', OK)
        normalizza('Via Roma', '14 i 02') -> ('Via Roma', '14', CORRETTO)
        normalizza('VIA RAIALE, 110 BIS', None) -> ('VIA RAIALE', '110/BIS', CORRETTO)
        normalizza('Via Roma', 'snc') -> ('Via Roma', 'SNC', SNC)
        normalizza('Via Roma', None) -> ('Via Roma', None, VUOTO)
        normalizza('Via Roma 12', '15') -> ('Via Roma 12', '15', VERIFICA)
    """
    # via_txt, civ_txt = testi originali;  via = via pulita
    # dv = civico letto dalla via (None se non c'e');  c = civico scelto (all'inizio il campo)
    # dubbio = True porta a DA_VERIFICARE
    via_txt, civ_txt = testo(via_in), testo(civico_in)
    via, dv, note_via, dubbio_via = leggi_via(via_txt)
    c = leggi_civico(civ_txt)
    note, dubbio, fonte = [], False, "CIVICO"
    m_esp = _VIA_ESP.match(via_txt)

    # --- 1. da dove viene il civico: vale il PRIMO caso che si verifica, l'ordine conta ---
    if m_esp and re.fullmatch(r"\d+|[A-Z]|BIS|TER", civ_txt, re.I):
        # 'VIALE KENNEDY 103 esp' + '3' -> 103/3: il campo civico contiene l'esponente
        via, fonte = m_esp.group(1).strip(" ,/\\"), "VIA"
        c = leggi_civico(f"{m_esp.group(2)}/{civ_txt}")
        note.append(f"numero letto dalla via, esponente '{civ_txt}' dal campo civico")
    elif dv and dv["num"] and re.match(r"[A-Z]", civ_txt, re.I) and c["num"]:
        # 'STRADA COLLE RENAZZO 154' + 'B2': B2 non e' un civico
        c, fonte, dubbio = dv, "VIA", True
        note.append(f"civico letto dalla via; il campo civico conteneva '{civ_txt}'")
    elif dv and dv["aperta"] and civ_txt:
        # '/snc s. 1 p. 1 i.' + '2': il campo civico contiene il valore della sigla
        dv[dv["aperta"]] = _valore_sigla(dv["aperta"], civ_txt)
        note.append(f"il valore '{civ_txt}' del campo civico e' {dv['aperta']}")
        dv["aperta"] = ""
        c, fonte = dv, "VIA"
        dubbio = dubbio_via
    elif c["num"] is None and dv and (dv["num"] or not civ_txt):
        # civico mancante: si usa quello trovato nella via
        fonte = "VIA"
        dubbio = dubbio_via
        note += note_via
        if dv["num"]:
            note.append("civico letto dalla via")
            if civ_txt:
                note.append(f"il campo civico conteneva '{civ_txt}'")
                dubbio = True
        c = dv
    elif c["num"] is None:
        # nessun numero ne' nel civico ne' nella via
        dubbio = dubbio_via
        note += note_via
    elif dv and dv["num"]:
        # numero sia nel civico sia nella via
        if dv["num"] != c["num"] or (dv["esp"] and dv["esp"] != c["esp"]):
            n_via = scrivi_civico(dv["num"], dv["esp"])
            # il numero nella via puo' far parte del nome: la via resta com'e'
            via = re.sub(r"\s+0$", "", via_txt)
            if not note_via:
                note.append(f"la via contiene anche il numero {n_via}: usato il campo civico")
                dubbio = True
        elif note_via:
            # 'Via Emanuele 2' + '2': il numero puo' essere del nome, la via resta com'e'
            via = via_txt
            note += note_via
            dubbio = True

    # --- 2. controlli: ognuno aggiunge una nota e rende il record da verificare ---
    if c["due_numeri"]:
        note.append(f"due numeri: {c['esp']} puo' essere esponente o interno")
        dubbio = True
    if c["resto"]:
        note.append(f"testo non riconosciuto: '{c['resto']}'")
        dubbio = True
    if c["aperta"]:
        note.append(f"{c['aperta']} senza valore")
        dubbio = True
    strani = sospetti(via, c["num"])
    if strani:
        note += strani
        dubbio = True
    if not via:
        note.append("via mancante")
        dubbio = True

    # --- 3. valore finale ed esito (sostituito da DA_VERIFICARE se c'e' un dubbio) ---
    if c["num"]:
        civico = scrivi_civico(c["num"], c["esp"])
        esito = OK if (civico == civ_txt and via == via_txt) else CORRETTO
    elif c["snc"]:
        civico, esito = "SNC", SNC
        c["esp"] = ""
    else:
        civico, esito, fonte = None, VUOTO, None
    # --- 4. note informative: non rendono il record dubbio ---
    tolti = [f"{k} {c[k]}" for k in ("scala", "piano", "interno") if c[k]]
    if tolti:
        note.append("separati: " + ", ".join(tolti))
    if via != via_txt and via:
        note.append("via ripulita")
    # valori disponibili per i campi in uscita: quelli scritti nel layer sono in CAMPI
    return dict(via_norm=via or None, civico=civico, civ_num=c["num"],
                civ_esp=c["esp"] or None, scala=c["scala"] or None,
                piano=c["piano"] or None, interno=c["interno"] or None,
                civ_fonte=fonte, civ_esito=VERIFICA if dubbio else esito,
                civ_nota="; ".join(note)[:254] or None)


# ===========================================================================
# ALGORITMO PROCESSING
# ===========================================================================
# Campi aggiunti al layer: (nome, chiave del dizionario di normalizza(), tipo, lunghezza).
# Per aggiungerne uno basta una riga, es. ("c_interno", "interno", QVariant.String, 20):
# chiavi disponibili anche civ_num, civ_esp, scala, piano, interno, civ_fonte.
CAMPI = [
    ("c_via_norm", "via_norm", QVariant.String, 200),
    ("c_civico_norm", "civico", QVariant.String, 20),
    ("c_civ_esito", "civ_esito", QVariant.String, 15),
    ("c_civ_nota", "civ_nota", QVariant.String, 254),
]
# solo con il raggruppamento: quanti record sono stati uniti
CAMPO_CONTEGGIO = ("c_n_record", QVariant.Int, 0)


class NormalizzaCivici(QgsProcessingAlgorithm):
    # nomi interni dei parametri: usati da modelli e script, meglio non cambiarli
    INPUT = "INPUT"
    CAMPO_VIA = "CAMPO_VIA"
    CAMPO_CIVICO = "CAMPO_CIVICO"
    RAGGRUPPA = "RAGGRUPPA"
    CAMPI_GRUPPO = "CAMPI_GRUPPO"
    CAMPO_SOMMA = "CAMPO_SOMMA"
    VALORE_VUOTI = "VALORE_VUOTI"
    OUTPUT = "OUTPUT"

    # name = id dell'algoritmo (script:normalizza_civici): non cambiarlo, i modelli lo usano.
    # displayName e group sono i testi visibili; groupId deve essere uguale negli script
    # dello stesso gruppo (vedi geocodifica_anncsu.py).
    def name(self):
        return "normalizza_civici"

    def displayName(self):
        return "Normalizza Civici"

    def group(self):
        return "CIVICI"

    def groupId(self):
        return "civici"

    def createInstance(self):
        return NormalizzaCivici()

    # testo di aiuto a destra del dialogo (HTML): aggiornarlo insieme ai parametri
    def shortHelpString(self):
        return (
            "<p>Normalizza i numeri civici e li separa da scala, piano e interno. Se il "
            "civico manca, lo cerca in fondo alla via. Il layer di input non viene "
            "modificato.</p>"
            "<h3>Esempi</h3><ul>"
            "<li>14 i 02 → civico 14, interno 2</li>"
            "<li>71A, 71 a, 71/A → 71/A</li>"
            "<li>Via Raiale, 110 BIS → Via Raiale + 110/BIS</li>"
            "<li>Via Roma 12 3 → Via Roma + 12/3, DA_VERIFICARE</li>"
            "<li>Via Emanuele 2 34 → Via Emanuele 2 + 34</li></ul>"
            "<h3>Parametri</h3>"
            "<p><b>Campo via</b>: la via, oppure l'indirizzo completo.</p>"
            "<p><b>Campo civico</b> (facoltativo): se manca, tutti i civici vengono letti "
            "dalla via.</p>"
            "<p><b>Raggruppa</b>: dopo la normalizzazione unisce i record con lo stesso "
            "<b>c_via_norm</b> e <b>c_civico_norm</b> e scrive in <b>c_n_record</b> quanti ne ha uniti. Se si indica un campo "
            "numerico (es. ud) lo somma: ogni valore vuoto vale 1, "
            "modificabile (0 per superfici come mq). Si possono "
            "scegliere altri attributi (es. comune, tipo utenza): si uniscono solo i record "
            "che hanno uguali anche quelli. Gli attributi non scelti e la geometria sono "
            "quelli del primo record del gruppo.</p>"
            "<h3>Campi in uscita</h3>"
            "<p>I campi originali restano invariati. Si aggiungono:</p><ul>"
            "<li><b>c_via_norm</b>: la via senza civico</li>"
            "<li><b>c_civico_norm</b>: il civico normalizzato (12, 12/A, SNC)</li>"
            "<li><b>c_civ_esito</b>: OK, CORRETTO, SNC, VUOTO, DA_VERIFICARE</li>"
            "<li><b>c_civ_nota</b>: spiega le correzioni e riporta scala, piano e interno "
            "tolti dal civico</li>"
            "<li><b>c_n_record</b>: numero di record uniti (solo se si raggruppa)</li></ul>")

    # parametri del dialogo, nell'ordine in cui compaiono
    def initAlgorithm(self, config=None):
        campo = QgsProcessingParameterField
        self.addParameter(QgsProcessingParameterFeatureSource(
            self.INPUT, "Tabella/layer degli indirizzi", [QgsProcessing.TypeVector]))
        self.addParameter(campo(
            self.CAMPO_VIA, "Campo via (o indirizzo completo)",
            parentLayerParameterName=self.INPUT))
        self.addParameter(campo(
            self.CAMPO_CIVICO, "Campo civico (vuoto = leggi il civico dalla via)",
            parentLayerParameterName=self.INPUT, optional=True))
        self.addParameter(QgsProcessingParameterBoolean(
            self.RAGGRUPPA, "Raggruppa per via e civico normalizzati (c_via_norm, c_civico_norm)", False))
        self.addParameter(campo(
            self.CAMPI_GRUPPO, "Raggruppamento: altri attributi da distinguere (es. comune)",
            parentLayerParameterName=self.INPUT, allowMultiple=True, optional=True))
        self.addParameter(campo(
            self.CAMPO_SOMMA, "Raggruppamento: campo da sommare (facoltativo, es. ud)",
            parentLayerParameterName=self.INPUT, type=campo.Numeric, optional=True))
        self.addParameter(QgsProcessingParameterNumber(
            self.VALORE_VUOTI, "Raggruppamento: quanto vale un record con il campo da sommare "
            "vuoto (1 per ud, 0 per superfici)",
            QgsProcessingParameterNumber.Integer, 1, minValue=0))
        self.addParameter(QgsProcessingParameterFeatureSink(self.OUTPUT, "Civici estratti"))

    def processAlgorithm(self, parameters, context, feedback):
        # --- 1. parametri ---
        source = self.parameterAsSource(parameters, self.INPUT, context)
        if source is None:
            raise QgsProcessingException("Layer di input non valido")
        f_via = self.parameterAsString(parameters, self.CAMPO_VIA, context)
        f_civ = self.parameterAsString(parameters, self.CAMPO_CIVICO, context)
        f_gruppo = self.parameterAsFields(parameters, self.CAMPI_GRUPPO, context)
        f_som = self.parameterAsString(parameters, self.CAMPO_SOMMA, context)
        val_vuoti = self.parameterAsInt(parameters, self.VALORE_VUOTI, context)
        raggruppa = self.parameterAsBool(parameters, self.RAGGRUPPA, context)
        if raggruppa and f_som and f_som in f_gruppo:
            raise QgsProcessingException(
                f"Il campo '{f_som}' non puo' essere sia da sommare sia di raggruppamento")

        # --- 2. campi in uscita: originali invariati + quelli nuovi ---
        originali = source.fields()
        fields = QgsFields(originali)
        nuovi = [(nome, tipo, lung) for nome, _, tipo, lung in CAMPI]
        if raggruppa:
            nuovi.append(CAMPO_CONTEGGIO)
        for nome, tipo, lung in nuovi:
            # nome gia' presente nel layer: si aggiunge '_' davanti
            while fields.lookupField(nome) >= 0:
                nome = "_" + nome
            fields.append(QgsField(nome, tipo, len=lung))

        sink, dest = self.parameterAsSink(parameters, self.OUTPUT, context, fields,
                                          source.wkbType(), source.sourceCrs())
        if sink is None:
            raise QgsProcessingException("Impossibile creare l'output")

        def scrivi(feat):
            if not sink.addFeature(feat, QgsFeatureSink.FastInsert):
                raise QgsProcessingException(f"Record non scritto: {sink.lastError()}")

        # --- 3. normalizzazione, un record alla volta ---
        # gruppi: chiave -> [(record originale, risultato di normalizza)], solo se si raggruppa
        conteggio = dict.fromkeys(ORDINE_ESITI, 0)
        gruppi = {}
        totale = source.featureCount() or 1
        letti = 0
        for f in source.getFeatures():
            if feedback.isCanceled():
                break
            r = normalizza(f[f_via], f[f_civ] if f_civ else None)
            conteggio[r["civ_esito"]] += 1
            letti += 1
            if raggruppa:
                # sui valori normalizzati; maiuscole e minuscole non contano
                k = (chiave(r["via_norm"] or ""), r["civico"],
                     *(testo(f[c]).upper() for c in f_gruppo))
                gruppi.setdefault(k, []).append((f, r))
            else:
                scrivi(self._feature(f, r, fields))
            feedback.setProgress(100.0 * letti / totale)

        # --- 4. raggruppamento: un record per gruppo (gruppi e' vuoto se non si raggruppa) ---
        # i_som = posizione del campo da sommare, -1 se non indicato
        i_som = originali.lookupField(f_som) if raggruppa and f_som else -1
        n_vuoti = 0
        for righe in gruppi.values():
            # si parte dal primo record del gruppo
            f, r = righe[0]
            r = dict(r)
            if len(righe) > 1:
                # esito e nota del record piu' critico, secondo ORDINE_ESITI
                peggiore = max((x for _, x in righe),
                               key=lambda x: ORDINE_ESITI.index(x["civ_esito"]))
                r["civ_esito"], r["civ_nota"] = peggiore["civ_esito"], peggiore["civ_nota"]
            out = self._feature(f, r, fields, [len(righe)])
            if i_som >= 0:
                # ogni valore vuoto vale val_vuoti (1 = una utenza); uno 0 scritto resta 0
                valori = [g[i_som] for g, _ in righe if testo(g[i_som])]
                vuoti = len(righe) - len(valori)
                n_vuoti += vuoti
                # con val_vuoti = 0 un gruppo tutto vuoto resta vuoto, non diventa 0
                out.setAttribute(i_som, sum(valori) + vuoti * val_vuoti
                                 if valori or val_vuoti else None)
            scrivi(out)

        # --- 5. riepilogo nel registro ---
        feedback.pushInfo("\n=== RIEPILOGO ===")
        feedback.pushInfo(f"{'Record letti':<16}{letti:>7}")
        for e in ORDINE_ESITI:
            feedback.pushInfo(f"{e:<16}{conteggio[e]:>7}")
        if raggruppa:
            feedback.pushInfo(f"{'Record in uscita':<16}{len(gruppi):>7}")
            if n_vuoti:
                feedback.pushInfo(f"Record con '{f_som}' vuoto: {n_vuoti}, "
                                  f"contati {val_vuoti} ciascuno")
            # avvisi solo se qualche record e' stato davvero unito ad altri
            if len(gruppi) < letti:
                if not f_som:
                    feedback.pushWarning(
                        "ATTENZIONE: campo da sommare non indicato, nessun valore e' stato sommato. "
                        "Il numero di record uniti e' in c_n_record.")
                primi = [c.name() for c in originali if c.name() not in f_gruppo and c.name() != f_som]
                if primi:
                    feedback.pushWarning(
                        "ATTENZIONE: i campi seguenti non sono stati scelti per il raggruppamento, "
                        "quindi riportano il valore del primo record del gruppo: " + ", ".join(primi))
        return {self.OUTPUT: dest}

    @staticmethod
    def _feature(f, r, fields, extra=()):
        """Record in uscita: attributi originali + CAMPI + extra, nell'ordine di fields."""
        out = QgsFeature(fields)
        out.setGeometry(f.geometry())
        out.setAttributes(list(f.attributes()) + [r[v] for _, v, _, _ in CAMPI] + list(extra))
        return out
