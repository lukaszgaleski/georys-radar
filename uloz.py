#!/usr/bin/env python3
"""Lista otwartych przetargów drogowych dla modułu Radar w GeoRysiu.

Źródła (oficjalne, bezpłatne, bez logowania):
- Biuletyn Zamówień Publicznych (e-Zamówienia, Urząd Zamówień Publicznych),
- TED, dziennik zamówień publicznych Unii Europejskiej.

Wynik: lista.json (czyta go GeoRyś) i stan.json (pamięć automatu między uruchomieniami).
Sama lista powstaje na bibliotece standardowej Pythona. Odczyt dokumentów (dokumenty_siwz.py) wymaga pdftotext i node,
pomiar na mapie (pomiar.py) bibliotek pyarrow i shapely; bez nich te kroki są pomijane.

    python uloz.py               pobiera ogłoszenia od ostatniego udanego razu
    python uloz.py --od 2026-10-19   pobiera od podanego dnia
"""
import collections, datetime as D, gzip, html, json, math, os, re, sys, time, urllib.error, urllib.request as U
from pathlib import Path

TU = Path(__file__).resolve().parent
BZP = "https://ezamowienia.gov.pl/mo-board/api/v1/notice"
TED = "https://api.ted.europa.eu/v3/notices/search"
PLIKI = "https://ezamowienia.gov.pl/mp-readmodels/api/Search/GetTenderDocuments?tenderId="
AGENT = "georys-radar (lista przetargow drogowych)"
PRZERWA = 2.2           # e-Zamówienia: najwyżej 30 zapytań na minutę
WOJ = {"02": "dolnośląskie", "04": "kujawsko-pomorskie", "06": "lubelskie", "08": "lubuskie", "10": "łódzkie", "12": "małopolskie", "14": "mazowieckie", "16": "opolskie",
       "18": "podkarpackie", "20": "podlaskie", "22": "pomorskie", "24": "śląskie", "26": "świętokrzyskie", "28": "warmińsko-mazurskie", "30": "wielkopolskie", "32": "zachodniopomorskie"}
NUTS = {"PL21": "małopolskie", "PL22": "śląskie", "PL41": "wielkopolskie", "PL42": "zachodniopomorskie", "PL43": "lubuskie", "PL51": "dolnośląskie", "PL52": "opolskie", "PL61": "kujawsko-pomorskie",
        "PL62": "warmińsko-mazurskie", "PL63": "pomorskie", "PL71": "łódzkie", "PL72": "świętokrzyskie", "PL81": "lubelskie", "PL82": "podkarpackie", "PL84": "podlaskie", "PL91": "mazowieckie", "PL92": "mazowieckie"}


# ---------------------------------------------------------------- pobieranie
_ost = [0.0]


def pobierz(adres, dane=None, przerwa=PRZERWA, proby=4):
    for proba in range(proby):
        time.sleep(max(0, _ost[0] + przerwa - time.time()))
        _ost[0] = time.time()
        try:
            n = {"User-Agent": AGENT, "Accept": "application/json"}
            if dane is not None:
                n["Content-Type"] = "application/json"
            with U.urlopen(U.Request(adres, None if dane is None else json.dumps(dane).encode(), n), timeout=110) as o:
                return json.loads(o.read())
        except Exception as e:
            blad = e
            print("  ponawiam:", str(e)[:120], flush=True)
            time.sleep(6 * (proba + 1))
    raise RuntimeError(str(blad)[:200])


def tekst(h):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<style.*?</style>|<[^>]+>", " ", h or "", flags=re.S))).strip()


def bzp(rodzaj, od, do):
    """wszystkie ogłoszenia jednego rodzaju, dzień po dniu"""
    while od <= do:
        dalej = ""
        while True:
            x = pobierz(f"{BZP}?NoticeType={rodzaj}&PageSize=500&PublicationDateFrom={od}&PublicationDateTo={od + D.timedelta(1)}{dalej}")
            for y in x:
                y["tx"] = tekst(y.pop("htmlBody", ""))
                yield y
            if len(x) < 500:
                break
            dalej = "&SearchAfter=" + x[-1]["objectId"]
        od += D.timedelta(1)


def ted(od, do, warunek, pola):
    """po dwa tygodnie, bo TED oddaje najwyżej 15 000 ogłoszeń z jednego zapytania"""
    while od <= do:
        k = min(do, od + D.timedelta(13))
        yield from ted_okres(f"publication-date>={od:%Y%m%d} AND publication-date<={k:%Y%m%d} AND {warunek}", pola)
        od = k + D.timedelta(1)


def ted_okres(warunek, pola):
    s = 1
    while True:
        x = pobierz(TED, {"query": "buyer-country=POL AND " + warunek, "fields": pola, "limit": 100, "page": s})
        yield from x["notices"]
        if s * 100 >= x["totalNoticeCount"]:
            return
        s += 1


# ---------------------------------------------------------------- wybór przetargów drogowych
# Kod CPV nie wystarcza: wielu zamawiających wpisuje kod ogólny (45000000). Decyduje nazwa, kod tylko pomaga.
I = re.I
DROGA = re.compile(r"\bdr[oó]g(?!owe usług|eri)\w*|\bulic\w*|\bul\.|\bchodnik\w*|\bciąg\w* (?:pieszo|rower|piesz)\w*|\bmost(?:u|ów|y|em|owe\w*|ach|ami)?\b|\bwiadukt\w*|skrzyżowa\w*|\brond\w*|(?:ścież|dró[żg])\w+ (?:rower|piesz)\w*|"
                   r"\bjezdni\w*|(?:sieci|infrastruktur\w+) rower\w+|obsług\w+ podróżnych|\bprzepust\w*|\bobwodnic\w*|\bkładk\w*|\bestakad\w*|przejś\w+ (?:dla pieszych|podziemn\w+)|\bautostrad\w*|sygnalizacj\w+ świetln\w+|\bparking\w*|miejsc\w* (?:postojow|parking)\w*|\bzato\w+ (?:autobus|postoj)\w*|"
                   r"\bD[KWPG] ?-?(?:nr )?\d|nawierzchni\w*|\bdojazd\w*|\btras\w* rower\w*|\binfrastruktur\w+ (?:rower|piesz)\w*|obiekt\w+ (?:mostow|inżynier)\w+|\bpobocz\w*|\browerow\w+|\baleja?i?\b|\bMOP\b", I)
CZYN = re.compile(r"budow|remont|moderniz|napraw|utrzyman|dokumentacj|projekt|nadz[oó]r|inżynier|utwardz|wykonani|roboty|konserwacj|odśnież|zimow|oznakowa|zagospodarow|popraw|rozbiór|odbudow|odtworz|zaprojekt|koszeni|"
                  r"sprząt|oczyszcz|badani|monitoring|przegląd|ułożeni|bezpieczeństw|budowlan|wymian|profilow|uzupełni|doposaż|układani|zieleni|przygotowani|opracowani|usługi", I)
MOCNE = re.compile(r"\bdr[oó]g(?:i|a|ę|ą|) (?:gminn|powiatow|wojew[oó]dzk|krajow|ekspresow|lokaln|publiczn|wewnętrzn|osiedl|dojazdow|rolnicz|leśn|rower|piesz|do |w |nr|od |na |ul|przy|oraz|i |poż)|\bdr[oó]g(?:i|a|ę)?$|dr[oó]g (?:gminn|powiatow|wojew|krajow|w |na |publ|lok|rower|leśn|i |oraz)|chodnik|\bmost(?:u|ów|y)?\b|"
                   r"wiadukt|skrzyżow|\brond|jezdni|obwodnic|kładk|estakad|przejś\w+ dla pieszych|autostrad|(?:budow|moderniz)\w+ (?:(?!przy |w |sieci )\w+ ){0,3}(?:ul\.|ulic)|remont\w* (?:(?!przy |w )\w+ ){0,3}(?:ul\.|ulic)|ciąg\w* (?:pieszo|rower|piesz)|ścież\w+ (?:rower|piesz)|sygnalizacj\w+ świetln|nawierzchni (?:dr|bit|asf|ul|jez)|\bD[KWPG] ?(?:nr )?\d|zimow\w+ utrzyman|obiekt\w+ mostow|parking|\bdr[oó]g\w* nr", I)
