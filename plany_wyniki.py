#!/usr/bin/env python3
"""Planowane i zakończone przetargi drogowe dla modułu Radar w GeoRysiu (od 3.72).

planowane.json    pozycje planów postępowań z Biuletynu Zamówień Publicznych, których termin wszczęcia jeszcze nie minął
                  i których postępowania jeszcze nie ogłoszono,
zakonczone.json   ogłoszenia o wyniku z BZP i TED z ostatnich 60 dni: wartość umowy, liczba ofert, wykonawca,
stan_plany.json   pamięć automatu.

Źródła jak w uloz.py: oficjalne, bezpłatne, bez logowania. Wyniki oddaje opisana usługa BZP. Planów ona nie oddaje, dlatego są
czytane z publicznej wyszukiwarki BZP (strefa ogólna e-Zamówień), najwyżej 30 zapytań na minutę i tylko nowe wersje planów.
Uruchamia go workflow po uloz.py; błąd tutaj nie zatrzymuje listy trwających.

    python plany_wyniki.py             od ostatniego udanego razu
    python plany_wyniki.py --start     pierwszy raz: plany zarządców dróg z całego roku, pozostałe z 21 dni, wyniki z 60 dni
"""
import collections, datetime as D, json, re, sys, time, urllib.parse as P
import uloz as Z

TU = Z.TU
TABLICA = "https://ezamowienia.gov.pl/mo-board/api/v1/Board/"
DNI = 60                    # ile dni wstecz sięga lista zakończonych
LIMIT = 40 * 60             # najdłuższy czas czytania planów w jednym biegu [s]; resztę dokończy następny
RZYM = {"I": 1, "II": 2, "III": 3, "IV": 4}
OSTATNI = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}


def wczytaj(n, brak):
    p = TU / n
    return json.loads(p.read_text("utf-8")) if p.exists() else brak


def liczba(t):
    """„1 219 512,20 PLN” → 1219512; inna waluta albo brak = 0"""
    m = re.search(r"(\d[\d \xa0.]*)(?:,\d+)?\s*(?:PLN|zł)", t or "")
    return int(re.sub(r"\D", "", m[1]) or 0) if m else 0


# ---------------------------------------------------------------- planowane
def spis_planow(od, do, zamawiajacy=""):
    """najnowsze wersje planów opublikowane w podanych dniach"""
    s = 1
    while True:
        q = P.urlencode({"noticeType": "TenderPlanNotice", "publicationDateFrom": f"{od}T00:00:00.000Z", "publicationDateTo": f"{do}T23:59:59.000Z",
                         "SortingColumnName": "PublicationDate", "SortingDirection": "ASC", "PageNumber": s, "PageSize": 100, **({"organizationName": zamawiajacy} if zamawiajacy else {})})
        x = Z.pobierz(TABLICA + "Search?" + q)
        yield from x
        if not x:
            return
        s += 1


