import logging
import pandas as pd
from datetime import date, timedelta
from typing import Optional, Dict, Any, List
from .storage import StorageBackend
from .providers.base import DataProvider
from .providers.kite_provider import KiteProvider

logger = logging.getLogger(__name__)

class SkasData:
    """
    Unified interface for managing stock data.
    Orchestrates storage and data providers to ensure data availability.
    """
    def __init__(self, provider: Optional[DataProvider] = None, storage: Optional[StorageBackend] = None, cache_only: bool = False, options_db_path: Optional[str] = None, **kwargs):
        self.storage = storage or StorageBackend()
        self.cache_only = cache_only
        self._options_db_path = options_db_path  # defaults to settings.database.path lazily
        self._options = None  # lazily-built DatabaseManager for the NSE options store

        if self.cache_only:
            self.provider = None
        else:
            self.provider = provider or KiteProvider(**kwargs)

    # ------------------------------------------------------------------ options
    def _options_store(self):
        """Lazily open the NSE options DuckDB store (separate from the equity cache)."""
        if self._options is None:
            from .core.database import DatabaseManager
            from .config.settings import get_settings
            path = self._options_db_path or get_settings().database.path
            self._options = DatabaseManager(path)
        return self._options

    def get_option_chain(self, underlying: str, on_date: date, expiry: Optional[date] = None) -> pd.DataFrame:
        """Option chain for an index/underlying on a date (optionally a single expiry)."""
        return self._options_store().get_option_chain(underlying, on_date, expiry=expiry)

    def get_option_series(self, underlying: str, expiry: date, strike: float, option_type: str,
                          start_date: Optional[date] = None, end_date: Optional[date] = None) -> pd.DataFrame:
        """Daily OHLC/settle/OI series for one option contract."""
        return self._options_store().get_option_series(
            underlying, expiry, strike, option_type, start_date=start_date, end_date=end_date)

    def list_option_expiries(self, underlying: str, on_date: Optional[date] = None) -> List[date]:
        """Distinct expiries cached for an underlying (that traded on ``on_date`` if given)."""
        return self._options_store().list_option_expiries(underlying, on_date=on_date)

    def list_option_underlyings(self) -> List[str]:
        """Underlyings (NIFTY, BANKNIFTY, …) present in the options cache."""
        return self._options_store().get_symbols_with_data()

    def options_coverage(self, underlying: str) -> Dict[str, Any]:
        """Coverage summary (date range, record/trading-day counts) for an underlying."""
        return self._options_store().options_coverage(underlying)

    def refresh_options(self, underlyings: List[str], start_date: date, end_date: date,
                        instruments: Optional[List[str]] = None,
                        pause_seconds: float = 0.0) -> Dict[str, Any]:
        """Download NSE F&O bhavcopy for a date range and upsert option rows for the
        given underlyings. Bhavcopy is a public NSE download — this works without a
        Kite login (even in cache_only mode). Returns a per-status summary.
        """
        from datetime import timedelta
        from .nse_options_data_collector import NSEOptionsDataCollector
        store = self._options_store()
        collector = NSEOptionsDataCollector(store.db_path)
        wanted = {u.upper() for u in underlyings}
        instruments = instruments or ["OPTIDX"]
        days = saved_rows = 0
        errors: List[str] = []
        d = start_date
        while d <= end_date:
            if d.weekday() < 5:  # skip weekends
                try:
                    raw = collector.download_bhav_copy(d)
                    if raw is not None:
                        proc = collector.process_options_data(raw, d)
                        proc = proc[proc["symbol"].str.upper().isin(wanted)]
                        if len(proc):
                            saved_rows += store.save_options(proc)
                            days += 1
                except Exception as e:  # keep going across the range
                    errors.append(f"{d}: {e}")
                if pause_seconds:
                    import time
                    time.sleep(pause_seconds)
            d += timedelta(days=1)
        return {"underlyings": sorted(wanted), "days_saved": days,
                "rows_saved": saved_rows, "errors": errors}

    # ----------------------------------------------------------------- futures
    def get_future_series(self, underlying: str, expiry: Optional[date] = None,
                          start_date: Optional[date] = None, end_date: Optional[date] = None) -> pd.DataFrame:
        """Daily OHLC/settle/OI series for an index/stock future. Without ``expiry`` this
        returns the front-month continuous series (nearest not-yet-expired contract per day)."""
        return self._options_store().get_future_series(
            underlying, expiry=expiry, start_date=start_date, end_date=end_date)

    def list_future_underlyings(self) -> List[str]:
        """Underlyings (NIFTY, BANKNIFTY, …) present in the futures cache."""
        return self._options_store().list_future_underlyings()

    def list_future_expiries(self, underlying: str, on_date: Optional[date] = None) -> List[date]:
        """Distinct futures expiries cached for an underlying (trading on ``on_date`` if given)."""
        return self._options_store().list_future_expiries(underlying, on_date=on_date)

    def futures_coverage(self, underlying: str) -> Dict[str, Any]:
        """Coverage summary (date range, record/trading-day counts) for a futures underlying."""
        return self._options_store().futures_coverage(underlying)

    def refresh_futures(self, underlyings: List[str], start_date: date, end_date: date,
                        instruments: Optional[List[str]] = None,
                        pause_seconds: float = 0.0) -> Dict[str, Any]:
        """Download NSE F&O bhavcopy for a date range and upsert FUTURES rows for the
        given underlyings. Like ``refresh_options`` this uses the public bhavcopy
        download, so it works without a Kite login (even in cache_only mode).
        """
        from .nse_options_data_collector import NSEOptionsDataCollector
        store = self._options_store()
        collector = NSEOptionsDataCollector(store.db_path)
        wanted = {u.upper() for u in underlyings}
        days = saved_rows = 0
        errors: List[str] = []
        d = start_date
        while d <= end_date:
            if d.weekday() < 5:  # skip weekends
                try:
                    raw = collector.download_bhav_copy(d)
                    if raw is not None:
                        proc = collector.process_futures_data(raw, d)
                        proc = proc[proc["symbol"].str.upper().isin(wanted)]
                        if len(proc):
                            saved_rows += store.save_futures(proc)
                            days += 1
                except Exception as e:  # keep going across the range
                    errors.append(f"{d}: {e}")
                if pause_seconds:
                    import time
                    time.sleep(pause_seconds)
            d += timedelta(days=1)
        return {"underlyings": sorted(wanted), "days_saved": days,
                "rows_saved": saved_rows, "errors": errors}

    # ------------------------------------------------------------- MCX commodities
    def _nearest_future(self, name: str, exchange: str = "MCX") -> Optional[Dict[str, Any]]:
        """The nearest not-yet-expired futures contract for ``name`` (e.g. GOLD) on ``exchange``."""
        insts = self.provider._instruments(exchange)  # KiteProvider per-exchange cache
        today = date.today()
        futs = [i for i in insts
                if i.get("instrument_type") == "FUT" and (i.get("name") or "").upper() == name.upper()]
        active = sorted((i for i in futs if i.get("expiry") and i["expiry"] >= today),
                        key=lambda i: i["expiry"])
        if active:
            return active[0]
        return sorted(futs, key=lambda i: i.get("expiry") or today)[-1] if futs else None

    def fetch_gold_futures(self, start_date: date, end_date: date, symbol: str = "GOLD",
                           store_as: str = "GOLD", continuous: bool = True,
                           exchange: str = "MCX") -> pd.DataFrame:
        """Fetch the MCX GOLD futures daily series (continuous by default) and cache it in
        the equity store under ``store_as`` so the platform's spot provider can read it as
        an ordinary 'stock' series. Requires a live Kite session (not cache_only)."""
        if self.cache_only or not self.provider:
            raise RuntimeError("fetch_gold_futures requires a live session (cache_only can't fetch)")
        inst = self._nearest_future(symbol, exchange)
        if inst is None:
            raise RuntimeError(f"No {symbol} futures contract found on {exchange}")
        try:
            df = self.provider.fetch_historical(
                inst["tradingsymbol"], start_date, end_date, interval="day",
                asset_type="stock", exchange=exchange, continuous=continuous)
        except Exception:
            # Continuous stitching can be unsupported for some tokens — fall back to the
            # single front-month contract's own history.
            df = self.provider.fetch_historical(
                inst["tradingsymbol"], start_date, end_date, interval="day",
                asset_type="stock", exchange=exchange, continuous=False)
        if df is None or len(df) == 0:
            return df
        df = df.copy()
        df["symbol"] = store_as.upper()
        self.storage.save_prices(df, asset_type="stock")
        return df

    def login(self, request_token: str, api_secret: Optional[str] = None, api_key: Optional[str] = None) -> str:
        """
        Authenticate with the provider.
        
        Args:
            request_token: Token from Kite login redirect.
            api_secret: Kite API Secret.
            api_key: Kite API Key (optional if already set).
            
        Returns:
            Access token.
        """
        if self.cache_only:
            raise RuntimeError("Cannot login in cache_only mode")
            
        if hasattr(self.provider, 'authenticate'):
            return self.provider.authenticate(request_token, api_secret=api_secret, api_key=api_key)
        raise NotImplementedError("Provider does not support authentication")

    def is_session_valid(self) -> bool:
        """Check if a valid session exists."""
        if self.cache_only:
            return False
            
        if hasattr(self.provider, 'is_session_valid'):
            return self.provider.is_session_valid()
        return True # Default to True for providers that don't need session (e.g. mock)

    def get_prices(self, symbol: str, start_date: Optional[date] = None, end_date: Optional[date] = None, 
                   asset_type: str = "stock", use_cache: bool = True) -> pd.DataFrame:
        """
        Get historical prices for a symbol.
        Automatically fetches missing data if use_cache is True.
        
        Args:
            symbol: Trading symbol.
            start_date: Start date (inclusive). Defaults to 2010-01-01 if not provided.
            end_date: End date (inclusive). Defaults to today.
            asset_type: 'stock', 'etf', 'mf'.
            use_cache: If True, checks DB first and fills gaps. If False, fetches from API.
        """
        symbol = symbol.upper()
        
        # Default dates
        if not end_date:
            end_date = date.today()
        if not start_date:
            start_date = date(2010, 1, 1)
            
        if self.cache_only:
            # In cache_only mode, we strictly read from DB.
            # We ignore use_cache=False because we can't fetch.
            if not use_cache:
                logger.warning("cache_only=True but use_cache=False. Ignoring use_cache and reading from DB.")
            return self.storage.get_prices(symbol, start_date, end_date, asset_type=asset_type)

        if not use_cache:
            logger.info(f"Bypassing cache. Fetching {symbol} from {start_date} to {end_date}")
            return self.provider.fetch_historical(symbol, start_date, end_date, asset_type=asset_type)
            
        # Check coverage in DB
        stats = self.storage.get_coverage_stats(symbol, asset_type=asset_type)
        db_start = stats.get('start_date')
        db_end = stats.get('end_date')
        
        # Logic to fill gaps
        if not db_start or not db_end:
            # No data in DB
            logger.info(f"No data in cache for {symbol}. Fetching full range {start_date} to {end_date}")
            df = self.provider.fetch_historical(symbol, start_date, end_date, asset_type=asset_type)
            self.storage.save_prices(df, asset_type=asset_type)
        else:
            # Check for gaps
            # 1. Gap before existing data
            if start_date < db_start:
                gap_end = db_start - timedelta(days=1)
                logger.info(f"Gap detected before cache. Fetching {symbol} from {start_date} to {gap_end}")
                df_before = self.provider.fetch_historical(symbol, start_date, gap_end, asset_type=asset_type)
                self.storage.save_prices(df_before, asset_type=asset_type)
                
            # 2. Gap after existing data
            if end_date > db_end:
                gap_start = db_end + timedelta(days=1)
                logger.info(f"Gap detected after cache. Fetching {symbol} from {gap_start} to {end_date}")
                df_after = self.provider.fetch_historical(symbol, gap_start, end_date, asset_type=asset_type)
                self.storage.save_prices(df_after, asset_type=asset_type)
                
        # Return from DB
        return self.storage.get_prices(symbol, start_date, end_date, asset_type=asset_type)

    def get_quote(self, symbols: List[str]) -> Dict[str, Any]:
        """Get live quotes."""
        if self.cache_only or not self.provider:
             raise RuntimeError("Live quotes not available in cache_only mode")
        return self.provider.get_quote(symbols)
        
    def search_instruments(self, query: str, exchange: str = "NSE") -> List[Dict[str, Any]]:
        """Search for instruments."""
        if self.cache_only or not self.provider:
             raise RuntimeError("Search not available in cache_only mode")
        return self.provider.search_instruments(query, exchange)

    def get_coverage_stats(self, symbol: str, asset_type: str = "stock") -> Dict[str, Any]:
        """Get coverage statistics."""
        return self.storage.get_coverage_stats(symbol, asset_type)

    def list_cached_symbols(self, asset_type: str = "stock") -> List[str]:
        """List all cached symbols."""
        return self.storage.list_symbols(asset_type)

    def refresh_cache(self, asset_type: str = "stock") -> Dict[str, str]:
        """
        Refresh cache for all symbols of a given type.
        Returns a dictionary mapping symbol to status.
        """
        if self.cache_only:
             raise RuntimeError("Cannot refresh cache in cache_only mode")

        symbols = self.list_cached_symbols(asset_type)
        results = {}
        
        for symbol in symbols:
            try:
                # get_prices with defaults fetches up to today
                self.get_prices(symbol, asset_type=asset_type)
                results[symbol] = "Updated"
            except Exception as e:
                logger.error(f"Failed to refresh {symbol}: {e}")
                results[symbol] = f"Error: {str(e)}"
                
        return results
