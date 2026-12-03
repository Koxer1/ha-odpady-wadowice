# Odpady Wadowice

Integracja Home Assistant z terminami wywozu odpadów w Gminie Wadowice.
Czyta oficjalne harmonogramy (PDF) publikowane przez gminę na
[wadowice.pl](https://wadowice.pl) i pokazuje je jako kalendarz.

## Co daje

- Kalendarz `calendar.wywoz_smieci` z całodniowymi wydarzeniami:
  - **Wywóz śmieci (zmieszane)**
  - **Wywóz śmieci (zmieszane + selektywne)**
  - **Wywóz wielkogabarytów**
- Sensory z datą najbliższego wywozu każdego rodzaju: `sensor.wywoz_zmieszane`,
  `sensor.wywoz_zmieszane_selektywne`, `sensor.wywoz_wielkogabaryty` (atrybut
  `inny_dzien`), oraz atrybut `nadchodzace` kalendarza z listą przyszłych terminów
  (dla kart pulpitu).
- W opisie wydarzenia: co wystawić (bio od kwietnia do października ze
  zmieszanymi, od listopada do marca z selektywnymi), godzina 7:00 i dopisek,
  gdy wywóz wypada w inny dzień tygodnia niż zwykle (czerwona kursywa w PDF-ie).
- Nowy rok wczytuje się sam: integracja dwa razy dziennie sprawdza bibliotekę
  plików na wadowice.pl i pobiera harmonogram, gdy gmina go opublikuje
  (zwykle w grudniu). Poprawione wersje pliku też są wczytywane.
- Terminy są zapisywane lokalnie, więc chwilowa niedostępność strony gminy nic
  nie psuje.
- Zgłoszenie w **Ustawienia → Naprawy**, gdy po 10 stycznia nadal nie ma
  harmonogramu na bieżący rok albo gdy nowego pliku nie da się odczytać.

## Instalacja

1. **Ustawienia → Marketplace → ⋮ → Dodaj z linku**:
   `https://github.com/Koxer1/ha-odpady-wadowice`, kategoria *Integracja*.
2. Zainstaluj **Odpady Wadowice** i uruchom ponownie Home Assistant.
3. **Ustawienia → Urządzenia i usługi → Dodaj integrację → Odpady Wadowice**.
4. Wpisz miejscowość (np. `Wysoka`) albo ulicę w Wadowicach lub Choczni, tak jak
   w harmonogramie gminy. Strefa (np. B8) zostanie znaleziona sama.

## Jak to działa

Gmina publikuje co roku trzy pliki: strefa A (miasto), B (wioski) i C (Chocznia,
Kaczyna). Każdy to tabela: strefy w wierszach (terminy I, II i G), miesiące w
kolumnach. Parser odczytuje liczby po ich położeniu na stronie, a znaczenie
terminów I/II bierze z legendy pliku (w mieście selektywne są w I terminie, na
wsi w II). Plik jest odrzucany, jeśli któregoś miesiąca brakuje - wtedy kalendarz
zostaje przy poprzednich terminach, a w Naprawach pojawia się zgłoszenie.

Sprawdzone na harmonogramach z lat 2024-2026 dla wszystkich stref.

## Rozwój

```bash
pip install -r requirements_test.txt
pytest
```

Testy parsera korzystają z prawdziwych plików gminy w `tests/fixtures`.
