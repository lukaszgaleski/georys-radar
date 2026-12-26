"""Pomiar odcinka „od … do …” wzdłuż drogi, na przebiegach z OpenStreetMap (przez Overture Maps, licencja ODbL).

Mierzy tylko wtedy, gdy w nazwie przetargu są oba końce odcinka i da się je jednoznacznie znaleźć na mapie:
skrzyżowanie z ulicą albo drogą o numerze, rondo, granica miasta, gminy, powiatu lub województwa.
W każdym innym razie wynik jest pusty. Nigdy nie mierzy w linii prostej.
Wymaga pyarrow i shapely; bez nich lista powstaje dalej, tylko bez pomiarów.
"""
import heapq, io, math, re, struct, urllib.request as U
from concurrent.futures import ThreadPoolExecutor

S3 = "https://overturemaps-us-west-2.s3.amazonaws.com/"
I = re.I


class Plik(io.RawIOBase):
    """plik w sieci czytany kawałkami (zapytania z nagłówkiem Range)"""
    def __init__(self, adres, n):
        self.a, self.n, self.p = adres, n, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def seek(self, o, w=0):
        self.p = o if w == 0 else self.p + o if w == 1 else self.n + o
        return self.p

    def tell(self):
        return self.p

    def readinto(self, b):
        k = min(len(b), self.n - self.p)
        if k <= 0:
            return 0
        for proba in range(4):
            try:
                with U.urlopen(U.Request(self.a, headers={"Range": f"bytes={self.p}-{self.p + k - 1}"}), timeout=60) as o:
                    d = o.read()
                break
            except Exception:
                if proba == 3:
                    raise
        b[:len(d)] = d
        self.p += len(d)
        return len(d)


def odl(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2)) * 111320
    return math.hypot((a[1] - b[1]) * k, (a[0] - b[0]) * 111195)


class Mapa:
    """przebiegi dróg i granice, doczytywane tylko z okolic potrzebnych punktów"""
    def __init__(self):
        import pyarrow.parquet as pq
        self.pq, self.wyd, self.spis, self.pam = pq, "", {}, {}
        x = U.urlopen(S3 + "?list-type=2&prefix=release/&delimiter=/", timeout=30).read().decode()
        self.wyd = sorted(re.findall(r"<Prefix>release/([\d.-]+)/</Prefix>", x))[-1]
        self.spis = {"s": self._spis("theme=transportation/type=segment/"), "g": self._spis("theme=divisions/type=division_area/")}

    def _otworz(self, k, n):
        return self.pq.ParquetFile(io.BufferedReader(Plik(S3 + k, n), 1 << 20))

    def _spis(self, typ):
        x = U.urlopen(f"{S3}?list-type=2&prefix=release/{self.wyd}/{typ}", timeout=30).read().decode()

        def jeden(a):
            k, n = a[0], int(a[1])
            m, w = self._otworz(k, n).metadata, []
            ix = {m.row_group(0).column(i).path_in_schema: i for i in range(m.num_columns)}
            for i in range(m.num_row_groups):
                s = lambda c: m.row_group(i).column(ix[c]).statistics
                b = (s("bbox.ymin").min, s("bbox.ymax").max, s("bbox.xmin").min, s("bbox.xmax").max)
                if b[0] < 54.9 and b[1] > 48.9 and b[2] < 24.2 and b[3] > 14:
                    w.append((k, n, i, b))
            return w
        with ThreadPoolExecutor(12) as e:
            return [q for w in e.map(jeden, re.findall(r"<Key>([^<]+\.parquet)</Key>.*?<Size>(\d+)", x)) for q in w]

    def _grupa(self, q, kol, b):
        """wiersze jednej części pliku, które zahaczają o prostokąt b"""
        import pyarrow.compute as pc
        if q[:3] not in self.pam:
            if len(self.pam) > 40:
                self.pam.clear()
            self.pam[q[:3]] = self._czytaj(q, kol + ["bbox"])
        t = self.pam[q[:3]]
        x = lambda k: pc.struct_field(t["bbox"], k)
        t = t.filter(pc.and_(pc.and_(pc.less(x("ymin"), b[1]), pc.greater(x("ymax"), b[0])), pc.and_(pc.less(x("xmin"), b[3]), pc.greater(x("xmax"), b[2]))))
        return zip(*[t[k].to_pylist() for k in kol])

    def _czytaj(self, q, kol):
        return self._otworz(q[0], q[1]).read_row_group(q[2], columns=kol)

    def _wczytaj(self, W, kol):
        """części plików czytane po kilka naraz"""
        import pyarrow  # noqa: F401
        W = [q for q in W if q[:3] not in self.pam]
        with ThreadPoolExecutor(6) as e:
            for q, t in zip(W, e.map(lambda q: self._czytaj(q, kol + ["bbox"]), W)):
                self.pam[q[:3]] = t

    def _dla(self, co, b):
        return [q for q in self.spis[co] if q[3][0] < b[1] and q[3][1] > b[0] and q[3][2] < b[3] and q[3][3] > b[2]]

    def drogi(self, b):
        """odcinki dróg w prostokącie b = [szer. min, max, dł. min, max]: (nazwa, {numery}, [(szer., dł.), …])"""
        W, kol = [], ["subtype", "class", "names", "routes", "geometry"]
        if len(self.pam) > 40:
            self.pam.clear()
        self._wczytaj(self._dla("s", b), kol)
        for q in self._dla("s", b):
            for st, kl, nm, ro, g in self._grupa(q, kol, b):
                if st != "road" or not (nm or ro) or kl in ("steps", "sidewalk", "crosswalk", "footway", "cycleway", "path"):
                    continue
                e = "<" if g[0] else ">"
                n = struct.unpack_from(e + "I", g, 5)[0]
                v = struct.unpack_from(f"{e}{2 * n}d", g, 9)
                l = [(round(v[i + 1], 6), round(v[i], 6)) for i in range(0, 2 * n, 2)]
                if b[0] <= l[0][0] <= b[1] and b[2] <= l[0][1] <= b[3]:
                    W.append(((nm or {}).get("primary") or "", numery(ro), l))
        return W

    def granice(self, b, rodzaj):
        import shapely
        W = []
        for q in self._dla("g", b):
            for st, nm, g in self._grupa(q, ["subtype", "names", "geometry"], b):
                if st == rodzaj:
                    W.append(((nm or {}).get("primary") or "", shapely.from_wkb(g)))
        return W


