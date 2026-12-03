"""Wspólne fixtures testów."""

from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Pozwól ładować integrację z custom_components."""
    return


@pytest.fixture
def pdf():
    """Zawartość pliku PDF z katalogu fixtures."""
    return lambda nazwa: (FIXTURES / nazwa).read_bytes()
