"""Stałe integracji Odpady Wadowice."""

from __future__ import annotations

import logging
from datetime import timedelta

from .parser import WIELKOGABARYTY, ZMIESZANE, ZMIESZANE_SELEKTYWNE, Termin

DOMAIN = "odpady_wadowice"
LOGGER = logging.getLogger(__package__)

CONF_MIEJSCOWOSC = "miejscowosc"

MEDIA_API_URL = "https://wadowice.pl/wp-json/wp/v2/media"
POSTS_API_URL = "https://wadowice.pl/wp-json/wp/v2/posts"
INTERWAL_AKTUALIZACJI = timedelta(hours=12)
LIMIT_CZASU_HTTP = 30

# Do tego dnia stycznia brak harmonogramu na bieżący rok jest normalny.
DZIEN_STYCZNIA_BEZ_ALARMU = 10

ZGLOSZENIE_BRAK = "brak_harmonogramu"
ZGLOSZENIE_BLAD = "blad_odczytu"

TYTULY = {
    ZMIESZANE: "Wywóz śmieci (zmieszane)",
    ZMIESZANE_SELEKTYWNE: "Wywóz śmieci (zmieszane + selektywne)",
    WIELKOGABARYTY: "Wywóz wielkogabarytów",
}

# Zasady z drugiej strony harmonogramu gminy: bio od kwietnia do października
# jedzie ze zmieszanymi, a od listopada do marca tylko z selektywnymi.
_MIESIACE_BIO_ZE_ZMIESZANYMI = range(4, 11)


def tytul(termin: Termin) -> str:
    """Nazwa wydarzenia w kalendarzu."""
    return TYTULY[termin.rodzaj]


def opis(termin: Termin) -> str:
    """Co wystawić, według zasad z harmonogramu gminy."""
    if termin.rodzaj == WIELKOGABARYTY:
        tresc = (
            "Meble, dywany, materace, zużyty sprzęt elektryczny i elektroniczny, "
            "wyposażenie łazienek, opony (do 10 szt.)."
        )
    else:
        czesci = ["zmieszane (czarne worki lub pojemnik)"]
        if termin.rodzaj == ZMIESZANE_SELEKTYWNE:
            czesci.append("segregowane (papier, metale i tworzywa, szkło)")
        if (
            termin.rodzaj == ZMIESZANE_SELEKTYWNE
            or termin.data.month in _MIESIACE_BIO_ZE_ZMIESZANYMI
        ):
            czesci.append("bio (brązowe worki)")
        tresc = "Wystaw: " + ", ".join(czesci) + ". Popiół w osobnym pojemniku."
    tresc += " Przed posesję do 7:00."
    if termin.inny_dzien:
        tresc += " Uwaga: inny dzień tygodnia niż zwykle."
    return tresc
