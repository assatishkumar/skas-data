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
    def __init__(self, provider: Optional[DataProvider] = None, storage: Optional[StorageBackend] = None, cache_only: bool = False, **kwargs):
        self.storage = storage or StorageBackend()
        self.cache_only = cache_only
        
        if self.cache_only:
            self.provider = None
        else:
            self.provider = provider or KiteProvider(**kwargs)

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
