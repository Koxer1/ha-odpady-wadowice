"""Parser rocznych harmonogramów wywozu odpadów Gminy Wadowice.

Gmina publikuje osobny PDF dla każdej grupy stref (A - miasto, B - wioski,
C - Chocznia i Kaczyna). Każdy plik to jedna tabela: wiersze to strefy (po trzy
wiersze terminów I, II i G), kolumny to miesiące. Tekst wyciągnięty z PDF-a gubi
układ kolumn (puste komórki, komórki z dwoma dniami w dwóch liniach), dlatego
parser przypisuje liczby do miesięcy i wierszy po współrzędnych na stronie,
a nie po kolejności tekstu.

Moduł nie zależy od Home Assistant, żeby dało się go testować osobno.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from pypdf import PdfReader

ZMIESZANE = "zmieszane"
ZMIESZANE_SELEKTYWNE = "zmieszane_selektywne"
WIELKOGABARYTY = "wielkogabaryty"

MIESIACE = (
    "styczeń",
    "luty",
    "marzec",
    "kwiecień",
    "maj",
    "czerwiec",
    "lipiec",
    "sierpień",
    "wrzesień",
    "październik",
    "listopad",
    "grudzień",
)

# Odległości w punktach PDF, dobrane na plikach z lat 2025-2026.
_TOLERANCJA_LINII = 1.0
_MAKS_ODSTEP_CYFR = 9.0
_TOLERANCJA_KOLUMNY_TERMIN = 12.0
_MARGINES_BLOKU = 15.0
_MARGINES_WIERSZA = 12.0


class BladHarmonogramu(Exception):
    """PDF nie wygląda jak harmonogram w znanym układzie."""


@dataclass(frozen=True, order=True)
class Termin:
    """Jeden dzień wywozu."""

    data: date
    rodzaj: str
    inny_dzien: bool = False


@dataclass
class Strefa:
    """Strefa z harmonogramu: nazwa (np. B8), opis z PDF-a i terminy."""

    nazwa: str
    opis: str
    terminy: list[Termin] = field(default_factory=list)

    def obejmuje(self, miejscowosc: str) -> bool:
        """Czy miejscowość lub ulica występuje w opisie strefy."""
        szukane = _klucz_nazwy(miejscowosc)
        if not szukane:
            return False
        return szukane in _nazwy_w_opisie(self.opis)

    @property
    def nazwy(self) -> list[str]:
        """Miejscowości i ulice strefy do pokazania użytkownikowi."""
        czesci = (
            re.sub(r"\s+", " ", c).strip() for c in re.split(r"[,;\n]", self.opis)
        )
        return [c.rstrip(".") for c in czesci if c]


@dataclass
class Harmonogram:
    """Wszystkie strefy z jednego pliku."""

    rok: int
    strefy: list[Strefa]

    def strefa_dla(self, miejscowosc: str) -> Strefa | None:
        """Strefa obejmująca miejscowość lub ulicę albo None."""
        return next((s for s in self.strefy if s.obejmuje(miejscowosc)), None)


@dataclass
class _Fragment:
    x: float
    y: float
    tekst: str
    obrocony: bool
    kursywa: bool


def normalizuj(tekst: str) -> str:
    """Postać do porównań: małe litery, bez polskich znaków i interpunkcji."""
    bez_ogonkow = (
        unicodedata.normalize("NFKD", tekst.replace("ł", "l").replace("Ł", "L"))
        .encode("ascii", "ignore")
        .decode()
    )
    return re.sub(r"[^a-z0-9]+", " ", bez_ogonkow.casefold()).strip()


def _klucz_nazwy(tekst: str) -> str:
    """Nazwa bez przedrostków i spacji: pypdf potrafi rozbić słowo ('Jawo rowa')."""
    nazwa = normalizuj(tekst)
    nazwa = re.sub(r"^((ul|os|al|pl|gen|dr|marsz)\s+)+", "", nazwa)
    return nazwa.replace(" ", "")


def _nazwy_w_opisie(opis: str) -> set[str]:
    """Nazwy miejscowości i ulic z opisu strefy, np. 'BABICA, ROKÓW'."""
    return {k for k in map(_klucz_nazwy, re.split(r"[,;.\n]", opis)) if k}


def parsuj(dane: bytes) -> Harmonogram:
    """Odczytaj harmonogram z zawartości pliku PDF."""
    fragmenty, tekst = _fragmenty(dane)
    rok = _rok(tekst)
    kolumny = _kolumny_miesiecy(fragmenty)
    x_termin = _x_kolumny_termin(fragmenty)
    rodzaje = _legenda(fragmenty)

    etykiety = [
        f
        for f in fragmenty
        if not f.obrocony
        and f.tekst in ("I", "II", "G")
        and abs(f.x - x_termin) < _TOLERANCJA_KOLUMNY_TERMIN
    ]
    bloki = _bloki(etykiety)
    naglowki_stref = sorted(
        (
            f
            for f in fragmenty
            if not f.obrocony
            and f.x < x_termin
            and normalizuj(f.tekst).startswith("strefa")
        ),
        key=lambda f: -f.y,
    )
    if not naglowki_stref or len(naglowki_stref) != len(bloki):
        raise BladHarmonogramu(
            f"liczba stref ({len(naglowki_stref)}) różni się od liczby bloków "
            f"terminów ({len(bloki)})"
        )

    liczby = [
        f
        for f in _scal_liczby(
            [f for f in fragmenty if not f.obrocony and f.x > x_termin + 10]
        )
        if re.fullmatch(r"\d{1,2},?", f.tekst)
    ]

    strefy = []
    for indeks, naglowek in enumerate(naglowki_stref):
        blok = min(bloki, key=lambda b: _odleglosc_od_bloku(naglowek.y, b))
        dol = (
            naglowki_stref[indeks + 1].y
            if indeks + 1 < len(naglowki_stref)
            else min(e.y for e in blok) - _MARGINES_WIERSZA
        )
        nazwa, opis = _nazwa_i_opis(fragmenty, naglowek, dol, x_termin)
        terminy = _terminy_bloku(blok, liczby, kolumny, rodzaje, rok)
        _sprawdz_kompletnosc(nazwa, terminy)
        strefy.append(Strefa(nazwa=nazwa, opis=opis, terminy=terminy))
    return Harmonogram(rok=rok, strefy=strefy)


def _fragmenty(dane: bytes) -> tuple[list[_Fragment], str]:
    try:
        strona = PdfReader(io.BytesIO(dane)).pages[0]
    except Exception as err:  # pypdf zgłasza różne wyjątki dla uszkodzonych plików
        raise BladHarmonogramu(f"nie da się otworzyć PDF-a: {err}") from err
    fragmenty: list[_Fragment] = []

    def odwiedz(tekst, cm, tm, czcionka, rozmiar):
        tekst = tekst.strip()
        if not tekst:
            return
        a, b, _c, _d, e, f = tm
        cm_a, cm_b, cm_c, cm_d, cm_e, cm_f = cm
        nazwa_czcionki = str((czcionka or {}).get("/BaseFont", ""))
        fragmenty.append(
            _Fragment(
                x=e * cm_a + f * cm_c + cm_e,
                y=e * cm_b + f * cm_d + cm_f,
                tekst=tekst,
                obrocony=abs(b) > abs(a),
                kursywa="Italic" in nazwa_czcionki,
            )
        )

    tekst = strona.extract_text(visitor_text=odwiedz)
    return fragmenty, tekst


def _rok(tekst: str) -> int:
    zwarty = re.sub(r"\s+", "", tekst)
    if trafienie := re.search(r"wroku(20\d\d)", zwarty):
        return int(trafienie.group(1))
    raise BladHarmonogramu("nie znaleziono roku w nagłówku")


def _kolumny_miesiecy(fragmenty: list[_Fragment]) -> list[tuple[int, float]]:
    kolumny = {}
    for f in fragmenty:
        if f.obrocony and f.tekst.lower() in MIESIACE:
            kolumny[MIESIACE.index(f.tekst.lower()) + 1] = f.x
    if len(kolumny) != 12:
        raise BladHarmonogramu(f"znaleziono {len(kolumny)} kolumn miesięcy zamiast 12")
    return sorted(kolumny.items(), key=lambda kv: kv[1])


def _x_kolumny_termin(fragmenty: list[_Fragment]) -> float:
    kandydaci = [f.x for f in fragmenty if f.obrocony and f.tekst == "Termin"]
    if not kandydaci:
        raise BladHarmonogramu("brak kolumny 'Termin'")
    return min(kandydaci)


def _legenda(fragmenty: list[_Fragment]) -> dict[str, str]:
    """Który termin (I czy II) obejmuje odpady selektywne.

    W strefach wiejskich selektywne są w II terminie, w mieście w I. Dopisek
    '+ selektywnych' stoi w legendzie pod etykietą terminu, którego dotyczy.
    """
    etykieta_i = next((f for f in fragmenty if f.tekst.startswith("I termin")), None)
    etykieta_ii = next((f for f in fragmenty if f.tekst.startswith("II termin")), None)
    selektywne = next(
        (f for f in fragmenty if "selektyw" in f.tekst and not f.obrocony), None
    )
    if not (etykieta_i and etykieta_ii and selektywne):
        raise BladHarmonogramu("nie odczytano legendy terminów I/II")
    powyzej = [e for e in (etykieta_i, etykieta_ii) if e.y >= selektywne.y - 1]
    if not powyzej:
        raise BladHarmonogramu("dopisek o selektywnych poza legendą")
    z_selektywnymi = min(powyzej, key=lambda e: e.y - selektywne.y)
    if z_selektywnymi is etykieta_i:
        return {"I": ZMIESZANE_SELEKTYWNE, "II": ZMIESZANE, "G": WIELKOGABARYTY}
    return {"I": ZMIESZANE, "II": ZMIESZANE_SELEKTYWNE, "G": WIELKOGABARYTY}


def _bloki(etykiety: list[_Fragment]) -> list[list[_Fragment]]:
    """Grupy etykiet I/II/G; każda strefa zaczyna się od etykiety I."""
    bloki: list[list[_Fragment]] = []
    for etykieta in sorted(etykiety, key=lambda e: -e.y):
        if etykieta.tekst == "I" or not bloki:
            bloki.append([])
        bloki[-1].append(etykieta)
    return bloki


def _odleglosc_od_bloku(y: float, blok: list[_Fragment]) -> float:
    gora = max(e.y for e in blok) + _MARGINES_BLOKU
    dol = min(e.y for e in blok) - _MARGINES_BLOKU
    if dol <= y <= gora:
        return 0.0
    return min(abs(y - gora), abs(y - dol))


def _scal_liczby(fragmenty: list[_Fragment]) -> list[_Fragment]:
    """pypdf dzieli liczby na pojedyncze cyfry ('1', '4'); sklej sąsiadów z linii."""
    wynik: list[_Fragment] = []
    for f in sorted(fragmenty, key=lambda f: (round(f.y), f.x)):
        poprzedni = wynik[-1] if wynik else None
        if (
            poprzedni
            and re.fullmatch(r"\d+", poprzedni.tekst)
            and re.fullmatch(r"\d+,?", f.tekst)
            and abs(poprzedni.y - f.y) < _TOLERANCJA_LINII
            and 0 < f.x - poprzedni.x < _MAKS_ODSTEP_CYFR
        ):
            poprzedni.tekst += f.tekst
            poprzedni.kursywa = poprzedni.kursywa or f.kursywa
        else:
            wynik.append(_Fragment(f.x, f.y, f.tekst, f.obrocony, f.kursywa))
    return wynik


def _nazwa_i_opis(
    fragmenty: list[_Fragment], naglowek: _Fragment, dol: float, x_termin: float
) -> tuple[str, str]:
    linie: dict[float, list[_Fragment]] = {}
    for f in fragmenty:
        if (
            f.obrocony
            or f.x >= x_termin - _TOLERANCJA_KOLUMNY_TERMIN
            or not dol < f.y <= naglowek.y + 1
        ):
            continue
        klucz = next((y for y in linie if abs(y - f.y) < _TOLERANCJA_LINII), f.y)
        linie.setdefault(klucz, []).append(f)
    tekst = "\n".join(
        " ".join(f.tekst for f in sorted(linie[y], key=lambda f: f.x))
        for y in sorted(linie, reverse=True)
    )
    trafienie = re.match(r"\s*STREFA\s*([A-Z])\s*(\d+)\s*[-–]?\s*(.*)", tekst, re.S)
    if not trafienie:
        raise BladHarmonogramu(f"nieczytelny nagłówek strefy: {tekst[:40]!r}")
    nazwa = f"{trafienie.group(1)}{trafienie.group(2)}"
    linie_opisu = [
        re.sub(r"[ \t]+", " ", linia).strip()
        for linia in trafienie.group(3).split("\n")
        if linia.strip()
    ]
    # Strefy miejskie wymieniają ulice po przecinku i łamią długie nazwy między
    # liniami ('Janiny' / 'Brzostowskiej'); strefy bez przecinków mają jedną
    # pozycję w linii.
    if any("," in linia for linia in linie_opisu):
        opis = ""
        for linia in linie_opisu:
            laczenie = "\n" if opis.endswith((",", ".")) or not opis else " "
            opis = f"{opis}{laczenie}{linia}" if opis else linia
    else:
        opis = "\n".join(linie_opisu)
    return nazwa, opis.rstrip(".")


def _terminy_bloku(
    blok: list[_Fragment],
    liczby: list[_Fragment],
    kolumny: list[tuple[int, float]],
    rodzaje: dict[str, str],
    rok: int,
) -> list[Termin]:
    gora = max(e.y for e in blok) + _MARGINES_WIERSZA
    dol = min(e.y for e in blok) - _MARGINES_WIERSZA
    terminy = set()
    for liczba in liczby:
        if not dol <= liczba.y <= gora:
            continue
        wiersz = min(blok, key=lambda e: abs(e.y - liczba.y))
        # liczby są wyrównane do środka komórki, a x to lewa krawędź tekstu
        miesiac = min(kolumny, key=lambda kv: abs(kv[1] - (liczba.x + 3)))[0]
        dzien = int(liczba.tekst.rstrip(","))
        try:
            dzien_wywozu = date(rok, miesiac, dzien)
        except ValueError as err:
            raise BladHarmonogramu(
                f"niepoprawna data {dzien}.{miesiac}.{rok} (wiersz {wiersz.tekst})"
            ) from err
        terminy.add(Termin(dzien_wywozu, rodzaje[wiersz.tekst], liczba.kursywa))
    return sorted(terminy)


def _sprawdz_kompletnosc(nazwa: str, terminy: list[Termin]) -> None:
    """Każdy miesiąc ma oba terminy podstawowe; inaczej układ się zmienił."""
    for rodzaj in (ZMIESZANE, ZMIESZANE_SELEKTYWNE):
        miesiace = {t.data.month for t in terminy if t.rodzaj == rodzaj}
        if miesiace != set(range(1, 13)):
            brakujace = sorted(set(range(1, 13)) - miesiace)
            raise BladHarmonogramu(
                f"strefa {nazwa}: brak terminów '{rodzaj}' w miesiącach {brakujace}"
            )