INNE = re.compile(r"szpital|szko[łl]|przedszkol|żłob|budyn(?:k|ek)|mieszka[nl]|kanaliz|wodoci|kanał|oczyszczaln\w+ ściek|boisk|\bhal[iay]\b|torowisk|tramwaj\w* (?:tor|linii)|gazoci|ciepłown|ciepłowni|termomod|świetlic|plac\w* zabaw|\bdostaw[ayę]\b|zakup|ochron[ayę] (?:osób|mienia|obiekt)|"
                  r"sprzątani\w+ (?:pom|budy|obiekt|lok|biur)|energi[ia]|cater|ubezp|sie(?:ć|ci)\b(?! (?:ścież|dróg|tras|rower))|przyłącz|sportow|basen|cmentarz|kolejow|wind[ay]\b|remiz|OSP|paliw|leków|autobus[óy]w? (?:elek|do)|przew[oó]z|transport\w* (?:uczni|dzieci)|odpad|samochod|pojazd|komputer|system\w* (?:infor|telein)|fotowolt|"
                  r"magazyn|przystań|stadion|muze|bibliotek|PSZOK|dworc|zbiornik|park(?:u|ów)\b|zlewni|rewital|oświetleni\w+ (?:budy|park|obiekt)|kruszyw|ofert\w* turyst|kąpiel|amfiteatr|lotnis|\bport(?:u|em)?\b|podręcz|pumptrack|skatepark|umiejętności|siłowni|śmietnik|przychodni|trolejbus|tramwaj|targowisk|podwórz|pociąg|wojskow|oświetleni|kominow|klatek|\bMTB\b|wież[ya]|r[oó]żnorodn|biwakow|legalizac|p[łl]atnego parkow|kampus|elektroenerg|gazow|\bgaz\.|\bmol[oa]\b|piętrzeni|bilet|ochrony ludno", I)
ADRES = re.compile(r"^(?:ul\.|ulic\w*|al\.?|alej\w*|dojazd\w*|przebud)$", I)          # sama ulica bywa tylko adresem budynku
WYJATEK = re.compile(r"(?:budow|remont|napraw|utwardz|moderniz|utrzyman|konserw|nadz[oó]r|rewitaliz|ulepsz|wymian|profilow|wykonani|rozw[oó]j)\w*\s+(?:(?!przy |w |sieci (?!ścież|dróg|rower|tras))[\w,-]+\s+){0,3}(?:dr[oó]g|ulic|ul\.|chodnik|ścież|tras\w* rower|infrastruktur\w* rower|jezdni|most|kładk|parking|nawierzchni (?:dr|ul|bit|asf|chod)|skrzyż|rond|przepust|ciąg)", I)
ZARZADCA = re.compile(r"\bDróg\b|Drogownictw|Infrastruktury Drogowej|Ulic i Most", I)


def drogowy(t, cpv, b):
    """czy przetarg dotyczy drogi, ulicy, mostu, chodnika albo parkingu (także projekt, nadzór, utrzymanie)"""
    c = cpv[:8]
    if c[:2] in ("33", "15", "09", "30", "39", "55", "66", "80", "85", "64", "60", "72", "48", "79", "03", "24", "44", "38", "35", "18", "22", "92", "70", "98", "42", "43", "16", "14", "31", "32", "51", "65", "75"):
        if not (ZARZADCA.search(b) and re.search(r"oznakowa|utrzyman|sygnaliz|badani|monitoring|przegląd|konserw|BRD", t, I) and DROGA.search(t)):
            return False
    if c[:2] == "34" and not re.search(r"utrzyman|montaż|wykonani|odnow|malowani", t, I):
        return False
    d = DROGA.search(t)
    if ZARZADCA.search(b) and not INNE.search(t) and (d or c[:2] in ("45", "71") or re.search(r"zieleni|koszeni|drzew|odśnież|zimow|oznakowa|barier|ekran|sprząt|przegląd|węz[łe]|BRD", t, I)) and not re.search(r"^(?:sukcesywn\w+ )?dostaw|zakup|leasing", t, I):
        return True
    if ZARZADCA.search(b) and re.search(r"oświetleni\w* (?:.{0,30}przejś|dr[oó]g|ulic)", t, I):
        return True
    if not d or not CZYN.search(t):
        return False
    droga_cpv = c.startswith(("452331", "452332", "45221", "452337", "50230", "9062", "9061", "71322", "71311")) or c in ("45233000",)
    inne = INNE.search(t)
    wyj = WYJATEK.search(t)
    if c[:2] == "90" and not re.search(r"dr[oó]g|ulic|jezdni|chodnik|zimow|odśnież", t, I):
        return False
    if inne and not (wyj and (wyj.end() <= inne.start() + 2 or droga_cpv)):
        return False
    if droga_cpv:
        return True
    return c[:2] in ("45", "71", "50", "90", "77", "34", "63", "") and bool(MOCNE.search(t) or any(not ADRES.search(m[0]) for m in DROGA.finditer(t)))


# ---------------------------------------------------------------- rodzaj, zarządca, zakres, numer drogi
def rodzaj(t, cpv, opis=""):
    if re.search(r"laborator|archeolog|monitoring\w* (?:geo|jako)|zarządzani\w+ projekt", t, I) and not re.search(r"^\W*(?:prze|roz|od)?budow|^\W*remont", t, I):
        return "N" if re.search("zarządzani", t, I) else "M"
    if re.search(r"nadz(?:ór|or\w{1,2})\b(?! autorsk)|inżynier\w* kontraktu|zarządzani\w+ kontrakt|inwestora? zastępcz", t, I) and not re.search(r"dokumentacj\w+ .{0,200}nadz|\bdok\. .{0,200}nadz|projekt(?:u|ów)? .{0,150}nadz", t, I):
        return "N"
    if re.search(r"\bbada[nń]|monitoring|przegląd|pomiar\w* (?:ruchu|równ|hałas)|inwentaryzacj|ekspertyz", t, I) and not re.search(r"budow|remont|projekt|utrzyman|czyszczeni", t, I):
        return "M"
    if not cpv.startswith("71") and re.search(r"zaprojektuj|zaprojektowani|projekt i (?:prze|roz)?budow|projekt i wykonan|projektowani\w+ i (?:prze|roz)?bud|projektuj|(?:dokumentacj|projekt)\w* .{0,60}(?:wraz z|i|oraz) (?:wykonani|robót|realizacj|przebudow|budow)|(?:wraz z|oraz|z) (?:opracowani|wykonani|przygotowani)\w+ (?:dokumentacj|projekt)", t + " " + opis[:400], I) or re.search(r"na jej podstawie", t, I):
        return "PB"
    if re.search(r"dokumentacj|koncepcj|studium|projektow(?!ej mocy)|materiałów do|oprac\w*\.? (?:projekt|dok)|\bPFU\b|program\w* funkcjonaln", t, I) or cpv.startswith(("712", "713", "7122", "7132", "714")):
        return "P"
    if re.search(r"utrzyman|konserwacj|cząstkow|bieżąc|odśnież|zimow|koszeni|sprząt|czyszcz|mycie|pielęgnac|profilowani|równiark|zieleni\b|pogotow|oznakowani\w* (?:poziom|pionow)|malowani|\bserwis", t, I) and not re.search(r"(?:prze|roz|\b)budow", t, I):
        return "U"
    if re.search(r"remont|napraw|odnow", t, I) and not re.search(r"(?<!do)budow|rozbudow|przebudow|odbudow", t, I):
        return "R"
    return "U" if cpv.startswith(("90", "77")) else "B"