def termin(t):
    """przewidywany termin wszczęcia → (rok, kwartał) albo None"""
    m = re.search(r"\b(IV|I{1,3})\b\s*(?:kwartał|kw\.?)\s*(\d{4})", t, re.I)
    if m:
        return int(m[2]), RZYM[m[1].upper()]
    m = re.search(r"\b(\d{4})-(\d\d)\b", t) or re.search(r"\b(\d\d)[./-](\d{4})\b", t)
    if m:
        r, k = (int(m[1]), int(m[2])) if len(m[1]) == 4 else (int(m[2]), int(m[1]))
        return (r, (k + 2) // 3) if 1 <= k <= 12 else None
    return None


def pozycje(h):
    """wiersze planu: [numer, dział 1–3, przedmiot, tryb, wartość, termin, aktualizacja]"""
    for w in re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S):
        k = [Z.tekst(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", w, re.S)]
        if len(k) >= 6 and re.fullmatch(r"\d\.\d\.\d+\.?", k[0]):
            yield k[0].strip("."), k[0][2], k[1], k[2], k[3], k[4], k[6] if len(k) > 6 else ""


def czytaj_plan(M, y, dzis):
    x = Z.pobierz(TABLICA + "GetNoticeQuery?noticeNumber=" + P.quote(y["noticeNumber"], safe=""))
    h, l = x.get("html") or "", []
    if not h:
        raise RuntimeError("pusty plan " + y["noticeNumber"])
    b, woj = re.sub(r"\s+", " ", y["organizationName"] or "").strip(), Z.WOJ.get((y["organizationProvince"] or "")[2:])
    kod = y["bzpNumber"].replace("BZP ", "")
    for nr, dzial, t, tryb, wart, kiedy, zmiana in pozycje(h):
        q = termin(kiedy)
        if dzial == "2" or not q or f"{q[0]}-{OSTATNI[q[1]]}" < str(dzis) or re.search(r"rezygn|usuni[ęe]|wykreśl|odstąp", zmiana, re.I) or not Z.drogowy(t, "", b):
            continue
        r = Z.wpis(M, f"{kod} {nr}", t, b, y["organizationCity"], woj, f"{q[0]}-{OSTATNI[q[1]]}", "", [], "", dzis)
        r.update(q=[q[0], q[1]], op=y["publicationDate"][:10], pl=y["noticeNumber"])
        v = liczba(wart)
        if v:
            r["wa"] = v
        if re.search(r"negocjac|wolnej ręki|konkurs|dialog", tryb, re.I):
            r["tr"] = re.search(r"negocjac\w*|wolnej ręki|konkurs\w*|dialog\w*", tryb, re.I)[0].lower()
        del r["u"]
        l.append(r)
    return kod, l


def planowane(M, S, L, od, dzis, start):
    czeka = S.setdefault("czeka", {})                       # plany do przeczytania: {numer bez wersji: wpis z wyszukiwarki}
    def dodaj(spis):
        for y in spis:
            k = {n: y.get(n) for n in ("noticeNumber", "bzpNumber", "publicationDate", "organizationName", "organizationCity", "organizationProvince", "objectId")}
            if (S["plany"].get(y["bzpNumber"]) or "") < y["noticeNumber"] and (czeka.get(y["bzpNumber"]) or k)["noticeNumber"] <= y["noticeNumber"]:
                czeka[y["bzpNumber"]] = k
    if start:
        for n in ("Dróg", "Drogow", "Drogi", "Infrastruktury", "Generalna Dyrekcja"):
            dodaj(spis_planow(D.date(dzis.year - (dzis.month < 3), 1, 1), dzis, n))
        od = dzis - D.timedelta(21)
    dodaj(spis_planow(od, dzis))
    t0, n = time.time(), 0
    pilne = lambda y: (not Z.ZARZADCA.search(y["organizationName"] or "") and not re.search(r"Dyrekcj|Zarząd Dr", y["organizationName"] or "", re.I), y["publicationDate"])
    print("planów do przeczytania:", len(czeka), flush=True)
    for y in sorted(czeka.values(), key=pilne):
        if time.time() - t0 > LIMIT:
            print("plany: resztę dokończy następny bieg,", len(czeka), flush=True)
            break
        kod, l = czytaj_plan(M, y, dzis)
        for i in [i for i in L if i.startswith(kod + " ")]:
            if i not in {r["id"] for r in l}:
                del L[i]
        for r in l:
            if r["id"] in L:
                r["j"] = L[r["id"]]["j"]
            L[r["id"]] = r
        S["plany"][y["bzpNumber"]] = y["noticeNumber"]
        del czeka[y["bzpNumber"]]
        n += 1
    return n


def ogloszone(S, y, dzis):
    """pozycja planu, dla której postępowanie już ogłoszono: znika z planowanych"""
    m = re.search(r"Numer planu postępowań w BZP: (\d{4}/BZP \d+)/\d+/P", y["tx"])
    p = re.search(r"Identyfikator pozycji planu postępowań: (\d\.\d\.\d+)", y["tx"])
    if m and p:
        S["ogl"][m[1].replace("BZP ", "") + " " + p[1]] = str(dzis)


# ---------------------------------------------------------------- zakończone
def suma(l):
    v = [liczba(x) for x in l]
    return sum(v)


def firmy(l):
    return list(dict.fromkeys(re.sub(r"\s+", " ", x).strip(" ,-") for x in l if x and x.strip()))[:4]


def wynik(r, wy, um, of, wyk, d, umowa=""):
    r.update(wy=wy)
    if um:
        r["um"] = um
    if of:
        r["of"] = of
    if wyk:
        r["wyk"] = wyk
    if umowa:
        r["du"] = umowa
    for k in ("j", "u"):                    # dzień wyniku jest w polu d
        r.pop(k, None)
    return r


def z_bzp(M, y, dzis):
    t, b, cpv, tx = y["orderObject"] or "", y["organizationName"] or "", y["cpvCode"] or "", y["tx"]
    if not Z.drogowy(t, cpv, b):
        return None
    d = y["publicationDate"][:10]
    op = re.findall(r"4\.5\.1\.\) Krótki opis przedmiotu zamówienia:? (.*?) 4\.5\.[2-9]\.?\)", tx)
    r = Z.wpis(M, y["bzpNumber"], t, b, y["organizationCity"], Z.WOJ.get((y["organizationProvince"] or "")[2:]), d, cpv, op, "", dzis)
    w = [x for x in (y["procedureResult"] or "").split(";") if x]
    wy = "u" if w and all(x == "uniewaznienie" for x in w) else "c" if "uniewaznienie" in w else "z"
    o = [int(x) for x in re.findall(r"6\.1\.\) Liczba otrzymanych ofert lub wniosków: (\d+)", tx)]
    um = re.findall(r"8\.2\.\) Wartość umowy/umowy ramowej: ([\d .,\xa0]+\w+)", tx)
    daty = re.findall(r"8\.1\.\) Data zawarcia umowy: (\d{4}-\d\d-\d\d)", tx)
    r = wynik(r, wy, suma(um), o, firmy(re.findall(r"7\.3\.1\) Nazwa \(firma\) wykonawcy, któremu udzielono zamówienia: (.*?) 7\.3\.2\)", tx)), d, max(daty) if daty else "")
    r["of"] = (sum(o) if len(o) == 1 else o[:12]) if o else None
    if r["of"] is None:
        del r["of"]
    if wy == "u":
        m = re.search(r"5\.2\.?1?\.?\) Podstawa prawna unieważnienia postępowania:? (.{3,160}?) (?:5\.2\.|SEKCJA)", tx)
        if m:
            r["pu"] = m[1].strip()
    x = re.search(r"(?:Numer referencyjny|4\.1\.\) Numer referencyjny):? (.*?) 4\.\d", tx)
    Z.numer_sprawy(r, x and x[1], y["tenderId"])
    return r


POLA = ["publication-number", "notice-title", "title-proc", "description-proc", "description-lot", "buyer-name", "winner-name", "total-value", "total-value-cur", "received-submissions-type-code", "received-submissions-type-val", "winner-selection-status",
        "procedure-identifier", "main-classification-proc", "organisation-city-buyer", "place-of-performance-subdiv-lot", "publication-date", "internal-identifier-proc", "contract-conclusion-date"]


def z_ted(M, x, dzis):
    t = Z.pol(x.get("title-proc")) or Z.pol(x.get("notice-title"))
    t = t if isinstance(t, str) else " ".join(t)
    b, cpv = (Z.lista_z(x.get("buyer-name")) or [""])[0], (x.get("main-classification-proc") or [""])[0]
    if not Z.drogowy(t, cpv, b):
        return None
    d = x["publication-date"][:10]
    woj = collections.Counter(Z.NUTS[p[:4]] for p in x.get("place-of-performance-subdiv-lot") or [] if p[:4] in Z.NUTS)
    op = list(dict.fromkeys(Z.lista_z(x.get("description-lot")))) or Z.lista_z(x.get("description-proc"))
    r = Z.wpis(M, "TED " + x["publication-number"], t, b, (Z.lista_z(x.get("organisation-city-buyer")) or [""])[0], woj.most_common(1)[0][0] if woj else None, d, cpv, op, "", dzis)
    w = x.get("winner-selection-status") or []
    kod, ile = x.get("received-submissions-type-code") or [], x.get("received-submissions-type-val") or []
    o = [int(v) for k, v in zip(kod, ile) if k == "tenders" and str(v).isdigit()] if len(kod) == len(ile) else []
    zl = x.get("total-value") if (lambda c: not c or "PLN" in c)(x.get("total-value-cur")) else 0
    um = max((s[:10] for s in x.get("contract-conclusion-date") or []), default="")
    r = wynik(r, "u" if w and all(a == "clos-nw" for a in w) else "c" if "clos-nw" in w else "z", round(float(zl or 0)), None, firmy(Z.lista_z(x.get("winner-name"))), d, um)
    if o:
        r["of"] = o[0] if len(o) == 1 else o[:12]
    Z.numer_sprawy(r, (Z.lista_z(x.get("internal-identifier-proc")) or [""])[0], "")
    return r


def zakonczone(M, S, L, od, dzis):
    n = 0
    for y in Z.bzp("ContractNotice", od, dzis):
        ogloszone(S, y, dzis)
    for y in Z.bzp("TenderResultNotice", od, dzis):
        ogloszone(S, y, dzis)
        r = z_bzp(M, y, dzis)
        if r:
            n += r["id"] not in L
            L[r["id"]] = r
    return n


def zakonczone_ted(M, L, od, dzis):
    n = 0
    for x in Z.ted(od, dzis, "notice-type IN (can-standard can-social)", POLA):
        r = z_ted(M, x, dzis)
        if r:
            n += r["id"] not in L
            L[r["id"]] = r
    return n


# ---------------------------------------------------------------- całość
def zapisz(n, l, zr, dzis, teraz):
    j = {"wer": 1, "stan": str(dzis), "kiedy": teraz, "zr": zr, "l": l}
    (TU / n).write_text(json.dumps(j, ensure_ascii=False, separators=(",", ":")).replace('{"id"', '\n{"id"'), "utf-8")


def main():
    dzis = D.datetime.now(D.timezone(D.timedelta(hours=1))).date()
    teraz, start, M = D.datetime.now(D.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "--start" in sys.argv, Z.Miejsca()
    S = wczytaj("stan_plany.json", {"do": {}, "plany": {}, "ogl": {}, "czeka": {}})
    A, B = wczytaj("planowane.json", {"l": [], "zr": {}}), wczytaj("zakonczone.json", {"l": [], "zr": {}})
    LP, LZ = {r["id"]: r for r in A["l"]}, {r["id"]: r for r in B["l"]}

    def zrodlo(klucz, zr, praca):
        od = dzis - D.timedelta(DNI) if start else max(dzis - D.timedelta(DNI), D.date.fromisoformat(S["do"].get(klucz, str(dzis - D.timedelta(3)))) - D.timedelta(1))
        try:
            n = praca(od)
            S["do"][klucz] = str(dzis)
            zr[klucz] = {"ok": teraz, "proba": teraz}
            print(klucz, "od", od, "nowych", n, flush=True)
        except Exception as e:
            print(klucz, "BŁĄD", repr(e)[:300], flush=True)
            zr[klucz] = {"ok": (zr.get(klucz) or {}).get("ok"), "proba": teraz, "blad": str(e)[:160]}

    def zapis():
        granica = str(dzis - D.timedelta(DNI))
        S["ogl"] = {i: d for i, d in S["ogl"].items() if d >= str(dzis - D.timedelta(400))}
        lp = sorted((r for r in LP.values() if r["d"] >= str(dzis) and r["id"] not in S["ogl"]), key=lambda r: (r["d"], r["id"]))
        lz = sorted((r for r in LZ.values() if r["d"] >= granica), key=lambda r: (r["d"], r["id"]), reverse=True)
        zapisz("planowane.json", lp, A["zr"], dzis, teraz)
        zapisz("zakonczone.json", lz, B["zr"], dzis, teraz)
        (TU / "stan_plany.json").write_text(json.dumps(S, ensure_ascii=False, indent=0, sort_keys=True), "utf-8")
        return len(lp), len(lz)

    tylko = next((a[8:] for a in sys.argv if a.startswith("--tylko=")), "")
    if tylko in ("", "wyniki"):
        zrodlo("bzp", B["zr"], lambda od: zakonczone(M, S, LZ, od, dzis))
        zrodlo("ted", B["zr"], lambda od: zakonczone_ted(M, LZ, od, dzis))
        zapis()
    if tylko in ("", "plany"):
        zrodlo("plany", A["zr"], lambda od: planowane(M, S, LP, od, dzis, start))
    lp, lz = zapis()
    print("planowane", lp, "zakończone", lz)


if __name__ == "__main__":
    main()
