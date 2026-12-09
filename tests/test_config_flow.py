"""Живий тест: багатосторінковий config flow на HA 2026.11.

- GPV: область -> випадаючий список груп з джерела -> запис.
- Yasno за адресою: область -> режим -> вулиця -> будинок ->
  група 19.1 визначається сама -> запис з адресою в заголовку.
- Yasno за групою: область -> режим -> список груп -> запис.
- Своє джерело: область -> URL+формат -> список груп -> запис.
- Дублікат (та сама область+група) — abort.
"""

import json
import re
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ha_power_outage_clock.const import (
    CONF_CITY_ID,
    CONF_CITY_QUERY,
    CONF_CUSTOM_FORMAT,
    CONF_CUSTOM_URL,
    CONF_GROUP,
    CONF_HOUSE_ID,
    CONF_HOUSE_QUERY,
    CONF_MODE,
    CONF_REGION,
    CONF_SCAN_INTERVAL,
    CONF_STREET_ID,
    CONF_STREET_QUERY,
    CONF_USE_CUSTOM_SOURCE,
    DOMAIN,
    MODE_ADDRESS,
    MODE_GROUP,
)

VINNYTSIA_URL = (
    "https://raw.githubusercontent.com/vn-progr/gpv-voe-vinnytsia/"
    "main/data/Vinnytsiaoblenerho.json"
)
KYIV_URL = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/"
    "regions/25/dsos/902/planned-outages"
)
DNIPRO_URL = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/"
    "regions/3/dsos/301/planned-outages"
)
ADDRESS_BASE = (
    "https://app.yasno.ua/api/blackout-service/public/shutdowns/addresses/v2"
)
CUSTOM_URL = "https://example.com/gpv.json"


def _mock_regions_no_cities(aioclient_mock):
    """Київ: у області нема населених пунктів — кроки міста
    пропускаються, cityId нікуди не передається."""
    aioclient_mock.get(
        f"{ADDRESS_BASE}/regions",
        json=[
            {
                "id": 25,
                "value": "Київ",
                "hasCities": False,
                "dsos": [{"id": 902, "name": "ДТЕК"}],
            }
        ],
    )


def _mock_regions_with_cities(aioclient_mock):
    """Дніпро: в області є населені пункти — кроки міста показуються."""
    aioclient_mock.get(
        f"{ADDRESS_BASE}/regions",
        json=[
            {
                "id": 3,
                "value": "Дніпро",
                "hasCities": True,
                "dsos": [{"id": 301, "name": "ДнЕМ"}],
            }
        ],
    )


@pytest.fixture(autouse=True)
def _mock_frontend_registration():
    """Створення запису через flow запускає async_setup інтеграції,
    а він — реєстрацію картки в Lovelace (таймер call_later на
    перевірку ресурсів). Мокаємо реєстрацію, як у решті тестів,
    щоб після тесту не лишався таймер."""
    with patch(
        "custom_components.ha_power_outage_clock.JSModuleRegistration.async_register",
        new=AsyncMock(),
    ):
        yield


def _sample(name: str) -> str:
    return (Path(__file__).parent / "samples" / name).read_text(encoding="utf-8")


async def _start_flow(hass: HomeAssistant):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    return result


async def _configure(hass: HomeAssistant, flow_id: str, data: dict):
    return await hass.config_entries.flow.async_configure(flow_id, data)


async def test_config_flow_gpv_group_dropdown(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))

    result = await _start_flow(hass)
    # Крок 1: область. Далі одразу крок групи — список з джерела.
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "group"

    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "1.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Вінницька область 1.1"
    assert result["data"][CONF_GROUP] == "1.1"
    assert result["data"][CONF_REGION] == "vinnytsia"


