"""Konfiguracja, kalendarz i odporność na niedostępność strony gminy."""

from __future__ import annotations

import aiohttp
import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.odpady_wadowice.const import (
    CONF_MIEJSCOWOSC,
    DOMAIN,
    MEDIA_API_URL,
    ZGLOSZENIE_BRAK,
)

URL = "https://wadowice.pl/wp-content/uploads/2025/12/"
PLIKI_2026 = {
    f"{URL}Strefa-A-miasto-2026.pdf": "Strefa-A-miasto-2026.pdf",
    f"{URL}Strefa-B-wioski-2026.pdf": "Strefa-B-wioski-2026.pdf",
    f"{URL}Strefa-C-Chocznia-2026.pdf": "Strefa-C-Chocznia-2026.pdf",
}
KALENDARZ = "calendar.wywoz_smieci"


@pytest.fixture(autouse=True)
async def strefa_czasowa(hass: HomeAssistant, freezer):
    """Czas i strefa jak u użytkownika: 3 grudnia 2026, Polska."""
    await hass.config.async_set_time_zone("Europe/Warsaw")
    freezer.move_to("2026-12-03T09:00:00+00:00")


@pytest.fixture
def strona_gminy(aioclient_mock: AiohttpClientMocker, pdf):
    """Strona gminy z harmonogramami na 2026."""
    aioclient_mock.get(
        MEDIA_API_URL,
        json=[{"date": "2025-12-29T10:00:00", "source_url": url} for url in PLIKI_2026]
        + [{"date": "2026-11-26T08:00:00", "source_url": f"{URL}strefa57.jpg"}],
    )
    for url, plik in PLIKI_2026.items():
        aioclient_mock.get(url, content=pdf(plik))
    return aioclient_mock


async def _dodaj(hass: HomeAssistant, miejscowosc: str = "Roków") -> MockConfigEntry:
    wpis = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_MIEJSCOWOSC: miejscowosc},
        unique_id=miejscowosc.lower(),
    )
    wpis.add_to_hass(hass)
    assert await hass.config_entries.async_setup(wpis.entry_id)
    await hass.async_block_till_done()
    return wpis


async def test_konfiguracja_wsi(hass: HomeAssistant, strona_gminy) -> None:
    wynik = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert wynik["type"] is FlowResultType.FORM

    wynik = await hass.config_entries.flow.async_configure(
        wynik["flow_id"], {CONF_MIEJSCOWOSC: " Roków "}
    )
    await hass.async_block_till_done()

    assert wynik["type"] is FlowResultType.CREATE_ENTRY
    assert wynik["title"] == "Roków (strefa B8)"
    assert wynik["data"] == {CONF_MIEJSCOWOSC: "Roków"}
    assert hass.states.get(KALENDARZ) is not None


async def test_konfiguracja_nieznana_miejscowosc(
    hass: HomeAssistant, strona_gminy
) -> None:
    wynik = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    wynik = await hass.config_entries.flow.async_configure(
        wynik["flow_id"], {CONF_MIEJSCOWOSC: "Kraków"}
    )
    assert wynik["type"] is FlowResultType.FORM
    assert wynik["errors"] == {CONF_MIEJSCOWOSC: "nie_znaleziono"}