# która kategoria drogi pada w nazwie jako pierwsza; „od drogi wojewódzkiej nr…” stoi zwykle dalej
KATEGORIE = (("k", re.compile(r"\bkrajow\w*\b(?! (?:plan|fundusz|rejestr|program|numer))|\bDK ?-?(?:nr )?\d|\bS-?\d{1,2}\b|\bA-?\d{1,2}\b|ekspres|autostrad", I)), ("w", re.compile(r"(?:dr\w*\.?|krajow\w+,|gminn\w+,|powiatow\w+,|i) woj(?:ew[oó]dzk|\.)|\bDW ?-?(?:nr )?\d", I)),
             ("p", re.compile(r"(?:dr\w*\.?|krajow\w+,|gminn\w+,|wojew[oó]dzk\w+,|i|ulic\w*) pow(?:iatow|\.)|\bDP ?(?:nr )?\d|\b\d{4} ?[A-Z]\b", I)), ("g", re.compile(r"(?:dr\w*\.?|ulic\w*) gmin|\bDG ?(?:nr )?\d|\b\d{6} ?[A-Z]\b", I)))
NA_PRAWACH = re.compile(r"\b(?:Wrocław|Gdyni|Gdańsk|Bytom|Rzesz[oó]|Lublin\b|Kielc|Łódź|Łodzi|Poznań|Kraków|Katowic|Szczecin|Białystok|Bydgoszcz|Toru[nń]|Olsztyn|Opole|Radom|Gliwic|Zabrz|Sosnow|Tychy|Rybnik|Legnic|Koszalin|Słupsk|Elbląg|Płock|Siedlc|Świnoujśc|Bielsk\w*-Biał)")


def zarzadca(t, b):
    t = re.sub(r"\s+", " ", t)
    if re.search(r"Generaln\w+ Dyrekcj|GDDKiA", b, I):
        return "k"
    l = sorted((m.start(), k) for k, w in KATEGORIE for m in [w.search(t)] if m)
    if re.search(r"dróg wojew|wojewódzki zarząd|służba dróg", b, I):
        return "w"
    if l:
        return l[0][1]
    if re.search(r"powiat|starost", b, I):
        return "p"
    if re.search(r"gmin|wójt|burmistrz", b, I) and not NA_PRAWACH.search(b):
        return "g"
    return "s"


def zakres(t, k):
    buduje = re.search(r"budow|remont", t, I)
    if re.search(r"oznakowan|oświetleni|barier|urządzeń bezpieczeństwa|\bBRD\b|akustyczn|przeciwhałas|doświetl|pomiaru ruchu|systemów w ciągu", t, I) and not buduje:
        return "e"
    if re.search(r"ekran\w* akust|przeciwhałas|(?:budow|montaż|wymian)\w* oświetleni", t, I):
        return "e"
    if re.search(r"sygnaliz|telematyk|sterowania ruch", t, I) and not re.search(r"dr[oó]g|ulic|ul\.", re.split(r"sygnaliz|telematyk|sterowania ruch", t, flags=I)[0], I):
        return "x"
    if re.search(r"zieleni|koszeni|drzew|sprząt|czyszcz|czystoś|mycie|odwadniając|odwodnien|zwierz|pielęgn", t, I) and not buduje:
        return "z"
    if re.search(r"obwodnic|ekspresow|autostrad", t, I) and re.search(r"budow", t, I):
        return "j"
    if k in "UM" and re.search(r"\bdr[oó]g(?:ach|)\b|\bulic\b|nawierzchni", t, I):
        return "n"
    if re.search(r"parking|P&R|P\+R|postojow", t, I) and not re.search(r"(?:budow|remont)\w* (?:\w+ ){0,3}(?:dr[oó]g|ulic|ścież)", t, I):
        return "p"
    if re.search(r"przejś\w+ dla|zato[kc]|przystan|pętl[ia] a", t, I) and not re.search(r"rower|chodnik|(?:budow|remont)\w* (?:\w+ ){0,3}(?:dr[oó]g|ulic|ul\.)", t, I):
        return "x"
    if k not in "R" and re.search(r"dr[oó]g\w* (?:dla|pieszo|rower)|rowerow|chodnik|ciąg\w* (?:piesz|dla)|ścież", t, I) and not re.search(r"skrzyżowa|\brond(?:a|o)\b(?=.*przebudow)|dróg i chodnik|(?:budow\w* )(?:dr[oó]g\w* (?:gminn|powiatow)\w+|ul\.|ulic\w*).{0,200}(?:wraz z|oraz|i) (?:budową )?(?:przebudową )?(?:chodnik|ścież)", t, I):
        return "c"
    if re.search(r"\bmost(?!ow(?:a|ej)\b)|wiadukt|przepust|obiekt\w* mostow|obiekt\w* inżynier|kładk|tunel|\bmostk|estakad", t, I) and not re.search(r"odcinku", t, I):
        return "m"
    if re.search(r"skrzyżowa|\brond(?!o\w*wa)|węzła|\bzjazd", t, I) and not re.search(r"(?:odcink|od |do |pomiędzy )[^.]{0,60}(?:skrzyżowa|rond|węz)", t, I):
        return "s"
    if re.search(r"\bdróg\b|\bulic\b(?! \w+ej)|\bul\. ?\S+(?: \S+)?,.{2,60} (?:i|oraz) |\bul\..{3,60}\b(?:oraz|i) (?:ul\.|ulic)|\bulic\w* \S+ i |zadanie (?:nr )?2|częś\w+ (?:nr )?2|obejmuj\w+ zadani", t, I):
        return "n"
    return "j"


def numer(t):
    t = re.sub(r"\bdr\. ?(k|w)(?:raj|oj)\. ?(?:nr\.? ?)?(\d{1,3})\b", lambda m: ("DK" if m[1].lower() == "k" else "DW") + m[2], t, flags=I)
    m = re.search(r"\b(\d{6} ?[A-Z]|\d{4} ?[A-Z])\b(?! ?\d)", t) or re.search(r"\b((?:DK|DW|S|A)[ -]?\d{1,3}[a-z]?)\b(?!/)", t)
    if m:
        return re.sub(r"[ -]", "", m[1])
    m = re.search(r"(krajow|wojew[oó]dzk)\w+ (?:nr\.? ?)?(\d{1,3})\b", t, I)
    return ("DK" if m[1][0].lower() == "k" else "DW") + m[2] if m else ""


def nazwa(t):
    """nazwa przetargu bez zbędnych cudzysłowów i wielkich liter"""
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"^[A-ZŁŚŻ]{2,5}\.[\w.-]*\d{4}\s+", "", t)
    t = re.sub(r"[\s–-]*(?:nr postępowania|znak sprawy|nr sprawy)[ :]*[\w./-]+\.?$", "", t, flags=I)
    litery = [c for c in t if c.isalpha()]
    if litery and sum(c.isupper() for c in litery) / len(litery) > .7:
        t = t.lower()
        t = re.sub(r"\b(dw|dk|dp|dg|bdr|gddkia)\b", lambda m: m[0].upper(), t)
        t = re.sub(r"\b(\d{4,6} ?)([a-z])\b", lambda m: m[1] + m[2].upper(), t)
        t = re.sub(r"\b((?:ul|al|pl|ulic[ay]|gmin[ay]|miasta|powiatu)\.? ?)(\w)", lambda m: m[1] + m[2].upper(), t)
    t = re.sub(r'^[\s„"”,\'“*]+(?=[^„"”]*$)', "", t)
    if len(re.findall('[„”"]', t)) == 2 and re.match('^[„"”]', t) and re.search(r'[”"]\.?$', t):
        t = re.sub(r'^[„"”]\s*|\s*[”"]\.?$', "", t)
    if len(re.findall('[”"]', t)) == 1 and "„" not in t:
        t = re.sub('[”"]', "", t)
    if len(t) > 230:
        t = t[:225].rsplit(" ", 1)[0].rstrip(" ,-–") + "…"
    return t[:1].upper() + t[1:]