def numery(ro):
    W = set()
    for x in ro or []:
        n = re.sub(r"\s", "", x.get("ref") or "").upper()
        s = (x.get("network") or "").lower()
        if re.fullmatch(r"[AS]\d{1,2}[A-Z]?|\d{4}[A-Z]|\d{6}[A-Z]", n):
            W.add(n)
        elif s.startswith("pl:national") and re.fullmatch(r"\d{1,2}[A-Z]?", n):
            W.add("DK" + n)
        elif s.startswith("pl:regional") and re.fullmatch(r"\d{3}", n):
            W.add("DW" + n)
    return W


# ---------------------------------------------------------------- nazwy ulic odmienione przez przypadki
SKR = set("ul ulicy ulica ulicą ulice al alei aleja aleją aleje pl placu plac św świętego świętej gen generała ks księdza dr doktora prof profesora mjr majora płk pułkownika por kpt marsz marszałka bp biskupa abp hr im rondo ronda ronem os osiedle im. imienia".split())


def slowa(n):
    return [w for w in re.findall(r"[^\W_]+", n.lower()) if w not in SKR and (len(w) > 2 or w in ("ii", "iii", "iv", "vi", "xx") or w.isdigit())]


def pasuje(nazwa_mapy, nazwa_tekst):
    """„Leszczyńska” i „Leszczyńskiej”, „Generała Kazimierza Pułaskiego” i „Gen. K. Pułaskiego”"""
    a, b = slowa(nazwa_mapy), slowa(nazwa_tekst)
    if not a or not b:
        return False

    def to(x, y):
        k = 0
        while k < min(len(x), len(y)) and x[k] == y[k]:
            k += 1
        return x == y or (k >= 3 and len(x) - k <= 3 and len(y) - k <= 4 and k >= min(len(x), len(y)) - 2)
    return any(to(a[-1], y) for y in b) and all(any(to(x, y) for x in a) for y in b)


