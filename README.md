# georys-radar

Lista otwartych przetargów drogowych w Polsce: budowa, projektowanie, nadzór, utrzymanie i remonty dróg, ulic, mostów, chodników i dróg rowerowych. Czyta ją moduł Radar w programie GeoRyś.

- `lista.json` – gotowa lista, układana automatycznie dwa razy dziennie,
- `stan.json` – pamięć automatu między uruchomieniami,
- `uloz.py` – skrypt, który układa listę (Python),
- `dokumenty_siwz.py`, `siwz.js` – długość, termin, wadium, gwarancja i parametry drogi z dokumentów w e-Zamówieniach,
- `pomiar.py` – pomiar długości odcinka wzdłuż drogi, gdy zamawiający jej nie podał (pole `lm`, wartość przybliżona),
- `na_drodze.py` – ustawia pinezkę na drodze o numerze albo na ulicy z nazwy przetargu (pola: `c` miejsce, `c0` miejscowość, `na` droga; pusty tekst = nie ma jej w danych mapy),
- `planowane.json` – pozycje z planów postępowań, których jeszcze nie ogłoszono (przewidywany kwartał, orientacyjna wartość),
- `zakonczone.json` – wyniki z ostatnich 60 dni (wykonawca, wartość umowy, liczba ofert),
- `plany_wyniki.py`, `stan_plany.json` – skrypt, który układa te dwie listy, i jego pamięć. Pyta Biuletyn najwyżej 30 razy na minutę,
- `miejscowosci.json.gz` – współrzędne miejscowości.

## Źródła danych

- Biuletyn Zamówień Publicznych, [e-Zamówienia](https://ezamowienia.gov.pl/), Urząd Zamówień Publicznych.
- [TED](https://ted.europa.eu/), dziennik zamówień publicznych Unii Europejskiej, © Unia Europejska.
- Drogi i granice do pomiaru: © autorzy OpenStreetMap (ODbL), przez Overture Maps, czytane na bieżąco. Pole `lm` w liście to wynik tego pomiaru.
- Miejscowości: © autorzy [OpenStreetMap](https://www.openstreetmap.org/copyright), przez [Overture Maps](https://overturemaps.org/). Plik `miejscowosci.json.gz` jest na licencji [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Uwaga

Rodzaj zamówienia, zakres, długość i miejsce ustala program na podstawie treści ogłoszenia, więc mogą być niedokładne. Lista nie zastępuje ogłoszeń. Termin i warunki zawsze sprawdź na stronie postępowania.