# ---------------------------------------------------------------- długość
KM = re.compile(r"(?:od\s+)?(?:km\.?\s*)?(?:ok\.?\s*)?(\d{1,3})\s*\+\s*(\d{3}(?:[.,]\d+)?)\s*(?:\([^)]{0,80}\)\s*)?(?:do|[-–—÷])\s*(?:km\.?\s*)?(?:ok\.?\s*)?(\d{1,3})\s*\+\s*(\d{3}(?:[.,]\d+)?)", I)
DL = re.compile(r"(?:(?:łączn\w+ |całkowit\w+ )?długo[śs]\w*|dł\.|\bL\s*=|na odcinku)(?:\s*(?:łączn\w+|całkowit\w+|odcink\w*|drog\w*|tras\w*|ścieżk\w*|chodnik\w*|budowan\w+|przebudowywan\w+|remontowan\w+|projektowan\w+|wynos\w+|to|jest|ok|około|ca|po|o|wszystkich|zadania|inwestycji|ulic\w*|w|km|obwodnicy|[.:=–-]))*\s*[.:~]?\s*(\d[\d \xa0]{0,6}(?:[.,]\d+)?)\s*(km|mb|m|metr\w*)\b(?!\s*[23²³])", I)
ZLE = re.compile(r"co najmniej|minimum|min\.|nie mniej|nie krótsz|doświadczen|wykaz|przepust|rur|kanaliz|kanał|wodoci|sieci|przyłącz|kabl|barier|krawęż|obrzeż|ogrodz|światł|most|wiadukt|pas(?:a|y|ów) |zatok|balustr|murk|ścian|drenaż|rów|rowu|rowów|wpust|słup|pobocz|peron|dylat|ławk|szerok[^,.;]{0,10}$|przęs|kładk|obiekt", I)


def dlugosci(t):
    """długości odcinków [m] z kilometraża, a gdy go nie ma, z podanej długości"""
    k = []
    for m in KM.finditer(t):
        a, b = sorted((int(m[1]) * 1000 + float(m[2].replace(",", ".")), int(m[3]) * 1000 + float(m[4].replace(",", "."))))
        d = round(b - a)
        if 20 <= d <= 150000 and not ZLE.search(t[max(0, m.start() - 60):m.start()]) and all(min(b, q[1]) - max(a, q[0]) < .5 * min(d, q[2]) for q in k):
            k.append((a, b, d))
    if k:
        return [q[2] for q in k]
    k, suma = [], None
    for m in DL.finditer(t):
        try:
            v = float(re.sub(r"\s", "", m[1]).replace(",", ".")) * (1000 if m[2].lower() == "km" else 1)
        except ValueError:
            continue
        if 30 <= v <= 150000 and not ZLE.search(t[max(0, m.start() - 45):m.start()]):
            if re.search("łączn|całkow", m[0] + t[max(0, m.start() - 12):m.start()], I):
                suma = suma or round(v)
            if round(v) not in k:
                k.append(round(v))
    return [suma] if suma else k


# ---------------------------------------------------------------- miejsce
KLASA = {"city": 0, "town": 1, "village": 2, "hamlet": 3}
WIELKA = "A-ZĄĆĘŁŃÓŚŹŻ"
POMIN = set("zdrój budowa most droga park rynek nowa nowy stary stara górna dolna wola kolonia osiedle zielona lipowa polna polska wschód zachód północ południe centrum las młyn dwór zamek stacja leśniczówka folwark kościół szkoła gmina powiat miasto wieś "
            "zadanie część etap inwestor wykonanie roboty zarząd rejon generalna dyrekcja dróg przebudowa rozbudowa remont modernizacja projekt opracowanie dokumentacja utrzymanie dolny górny mały mała wielki wielka nowe stare ulica łącznik kolonie program fundusz rządowy europejski unia bieżące zimowe letnie rolna leśna łąkowa słoneczna krótka długa szkolna kościelna ogrodowa odcinek odcinki oddział oddziały drogi miejsce miejsca obszarek obszar mostki mostek etapy tom unii polski polskie prace opole-rejon budowo rozwój poprawa pasy parkowa rowy tunel brama ład polskiego rzeczypospolitej skarb państwa lasy państwowe nadleśnictwo".split())
KONC = set(" u a ie iu em e y i ą ę ach ów om ami niu ni ci cu nia sku ku iem rze zie dzie le ce dze ze cie o im ej iej ego iego skiej skim ych ich ym m aniu ania yniu ynie cach nie wie wa ła ża ż ży żu ra dza ka zu sa sie pa pie biu bia ca ń ek ko na zy sza szy szu cia ciu ta śnie śnia tnie tek rek ewie owie ewa owa śle sła źle zła szczy czy czu".split(" "))


def zgodne(n, slowa):
    """nazwa miejscowości a słowa z tekstu, także odmienione: „Kozy” i „w Kozach”"""
    q = re.split(r"[ -]", n)
    if len(slowa) < len(q):
        return False
    for a, b in zip(q, slowa):
        if not re.match("[" + WIELKA + "]", b) and a[:1].isupper():
            return False
        a, b = a.lower(), b.lower()
        if a == b:
            continue
        k = 0
        while k < min(len(a), len(b)) and a[k] == b[k]:
            k += 1
        if len(a) < 4 or k < max(3, len(a) - 2) or len(b) > len(a) + 3 or len(b) < len(a) - 1:
            return False
        if re.search(r"(sk|ck)(a|i|ą|iej|iego|im|ich|ie)$", b) and not re.search(r"(sk|ck)[aieo]?e?$", a):
            return False
        if b[k:] not in KONC or (k == len(a) and b[k:] in ("ku", "ko", "cu", "ca", "ek", "ka", "ewa", "owa", "owie", "ewie")):
            return False
    return True


def km(a, b):
    r = math.radians
    x = math.sin(r(b[0] - a[0]) / 2) ** 2 + math.cos(r(a[0])) * math.cos(r(b[0])) * math.sin(r(b[1] - a[1]) / 2) ** 2
    return 12742 * math.asin(x ** .5)


