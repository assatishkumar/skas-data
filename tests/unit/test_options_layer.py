"""Options data layer: bhavcopy parsing (both formats), upsert, and SkasData accessors."""

from __future__ import annotations

import os
import tempfile
from datetime import date, datetime

import pandas as pd
import pytest

from skas_data import SkasData
from skas_data.core.database import DatabaseManager
from skas_data.nse_options_data_collector import NSEOptionsDataCollector


@pytest.fixture()
def db_path():
    tmp = tempfile.mkdtemp()
    yield os.path.join(tmp, "opt.db")


def _legacy_frame():
    return pd.DataFrame([{
        "INSTRUMENT": "OPTIDX", "SYMBOL": "NIFTY", "EXPIRY_DT": "25-Jan-2024",
        "STRIKE_PR": 21000, "OPTION_TYP": "CE", "OPEN": 100, "HIGH": 120, "LOW": 90,
        "CLOSE": 110, "SETTLE_PR": 110, "CONTRACTS": 5000, "VAL_INLAKH": 55,
        "OPEN_INT": 12000, "CHG_IN_OI": 300,
    }])


def _udiff_frame():
    return pd.DataFrame([{
        "FinInstrmTp": "IDO", "TckrSymb": "NIFTY", "XpryDt": "2024-08-01",
        "StrkPric": 24000, "OptnTp": "PE", "OpnPric": 80, "HghPric": 95, "LwPric": 70,
        "ClsPric": 85, "SttlmPric": 85, "TtlTradgVol": 4000, "TtlTrfVal": 34,
        "OpnIntrst": 9000, "ChngInOpnIntrst": -100,
    }])


def _legacy_fut_frame():
    return pd.DataFrame([{
        "INSTRUMENT": "FUTIDX", "SYMBOL": "NIFTY", "EXPIRY_DT": "25-Jan-2024",
        "STRIKE_PR": 0, "OPTION_TYP": "XX", "OPEN": 21000, "HIGH": 21200, "LOW": 20900,
        "CLOSE": 21100, "SETTLE_PR": 21100, "CONTRACTS": 8000, "VAL_INLAKH": 900,
        "OPEN_INT": 50000, "CHG_IN_OI": 1200,
    }])


def _udiff_fut_frame():
    return pd.DataFrame([{
        "FinInstrmTp": "IDF", "TckrSymb": "NIFTY", "XpryDt": "2024-08-29",
        "StrkPric": 0, "OptnTp": "", "OpnPric": 24000, "HghPric": 24200, "LwPric": 23900,
        "ClsPric": 24100, "SttlmPric": 24100, "TtlTradgVol": 7000, "TtlTrfVal": 800,
        "OpnIntrst": 45000, "ChngInOpnIntrst": -500,
    }])


def test_process_both_bhavcopy_formats(db_path):
    c = NSEOptionsDataCollector(db_path)
    legacy = c.process_options_data(_legacy_frame(), datetime(2024, 1, 2))
    udiff = c.process_options_data(_udiff_frame(), datetime(2024, 8, 2))
    assert list(legacy.columns) == NSEOptionsDataCollector._OUT_COLUMNS
    assert list(udiff.columns) == NSEOptionsDataCollector._OUT_COLUMNS
    assert legacy.iloc[0]["symbol"] == "NIFTY" and legacy.iloc[0]["option_type"] == "CE"
    # UDiFF maps the renamed columns correctly.
    assert udiff.iloc[0]["option_type"] == "PE" and udiff.iloc[0]["close"] == 85


def test_save_options_is_idempotent_upsert(db_path):
    c = NSEOptionsDataCollector(db_path)
    dm = DatabaseManager(db_path)
    rows = c.process_options_data(_legacy_frame(), datetime(2024, 1, 2))
    assert dm.save_options(rows) == 1
    # Re-saving the same (date,symbol,expiry,strike,type) replaces, not duplicates.
    assert dm.save_options(rows) == 1
    assert dm.options_coverage("NIFTY")["total_records"] == 1


def test_skas_data_options_accessors(db_path):
    c = NSEOptionsDataCollector(db_path)
    dm = DatabaseManager(db_path)
    dm.save_options(c.process_options_data(_legacy_frame(), datetime(2024, 1, 2)))
    dm.save_options(c.process_options_data(_udiff_frame(), datetime(2024, 8, 2)))

    sd = SkasData(cache_only=True, options_db_path=db_path)
    assert sd.list_option_underlyings() == ["NIFTY"]
    assert sd.list_option_expiries("NIFTY") == [date(2024, 1, 25), date(2024, 8, 1)]

    chain = sd.get_option_chain("NIFTY", date(2024, 1, 2))
    assert len(chain) == 1 and {"strike_price", "option_type"} <= set(chain.columns)

    series = sd.get_option_series("NIFTY", date(2024, 1, 25), 21000, "CE")
    assert len(series) == 1 and series.iloc[0]["close"] == 110.0

    cov = sd.options_coverage("NIFTY")
    assert cov["start_date"] == date(2024, 1, 2) and cov["end_date"] == date(2024, 8, 2)
    assert cov["total_records"] == 2 and cov["trading_days"] == 2


def test_process_both_futures_formats(db_path):
    c = NSEOptionsDataCollector(db_path)
    legacy = c.process_futures_data(_legacy_fut_frame(), datetime(2024, 1, 2))
    udiff = c.process_futures_data(_udiff_fut_frame(), datetime(2024, 8, 2))
    assert list(legacy.columns) == NSEOptionsDataCollector._FUT_OUT_COLUMNS
    assert list(udiff.columns) == NSEOptionsDataCollector._FUT_OUT_COLUMNS
    assert "strike_price" not in legacy.columns and "option_type" not in legacy.columns
    assert legacy.iloc[0]["symbol"] == "NIFTY" and legacy.iloc[0]["close"] == 21100
    assert udiff.iloc[0]["close"] == 24100


def test_save_futures_is_idempotent_upsert(db_path):
    c = NSEOptionsDataCollector(db_path)
    dm = DatabaseManager(db_path)
    rows = c.process_futures_data(_legacy_fut_frame(), datetime(2024, 1, 2))
    assert dm.save_futures(rows) == 1
    assert dm.save_futures(rows) == 1  # upsert, not duplicate
    assert dm.futures_coverage("NIFTY")["total_records"] == 1


def test_skas_data_futures_accessors(db_path):
    c = NSEOptionsDataCollector(db_path)
    dm = DatabaseManager(db_path)
    dm.save_futures(c.process_futures_data(_legacy_fut_frame(), datetime(2024, 1, 2)))
    dm.save_futures(c.process_futures_data(_udiff_fut_frame(), datetime(2024, 8, 2)))

    sd = SkasData(cache_only=True, options_db_path=db_path)
    assert sd.list_future_underlyings() == ["NIFTY"]
    assert sd.list_future_expiries("NIFTY") == [date(2024, 1, 25), date(2024, 8, 29)]

    # Front-month continuous series: one row per trade_date.
    series = sd.get_future_series("NIFTY")
    assert len(series) == 2 and "close" in series.columns and "rn" not in series.columns

    cov = sd.futures_coverage("NIFTY")
    assert cov["start_date"] == date(2024, 1, 2) and cov["end_date"] == date(2024, 8, 2)
    assert cov["total_records"] == 2 and cov["trading_days"] == 2
