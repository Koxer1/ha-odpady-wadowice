"""Pobieranie harmonogramów ze strony Gminy Wadowice (WordPress)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import LIMIT_CZASU_HTTP, LOGGER, MEDIA_API_URL, POSTS_API_URL
from .parser import BladHarmonogramu, Harmonogram, Strefa, parsuj

# Nazwy plików zmieniają się z roku na rok: "Strefa-B-wioski-2026.pdf",
# "Strefa-B-wioski-2024-N.pdf", "Strefa-C-Chocznia-2020-r-poprawiona1.pdf".
# Pewne są tylko litera strefy i rok; o wersji decyduje data wgrania.
_PLIK_RE = re.compile(r"/Strefa-([A-Za-z])-[^/]*?(20\d\d)[^/]*\.pdf$", re.I)
_LINK_PDF_RE = re.compile(r"""href=["']([^"']+\.pdf)["']""", re.I)


@dataclass(frozen=True)
class PlikHarmonogramu:
    """Plik PDF z harmonogramem jednej grupy stref (A, B lub C) na jeden rok."""

    url: str
    rok: int
    litera: str
    opublikowano: str


def _limit_czasu() -> aiohttp.ClientTimeout:
    return aiohttp.ClientTimeout(total=LIMIT_CZASU_HTTP)


async def _async_json(hass: HomeAssistant, url: str, params: dict[str, str]) -> Any:
    sesja = async_get_clientsession(hass)
    async with sesja.get(url, params=params, timeout=_limit_czasu()) as odpowiedz:
        odpowiedz.raise_for_status()
        return await odpowiedz.json(content_type=None)


async def async_lista_plikow(
    hass: HomeAssistant,
) -> dict[int, dict[str, PlikHarmonogramu]]:
    """Najnowszy plik dla każdego roku i grupy stref.

    Najpierw biblioteka mediów (zawiera też poprawione wersje plików),
    a gdy nic w niej nie pasuje - linki z wpisów o harmonogramach.
    """
    media = await _async_json(
        hass,
        MEDIA_API_URL,
        {
            "search": "Strefa",
            "mime_type": "application/pdf",
            "per_page": "100",
            "_fields": "date,source_url",
        },
    )
    kandydaci = [(m.get("source_url", ""), m.get("date", "")) for m in media]
    if not any(_PLIK_RE.search(url) for url, _ in kandydaci):
        LOGGER.debug("Brak harmonogramów w bibliotece mediów, sprawdzam wpisy")
        wpisy = await _async_json(
            hass,
            POSTS_API_URL,
            {"search": "harmonogram", "per_page": "20", "_fields": "date,content"},
        )
        for wpis in wpisy:
            tresc = (wpis.get("content") or {}).get("rendered", "")
            kandydaci.extend(
                (url, wpis.get("date", "")) for url in _LINK_PDF_RE.findall(tresc)
            )

    pliki: dict[int, dict[str, PlikHarmonogramu]] = {}
    for url, opublikowano in kandydaci:
        if not (trafienie := _PLIK_RE.search(url)):
            continue
        plik = PlikHarmonogramu(
            url=url,
            rok=int(trafienie.group(2)),
            litera=trafienie.group(1).upper(),
            opublikowano=opublikowano,
        )
        rok = pliki.setdefault(plik.rok, {})
        if plik.litera not in rok or plik.opublikowano > rok[plik.litera].opublikowano:
            rok[plik.litera] = plik
    return pliki


async def async_wczytaj(hass: HomeAssistant, plik: PlikHarmonogramu) -> Harmonogram:
    """Pobierz i odczytaj jeden plik."""
    sesja = async_get_clientsession(hass)
    async with sesja.get(plik.url, timeout=_limit_czasu()) as odpowiedz:
        odpowiedz.raise_for_status()
        dane = await odpowiedz.read()
    return await hass.async_add_executor_job(parsuj, dane)


async def async_znajdz_strefe(
    hass: HomeAssistant,
    miejscowosc: str,
    pliki_roku: dict[str, PlikHarmonogramu],
    preferowana: str | None = None,
) -> tuple[PlikHarmonogramu, Strefa] | None:
    """Plik i strefa obejmujące miejscowość albo None, gdy nigdzie jej nie ma.

    Zgłasza BladHarmonogramu, gdy miejscowości nie znaleziono, a któregoś pliku
    nie dało się odczytać - wtedy brak wyniku nie jest pewny.
    """
    bledy: list[str] = []
    for litera in sorted(pliki_roku, key=lambda lit: (lit != preferowana, lit)):
        plik = pliki_roku[litera]
        try:
            harmonogram = await async_wczytaj(hass, plik)
        except BladHarmonogramu as err:
            LOGGER.warning("Nie udało się odczytać %s: %s", plik.url, err)
            bledy.append(f"{plik.url}: {err}")
            continue
        if harmonogram.rok != plik.rok:
            LOGGER.warning(
                "Plik %s zawiera harmonogram na %s, nie na %s",
                plik.url,
                harmonogram.rok,
                plik.rok,
            )
            continue
        if strefa := harmonogram.strefa_dla(miejscowosc):
            return plik, strefa
    if bledy:
        raise BladHarmonogramu("; ".join(bledy))
    return None