class Miejsca:
    """miejscowości z OpenStreetMap (przez Overture Maps): [nazwa, szer., dł., województwo, klasa, powiat, gmina]"""

    def __init__(self):
        with gzip.open(TU / "miejscowosci.json.gz", "rt", encoding="utf-8") as f:
            self.w = json.load(f)
        self.woj, self.naz = collections.defaultdict(list), collections.defaultdict(list)
        for m in self.w:
            self.woj[WOJ.get(m[3])].append(m)
            self.naz[m[0].lower()].append(m)

    @staticmethod
    def ranga(m):
        return KLASA.get(m[4], 5)

    def miasto(self, n, w=None):
        n = re.sub(r"\s+", " ", re.sub(r"\(.*?\)|[\d,].*", "", n or "")).strip().lower()
        l = [m for m in self.naz.get(n, []) if not w or WOJ.get(m[3]) == w]
        return min(l, key=lambda m: (self.ranga(m) > 1, m[6] not in ("", m[0]), self.ranga(m))) if l else None

    def okolica(self, b, w, siedziba):
        """miejscowości, w których zamawiający może prowadzić roboty"""
        l = self.woj.get(w) or self.w
        if re.search(r"krajow|wojew|marszał|Lasów|Lasy|służba dr", b, I):
            swoje = {id(m) for m in l}
            return l + [m for m in self.w if self.ranga(m) < 2 and id(m) not in swoje], w
        if siedziba and re.search(r"gmin|miast|burmistrz|wójt|komunal", b, I) and not re.search(r"powiat|starost", b, I):
            g = [m for m in l if m[6] and m[6] == siedziba[6] and m[5] == siedziba[5]]
            if len(g) > 2:
                return g, False
        if siedziba:
            p = [m for m in l if m[5] == siedziba[5]] if re.search(r"powiat|starost", b, I) else []
            return [m for m in l if km(m[1:3], siedziba[1:3]) < (30 if p else 22)] + [m for m in p if km(m[1:3], siedziba[1:3]) >= 30], False
        return l, w

    def znajdz(self, t, blisko, daleko, siedziba, caly="", wersaliki=False):
        """miejscowości wymienione w tekście, w kolejności; ulice i nazwy gmin są pomijane"""
        t = re.sub(r"\b(?:ul|ulic\w*|al|alej\w*|os|osiedl\w*|pl|plac\w*|im|rzek\w*|rz|gen|płk|mjr|ks|św)\.?\s+(?:[" + WIELKA + r"\d][\w.]*[ -]*(?:i |oraz |, )?){1,6}", lambda m: " ulx " + (m[0][-1] if m[0][-1] in ",;" else ""), t)
        s = [x for x in re.findall(r"\w+|[^\w\s]", t) if x != "-"]
        wyn, i = [], 0
        while i < len(s):
            naj = None
            if re.match("[" + WIELKA + r"]\w\w", s[i]) and s[i].lower() not in POMIN and not (i and re.match(r"gmin|powia|ulx|wojew|rejon|obw[oó]d$|nadleś|sołec", s[i - 1], I)):
                for m in blisko:
                    if m[0][:2].lower() != s[i][:2].lower() or m[0].lower() in POMIN:
                        continue
                    q = len(re.split(r"[ -]", m[0]))
                    if zgodne(m[0], s[i:i + q]):
                        dokl = sum(a.lower() == b.lower() for a, b in zip(re.split(r"[ -]", m[0]), s[i:i + q]))
                        wskaz = bool(m[6] and m[6] != m[0] and re.search(r"\b" + re.escape(m[6][:max(4, len(m[6]) - 2)]), caly))
                        if daleko is not False:                # zarządca całego województwa: nazwa musi być jednoznaczna
                            if self.ranga(m) > 2 or (WOJ.get(m[3]) != daleko and dokl < q):
                                continue
                            tak = [x for x in self.naz[m[0].lower()] if WOJ.get(x[3]) == daleko and self.ranga(x) < 4]
                            gminne = [x for x in tak if x[0] == x[6]]
                            if self.ranga(m) == 2 and not wskaz and len(tak) > 1 and not (len(gminne) == 1 and gminne[0] is m):
                                continue
                        if wersaliki and not (i and re.match(r"(?:w|we|od|do|i|oraz|miejscowo\w*|m|na|odcin\w*|[-–,.])$", s[i - 1], I)):
                            continue
                        if not i and dokl < q:
                            continue
                        o = (q, dokl, wskaz, -self.ranga(m), -sum(abs(len(a) - len(b)) for a, b in zip(re.split(r"[ -]", m[0]), s[i:i + q])), -km(siedziba[1:3], m[1:3]) if siedziba else 0)
                        if not naj or o > naj[0]:
                            naj = (o, m, q)
            if naj:
                if naj[1] not in wyn:
                    wyn.append(naj[1])
                i += naj[2]
            else:
                i += 1
        return wyn


def ustal_miejsce(r, M, t, opisy, b, miasto, w, wersaliki=False):
    siedz = M.miasto(miasto, w) or M.miasto(miasto)
    r["w"] = w = w or (WOJ.get(siedz[3]) if siedz else None)
    blisko, daleko = M.okolica(b, w, siedz)
    pt = lambda m: [m[1], m[2]]
    caly = t + " " + " ".join(opisy)[:3000]
    szukaj = lambda x: M.znajdz(x, blisko, daleko, siedz, caly, wersaliki)
    l = szukaj(t)
    if len(l) > 2 and not re.search(r"zadani|częś", t, I):            # „S11 Piła – Poznań, odc. Ujście – Budzyń”: liczy się sam odcinek
        l = szukaj("na " + re.split(r"\bodc(?:in\w+|\.)", t, flags=I)[-1]) or l
    if len(l) > 1 and siedz in l and not re.search(r"\b(?:od|do)\b|[-–]", t):      # „w Kozach, gmina Kozy”: siedziba nic nie wnosi
        l = [m for m in l if m is not siedz] or l
    ulica = re.search(r"\bul\.|\bulic|\bal\.|\bplac", t, I)
    if not l and len(opisy) == 1:
        l = M.znajdz(opisy[0][:700], blisko, daleko, siedz, caly)[:1]
    if not l and daleko is not False:                                  # „gmina Zakrzew, powiat radomski”
        for g in re.findall(r"gmin\w*\s+([" + WIELKA + r"]\w+(?:[ -][" + WIELKA + r"]\w+)?)", caly):
            k = [m for m in M.naz.get(g.lower(), []) if m[0] == m[6] and WOJ.get(m[3]) == w]
            if len(k) == 1:
                r.update(c=pt(k[0]), m=k[0][0], p="z")
                return
    if not l:
        if siedz:
            r.update(c=pt(siedz), m=siedz[0], p="t" if M.ranga(siedz) == 0 and ulica else "m" if ulica and M.ranga(siedz) == 1 else "z")
        else:
            r["p"] = "x"
        return
    ciag = len(l) == 2 and km(l[0][1:3], l[1][1:3]) < 40 and (re.search(r"\bod\b.+\bdo\b|\bodcin|\brelacji|\btrasie", t, I) or re.search(r"\w ?[-–] ?[" + WIELKA + "]", t))
    if ciag:
        a, z = l
        r.update(c=[round((a[1] + z[1]) / 2, 4), round((a[2] + z[2]) / 2, 4)], m=a[0] + " – " + z[0], p="o")
    elif len(l) > 1:
        l = l[:8]
        r.update(c=pt(l[0]), m=", ".join(m[0] for m in l), p="m", cc=[{"c": pt(m), "m": m[0]} for m in l])
    else:
        r.update(c=pt(l[0]), m=l[0][0], p="t" if M.ranga(l[0]) == 0 else "m")