async def test_config_flow_duplicate_aborts(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))
    MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_REGION: "vinnytsia",
            CONF_GROUP: "1.1",
            CONF_SCAN_INTERVAL: 15,
            CONF_USE_CUSTOM_SOURCE: False,
            CONF_CUSTOM_URL: "",
            CONF_CUSTOM_FORMAT: "gpv",
        },
        unique_id="vinnytsia:1.1:builtin",
    ).add_to_hass(hass)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "1.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_config_flow_yasno_by_address(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(KYIV_URL, text=_sample("yasno-kyiv-19.json"))
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 41682, "value": "1"}, {"id": 41683, "value": "1/2"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 19, "subgroup": 1},
    )

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"

    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["step_id"] == "street_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Хрещатик"}
    )
    # Рівно одна вулиця — крок вибору вулиці пропущено, одразу будинок.
    assert result["step_id"] == "house_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1/"}
    )
    # Запит «1/» — навмисно без точного збігу («1» тепер
    # авто-вибирається), тож лишаємось на кроці вибору.
    assert result["step_id"] == "house"

    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_ID: "41682"}
    )
    assert result["step_id"] == "confirm_address"

    result = await _configure(
        hass, result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Київ, вул. Хрещатик 1 — 19.1"
    assert result["data"][CONF_GROUP] == "19.1"
    assert result["data"]["address_street"] == "вул. Хрещатик"
    assert result["data"]["address_house"] == "1"
    # Київ без міст: cityId ні в один запит адрес не передається.
    assert not any(
        "cityId" in str(url) for _, url, _, _ in aioclient_mock.mock_calls
    )


async def test_config_flow_yasno_by_group(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    aioclient_mock.get(KYIV_URL, text=_sample("yasno-kyiv-19.json"))

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_GROUP}
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "19.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Київ 19.1"


async def test_config_flow_custom_source(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    aioclient_mock.get(CUSTOM_URL, text=_sample("gpv-vinnytsia.json"))

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: True},
    )
    assert result["step_id"] == "custom"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_CUSTOM_URL: CUSTOM_URL, CONF_CUSTOM_FORMAT: "gpv"},
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "3.2", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_CUSTOM_URL] == CUSTOM_URL


async def test_config_flow_source_unreachable(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    aioclient_mock.get(VINNYTSIA_URL, status=500)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    # Список груп не отримано — помилка на кроці області.
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_config_flow_reconfigure(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock, freezer
):
    # Зразок GPV за 02.12.2026: координатор відкидає дані старші
    # за 2 дні, тому час заморожено на дату зразка.
    freezer.move_to("2026-12-02 15:00:00")
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_REGION: "vinnytsia",
            CONF_GROUP: "3.2",
            CONF_SCAN_INTERVAL: 15,
            CONF_USE_CUSTOM_SOURCE: False,
            CONF_CUSTOM_URL: "",
            CONF_CUSTOM_FORMAT: "gpv",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "1.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()

    assert entry.data[CONF_GROUP] == "1.1"
    state = hass.states.get("sensor.ha_power_outage_schedule")
    assert state is not None and state.state == "1.1 черга"


def _schema_defaults(schema) -> dict:
    """Дефолти полів схеми форми (ключ -> значення)."""
    return {str(marker): marker.default() for marker in schema.schema}


def _add_dummy_entries(hass: HomeAssistant, count: int) -> None:
    """Додати count записів у реєстр (тільки для підрахунку ліміту)."""
    for i in range(count):
        MockConfigEntry(
            domain=DOMAIN,
            unique_id=f"kyiv:{i + 1}.1:builtin",
            data={
                CONF_REGION: "kyiv",
                CONF_GROUP: f"{i + 1}.1",
                CONF_SCAN_INTERVAL: 15,
                CONF_USE_CUSTOM_SOURCE: False,
                CONF_CUSTOM_URL: "",
                CONF_CUSTOM_FORMAT: "gpv",
            },
        ).add_to_hass(hass)


async def test_config_flow_yasno_address_single_match_skips_both(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Адреса: по одному збігу вулиці і будинку — жодного кроку вибору."""
    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(KYIV_URL, text=_sample("yasno-kyiv-19.json"))
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 41682, "value": "1"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 19, "subgroup": 1},
    )

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["step_id"] == "street_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Хрещатик"}
    )
    assert result["step_id"] == "house_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1"}
    )
    # Рівно один будинок — одразу підтвердження, група 19.1 знайдена.
    assert result["step_id"] == "confirm_address"
    result = await _configure(
        hass, result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Київ, вул. Хрещатик 1 — 19.1"
    assert result["data"][CONF_GROUP] == "19.1"


async def test_config_flow_yasno_address_no_streets(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Адреса: 0 вулиць — помилка «не знайдено» на тому ж кроці."""
    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(KYIV_URL, text=_sample("yasno-kyiv-19.json"))
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[],
    )

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Неіснуюча"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "street_query"
    assert result["errors"] == {"base": "no_streets"}


async def test_config_flow_yasno_address_group_not_found_from_list(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """/group повернув 404 після вибору будинку зі списку —
    чесна помилка no_group_for_address, а не cannot_connect."""
    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 41682, "value": "1"}, {"id": 41683, "value": "1/2"}],
    )
    aioclient_mock.get(re.compile(r"addresses/v2/group.*"), status=404)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Хрещатик"}
    )
    assert result["step_id"] == "house_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1/"}
    )
    # Запит «1/» — навмисно без точного збігу («1» тепер
    # авто-вибирається), тож лишаємось на кроці вибору.
    assert result["step_id"] == "house"
    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_ID: "41682"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "house"
    assert result["errors"] == {"base": "no_group_for_address"}


