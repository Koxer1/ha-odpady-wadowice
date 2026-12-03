"""Najbliższy termin wywozu dla każdego rodzaju odpadów."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import OdpadyConfigEntry
from .coordinator import OdpadyCoordinator
from .parser import WIELKOGABARYTY, ZMIESZANE, ZMIESZANE_SELEKTYWNE, Termin

SENSORY = (
    (ZMIESZANE, "Wywóz: zmieszane", "mdi:trash-can-outline"),
    (ZMIESZANE_SELEKTYWNE, "Wywóz: zmieszane + selektywne", "mdi:recycle"),
    (WIELKOGABARYTY, "Wywóz: wielkogabaryty", "mdi:sofa-outline"),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OdpadyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Dodaj po jednym sensorze na rodzaj wywozu."""
    async_add_entities(
        NajblizszyWywoz(entry.runtime_data, rodzaj, nazwa, ikona)
        for rodzaj, nazwa, ikona in SENSORY
    )


class NajblizszyWywoz(CoordinatorEntity[OdpadyCoordinator], SensorEntity):
    """Data najbliższego (dzisiejszego lub przyszłego) wywozu danego rodzaju."""

    _attr_device_class = SensorDeviceClass.DATE

    def __init__(
        self, coordinator: OdpadyCoordinator, rodzaj: str, nazwa: str, ikona: str
    ) -> None:
        super().__init__(coordinator)
        self._rodzaj = rodzaj
        self._attr_name = nazwa
        self._attr_icon = ikona
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_{rodzaj}"

    async def async_added_to_hass(self) -> None:
        """Przelicz o północy: wczorajszy wywóz przestaje być najbliższym."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_track_time_change(
                self.hass, self._o_polnocy, hour=0, minute=0, second=5
            )
        )

    @callback
    def _o_polnocy(self, _teraz: datetime) -> None:
        self.async_write_ha_state()

    def _najblizszy(self) -> Termin | None:
        dzis = dt_util.now().date()
        return next(
            (
                t
                for t in self.coordinator.data.terminy
                if t.rodzaj == self._rodzaj and t.data >= dzis
            ),
            None,
        )

    @property
    def native_value(self) -> date | None:
        """Data wywozu albo brak, gdy nie ma jeszcze harmonogramu."""
        termin = self._najblizszy()
        return termin.data if termin else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Czy wywóz wypada w inny dzień tygodnia niż zwykle."""
        termin = self._najblizszy()
        return {"inny_dzien": bool(termin and termin.inny_dzien)}
