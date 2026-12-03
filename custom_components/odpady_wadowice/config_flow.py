"""Konfiguracja: wybór miejscowości lub ulicy."""

from __future__ import annotations

from typing import Any

import aiohttp
import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.util import dt as dt_util

from .const import CONF_MIEJSCOWOSC, DOMAIN, LOGGER
from .parser import BladHarmonogramu, Strefa, normalizuj
from .zrodlo import async_lista_plikow, async_znajdz_strefe

SCHEMAT = vol.Schema({vol.Required(CONF_MIEJSCOWOSC): str})


class OdpadyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Dodanie miejscowości."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Zapytaj o miejscowość i sprawdź, czy jest w harmonogramie."""
        bledy: dict[str, str] = {}
        if user_input is not None:
            miejscowosc = user_input[CONF_MIEJSCOWOSC].strip()
            await self.async_set_unique_id(normalizuj(miejscowosc))
            self._abort_if_unique_id_configured()
            try:
                strefa = await self._async_znajdz(miejscowosc)
            except (aiohttp.ClientError, TimeoutError, ValueError):
                LOGGER.exception("Nie udało się pobrać harmonogramu")
                bledy["base"] = "cannot_connect"
            except BladHarmonogramu:
                LOGGER.exception("Nie udało się odczytać harmonogramu")
                bledy["base"] = "blad_odczytu"
            else:
                if strefa is None:
                    bledy[CONF_MIEJSCOWOSC] = "nie_znaleziono"
                else:
                    return self.async_create_entry(
                        title=f"{miejscowosc} (strefa {strefa.nazwa})",
                        data={CONF_MIEJSCOWOSC: miejscowosc},
                    )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(SCHEMAT, user_input),
            errors=bledy,
        )

    async def _async_znajdz(self, miejscowosc: str) -> Strefa | None:
        pliki = await async_lista_plikow(self.hass)
        lata = [rok for rok in pliki if rok <= dt_util.now().year + 1]
        if not lata:
            raise BladHarmonogramu("na stronie gminy nie ma harmonogramów")
        wynik = await async_znajdz_strefe(self.hass, miejscowosc, pliki[max(lata)])
        return wynik[1] if wynik else None