async def test_konfiguracja_bez_polaczenia(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.get(MEDIA_API_URL, exc=aiohttp.ClientError())
    wynik = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    wynik = await hass.config_entries.flow.async_configure(
        wynik["flow_id"], {CONF_MIEJSCOWOSC: "Roków"}
    )
    assert wynik["errors"] == {"base": "cannot_connect"}


async def test_kalendarz_pokazuje_jutrzejszy_wywoz(
    hass: HomeAssistant, strona_gminy
) -> None:
    await _dodaj(hass)

    stan = hass.states.get(KALENDARZ)
    assert stan.state == "off"
    assert stan.attributes["message"] == "Wywóz śmieci (zmieszane)"
    assert stan.attributes["start_time"] == "2026-12-04 00:00:00"
    assert stan.attributes["all_day"] is True
    assert stan.attributes["strefa"] == "B8"
    assert stan.attributes["lata"] == [2026]

    odpowiedz = await hass.services.async_call(
        "calendar",
        "get_events",
        {
            "entity_id": KALENDARZ,
            "start_date_time": "2026-12-01T00:00:00+01:00",
            "end_date_time": "2027-01-01T00:00:00+01:00",
        },
        blocking=True,
        return_response=True,
    )
    wydarzenia = odpowiedz[KALENDARZ]["events"]
    assert [(w["start"], w["summary"]) for w in wydarzenia] == [
        ("2026-12-04", "Wywóz śmieci (zmieszane)"),
        ("2026-12-18", "Wywóz śmieci (zmieszane + selektywne)"),
        ("2026-12-30", "Wywóz śmieci (zmieszane)"),
    ]
    assert "segregowane" in wydarzenia[1]["description"]
    assert "bio" in wydarzenia[1]["description"]
    assert "bio" not in wydarzenia[0]["description"]
    assert "inny dzień tygodnia" in wydarzenia[2]["description"]


async def test_terminy_przetrwaja_awarie_strony(
    hass: HomeAssistant, strona_gminy, aioclient_mock: AiohttpClientMocker
) -> None:
    wpis = await _dodaj(hass)
    assert await hass.config_entries.async_unload(wpis.entry_id)

    aioclient_mock.clear_requests()
    aioclient_mock.get(MEDIA_API_URL, exc=aiohttp.ClientError())
    assert await hass.config_entries.async_setup(wpis.entry_id)
    await hass.async_block_till_done()

    stan = hass.states.get(KALENDARZ)
    assert stan.attributes["start_time"] == "2026-12-04 00:00:00"


async def test_ten_sam_plik_nie_jest_pobierany_ponownie(
    hass: HomeAssistant, strona_gminy, aioclient_mock: AiohttpClientMocker
) -> None:
    wpis = await _dodaj(hass)
    pobrania_przed = aioclient_mock.call_count

    await wpis.runtime_data.async_refresh()

    # tylko lista plików, bez ponownego pobierania PDF-ów
    assert aioclient_mock.call_count == pobrania_przed + 1


async def test_zgloszenie_gdy_brak_harmonogramu_na_nowy_rok(
    hass: HomeAssistant, strona_gminy, freezer
) -> None:
    freezer.move_to("2027-02-01T09:00:00+00:00")
    wpis = await _dodaj(hass)

    rejestr = ir.async_get(hass)
    zgloszenie = rejestr.async_get_issue(DOMAIN, f"{ZGLOSZENIE_BRAK}_{wpis.entry_id}")
    assert zgloszenie is not None
    assert zgloszenie.translation_placeholders["rok"] == "2027"


async def test_sensory_najblizszego_wywozu(hass: HomeAssistant, strona_gminy) -> None:
    await _dodaj(hass)

    assert hass.states.get("sensor.wywoz_zmieszane").state == "2026-12-04"
    assert hass.states.get("sensor.wywoz_zmieszane_selektywne").state == "2026-12-18"
    # wielkogabaryty 2026 już były, a harmonogramu na 2027 jeszcze nie ma
    assert hass.states.get("sensor.wywoz_wielkogabaryty").state == "unknown"


async def test_sensor_przeskakuje_o_polnocy(
    hass: HomeAssistant, strona_gminy, freezer
) -> None:
    await _dodaj(hass)

    freezer.move_to("2026-12-04T23:00:10+00:00")  # 5 grudnia, 00:00:10 w Polsce
    async_fire_time_changed(hass)
    await hass.async_block_till_done()

    stan = hass.states.get("sensor.wywoz_zmieszane")
    assert stan.state == "2026-12-30"
    assert stan.attributes["inny_dzien"] is True


async def test_kalendarz_podaje_nadchodzace_terminy(
    hass: HomeAssistant, strona_gminy
) -> None:
    await _dodaj(hass)

    nadchodzace = hass.states.get(KALENDARZ).attributes["nadchodzace"]
    assert nadchodzace == [
        {"data": "2026-12-04", "rodzaj": "zmieszane", "inny_dzien": False},
        {"data": "2026-12-18", "rodzaj": "zmieszane_selektywne", "inny_dzien": False},
        {"data": "2026-12-30", "rodzaj": "zmieszane", "inny_dzien": True},
    ]
