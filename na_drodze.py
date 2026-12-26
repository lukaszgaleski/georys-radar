"""Pinezka na drodze: przesuwa położenie przetargu ze środka miejscowości na drogę o numerze albo na ulicę z nazwy przetargu.

Przebiegi dróg: OpenStreetMap przez Overture Maps (licencja ODbL), jak w pomiar.py. Wymaga pyarrow.
Pola przetargu: c = położenie pinezki, c0 = miejscowość (przed przesunięciem), na = droga, na której stoi pinezka
(pusty tekst: numer lub ulica są w nazwie, ale nie ma ich w danych mapy w tej okolicy, pinezka zostaje w miejscowości).
"""
import re
import time

import pomiar
from pomiar import odl

I = re.I
ZASIEG = {"t": 9, "m": 3.5, "o": 9, "z": 9, "g": 9}        # [km] jak daleko od miejscowości szukać, według dokładności miejsca


def numer(r):
    """numer drogi jak w danych mapy: DK32, DW305, S10, A2, 1234G"""
    n = re.sub(r"[\s-]", "", r.get("dr") or "").upper()
    return n if re.fullmatch(r"(?:DK|DW|S|A)\d{1,3}[A-Z]?|\d{4}[A-Z]|\d{6}[A-Z]", n) else ""


def ulice(t):
    """ulice z nazwy przetargu, najwyżej trzy; adres budynku i siedziby pomijany"""
    w = []
    for m in re.finditer(pomiar.ULICA, t):
        if m[1][0].isupper() and pomiar.slowa(m[1]) and m[1] not in w:
            w.append(("r" if m[0][:4].lower() == "rond" else "u", m[1].strip()))
    return w[:3]


def najblizej(c, l):
    """punkt łamanej l najbliżej punktu c i odległość [m]"""
    import math
    k, naj = math.cos(math.radians(c[0])), (9e9, None)
    for p, q in zip(l, l[1:]):
        dy, dx = q[0] - p[0], (q[1] - p[1]) * k
        s = dy * dy + dx * dx
        u = max(0, min(1, ((c[0] - p[0]) * dy + (c[1] - p[1]) * k * dx) / s)) if s else 0
        x = (p[0] + u * (q[0] - p[0]), p[1] + u * (q[1] - p[1]))
        d = odl(c, x)
        if d < naj[0]:
            naj = d, x
    return naj


def srodek_ulicy(c, X):
    """ulica: środek jej kawałka najbliższego miejscowości (kawałki do 300 m od siebie to jedna ulica)"""
    X = sorted(X, key=lambda l: najblizej(c, l)[0])
    grupa, reszta, bylo = [X[0]], X[1:], True
    while bylo:
        bylo = False
        for l in reszta[:]:
            if any(abs(a[0] - b[0]) < .003 and odl(a, b) < 300 for g in grupa for a in (g[0], g[-1]) for b in (l[0], l[-1])):
                grupa.append(l)
                reszta.remove(l)
                bylo = True
    V = [v for l in grupa for v in l]
    s = (min(v[0] for v in V) + max(v[0] for v in V)) / 2, (min(v[1] for v in V) + max(v[1] for v in V)) / 2
    return min((najblizej(s, l) for l in grupa), key=lambda x: x[0])[1]


def znajdz(M, c, r, promien, nr, ul):
    """(punkt, nazwa drogi) albo nic"""
    B = [c[0] - promien / 111, c[0] + promien / 111, c[1] - promien / 68, c[1] + promien / 68]
    D = M.drogi(B)
    if nr:
        X = [najblizej(c, l) for _, s, l in D if nr in s]
        X = [x for x in X if x[0] <= promien * 1000]
        if X:
            return min(X, key=lambda x: x[0])[1], nr
    for rodzaj, u in ul:
        X = [(n, l) for n, _, l in D if n and pomiar.pasuje(n, u) and (n[:5].lower() == "rondo") == (rodzaj == "r")]
        if "-" not in u:                                     # „Głogowska” to nie „Racula-Głogowska”, gdy jest też zwykła Głogowska
            X = [x for x in X if "-" not in x[0]] or X
        if X:
            n = min(X, key=lambda x: najblizej(c, x[1])[0])[0]
            return srodek_ulicy(c, [l for m, l in X if m == n]), n if rodzaj == "r" else "ul. " + n if not re.match(r"(?:ul|al|pl)\w*\.? |Rynek|Plac|Aleja|Trakt|Szosa|Osiedle", n, I) else n
    return None


def przesun(L, S, dzis, limit=45 * 60):
    P, mapa, n, t0 = S.setdefault("na", {}), None, 0, time.time()
    praca = []
    for r in L.values():
        if not r.get("c") or r["d"] < str(dzis):
            continue
        nr, ul = numer(r), ulice(r["t"])
        if not nr and not ul:
            for x in [r] + (r.get("cc") or []):       # nazwa zmieniona, drogi już w niej nie ma
                if "c0" in x:
                    x["c"] = x.pop("c0")
            r.pop("na", None)
            P.pop(r["id"], None)
            continue
        cc = [x.get("c0") or x["c"] for x in r.get("cc") or []]
        c = r.get("c0") or r["c"]
        klucz = f"{nr}|{ul}|{c}|{cc}|{r['p']}"
        if (P.get(r["id"]) or [""])[0] != klucz:
            praca.append((round(c[0]), round(c[1]), r["id"], klucz, nr, ul, c, cc))
    for _, _, i, klucz, nr, ul, c, cc in sorted(praca):
        if time.time() - t0 > limit:
            print("na drodze: resztę dokończy następny bieg", flush=True)
            break
        mapa = mapa or pomiar.Mapa()
        r = L[i]
        w = [znajdz(mapa, x, r, 3.5, nr, ul if len(cc) == 1 else []) for x in cc] if cc else [znajdz(mapa, c, r, ZASIEG.get(r["p"], 4), nr, ul)]
        P[i] = [klucz, [x and [round(x[0][0], 5), round(x[0][1], 5)] for x in w], next((x[1] for x in w if x), "")]
        n += 1
        if n % 50 == 0:
            print("  na drodze:", n, "z", len(praca), round(time.time() - t0), "s", flush=True)
    for r in L.values():
        if r["id"] not in P:
            continue
        w = P[r["id"]]
        cele = r.get("cc") or [r]
        for x, p in zip(cele, w[1]):
            if p:
                x.setdefault("c0", x["c"])
                x["c"] = p
            elif "c0" in x:
                x["c"] = x.pop("c0")
        if r.get("cc"):
            r.setdefault("c0", r["c"])
            r["c"] = r["cc"][0]["c"]
        r["na"] = w[2]
    for i in [i for i in P if i not in L]:
        del P[i]
    print("na drodze: sprawdzone teraz", n, "przesunięte", sum(bool(r.get("na")) for r in L.values()), "bez drogi w danych", sum(r.get("na") == "" for r in L.values()), flush=True)
