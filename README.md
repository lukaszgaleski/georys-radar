# georys-radar

Lista otwartych przetargów drogowych w Polsce: budowa, projektowanie, nadzór, utrzymanie i remonty dróg, ulic, mostów, chodników i dróg rowerowych. Czyta ją moduł Radar w programie GeoRyś.

- `lista.json` – gotowa lista, układana automatycznie dwa razy dziennie,
- `stan.json` – pamięć automatu między uruchomieniami,
- `uloz.py` – skrypt, który układa listę (Python, tylko biblioteka standardowa),
- `miejscowosci.json.gz` – współrzędne miejscowości.

## Źródła danych

- Biuletyn Zamówień Publicznych, [e-Zamówienia](https://ezamowienia.gov.pl/), Urząd Zamówień Publicznych.
- [TED](https://ted.europa.eu/), dziennik zamówień publicznych Unii Europejskiej, © Unia Europejska.
- Miejscowości: © autorzy [OpenStreetMap](https://www.openstreetmap.org/copyright), przez [Overture Maps](https://overturemaps.org/). Plik `miejscowosci.json.gz` jest na licencji [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/).

## Uwaga

Rodzaj zamówienia, zakres, długość i miejsce ustala program na podstawie treści ogłoszenia, więc mogą być niedokładne. Lista nie zastępuje ogłoszeń. Termin i warunki zawsze sprawdź na stronie postępowania.
