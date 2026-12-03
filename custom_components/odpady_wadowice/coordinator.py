"""Koordynator: terminy wywozu z pamięcią na dysku."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_MIEJSCOWOSC,
    DOMAIN,
    DZIEN_STYCZNIA_BEZ_ALARMU,
    INTERWAL_AKTUALIZACJI,
    LOGGER,
    ZGLOSZENIE_BLAD,
    ZGLOSZENIE_BRAK,
)
from .parser import BladHarmonogramu, Termin
from .zrodlo import async_lista_plikow, async_znajdz_strefe

if TYPE_CHECKING:
    from . import OdpadyConfigEntry

WERSJA_ZAPISU = 1


@dataclass
class DaneOdpadow:
    """Terminy ze wszystkich zapamiętanych lat."""

    terminy: list[Termin] = field(default_factory=list)
    strefa: str | None = None
    zrodlo: str | None = None
    lata: list[int] = field(default_factory=list)


class OdpadyCoordinator(DataUpdateCoordinator[DaneOdpadow]):
    """Sprawdza stronę gminy i trzyma terminy dla jednej miejscowości.

    Terminy są zapisywane na dysku, więc niedostępność strony gminy albo
    restart HA nie kasują kalendarza. Plik jest pobierany ponownie tylko
    wtedy, gdy gmina wgra nową wersję (zmieni się adres pliku).
    """

    config_entry: OdpadyConfigEntry

    def __init__(self, hass: HomeAssistant, entry: OdpadyConfigEntry) -> None:
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=INTERWAL_AKTUALIZACJI,
        )
        self.miejscowosc: str = entry.data[CONF_MIEJSCOWOSC]
        self._magazyn: Store[dict[str, Any]] = Store(
            hass, WERSJA_ZAPISU, f"{DOMAIN}.{entry.entry_id}"
        )
        self._lata: dict[str, dict[str, Any]] = {}

    async def _async_setup(self) -> None:
        zapis = await self._magazyn.async_load()
        self._lata = (zapis or {}).get("lata", {})

    async def _async_update_data(self) -> DaneOdpadow:
        dzis = dt_util.now().date()
        try:
            pliki = await async_lista_plikow(self.hass)
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            if not self._lata:
                raise UpdateFailed(f"Strona gminy niedostępna: {err}") from err
            LOGGER.warning(
                "Strona gminy niedostępna, zostają zapisane terminy: %s", err
            )
            pliki = {}

        zmiany = False
        nieodczytane: list[int] = []
        for rok in (dzis.year, dzis.year + 1):
            pliki_roku = pliki.get(rok)
            if not pliki_roku:
                continue
            zapis = self._lata.get(str(rok))
            if zapis and zapis["url"] in {p.url for p in pliki_roku.values()}:
                continue
            try:
                wynik = await async_znajdz_strefe(
                    self.hass,
                    self.miejscowosc,
                    pliki_roku,
                    preferowana=zapis["litera"] if zapis else None,
                )
            except (aiohttp.ClientError, TimeoutError) as err:
                LOGGER.warning("Nie udało się pobrać harmonogramu na %s: %s", rok, err)
                continue
            except BladHarmonogramu as err:
                LOGGER.error("Nie udało się odczytać harmonogramu na %s: %s", rok, err)
                nieodczytane.append(rok)
                continue
            if wynik is None:
                LOGGER.error(
                    "Harmonogram na %s nie obejmuje miejscowości %s",
                    rok,
                    self.miejscowosc,
                )
                nieodczytane.append(rok)
                continue
            plik, strefa = wynik
            LOGGER.info(
                "Wczytano harmonogram na %s: strefa %s, %s terminów",
                rok,
                strefa.nazwa,
                len(strefa.terminy),
            )
            self._lata[str(rok)] = {
                "url": plik.url,
                "litera": plik.litera,
                "strefa": strefa.nazwa,
                "pobrano": dt_util.utcnow().isoformat(),
                "terminy": [
                    [t.data.isoformat(), t.rodzaj, t.inny_dzien] for t in strefa.terminy
                ],
            }
            zmiany = True

        if zmiany:
            self._lata = {
                r: d for r, d in self._lata.items() if int(r) >= dzis.year - 1
            }
            await self._magazyn.async_save({"lata": self._lata})
        self._aktualizuj_zgloszenia(dzis, nieodczytane)
        return self._dane()

    def _dane(self) -> DaneOdpadow:
        terminy = sorted(
            Termin(date.fromisoformat(dzien), rodzaj, bool(inny))
            for rok in self._lata.values()
            for dzien, rodzaj, inny in rok["terminy"]
        )
        if not self._lata:
            return DaneOdpadow(terminy=terminy)
        najnowszy = self._lata[max(self._lata)]
        return DaneOdpadow(
            terminy=terminy,
            strefa=najnowszy["strefa"],
            zrodlo=najnowszy["url"],
            lata=sorted(int(rok) for rok in self._lata),
        )

    def _aktualizuj_zgloszenia(self, dzis: date, nieodczytane: list[int]) -> None:
        wpis = self.config_entry.entry_id
        brak_id = f"{ZGLOSZENIE_BRAK}_{wpis}"
        brak_biezacego_roku = str(dzis.year) not in self._lata and (
            dzis.month > 1 or dzis.day >= DZIEN_STYCZNIA_BEZ_ALARMU
        )
        if brak_biezacego_roku:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                brak_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=ZGLOSZENIE_BRAK,
                translation_placeholders={
                    "rok": str(dzis.year),
                    "miejscowosc": self.miejscowosc,
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, brak_id)

        blad_id = f"{ZGLOSZENIE_BLAD}_{wpis}"
        if nieodczytane:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                blad_id,
                is_fixable=False,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ZGLOSZENIE_BLAD,
                translation_placeholders={
                    "lata": ", ".join(map(str, nieodczytane)),
                    "miejscowosc": self.miejscowosc,
                },
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, blad_id)
