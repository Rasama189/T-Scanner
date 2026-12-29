import pytest

from ml.dati.names import Name, parse, series, yahoo_symbol


def test_perpetual_usdt():
    assert parse("BTC-USDT-SWAP") == Name("BTC-USDT-SWAP", "BTC", False)


@pytest.mark.parametrize("raw,base", [("LUNA-USDT-SWAP-OLD", "LUNA"), ("SRM-USDT-SWAP#OLD#1668412990787", "SRM")])
def test_moneta_rimossa_resta_separata_da_quella_nuova(raw, base):
    n = parse(raw)
    assert n.old and n.base == base
    assert n.key != parse(f"{base}-USDT-SWAP").key


@pytest.mark.parametrize("raw", ["BTC-USD-SWAP", "BTC-USDC-SWAP", "TEST002-USDT-SWAP", "TESTD-USDT-SWAP", "1INCH-USD-SWAP#OLD#1744099803570",
                                 "BTC-USD_UM_XPERP-310404", "", "BTC-USDT"])
def test_fuori_dallo_storico(raw):
    assert parse(raw) is None


@pytest.mark.parametrize("raw,serie", [
    ("MATIC-USDT-SWAP#OLD#1725436913368", "MATIC-USDT-SWAP"),            # tolta nel 2024: dal 21/8/2023 è MATIC-USDT-SWAP
    ("SRM-USDT-SWAP#OLD#1668412990787", "SRM-USDT-SWAP#OLD#1668412990787"),  # tolta prima del cambio di nome
    ("LUNA-USDT-SWAP-OLD", "LUNA-USDT-SWAP-OLD"), ("BTC-USDT-SWAP", "BTC-USDT-SWAP")])
def test_serie_spezzata_dal_cambio_di_nome(raw, serie):
    assert series(raw) == serie


def test_simboli_yahoo():
    assert yahoo_symbol("XAU") == "GC=F"
    assert yahoo_symbol("NVDA") == "NVDA"
    assert yahoo_symbol("BRKB") == "BRK-B"