# ---------------------------------------------------------------- jeden przetarg
def wpis(M, nr, t, b, miasto, w, d, cpv, opisy, u, dzis):
    n = nazwa(t)
    litery = [c for c in t if c.isalpha()]
    duze = sum(c.isupper() for c in litery) > .7 * len(litery)
    k = rodzaj(t, cpv, opisy[0] if opisy else "")
    r = {"id": nr, "w": None, "d": d, "k": k, "z": zarzadca(t, b), "dr": numer(n), "r": zakres(t, k), "t": n, "b": re.sub(r"\s+", " ", b).strip(), "u": u if u.startswith("http") else "https://" + u if u else ""}
    if r["b"].isupper():
        r["b"] = " ".join(x.capitalize() if len(x) > 2 else x.lower() for x in r["b"].split())
    ustal_miejsce(r, M, t.title() if duze else n, opisy, b, miasto, w, duze)
    if duze:                                    # nazwy miejscowości znów wielką literą
        for m in (r.get("m") or "").replace(" – ", ", ").split(", "):
            for x in re.split(r"[ -]", m):
                if len(x) > 3:
                    r["t"] = re.sub(r"\b" + re.escape(x.lower()[:max(4, len(x) - 2)]), lambda y: y[0].capitalize(), r["t"])
    if k not in "UM":
        z_nazwy = dlugosci(t)
        l = z_nazwy or list(dict.fromkeys(x for o in opisy[:12] for x in dlugosci(o)))
        if l and len(l) <= 12:
            r["l"], r["s"] = round(sum(l) / 1000, 3), "n" if z_nazwy else "o"
            if len(l) > 1:
                r["od"] = [round(x / 1000, 3) for x in l]
    r["j"] = str(dzis)
    return r


def pol(v):
    v = v or ""
    if isinstance(v, dict):
        v = v.get("pol") or next(iter(v.values()), "")
    return v


def lista_z(v):
    v = pol(v)
    return [v] if isinstance(v, str) and v else list(v or [])


POLA = ["publication-number", "notice-title", "buyer-name", "description-lot", "title-proc", "description-proc", "deadline-receipt-tender-date-lot", "procedure-identifier", "publication-date", "main-classification-proc", "organisation-city-buyer", "place-of-performance-subdiv-lot", "document-url-lot", "submission-url-lot", "notice-type", "internal-identifier-proc", "internal-identifier-lot",
        "duration-period-value-lot", "duration-period-unit-lot", "contract-duration-end-date-lot", "guarantee-required-lot", "guarantee-required-description-lot", "award-criterion-name-lot", "award-criterion-number-lot", "selection-criterion-description-lot"]


def numer_sprawy(r, sp, tid):
    """sp = numer sprawy u zamawiającego, e = identyfikator strony postępowania w e-Zamówieniach"""
    sp = (sp or "").strip(" .,-")
    if 2 < len(sp) < 60:
        r["sp"] = sp
    if (tid or "").startswith("ocds-"):
        r["e"] = tid


def strona(u, inne):
    """adres samego postępowania, gdy zamawiający podał gdzieś w ogłoszeniu więcej niż stronę główną swojej platformy"""
    if not re.fullmatch(r"(https?://)?[^/]+/?", u or ""):
        return u
    dom = re.sub(r"^https?://(www\.)?|/.*", "", u or "")
    for x in inne:
        if dom and dom in x and re.search(r"auction\.html/\d+|/transakcja/\d+|/postepowani\w+/\S*\d", x):
            return re.sub(r"[.,;)]+$", "", x)
    return u


# ---------------------------------------------------------------- warunki z ogłoszenia (pole sw)
def kwota(t):
    """pierwsza kwota w złotych z tekstu: „75.000,00 PLN” → „75 000 zł”"""
    m = re.search(r"(\d{1,3}(?:[ .\xa0]\d{3})+|\d{3,8})(?:[,.]\d\d)?\s*(?:zł|PLN|z\w+tych)", t, I)
    v = int(re.sub(r"\D", "", m[1])) if m else 0
    return f"{v:,} zł".replace(",", " ") if 100 <= v < 10 ** 8 else ""


def wadium(t):
    """kwota wadium; przy kilku częściach z różnymi kwotami bez wybierania jednej"""
    k = {kwota(m[0]) for m in re.finditer(r"\d[\d .\xa0]*(?:,\d\d)?\s*(?:zł|PLN)", t, I)} - {""}
    return "różne dla części" if len(k) > 1 and re.search("częś|zadani", t, I) else kwota(t) or "wymagane"


def doswiadczenie(t):
    """wymagane roboty wykonawcy: zdanie od „wykonał…”, najwyżej 420 znaków"""
    t = re.sub(r"\(?w (?:okresie|ciągu) (?:ostatnich|nie dłuższym).{0,260}?w tym okresie\)?\s*[,:–-]?\s*", "", t)
    for m in re.finditer(r"(?:należycie )?(?:wykona[łl]|zrealizowa[łl]|ukończy[łl])\w*|doświadczenie polegające na", t, I):
        x = t[m.start():m.start() + 900]
        if re.search(r"najmniej|minimum|min\.|przynajmniej|jedn[ąe]|dwi?e|maksymalnie|\b[1-9]\b", x[:260], I) and re.search(r"robot|robót|dokumentacj|projekt|usług|nadz|zada[nń]|zamówie|dr[oó]g", x[:260], I):
            k = re.search(r"(?:;|(?<!min)(?<!ul)(?<!nr)(?<!pow)(?<!szer)(?<!pkt)(?<!tj)\.\s+(?=[A-ZŁŚŻ\d])|\s(?:b\)|2\)|wraz z podaniem|z podaniem|Uwag|Ww\.|z załączeniem|przy czym|Zamawiający |Wykaz ))", x[90:])
            x = x[:90 + k.start()] if k else x
            return (x[:415].rsplit(" ", 1)[0] + "…" if len(x) > 420 else x).strip(" .,;:")
    return ""


def odmiana(n, j):
    """„4 miesiące”, „12 miesięcy”"""
    n = int(n)
    k = 0 if n == 1 else 1 if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else 2
    f = {"d": ("dzień", "dni", "dni"), "t": ("tydzień", "tygodnie", "tygodni"), "m": ("miesiąc", "miesiące", "miesięcy"), "r": ("rok", "lata", "lat")}[j]
    return f"{n} {f[k]}"


def sw_bzp(tx):
    o, sekcje = {}, tx
    t = list(dict.fromkeys(re.findall(r"4\.2\.10\.\) Okres realizacji zamówienia albo umowy ramowej:? (.*?) 4\.2\.1", sekcje)))
    w = []
    for x in t:
        m = re.match(r"(\d+) (dni|dzień|tyg|mies|rok|lat)", x)
        d = re.findall(r"(\d{4})-(\d\d)-(\d\d)", x)
        w.append(odmiana(m[1], {"d": "d", "t": "t", "m": "m", "r": "r", "l": "r"}[m[2][0]]) if m else "do " + ".".join(d[-1][::-1]) if d else "")
    w = [x for x in dict.fromkeys(w) if x]
    if w:
        o["t"] = w[0] if len(w) == 1 else "różne dla części"
    m = re.search(r"6\.4\.\) Zamawiający wymaga wadium:? (Tak|Nie)(.*?) 6\.5\.\)", sekcje)
    if m:
        o["w"] = "niewymagane" if m[1] == "Nie" else wadium(m[2])
    k = []
    for n, v in re.findall(r"4\.3\.5\.\) Nazwa kryterium:? (.{2,160}?) 4\.3\.6\.\) Waga:? (\d+)(?:[,.]\d+)?", sekcje):
        n = re.sub(r"^(?:[a-z\d]\)|\d+\.|[-–])\s*", "", n).strip(' „”"')
        if not re.search("[a-z]{3}", n, I):
            n = "inne kryterium"
        if [n, int(v)] not in k:
            k.append([n[:1].upper() + n[1:90], int(v)])
    if k and sum(v for _, v in k) == 100:      # przy częściach z różnymi kryteriami suma się nie zgadza
        o["k"] = k[:6]
    m = re.search(r"5\.4\.\) Nazwa i opis warunków udziału w postępowaniu\.?:? (.*?) 5\.5\.\)", sekcje)
    d = doswiadczenie(m[1]) if m else ""
    if d:
        o["d"] = d
    return o