async def test_config_flow_yasno_address_group_not_found_single_match(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """/group повернув 404 при авто-переході (один будинок) —
    той самий крок house_query з no_group_for_address."""
    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 41682, "value": "1"}],
    )
    aioclient_mock.get(re.compile(r"addresses/v2/group.*"), status=404)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Хрещатик"}
    )
    assert result["step_id"] == "house_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "house_query"
    assert result["errors"] == {"base": "no_group_for_address"}


async def test_config_flow_yasno_address_group_connection_error(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """/group не відповідає (розрив з'єднання) — як раніше
    cannot_connect, а не no_group_for_address.

    AiohttpClientMocker тут не вміє кидати виняток з'єднання,
    тому помилка інжектиться патчем fetch-функції; мапінг
    ClientError -> YasnoAddressError покрито в test_yasno_address
    (500) і тим самим except у _get_json.
    """
    from custom_components.ha_power_outage_clock.yasno_address import (
        YasnoAddressError,
    )

    _mock_regions_no_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 907, "value": "вул. Хрещатик"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 41682, "value": "1"}],
    )

    with patch(
        "custom_components.ha_power_outage_clock.config_flow"
        ".async_fetch_group_by_address",
        side_effect=YasnoAddressError("boom"),
    ):
        result = await _start_flow(hass)
        result = await _configure(
            hass,
            result["flow_id"],
            {CONF_REGION: "kyiv", CONF_USE_CUSTOM_SOURCE: False},
        )
        result = await _configure(
            hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
        )
        result = await _configure(
            hass, result["flow_id"], {CONF_STREET_QUERY: "Хрещатик"}
        )
        result = await _configure(
            hass, result["flow_id"], {CONF_HOUSE_QUERY: "1"}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "house_query"
        assert result["errors"] == {"base": "cannot_connect"}


async def test_config_flow_kyiv_defaults(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Дефолт скрізь — Київ і група 1.1."""
    from custom_components.ha_power_outage_clock.config_flow import (
        _all_defaults,
    )

    defaults = _all_defaults(None)
    assert defaults[CONF_REGION] == "kyiv"
    assert defaults[CONF_GROUP] == "1.1"

    result = await _start_flow(hass)
    assert _schema_defaults(result["data_schema"])[CONF_REGION] == "kyiv"

    # Крок групи: дефолт — 1.1, якщо вона є в джерелі.
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "group"
    assert _schema_defaults(result["data_schema"])[CONF_GROUP] == "1.1"


async def test_config_flow_max_clocks_aborts(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Ліміт: 10 записів — 11-й відхиляється з max_entries."""
    from custom_components.ha_power_outage_clock.const import MAX_CLOCKS

    assert MAX_CLOCKS == 10
    _add_dummy_entries(hass, 10)
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "3.2", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "max_entries"


async def test_config_flow_max_clocks_nine_creates(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Ліміт: 9 записів — 10-й ще створюється."""
    _add_dummy_entries(hass, 9)
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "3.2", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_GROUP] == "3.2"


async def test_config_flow_reconfigure_ignores_max_clocks(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock, freezer
):
    """Ліміт: переналаштування існуючого запису при 10 записах — ок."""
    # Зразок GPV за 02.12.2026: координатор відкидає дані старші
    # за 2 дні, тому час заморожено на дату зразка.
    freezer.move_to("2026-12-02 15:00:00")
    _add_dummy_entries(hass, 9)
    aioclient_mock.get(VINNYTSIA_URL, text=_sample("gpv-vinnytsia.json"))
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            CONF_REGION: "vinnytsia",
            CONF_GROUP: "3.2",
            CONF_SCAN_INTERVAL: 15,
            CONF_USE_CUSTOM_SOURCE: False,
            CONF_CUSTOM_URL: "",
            CONF_CUSTOM_FORMAT: "gpv",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={
            "source": config_entries.SOURCE_RECONFIGURE,
            "entry_id": entry.entry_id,
        },
    )
    assert result["type"] is FlowResultType.FORM
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "vinnytsia", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "group"
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_GROUP: "1.1", CONF_SCAN_INTERVAL: 15},
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data[CONF_GROUP] == "1.1"

async def test_config_flow_yasno_address_dnipro_with_city(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Дніпро: живий ланцюжок 06.12.2026 — м. Дніпро id 6 ->
    вул. Вінницька id 548 -> будинок «1» id 22530 -> група 17.1.

    cityId=6 передається у вулиці, будинки і групу; заголовок
    запису — з містом.
    """
    _mock_regions_with_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"),
        json=[{"id": 6, "value": "м. Дніпро"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[{"id": 548, "value": "вул. Вінницька"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[{"id": 22530, "value": "1"}],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 17, "subgroup": 1},
    )
    # У зразку Дніпра є тільки групи 1.1 і 3.1 — додаємо 17.1
    # копією 1.1, щоб жива перевірка групи на кроці підтвердження
    # пройшла через справжній розбір розкладу.
    dnipro_doc = json.loads(_sample("yasno-dnipro.json"))
    dnipro_doc["17.1"] = dnipro_doc["1.1"]
    aioclient_mock.get(DNIPRO_URL, json=dnipro_doc)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "dnipro", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    # Область з містами — перший крок адреси це місто.
    assert result["step_id"] == "city_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_CITY_QUERY: "Дніпро"}
    )
    # Рівно одне місто — крок вибору пропущено, одразу вулиця.
    assert result["step_id"] == "street_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Вінницька"}
    )
    assert result["step_id"] == "house_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1"}
    )
    # Рівно один будинок — одразу підтвердження, група 17.1.
    assert result["step_id"] == "confirm_address"
    assert result["description_placeholders"]["city"] == "м. Дніпро, "

    result = await _configure(
        hass, result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Дніпро, м. Дніпро, вул. Вінницька 1 — 17.1"
    assert result["data"][CONF_GROUP] == "17.1"
    assert result["data"]["address_city"] == "м. Дніпро"
    assert result["data"]["address_street"] == "вул. Вінницька"
    assert result["data"]["address_house"] == "1"

    # cityId=6 — у запитах вулиць, будинків і групи.
    urls = [str(url) for _, url, _, _ in aioclient_mock.mock_calls]
    assert any("addresses/v2/cities" in url for url in urls)
    for fragment in ("streets", "houses", "group"):
        assert any(
            f"addresses/v2/{fragment}" in url and "cityId=6" in url
            for url in urls
        ), fragment


async def test_config_flow_yasno_address_city_select(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Дніпро: кілька міст у пошуку — крок вибору міста зі списку."""
    _mock_regions_with_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"),
        json=[
            {"id": 6, "value": "м. Дніпро"},
            {"id": 7, "value": "м. Дніпровське"},
        ],
    )

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "dnipro", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["step_id"] == "city_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_CITY_QUERY: "Дніпр"}
    )
    # Запит «Дніпр» — без точного збігу, тож крок вибору міста.
    assert result["step_id"] == "city"
    result = await _configure(
        hass, result["flow_id"], {CONF_CITY_ID: "6"}
    )
    assert result["step_id"] == "street_query"


async def test_config_flow_yasno_address_exact_match(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Дніпро: точний збіг на всіх трьох кроках — жодного вибору.

    Кілька результатів на кожному кроці, але запит точно дорівнює
    одному з них («Дніпро» -> «м. Дніпро» id 6, «Вінницька» ->
    «вул. Вінницька» id 548, «1» -> «1» id 22530) — майстер іде
    далі без кроків вибору, група 17.1.
    """
    _mock_regions_with_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"),
        json=[
            {"id": 6, "value": "м. Дніпро"},
            {"id": 7, "value": "м. Дніпровське"},
        ],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/streets.*"),
        json=[
            {"id": 548, "value": "вул. Вінницька"},
            {"id": 549, "value": "вул. Вінницький"},
        ],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/houses.*"),
        json=[
            {"id": 22530, "value": "1"},
            {"id": 22531, "value": "1А"},
            {"id": 22532, "value": "10"},
        ],
    )
    aioclient_mock.get(
        re.compile(r"addresses/v2/group.*"),
        json={"group": 17, "subgroup": 1},
    )
    dnipro_doc = json.loads(_sample("yasno-dnipro.json"))
    dnipro_doc["17.1"] = dnipro_doc["1.1"]
    aioclient_mock.get(DNIPRO_URL, json=dnipro_doc)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "dnipro", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["step_id"] == "city_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_CITY_QUERY: "Дніпро"}
    )
    # Точний «м. Дніпро» серед кількох — крок вибору пропущено.
    assert result["step_id"] == "street_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_STREET_QUERY: "Вінницька"}
    )
    assert result["step_id"] == "house_query"

    result = await _configure(
        hass, result["flow_id"], {CONF_HOUSE_QUERY: "1"}
    )
    # Точний «1» серед кількох — одразу підтвердження, група 17.1.
    assert result["step_id"] == "confirm_address"
    assert result["description_placeholders"]["city"] == "м. Дніпро, "

    result = await _configure(
        hass, result["flow_id"], {CONF_SCAN_INTERVAL: 15}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Дніпро, м. Дніпро, вул. Вінницька 1 — 17.1"
    assert result["data"][CONF_GROUP] == "17.1"


def test_find_exact_match():
    """Точний збіг: регістр, префікси, два точні — None."""
    from custom_components.ha_power_outage_clock.config_flow import (
        _find_exact_match,
    )

    cities = [
        {"id": 6, "value": "м. Дніпро"},
        {"id": 7, "value": "м. Дніпровське"},
    ]
    assert _find_exact_match(cities, "Дніпро")["id"] == 6
    assert _find_exact_match(cities, "дніпро")["id"] == 6
    assert _find_exact_match(cities, "м. Дніпро")["id"] == 6
    assert _find_exact_match(cities, "Дніпр") is None
    assert _find_exact_match(cities, "Хрещатик") is None
    assert _find_exact_match(cities, "") is None
    streets = [
        {"id": 548, "value": "вул. Вінницька"},
        {"id": 549, "value": "вул. Вінницький"},
    ]
    assert _find_exact_match(streets, "Вінницька")["id"] == 548
    assert _find_exact_match(streets, "вул. Вінницька")["id"] == 548
    houses = [
        {"id": 1, "value": "1"},
        {"id": 2, "value": "1А"},
        {"id": 3, "value": "10"},
    ]
    assert _find_exact_match(houses, "1")["id"] == 1
    assert _find_exact_match(houses, "1а")["id"] == 2
    # Два точні збіги після нормалізації — вибір лишається за людиною.
    dupes = [
        {"id": 1, "value": "Дніпро"},
        {"id": 2, "value": "м. Дніпро"},
    ]
    assert _find_exact_match(dupes, "Дніпро") is None


def test_region_options_alphabetical():
    """Список областей і міст у майстрі — в алфавітному порядку (укр. абетка)."""
    from custom_components.ha_power_outage_clock.config_flow import (
        _region_options,
    )

    assert [o["label"] for o in _region_options()] == [
        "Вінницька область",
        "Дніпро",
        "Дніпро (ЦЕК)",
        "Дніпропетровська область",
        "Житомирська область",
        "Закарпатська область",
        "Запорізька область",
        "Івано-Франківська область",
        "Київ",
        "Київська область",
        "Львівська область",
        "Одеська область",
        "Полтавська область",
        "Рівненська область",
        "Тернопільська область",
        "Харківська область",
        "Хмельницька область",
        "Черкаська область",
        "Чернігівська область",
    ]


async def test_config_flow_yasno_address_no_cities(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """Адреса: 0 міст — помилка «не знайдено» на тому ж кроці."""
    _mock_regions_with_cities(aioclient_mock)
    aioclient_mock.get(
        re.compile(r"addresses/v2/cities.*"),
        json=[],
    )

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "dnipro", CONF_USE_CUSTOM_SOURCE: False},
    )
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["step_id"] == "city_query"
    result = await _configure(
        hass, result["flow_id"], {CONF_CITY_QUERY: "Неіснуюче"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "city_query"
    assert result["errors"] == {"base": "no_cities"}


async def test_config_flow_yasno_address_regions_unreachable(
    hass: HomeAssistant, enable_custom_integrations, aioclient_mock
):
    """/regions недоступний — cannot_connect на кроці режиму."""
    aioclient_mock.get(f"{ADDRESS_BASE}/regions", status=500)

    result = await _start_flow(hass)
    result = await _configure(
        hass,
        result["flow_id"],
        {CONF_REGION: "dnipro", CONF_USE_CUSTOM_SOURCE: False},
    )
    assert result["step_id"] == "mode"
    result = await _configure(
        hass, result["flow_id"], {CONF_MODE: MODE_ADDRESS}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "mode"
    assert result["errors"] == {"base": "cannot_connect"}
