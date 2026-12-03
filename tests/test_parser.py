"""Parser na prawdziwych harmonogramach gminy.

Oczekiwane terminy przepisane ręcznie z tabel w plikach PDF.
"""

from datetime import date

import pytest

from custom_components.odpady_wadowice.parser import (
    WIELKOGABARYTY,
    ZMIESZANE,
    ZMIESZANE_SELEKTYWNE,
    BladHarmonogramu,
    parsuj,
)


def _dni(strefa, rodzaj):
    return [t.data for t in strefa.terminy if t.rodzaj == rodzaj]


def _daty(rok, *pary):
    return [date(rok, m, d) for m, d in pary]


def test_strefa_b8_2026_wszystkie_terminy(pdf):
    harmonogram = parsuj(pdf("Strefa-B-wioski-2026.pdf"))
    strefa = harmonogram.strefa_dla("Roków")

    assert harmonogram.rok == 2026
    assert strefa.nazwa == "B8"
    assert strefa.nazwy == ["BABICA", "ROKÓW"]
    assert _dni(strefa, ZMIESZANE) == _daty(
        2026,
        (1, 2), (2, 13), (3, 13), (4, 10), (5, 8), (6, 5), (7, 3),
        (8, 14), (9, 11), (10, 9), (11, 6), (12, 4), (12, 30),
    )  # fmt: skip
    assert _dni(strefa, ZMIESZANE_SELEKTYWNE) == _daty(
        2026,
        (1, 16), (1, 30), (2, 27), (3, 27), (4, 24), (5, 22), (6, 19),
        (7, 17), (7, 31), (8, 28), (9, 25), (10, 23), (11, 20), (12, 18),
    )  # fmt: skip
    assert _dni(strefa, WIELKOGABARYTY) == _daty(2026, (4, 20), (10, 12))
    inne_dni = [t.data for t in strefa.terminy if t.inny_dzien]
    assert inne_dni == [date(2026, 12, 30)]


def test_miasto_ma_selektywne_w_pierwszym_terminie(pdf):
    harmonogram = parsuj(pdf("Strefa-A-miasto-2026.pdf"))
    strefa = harmonogram.strefa_dla("Krakowska")

    assert strefa.nazwa == "A1"
    assert _dni(strefa, ZMIESZANE_SELEKTYWNE) == _daty(
        2026,
        (1, 8), (2, 3), (3, 3), (3, 31), (4, 14), (5, 12), (6, 9),
        (7, 7), (8, 4), (9, 1), (9, 29), (10, 13), (11, 10), (12, 8),
    )  # fmt: skip
    assert _dni(strefa, ZMIESZANE) == _daty(
        2026,
        (1, 20), (2, 17), (3, 17), (4, 28), (5, 26), (6, 23),
        (7, 21), (8, 18), (9, 15), (10, 27), (11, 24), (12, 22),
    )  # fmt: skip
    assert _dni(strefa, WIELKOGABARYTY) == _daty(2026, (3, 17), (9, 15))


@pytest.mark.parametrize(
    ("plik", "szukane", "strefa"),
    [
        ("Strefa-B-wioski-2026.pdf", "BABICA", "B8"),
        ("Strefa-B-wioski-2026.pdf", "stanislaw gorny", "B4"),
        ("Strefa-B-wioski-2026.pdf", "ZAWADKA", "B3"),
        ("Strefa-A-miasto-2026.pdf", "Jaworowa", "A3"),
        ("Strefa-A-miasto-2026.pdf", "Janiny Brzostowskiej", "A4"),
        ("Strefa-A-miasto-2026.pdf", "os. XX-Lecia", "A1"),
        ("Strefa-C-Chocznia-2026.pdf", "Zawale", "C1"),
        ("Strefa-C-Chocznia-2026.pdf", "Kaczyna", "C7"),
        ("Strefa-B-wioski-2025.pdf", "Rokow", "B8"),
    ],
)
def test_dopasowanie_miejscowosci(pdf, plik, szukane, strefa):
    assert parsuj(pdf(plik)).strefa_dla(szukane).nazwa == strefa


def test_brak_miejscowosci(pdf):
    assert parsuj(pdf("Strefa-B-wioski-2026.pdf")).strefa_dla("Wadowice") is None


@pytest.mark.parametrize(
    "plik",
    [
        "Strefa-A-miasto-2026.pdf",
        "Strefa-B-wioski-2025.pdf",
        "Strefa-B-wioski-2026.pdf",
        "Strefa-C-Chocznia-2026.pdf",
    ],
)
def test_kazda_strefa_ma_pelny_rok(pdf, plik):
    harmonogram = parsuj(pdf(plik))
    assert len(harmonogram.strefy) == 8
    for strefa in harmonogram.strefy:
        for rodzaj in (ZMIESZANE, ZMIESZANE_SELEKTYWNE):
            assert {d.month for d in _dni(strefa, rodzaj)} == set(range(1, 13))
        assert len(_dni(strefa, WIELKOGABARYTY)) == 2


def test_uszkodzony_plik():
    with pytest.raises(BladHarmonogramu):
        parsuj(b"to nie jest PDF")