def sw_ted(x):
    o = {}
    w, j = x.get("duration-period-value-lot") or [], x.get("duration-period-unit-lot") or []
    w = list(dict.fromkeys(w))
    if len(w) == 1 and str(w[0]).isdigit():
        u = (j[0] if j else "").upper()
        if u[:1] in "DWMYA" and u:
            o["t"] = odmiana(w[0], {"D": "d", "W": "t", "M": "m", "Y": "r", "A": "r"}[u[0]])
    elif len(w) > 1:
        o["t"] = "różne dla części"
    if not o.get("t"):
        d = sorted({y[:10] for y in x.get("contract-duration-end-date-lot") or []})
        if len(d) == 1:
            o["t"] = "do " + ".".join(d[0].split("-")[::-1])
    g = " ".join(lista_z(x.get("guarantee-required-description-lot")))
    if g:
        o["w"] = wadium(g)
    elif [str(y).lower() for y in x.get("guarantee-required-lot") or []].count("false") and "true" not in [str(y).lower() for y in x["guarantee-required-lot"]]:
        o["w"] = "niewymagane"
    n, v = lista_z(x.get("award-criterion-name-lot")), x.get("award-criterion-number-lot") or []
    try:
        k = [[a.strip()[:90], round(float(b))] for a, b in zip(n, v)]
    except ValueError:
        k = []
    if len(n) == len(v) and sum(b for _, b in k) == 100:
        o["k"] = k[:6]
    elif len(n) == 1 and re.match("cena", n[0], I):
        o["k"] = [["Cena", 100]]
    d = next((y for y in map(doswiadczenie, lista_z(x.get("selection-criterion-description-lot"))) if y), "")
    if d:
        o["d"] = d
    return o


def z_bzp(M, y, dzis, nowy_termin=None, znany=False):
    t, b, cpv = y["orderObject"] or "", y["organizationName"] or "", y["cpvCode"] or ""
    d0 = (y["submittingOffersDate"] or "")[:10]
    d = nowy_termin or d0
    if d < str(dzis) or not (znany or drogowy(t, cpv, b)):      # znany: jest już na liście, także dodany ręcznie
        return None
    op = re.findall(r"4\.2\.2\.\) Krótki opis przedmiotu zamówienia:? (.*?) 4\.2\.[3-9]\.?\)", y["tx"])
    u = re.search(r"3\.1\.\) Adres strony internetowej prowadzonego postępowania:? (\S+)", y["tx"])
    r = wpis(M, y["bzpNumber"], t, b, y["organizationCity"], WOJ.get((y["organizationProvince"] or "")[2:]), d, cpv, op, strona(u[1] if u else "", re.findall(r"https?://\S+", y["tx"])), dzis)
    r["op"] = y["publicationDate"][:10]
    if d0 and d0 != d:
        r["d0"] = d0
    x = re.search(r"4\.1\.2\.\) Numer referencyjny:? (.*?) 4\.1\.3\.\)", y["tx"])
    numer_sprawy(r, x and x[1], y["tenderId"])
    r["sw"] = sw_bzp(y["tx"])
    return r


def z_ted(M, x, dzis):
    t = pol(x.get("title-proc")) or pol(x.get("notice-title"))
    t = t if isinstance(t, str) else " ".join(t)
    b, cpv = (lista_z(x.get("buyer-name")) or [""])[0], (x.get("main-classification-proc") or [""])[0]
    d = max(x.get("deadline-receipt-tender-date-lot") or [""])[:10]
    if d < str(dzis) or not drogowy(t, cpv, b):
        return None
    woj = collections.Counter(NUTS[p[:4]] for p in x.get("place-of-performance-subdiv-lot") or [] if p[:4] in NUTS)
    op = list(dict.fromkeys(lista_z(x.get("description-lot")))) or lista_z(x.get("description-proc"))
    r = wpis(M, "TED " + x["publication-number"], t, b, (lista_z(x.get("organisation-city-buyer")) or [""])[0], woj.most_common(1)[0][0] if woj else None, d, cpv, op, strona((lista_z(x.get("document-url-lot")) or [""])[0], lista_z(x.get("document-url-lot")) + lista_z(x.get("submission-url-lot"))), dzis)
    r["op"] = x["publication-date"][:10]
    numer_sprawy(r, (lista_z(x.get("internal-identifier-proc")) or lista_z(x.get("internal-identifier-lot")) or [""])[0], "")
    r["sw"] = sw_ted(x)
    return r


# ---------------------------------------------------------------- całość
def dopisz(S, L, r, tid):
    """nowy przetarg albo nowa wersja znanego (ten sam numer postępowania)"""
    stary = S["tid"].get(tid)
    znany = L.get(stary) or L.get(r["id"])
    if znany:
        for k in ("sp", "e", "op"):
            if r.get(k) and not (k == "op" and znany.get(k)):
                znany[k] = r[k]
        for k, v in (r.get("sw") or {}).items():
            znany.setdefault("sw", {})[k] = v
        if strona(znany["u"], [r["u"]]) != znany["u"]:
            znany["u"] = r["u"]
        if r["id"].startswith("TED ") and r["id"] != znany["id"] and r["op"] > max(znany.get("op", ""), znany.get("zm", [""])[0]):
            znany["zm"] = [r["op"]]         # nowe ogłoszenie tego samego postępowania w TED = zmiana
    if stary and stary in L:
        zmien_termin(L[stary], r["d"])
        return 0
    if r["id"] in L:
        S["tid"][tid] = r["id"]
        zmien_termin(L[r["id"]], r["d"])
        return 0
    if stary:                               # było na liście, minął termin, a teraz termin jest nowy
        r["id"] = stary
    S["tid"][tid] = r["id"]
    L[r["id"]] = r
    return 1


def zmien_termin(r, d):
    if d and d != r["d"] and d != r.get("d0"):
        r["d0"] = r["d"]                    # poprzedni termin, GeoRyś pokazuje zmianę
        r["d"] = d


def dokumenty(L, dzis):
    """dk = spis plików postępowania prowadzonego w e-Zamówieniach: n liczba, d ostatnia publikacja, u dodane po dniu ogłoszenia (najnowsze pierwsze)"""
    bledy = 0
    for r in L.values():
        m = re.search(r"ezamowienia\.gov\.pl/\S*(ocds-[\w-]+)", r["u"])
        if not m or r["d"] < str(dzis):
            continue
        r["e"] = m[1]
        try:
            x = [f for f in pobierz(PLIKI + m[1], przerwa=.4, proby=2) if f.get("tenderDocumentState") == "Published" and f.get("publishedDate")]
        except Exception as e:                 # zostaje poprzedni spis
            bledy += 1
            if bledy > 5:
                print("dokumenty: przerwane,", e, flush=True)
                return
            continue
        if x:
            x.sort(key=lambda f: f["publishedDate"], reverse=True)
            pierwszy = x[-1]["publishedDate"][:10]
            r["dk"] = {"n": len(x), "d": x[0]["publishedDate"][:16], "u": [[f["publishedDate"][:16], re.sub(r"\s+", " ", f.get("name") or f.get("fileName") or "plik").strip()[:80]] for f in x if f["publishedDate"][:10] > pierwszy][:8]}
        else:
            r.pop("dk", None)
    print("dokumenty:", sum("dk" in r for r in L.values()), "błędy", bledy, flush=True)


def siwz(L, S, M, dzis):
    import dokumenty_siwz
    dokumenty_siwz.uzupelnij(L, S, dzis)