# ---------------------------------------------------------------- końce odcinka z nazwy przetargu
W = "A-ZĄĆĘŁŃÓŚŹŻ"
ULICA = r"(?i:ul(?:ic\w*|\.)|al(?:ej\w*|\.)|pl(?:ac\w*|\.)|rond\w*)\s*((?:[" + W + r"][\w.]*|\d+)(?:[ -](?:[" + W + r"][\w.]*|i(?= [" + W + r"])|\d+\b))*)"
NUMER = r"(?:(DK|DW|DP|DG|S|A|drog\w+ (?:krajow|wojew[oó]dzk|powiatow|gminn|ekspresow)\w+)\s*(?:nr\.?\s*)?)(\d{1,6}(?-i:\s?[A-Z](?![\w.]))?)\b"
GRANICA = r"granic\w* (?:administracyjn\w+ )?(miast|gmin|powiat|wojew)\w*"
KON = r"(?:skrzyżowani\w+ (?:z |ulic\w* )?|włączeni\w+ (?:do |w )?|połączeni\w+ z )?"


def koniec(t):
    """(rodzaj, wartość) końca odcinka, który zaczyna się na początku tekstu t"""
    t = re.sub(r"^\s*" + KON, "", t, flags=I)
    m = re.match(GRANICA, t, I)
    if m:
        return "g", {"m": "locality", "g": "county", "p": "county", "w": "region"}[m[1][0].lower()], m[1][0].lower()
    m = re.match(NUMER, t, I)
    if m:
        n, r = re.sub(r"\s", "", m[2]).upper(), m[1].lower()
        if r in ("dk", "dw", "s", "a"):
            return "n", r.upper() + n
        if r.startswith("drog"):
            r = "DK" if "kraj" in r else "DW" if "woj" in r else "S" if "eksp" in r else ""
        else:
            r = ""
        return ("n", r + n) if r or re.fullmatch(r"\d{4,6}[A-Z]", n) else None
    m = re.match(ULICA, t)
    return ("r" if m[0][:4].lower() == "rond" else "u", m[1].strip()) if m and m[1][0].isupper() else None


def odcinek(t):
    """(droga, początek, koniec) z nazwy przetargu albo nic"""
    W_, poczatki = [], 0
    for m in re.finditer(r"\bod (?=\S)", t, I):
        a = koniec(t[m.end():])
        if not a:
            continue
        poczatki += 1
        r = t[m.end():m.end() + 140]
        for d in re.finditer(r"\bdo (?=\S)", r):
            b = koniec(r[d.end():])
            if b:
                W_.append((m.start(), a, b))
            break
    if len(W_) != 1 or poczatki != 1:                       # kilka odcinków w jednej nazwie: nie wiadomo, co jest czym
        return None
    p, a, b = W_[0]
    przed = t[:p]
    if len(re.findall(r"\bul\.|\bulic", przed, I)) > 1:
        return None
    x = list(re.finditer(ULICA, przed))
    n = list(re.finditer(NUMER, przed)) or list(re.finditer(r"()(\d{4}\s?[A-Z]|\d{6}\s?[A-Z])\b", przed))
    d = None
    if x:
        d = "r" if x[-1][0][:4].lower() == "rond" else "u", x[-1][1].strip()
    elif n:
        d = koniec(n[-1][0]) or ("n", re.sub(r"\s", "", n[-1][2]))
    return (d, a, b) if d else None


