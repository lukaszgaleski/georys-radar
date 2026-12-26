"""Odczyt dokumentów przetargu (SWZ, SIWZ, OPZ) dla przetargów prowadzonych w e-Zamówieniach.

Z dokumentów brane są tylko fakty: długość odcinka, termin, wadium, gwarancja, klasa drogi, kategoria ruchu, szerokość jezdni.
Same pliki nie są nigdzie zapisywane. Tekst z PDF daje program pdftotext (poppler-utils), odczyt robi siwz.js (node),
ten sam plik, którego używa GeoRyś (48b_radar_siwz.js). Gdy brakuje jednego z tych programów, krok jest pomijany.
"""
import io, json, os, re, shutil, subprocess, tempfile, time, urllib.parse, urllib.request as U, zipfile
from pathlib import Path

TU = Path(__file__).resolve().parent
API = "https://ezamowienia.gov.pl/mp-readmodels/api/"
PLIK, RAZEM, TEKST = 40_000_000, 120_000_000, 3_000_000      # najwięcej bajtów na plik i na przetarg, znaków tekstu
I = re.I
POMIN = re.compile(r"ośw|osw|jedz|espd|rodo|wykaz|zobow|formularz|gwaranc|uzgod", I)


def dziala():
    return bool(shutil.which("pdftotext") and shutil.which("node"))


def kolejnosc(d):
    s = (d.get("name") or "") + " " + (d.get("fileName") or "")
    if POMIN.search(s):
        return 9
    if re.search(r"opz|opis|przedmiot|pfu|program.?funkc", s, I):
        return 0
    if re.search(r"\bs?i?wz|specyfikacj|s[\W_]?w[\W_]?z", s, I):
        return 1
    if re.search(r"\bzip$", s, I):
        return 2
    if re.search(r"przedmiar|kosztorys|stwi|sst|projekt|dokumentac|techn", s, I):
        return 3
    return 5


def tekst(b, nazwa, glebiej=2):
    x = os.path.splitext(nazwa)[1].lower()
    if x == ".pdf":
        with tempfile.TemporaryDirectory() as k:
            p = os.path.join(k, "a.pdf")
            Path(p).write_bytes(b)
            return subprocess.run(["pdftotext", "-l", "150", p, "-"], capture_output=True, timeout=60).stdout.decode("utf8", "ignore")
    if x == ".docx":
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            if z.getinfo("word/document.xml").file_size > PLIK:
                return ""
            t = z.read("word/document.xml").decode("utf8", "ignore")
        return re.sub("<[^>]+>", "", re.sub(r"</w:p>|<w:tab/>|</w:tc>", "\n", t))
    if x == ".zip" and glebiej:
        o, razem = [], 0
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            for i in z.infolist()[:400]:
                if re.search(r"\.(pdf|docx|zip)$", i.filename, I) and i.file_size < PLIK and not POMIN.search(i.filename) and razem < RAZEM and sum(map(len, o)) < TEKST:
                    razem += i.file_size
                    try:
                        o.append(tekst(z.read(i), i.filename, glebiej - 1))
                    except Exception:           # uszkodzony albo zabezpieczony plik w paczce
                        pass
        return "\n".join(o)
    return ""


_ost = [0.0]


def pobierz(sciezka):
    time.sleep(max(0, _ost[0] + 1 - time.time()))
    _ost[0] = time.time()
    with U.urlopen(U.Request(API + sciezka, headers={"User-Agent": "georys-radar (lista przetargow drogowych)"}), timeout=90) as r:
        if int(r.headers.get("content-length") or 0) > PLIK:
            return b""
        b = r.read(PLIK + 1)
        return b if len(b) <= PLIK else b""


def czytaj(r):
    """tekst najważniejszych dokumentów przetargu"""
    D = [d for d in json.loads(pobierz("Search/GetTenderDocuments?tenderId=" + r["e"])) if d.get("tenderDocumentState") == "Published" and d.get("objectId")]
    o, razem = [], 0
    for d in sorted((d for d in D if kolejnosc(d) < 9), key=kolejnosc)[:8]:
        n = d.get("fileName") or ""
        if razem > RAZEM or sum(map(len, o)) > TEKST or not re.search(r"\.(pdf|docx|zip)$", n, I):
            continue
        try:
            b = pobierz("Tender/DownloadDocument/" + r["e"] + "/" + urllib.parse.quote(d["objectId"]))
            razem += len(b)
            o.append(tekst(b, n))
        except Exception as e:
            print("   ", r["id"], "plik pominięty:", str(e)[:80], flush=True)
    return "\n".join(o)[:TEKST * 2]


def odczytaj(t, r):
    """fakty z tekstu, jak w GeoRysiu"""
    we = {"tekst": t, "tytul": r["t"], "jeden": r["r"] not in "ns" and not re.search("zadań|dróg ", r["t"])}
    js = "const s=require(process.argv[1]),d=JSON.parse(require('fs').readFileSync(0,'utf8'));process.stdout.write(JSON.stringify(s.siwzDane(d.tekst,d.tytul,d.jeden)))"
    w = subprocess.run(["node", "-e", js, str(TU / "siwz.js")], input=json.dumps(we).encode(), capture_output=True, timeout=90)
    o = json.loads(w.stdout)
    wy = {k: o[k]["v"] for k in ("t", "w", "g", "kl", "kr", "sj") if o.get(k)}
    if o.get("dl"):
        wy["dl"] = [round(o["dl"]["m"] / 1000, 3), re.sub(r"\s+", " ", o["dl"]["z"]).strip()[:220]]
    return wy


def uzupelnij(L, S, dzis, minut=14):
    """sw, a przy braku długości także l; każdy przetarg czytany raz i ponownie dopiero, gdy zmienią się dokumenty"""
    if not dziala():
        print("SIWZ: brak pdftotext lub node, krok pominięty", flush=True)
        return
    P, kon, n = S.setdefault("siwz", {}), time.time() + minut * 60, 0
    for r in sorted(L.values(), key=lambda r: (bool(r.get("l")), r["d"])):
        if not r.get("dk") or not r.get("e") or r["d"] < str(dzis):
            continue
        if (P.get(r["id"]) or [""])[0] != r["dk"]["d"] and time.time() < kon:
            try:
                P[r["id"]] = [r["dk"]["d"], odczytaj(czytaj(r), r)]
                n += 1
            except Exception as e:
                print("   ", r["id"], "SIWZ:", str(e)[:100], flush=True)
        if r["id"] in P:
            r["cz"] = 1                       # dokumenty przeczytane; GeoRyś może wtedy powiedzieć, że nie ma w nich długości
        w = (P.get(r["id"]) or [0, {}])[1]
        sw = r.setdefault("sw", {})
        for k in ("t", "w", "g", "kl", "kr", "sj"):
            if w.get(k) and (k in ("g", "kl", "kr", "sj") or not sw.get(k)):
                sw[k] = w[k]
        if w.get("dl") and (not r.get("l") or r.get("s") == "w") and r["r"] not in "smxpez" and r["k"] not in "UM":
            r["l"], r["s"], r["lz"] = w["dl"][0], "w", w["dl"][1]
    for i in [i for i in P if i not in L]:
        del P[i]
    print("SIWZ: przeczytane teraz", n, "razem", len(P), "długości", sum(r.get("s") == "w" for r in L.values()), flush=True)
