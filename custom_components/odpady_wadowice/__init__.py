"""Odpady Wadowice: terminy wywozu odpadów z harmonogramów Gminy Wadowice."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import OdpadyCoordinator

PLATFORMS = [Platform.CALENDAR, Platform.SENSOR]

type OdpadyConfigEntry = ConfigEntry[OdpadyCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: OdpadyConfigEntry) -> bool:
    """Wczytaj harmonogram i dodaj kalendarz."""
    coordinator = OdpadyCoordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OdpadyConfigEntry) -> bool:
    """Usuń kalendarz."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
