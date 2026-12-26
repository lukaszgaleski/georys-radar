/* =====================================================================
   Moduł RADAR PRZETARGÓW: odczyt SIWZ, SWZ i OPZ (3.69)
   ---------------------------------------------------------------------
   Sam tekst na wejściu, sam wynik na wyjściu: niczego nie pobiera, nie wysyła i nie rysuje. Ten sam plik czyta dokumenty
   w automacie georys-radar (node), więc po zmianie skopiuj go tam jako siwz.js.
   Każdy wynik ma zdanie źródłowe (z). Długość podawana jest tylko wtedy, gdy dokument mówi o niej jednoznacznie;
   w innym razie zostają propozycje (kand), z których wybiera użytkownik. Bez zgadywania.
   ===================================================================== */
const SIWZ_KM = /(?:od\s+)?(?:km\.?\s*)?(?:ok\.?\s*)?(\d{1,3})\s*\+\s*(\d{3}(?:[.,]\d+)?)\s*(?:\([^)]{0,80}\)\s*)?(?:do|[-–—÷])\s*(?:km\.?\s*)?(?:ok\.?\s*)?(\d{1,3})\s*\+\s*(\d{3}(?:[.,]\d+)?)/gi;
const SIWZ_DL = /(?:długo[śs]\p{L}*|dł\.|na odcinku)(?:\s*(?:łączn\p{L}+|całkowit\p{L}+|odcink\p{L}*|drog\p{L}*|tras\p{L}*|ścieżk\p{L}*|budowan\p{L}+|przebudowywan\p{L}+|remontowan\p{L}+|projektowan\p{L}+|wynos\p{L}+|wynosi|to|jest|ok|około|ca|po|o|zadania|inwestycji|ulic\p{L}*|obwodnicy|[.:=–-]))*\s*[.:~]?\s*(\d[\d \u00a0]{0,6}(?:[.,]\d+)?)\s*(km|mb|m|metr\p{L}*)(?![\p{L}\d²³])/giu;
/** to nie jest długość drogi: elementy ulicy, sieci, materiały, wymagane doświadczenie */
const SIWZ_ZLE = /co najmniej|minimum|min\.|nie mniej|nie krótsz|nie więcej|doświadczen|zdolnoś|wykonał|wykaz|referenc|przepust|rur|kanaliz|kanał|wodoci|sieci|przyłącz|kabl|barier|krawęż|obrzeż|ogrodz|światł|zatok|balustr|murk|ścian|drenaż|rów|rowu|rowów|wpust|słup|pobocz|peron|dylat|ławk|przęs|kładk|palik|pal[ei] |świad|pręt|uziom|gwoźdź|gwoźdz|szpil|spoin|szczelin|skos|rampa|łat[ay]|próbk|odcinek próbny|odcinku próbn|przekrój|przekroj|rys\.|robót ziemnych|stanowisk|pojazd|zjazd|najazd|partia|działk|zamknięci|etapow|spad|łuk|promie|krzyw|taśm|lini[ia] (?:kabl|segreg)|oznakow|strona:|dzienn/iu;
const SIWZ_DROGA = /drog|dróg|ulic|\bul\.|odcin|ścież|chodnik|ciąg|tras|jezdn|inwestyc|zadani|obwodnic/iu, SIWZ_ROB = /budow|remont|moderniz|odnow|wykonani|zakres|przedmiot|projektow|obejmuj|odbudow|opracowani/iu;
const siwzLiczba = t => +String(t).replace(/[\s\u00a0]/g, '').replace(',', '.');
/** zdanie wokół znalezionego miejsca, najwyżej 260 znaków */
function siwzZdanie(t, a, b) {
  let p = Math.max(0, a - 150), k = Math.min(t.length, b + 80); const x = t.slice(p, a), m = [...x.matchAll(/[.;•]\s+(?=[\p{Lu}\d(„])/gu)].pop(); if (m && a - (p + m.index + m[0].length) > 12) p += m.index + m[0].length; else if (p) p += x.indexOf(' ') + 1;
  const y = t.slice(b, k).search(/[.;](?:\s|$)/); k = y >= 0 ? b + y : b + Math.max(0, t.slice(b, k).lastIndexOf(' ')); return t.slice(p, k).trim();
}
const SIWZ_WAR = /doświadczen|zdolnoś|należycie|ukończył|wykonał[ iay]|referenc|warunek|w okresie ostatnich|gwaranc|próbn/iu;     // warunki udziału, a nie zakres robót
/** czy zdanie mówi o drodze z tytułu przetargu: numer lub nazwa z tytułu, a przy innym numerze albo odcinku nie */
function siwzOTytule(z, tytul) {
  if (!tytul) return false; const nr = x => [...x.matchAll(/(?<![\p{L}\d])(?:DK|DW|DP|DG|nr)?\s?(\d{3,6}\s?[A-Z]?|\d{1,3}(?=\s|$))(?![\p{L}\d+.,])/gu)].map(m => m[1].replace(/\s/g, '')).filter(n => /^\d{3}$|^\d{4,6}[A-Z]$/.test(n));
  const odc = x => (x.match(/odcin\p{L}* (?:nr )?([A-Z]|[IVX]+)(?![\p{L}\d])/u) || [])[1], a = nr(tytul), b = nr(z); if (a.length && b.length && !b.some(n => a.includes(n))) return false; if (odc(tytul) && odc(z) && odc(tytul) !== odc(z)) return false;
  if (b.some(n => a.includes(n))) return true;
  const sl = x => new Set([...x.matchAll(/\p{Lu}[\p{Ll}]{4,}/gu)].map(m => m[0].toLowerCase().slice(0, -2))), T = [...sl(tytul)].filter(w => !/^(?:przebudo|budo|rozbudo|remo|moderniza|opracowa|dokumentac|projek|gmin|powia|mias|wykonan|zadan|eta|dro|uli)/.test(w)), Z = z.toLowerCase(); return T.some(w => Z.includes(w));
}
/** długości z tekstu w metrach: pewna (albo null) i wszystkie sensowne propozycje; tytul = nazwa przetargu, jeden = dotyczy jednej drogi */
function siwzDlugosc(t, tytul, jeden) {
  const W = new Map(), dodaj = (kl, m, z, sil) => { const w = W.get(kl); if (w) { w.ile++; w.sil = Math.max(w.sil, sil); } else W.set(kl, { m, z, sil, ile: 1, kl }); };
  for (const m of t.matchAll(SIWZ_KM)) {
    const [a, b] = [siwzLiczba(m[1]) * 1000 + siwzLiczba(m[2]), siwzLiczba(m[3]) * 1000 + siwzLiczba(m[4])].sort((x, y) => x - y), d = Math.round(b - a), przed = t.slice(Math.max(0, m.index - 130), m.index);
    if (d < 50 || d > 150000 || SIWZ_ZLE.test(przed.slice(-60)) || SIWZ_WAR.test(t.slice(Math.max(0, m.index - 260), m.index)) || !SIWZ_DROGA.test(przed) || !SIWZ_ROB.test(przed)) continue;
    dodaj('k' + Math.round(a) + '-' + Math.round(b), d, siwzZdanie(t, m.index, m.index + m[0].length), 2); W.get('k' + Math.round(a) + '-' + Math.round(b)).od = [a, b];
  }
  for (const m of t.matchAll(SIWZ_DL)) {
    const v = siwzLiczba(m[1]) * (/^km/i.test(m[2]) ? 1000 : 1), przed = t.slice(Math.max(0, m.index - 110), m.index), blisko = przed.slice(-55) + m[0];
    if (!(v >= 50 && v <= 150000) || SIWZ_ZLE.test(blisko) || SIWZ_WAR.test(t.slice(Math.max(0, m.index - 260), m.index)) || !SIWZ_DROGA.test(przed + m[0]) || !SIWZ_ROB.test(przed)) continue;
    dodaj('d' + Math.round(v), Math.round(v), siwzZdanie(t, m.index, m.index + m[0].length), /łączn|całkow/iu.test(przed.slice(-14) + m[0]) ? 2 : 1);
  }
  const L = [...W.values()].sort((a, b) => b.sil - a.sil || b.ile - a.ile || b.m - a.m), bl = (a, b) => Math.abs(a - b) <= Math.max(2, .03 * Math.max(a, b));
  if (!L.length) return { pewna: null, kand: [] };
  // pewna: jedna droga w przetargu, wszystkie znalezione długości mówią to samo, a zdanie dotyczy tytułu przetargu albo całego opracowania
  const p = jeden && L.every(x => bl(x.m, L[0].m)) ? L.find(x => siwzOTytule(x.z, tytul) || (/(?:opracowani|przedmiot|inwestycj|zadani|obszar)\p{L}* [^.;]{0,90}(?:obejm|odcin|długoś)|(?:łączn|całkow)\p{L}* (?:długoś|obszar)|długość odcinka/iu.test(x.z) && !/(?<!\d)\d{4}\s?[A-Z](?!\p{L})/u.test(x.z))) : null;
  return { pewna: p && { m: p.m, z: p.z }, kand: L.slice(0, 6).map(x => ({ m: x.m, z: x.z })) };
}
/** pierwsze trafienie jednego z wzorów: { v, z } */
function siwzZnajdz(t, wzory, jak, zle) {
  for (const w of wzory) for (const m of t.matchAll(w)) {
    if (zle && zle.test(t.slice(Math.max(0, m.index - 80), m.index + m[0].length))) continue; const v = jak ? jak(m) : m[1].trim(); if (v) return { v, z: siwzZdanie(t, m.index, m.index + m[0].length) };
  }
  return null;
}
/** parametr drogi: tylko gdy wszystkie miejsca w dokumentach mówią to samo */
function siwzZgodne(t, wzory, jak, zle) {
  let o = null; for (const w of wzory) for (const m of t.matchAll(w)) {
    if (zle.test(t.slice(Math.max(0, m.index - 80), m.index + m[0].length))) continue; const v = jak(m); if (!v) continue; if (o && o.v !== v) return null; o = o || { v, z: siwzZdanie(t, m.index, m.index + m[0].length) };
  }
  return o;
}
const siwzKwota = x => { const v = siwzLiczba(x.replace(/\.(?=\d{3}(?:\D|$))/g, '').replace(/,-+$/, '')); return v >= 100 && v < 1e8 ? Math.round(v).toString().replace(/\B(?=(\d{3})+$)/g, ' ') + ' zł' : ''; };
/** wszystko, co da się pewnie odczytać z tekstu dokumentów */
function siwzDane(tekst, tytul, jeden) {
  const t = String(tekst || '').replace(/[\s\u00a0]+/g, ' '), D = siwzDlugosc(t, tytul || '', jeden !== false), o = { dl: D.pewna, kand: D.kand }, jedn = m => m[1] + ' ' + (/^dni/i.test(m[2]) ? 'dni' : /^tyg/i.test(m[2]) ? 'tyg.' : 'mies.');
  const daj = (k, w) => { if (w) o[k] = w; };
  daj('t', siwzZnajdz(t, [/termin\p{L}* (?:wykonania|realizacji)(?: (?:przedmiotu )?(?:zamówienia|umowy|robót|zadania))?[^.;]{0,90}?(?:do|w ciągu|:|wynosi|-|–)\s*(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?(dni|miesi\p{L}+|tygod\p{L}+)/giu], jedn, /gwaranc|rękojm|płatno/iu));
  if (!o.t) daj('t', siwzZnajdz(t, [/termin\p{L}* (?:wykonania|realizacji)[^.;]{0,90}?do (?:dnia )?(\d{1,2}[. ](?:\d{1,2}|\p{L}{4,12})[. ]20\d\d)/giu], m => 'do ' + m[1]));
  daj('w', siwzZnajdz(t, [/wadium\s+w\s+(?:wysokości|kwocie)[:\s]*(\d[\d .]*(?:,\d\d)?)\s*(?:zł|PLN)/giu, /wadium[^.;]{0,60}?(\d{1,3}(?:[ .]\d{3})+(?:,\d\d)?)\s*(?:zł|PLN)/giu], m => siwzKwota(m[1])) || siwzZnajdz(t, [/(?:nie (?:wymaga|żąda)\p{L}*[^.;]{0,30}wadium|wadium nie jest wymagane)/giu], () => 'niewymagane'));
  if (o.w && /częś/iu.test(o.w.z)) o.w.v = 'różne dla części';
  daj('g', siwzZnajdz(t, [/(?:minimaln\p{L}+|najkrótsz\p{L}+|co najmniej|nie krótsz\p{L}+ niż|minimum)[^.;]{0,60}?gwaranc[^.;]{0,60}?(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?(miesi\p{L}+)/giu, /gwaranc\p{L}+[^.;]{0,80}?(?:min(?:imum|\.)|co najmniej|nie krótsz\p{L}+ niż)[^.;\d]{0,30}(\d{1,3})\s*(?:\([^)]{0,40}\)\s*)?(miesi\p{L}+)/giu], m => +m[1] >= 12 && +m[1] <= 180 ? 'min. ' + m[1] + ' mies.' : ''));
  daj('d', siwzZnajdz(t, [/((?:wykonał|zrealizował|wykonali|wykaże[^.;]{0,120}?wykonał)[^.;]{0,120}?(?:co najmniej|minimum|min\.)[^;]{20,260}?(?:zł|PLN|km\b|mb\b|m2|m²))/giu], m => m[1].replace(/\s+/g, ' ').trim()));
  daj('kl', siwzZgodne(t, [/[Kk]las[aę](?: techniczn\p{L}+)?(?: drogi| ulicy)?(?: techniczn\p{L}+)?\s*[:–-]\s*[„"”]?(GP|A|S|G|Z|L|D)(?![\p{L}\d/,]|\.\S)(?!["”]?\s?(?:i|oraz|lub)\s)/gu, /(?:jest drogą|posiada klasę|drog[aęi] \p{L}+ (?:o )?klas\p{L}+)(?: \p{L}+){0,2} (?:klasy )?[„"”]?(GP|A|S|G|Z|L|D)(?![\p{L}\d/,]|\.\S)(?!["”]?\s?(?:i|oraz|lub)\s)/gu], m => m[1], /beton|odporno|wytrzym|pożar|stal|izolacj|ochron|kabl|szczeln|rur|tablic|foli|odblask|dokładno|warstw|równoś|doświadcz|zdolno|polegając|kruszyw/iu));
  daj('kr', siwzZgodne(t, [/(?:kategori\p{L}+ (?:obciąż\p{L}+ )?ruch\p{L}*|obciążeni\p{L}+ ruchem|ruchu?)[^.;]{0,30}?\bKR\s?-?([1-7])(?!\s?[-–÷/,]\s?(?:KR)?\s?\d)/giu], m => /KR\s?-?\d.*KR|\bod\b|÷|[≤≥<>]/i.test(m[0]) ? '' : (/nie (?:niż|mniej|niższ)/i.test(m[0]) ? 'min. ' : '') + 'KR' + m[1], /wartoś|zalecan|wskaźnik|wymagania|tablic|istniejąc|poz\.|kruszyw|lepiszcz|mieszan|podbudów|można|osiach/iu));
  daj('sj', siwzZgodne(t, [/(?:szeroko[śs]\p{L}+ (?:pasa )?jezdni|jezdni\p{L}* o szeroko[śs]\p{L}+)[^.;\d]{0,25}(\d{1,2}(?:[.,]\d{1,2})?)\s*m(?![\p{L}²³\d])/giu], m => { const v = siwzLiczba(m[1]); return v >= 2.5 && v <= 15 ? String(v).replace('.', ',') + ' m' : ''; }, /istniejąc|posiada|obecn|zjazd|doświadcz/iu));
  return o;
}
if (typeof module !== 'undefined' && module.exports) module.exports = { siwzDane, siwzDlugosc };
