"""Rozpoznawanie plików harmonogramu po nazwie."""

import pytest

from custom_components.odpady_wadowice.zrodlo import _PLIK_RE


@pytest.mark.parametrize(
    ("nazwa", "oczekiwane"),
    [
        # prawdziwe nazwy z biblioteki mediów wadowice.pl
        ("Strefa-B-wioski-2026.pdf", ("B", "2026")),
        ("Strefa-B-wioski-2024-N.pdf", ("B", "2024")),
        ("Strefa-A-miasto-2022-styczen.pdf", ("A", "2022")),
        ("Strefa-C-Chocznia-2020-r-poprawiona1.pdf", ("C", "2020")),
        ("Strefa-A-miasto-2020-r1.pdf", ("A", "2020")),
        ("strefa57.jpg", None),
        ("Strefa-mlodych-2024.pdf", None),
    ],
)
def test_nazwy_plikow(nazwa, oczekiwane):
    trafienie = _PLIK_RE.search(f"https://wadowice.pl/wp-content/uploads/x/{nazwa}")
    wynik = (trafienie.group(1).upper(), trafienie.group(2)) if trafienie else None
    assert wynik == oczekiwane