# ---------------------------------------------------------------- pomiar
def zmierz(M, t, c, miasto="", szeroko=False, wies=None):
    """(długość w metrach, środek odcinka) albo nic; miasto = miejscowość przetargu, potrzebna do granicy miasta;
    wies(nazwa) mówi, czy to osobna wieś: miasto w gminie miejsko-wiejskiej ma w danych granicę całej gminy"""
    o = odcinek(t)
    if not o:
        return None
    dr, a, b = o
    r = 16 if szeroko or dr[0] == "n" else 7
    B = [c[0] - r / 111, c[0] + r / 111, c[1] - r / 70, c[1] + r / 70]
    D = M.drogi(B)
    ta = lambda n, k: n and pasuje(n, k[1]) and (n[:5].lower() == "rondo") == (k[0] == "r")
    if dr[0] == "r":
        return None
    if dr[0] == "u":
        N = {n for n, _, _ in D if ta(n, dr)}
        if not N:
            return None
        X = [l for n, _, l in D if n in N]
        if len(N) > 1 and len({slowa(n)[-1] for n in N}) > 1:
            return None
    else:
        X = [l for _, s, l in D if dr[1] in s]
    if not X:
        return None
    G, wierz = {}, set()

    def kraw(p, q, d):
        G.setdefault(p, []).append((q, d))
        G.setdefault(q, []).append((p, d))
    for l in X:
        for p, q in zip(l, l[1:]):
            n = max(1, int(odl(p, q) // 25))        # gęściej, żeby koniec na granicy trafił z dokładnością do kilku metrów
            w = [p] + [(p[0] + (q[0] - p[0]) * i / n, p[1] + (q[1] - p[1]) * i / n) for i in range(1, n)] + [q]
            for i in range(n):
                kraw(w[i], w[i + 1], odl(w[i], w[i + 1]))
    # rondo albo krótki fragment bez nazwy: połączenie do 45 m między końcami odcinków
    K = list({l[i] for l in X for i in (0, -1)})
    for i, p in enumerate(K):
        for q in K[i + 1:]:
            if abs(p[0] - q[0]) < .0005 and 0 < odl(p, q) < 45 and not any(z == q for z, _ in G[p]):
                kraw(p, q, odl(p, q))

    def wezly(k):
        if k[0] == "g":
            W_ = set()
            if k[2] == "g":
                return set()                        # granic gmin nie ma w tych danych
            for nm, g in M.granice(B, k[1]):
                if k[2] == "m" and nm.lower() != miasto.lower():
                    continue                        # osiedla i wsie obok też mają swoje granice
                gr = g.boundary
                import shapely
                for l in X:
                    p = shapely.LineString([(y, x) for x, y in l]).intersection(gr)
                    for q in [] if p.is_empty else getattr(p, "geoms", [p]):
                        q = q.representative_point()
                        W_.add(min(G, key=lambda v: odl(v, (q.y, q.x))))
                if not W_ and nm.lower() == miasto.lower() or k[2] != "m" and not W_:      # ulica kończy się tuż przed granicą
                    for v in K:
                        if len(G[v]) == 1 and gr.distance(shapely.Point(v[1], v[0])) * 90000 < 120:
                            W_.add(v)
            if not W_ and k[2] == "m" and wies:     # koniec ulicy na granicy sąsiedniej wsi
                import shapely
                for nm, g in M.granice(B, k[1]):
                    if nm.lower() != miasto.lower() and wies(nm):
                        W_ |= {v for v in K if len(G[v]) == 1 and g.boundary.distance(shapely.Point(v[1], v[0])) * 90000 < 60}
            return W_
        Y = [l for n, s, l in D if (ta(n, k) if k[0] in "ur" else k[1] in s)]
        P = {v for l in Y for v in l}
        W_ = {v for v in G if v in P}
        return W_ or {v for v in K if any(abs(v[0] - q[0]) < .0004 and odl(v, q) < 30 for q in P)}
    A, Z = wezly(a), wezly(b)
    if not A or not Z or A & Z:
        return None
    # ta sama nazwa ulicy w innej miejscowości: liczy się jedyny ciąg drogi, który ma oba końce
    ciagi, byly = [], set()
    for p in A:
        if p in byly:
            continue
        c1, stos = {p}, [p]
        while stos:
            for q, _ in G[stos.pop()]:
                if q not in c1:
                    c1.add(q)
                    stos.append(q)
        byly |= c1
        if c1 & Z:
            ciagi.append(c1)
    if len(ciagi) != 1:
        return None
    A, Z = A & ciagi[0], Z & ciagi[0]
    if any(max(odl(p, q) for p in s for q in s) > 160 for s in (A, Z)):
        return None
    ile, skad, kol = {p: 0 for p in A}, {}, [(0, p) for p in A]
    heapq.heapify(kol)
    while kol:
        d, p = heapq.heappop(kol)
        if d > ile[p]:
            continue
        if p in Z:
            w = [p]
            while w[-1] in skad:
                w.append(skad[w[-1]])
            if not 50 <= d <= 40000 or d > 3 * odl(w[0], w[-1]) + 200:
                return None
            s, pol = 0, w[0]
            for x, y in zip(w, w[1:]):
                s += odl(x, y)
                if s >= d / 2:
                    pol = y
                    break
            return round(d / 10) * 10, [round(pol[0], 5), round(pol[1], 5)]
        for q, e in G[p]:
            if d + e < ile.get(q, 9e9):
                ile[q], skad[q] = d + e, p
                heapq.heappush(kol, (d + e, q))
    return None
