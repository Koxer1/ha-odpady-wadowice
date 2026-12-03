"""Kalendarz terminów wywozu odpadów."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import OdpadyConfigEntry
from .const import DOMAIN, opis, tytul
from .coordinator import OdpadyCoordinator
from .parser import Termin


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OdpadyConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Dodaj kalendarz dla wpisu."""
    async_add_entities([KalendarzWywozu(entry.runtime_data)])


def _zdarzenie(termin: Termin) -> CalendarEvent:
    return CalendarEvent(
        start=termin.data,
        end=termin.data + timedelta(days=1),
        summary=tytul(termin),
        description=opis(termin),
        uid=f"{DOMAIN}-{termin.data.isoformat()}-{termin.rodzaj}",
    )


class KalendarzWywozu(CoordinatorEntity[OdpadyCoordinator], CalendarEntity):
    """Całodniowe wydarzenia w dni wywozu."""

    _attr_name = "Wywóz śmieci"
    _attr_icon = "mdi:trash-can-outline"

    def __init__(self, coordinator: OdpadyCoordinator) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_kalendarz"

    @property
    def event(self) -> CalendarEvent | None:
        """Dzisiejszy albo najbliższy wywóz."""
        dzis = dt_util.now().date()
        termin = next(
            (t for t in self.coordinator.data.terminy if t.data >= dzis), None
        )
        return _zdarzenie(termin) if termin else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Wydarzenia nachodzące na zakres."""
        wynik = []
        for termin in self.coordinator.data.terminy:
            poczatek = dt_util.start_of_local_day(termin.data)
            if poczatek < end_date and poczatek + timedelta(days=1) > start_date:
                wynik.append(_zdarzenie(termin))
        return wynik

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Skąd pochodzą terminy."""
        dane = self.coordinator.data
        dzis = dt_util.now().date()
        return {
            "miejscowosc": self.coordinator.miejscowosc,
            "strefa": dane.strefa,
            "lata": dane.lata,
            "zrodlo": dane.zrodlo,
            # do list na pulpicie: karta nie ma dostępu do calendar.get_events
            "nadchodzace": [
                {
                    "data": t.data.isoformat(),
                    "rodzaj": t.rodzaj,
                    "inny_dzien": t.inny_dzien,
                }
                for t in dane.terminy
                if t.data >= dzis
            ],
        }