def pomiary(L, S, M, dzis):
    """lm = długość [km] zmierzona na mapie wzdłuż drogi, gdy nie podaje jej ani ogłoszenie, ani dokumenty, a nazwa mówi, gdzie odcinek się zaczyna i kończy"""
    try:
        import pyarrow, shapely  # noqa: F401
    except ImportError:
        print("pomiar: brak pyarrow lub shapely, krok pominięty", flush=True)
        return
    import pomiar
    P, mapa, n = S.setdefault("pom", {}), None, 0
    wies = lambda x: any(m[4] in ("village", "hamlet") for m in M.naz.get(x.lower(), []))
    for r in L.values():
        r.pop("lm", None)
        if r.get("l") or r["k"] in "UM" or not r.get("c") or r["d"] < str(dzis) or not pomiar.odcinek(r["t"]):
            continue
        c = r.get("c0") or r["c"]                    # miejscowość, bo pinezka mogła już stanąć na drodze
        klucz = r["t"] + "|" + str(c)
        if (P.get(r["id"]) or [""])[0] != klucz:
            mapa = mapa or pomiar.Mapa()
            w = pomiar.zmierz(mapa, r["t"], c, (r.get("m") or "").split(",")[0], r["p"] in "gz", wies)
            P[r["id"]] = [klucz, w and w[0]]
            n += 1
        if P[r["id"]][1]:
            r["lm"] = P[r["id"]][1] / 1000
    for i in [i for i in P if i not in L]:
        del P[i]
    print("pomiar: sprawdzone teraz", n, "zmierzone", sum("lm" in r for r in L.values()), flush=True)


def na_drodze(L, S, M, dzis):
    """c = miejsce na drodze o numerze lub ulicy z nazwy (c0 = miejscowość, na = nazwa drogi, pusta gdy nie ma jej w danych mapy)"""
    try:
        import pyarrow  # noqa: F401
    except ImportError:
        print("na drodze: brak pyarrow, krok pominięty", flush=True)
        return
    import na_drodze as krok
    krok.przesun(L, S, dzis)


def main():
    dzis = D.datetime.now(D.timezone(D.timedelta(hours=1))).date()
    S = json.loads((TU / "stan.json").read_text("utf-8")) if (TU / "stan.json").exists() else {"tid": {}, "wyn": {}, "do": {}}
    P = json.loads((TU / "lista.json").read_text("utf-8"))
    L = {r["id"]: r for r in P["l"]}
    wym = D.date.fromisoformat(sys.argv[sys.argv.index("--od") + 1]) if "--od" in sys.argv else None
    M, Z, przed = Miejsca(), P.get("zr") or {}, len(L)
    teraz = D.datetime.now(D.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")

    def zrodlo(klucz, praca):
        od = wym or D.date.fromisoformat(S["do"].get(klucz, str(dzis - D.timedelta(3)))) - D.timedelta(1)
        try:
            n = praca(max(od, dzis - D.timedelta(75)))
            S["do"][klucz] = str(dzis)
            Z[klucz] = {"ok": teraz, "proba": teraz}
            print(klucz, "od", od, "nowych", n, flush=True)
        except Exception as e:                # jedno źródło nie działa: reszta listy powstaje dalej
            print(klucz, "BŁĄD", e, flush=True)
            Z[klucz] = {"ok": (Z.get(klucz) or {}).get("ok"), "proba": teraz, "blad": str(e)[:160]}

    def praca_bzp(od):
        zmiany, opisy, n = {}, {}, 0
        for y in bzp("NoticeUpdateNotice", od, dzis):
            nr = re.search(r"3\.2\.\) Numer zmienianego ogłoszenia w BZP: (\d{4}/BZP \d+)", y["tx"])
            t = re.findall(r"8\.1\. Termin składania ofert Przed zmianą: \S+(?: \S+)? Po zmianie: (\d{4}-\d\d-\d\d)", y["tx"])
            if nr and t:
                zmiany[nr[1]] = t[-1]
            if nr:
                co = [re.sub(r"^(?:SEKCJA [IVX]+\s*[–-]?\s*)?[\d.)\s]*", "", a).strip(" :") for a in re.findall(r"dodać lub zmienić:? (.{3,90}?) Przed zmianą", y["tx"])]
                opisy[nr[1]] = [y["publicationDate"][:10], ", ".join(list(dict.fromkeys(a[:1].lower() + a[1:] for a in co if a and not re.match("numer planu|termin otwarcia|termin związania", a, re.I)))[:4])]
        for y in bzp("ContractNotice", od, dzis):
            r = z_bzp(M, y, dzis, zmiany.get(y["bzpNumber"]), y["bzpNumber"] in L)
            if r:
                n += dopisz(S, L, r, y["tenderId"])
        for i, d in zmiany.items():
            if i in L:
                zmien_termin(L[i], d)
        for i, o in opisy.items():
            if i in L and o[0] >= L[i].get("zm", [""])[0]:
                L[i]["zm"] = o                  # dzień ostatniej zmiany ogłoszenia i czego dotyczyła
        for y in bzp("TenderResultNotice", od, dzis):
            i = S["tid"].get(y["tenderId"])
            if i:
                w = [x for x in (y["procedureResult"] or "").split(";") if x]
                S["wyn"][i] = ["u" if w and all(x == "uniewaznienie" for x in w) else "c" if "uniewaznienie" in w else "z", y["publicationDate"][:10]]
        return n

    def praca_ted(od):
        n = 0
        for x in sorted(ted(od, dzis, "notice-type IN (cn-standard cn-social)", POLA), key=lambda x: x["publication-date"]):
            r = z_ted(M, x, dzis)
            if r:
                n += dopisz(S, L, r, x["procedure-identifier"])
        for x in ted(od, dzis, "notice-type IN (can-standard can-social)", ["publication-number", "procedure-identifier", "winner-selection-status", "publication-date"]):
            i = S["tid"].get(x.get("procedure-identifier"))
            if i:
                w = x.get("winner-selection-status") or []
                S["wyn"][i] = ["u" if w and all(a == "clos-nw" for a in w) else "c" if "clos-nw" in w else "z", x["publication-date"][:10]]
        return n

    zrodlo("bzp", praca_bzp)
    zrodlo("ted", praca_ted)
    dokumenty(L, dzis)
    for nazwa, krok in (("SIWZ", siwz), ("pomiar", pomiary), ("na drodze", na_drodze)):
        try:
            krok(L, S, M, dzis)
        except Exception as e:                # dodatki nie mogą zatrzymać listy
            print(nazwa, "BŁĄD", repr(e)[:200], flush=True)
    granica = str(dzis - D.timedelta(180))
    S["wyn"] = {i: w for i, w in S["wyn"].items() if w[1] >= granica}
    l = sorted((r for r in L.values() if r["d"] >= str(dzis) and S["wyn"].get(r["id"], [""])[0] != "u"), key=lambda r: (r["d"], r["id"]))
    zyje = {r["id"] for r in l} | set(S["wyn"])
    stare = S.setdefault("po", {})             # kiedy zniknął z listy; pamiętany pół roku, żeby rozpoznać wynik
    for t, i in list(S["tid"].items()):
        if i in zyje:
            stare.pop(i, None)
        elif stare.setdefault(i, str(dzis)) < granica:
            del S["tid"][t], stare[i]
    if przed > 100 and len(l) < przed * .5:
        sys.exit(f"Lista skurczyła się z {przed} do {len(l)}. Nic nie zapisano.")
    zapisz(l, S, Z, dzis, teraz)
    print("razem", len(l))


def zapisz(l, S, Z, dzis, teraz):
    P = {"wer": 1, "stan": str(dzis), "kiedy": teraz, "zr": Z, "wyn": S["wyn"], "l": l}
    (TU / "lista.json").write_text(json.dumps(P, ensure_ascii=False, separators=(",", ":")).replace('{"id"', '\n{"id"'), "utf-8")
    (TU / "stan.json").write_text(json.dumps(S, ensure_ascii=False, indent=0, sort_keys=True), "utf-8")


if __name__ == "__main__":
    main()
