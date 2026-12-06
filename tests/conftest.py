import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from atrapa import SKLEP, AtrapaShopera  # noqa: E402
from zemot_shoper_mcp.api import ShoperKlient  # noqa: E402
from zemot_shoper_mcp.konfiguracja import Konfiguracja  # noqa: E402
from zemot_shoper_mcp.kontekst import Kontekst  # noqa: E402


@pytest.fixture
def atrapa():
    return AtrapaShopera()


@pytest.fixture
def czekania():
    return []


@pytest.fixture
def konf(tmp_path, atrapa):
    return Konfiguracja(url=SKLEP, login=atrapa.login, haslo=atrapa.haslo, folder=tmp_path, tempo=1000)


@pytest.fixture
def ctx(konf, atrapa, czekania):
    klient = ShoperKlient(konf, transport=atrapa.transport(), czekaj=czekania.append)
    return Kontekst(konf, klient)
