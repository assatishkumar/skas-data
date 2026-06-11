import logging
import json
import os
import pandas as pd
from datetime import date, timedelta, datetime
from typing import List, Optional, Dict, Any
from pathlib import Path
from kiteconnect import KiteConnect
from ..config.settings import get_settings
from .base import DataProvider

logger = logging.getLogger(__name__)

class KiteProvider(DataProvider):
    """
    Kite API Provider implementation.
    """
    def __init__(self, api_key: Optional[str] = None):
        self.settings = get_settings()
        
        # Priority: 1. Passed arg, 2. Env var (via settings), 3. Settings file
        self.api_key = api_key or self.settings.kite.api_key
        
        self.kite = self._initialize_kite()

    @property
    def session_file(self) -> Path:
        """Get path to session file based on API key."""
        db_path = Path(self.settings.database.stocks_path)
        if self.api_key:
            return db_path.parent / f".kite_session_{self.api_key}.json"
        return db_path.parent / ".kite_session.json"

    def _initialize_kite(self) -> Optional[KiteConnect]:
        """Initialize KiteConnect instance."""
        # Try to load session first to get cached API key if available
        session_data = self.load_session()
        
        # If no session found and no API key, try to discover any valid session file
        if not session_data and not self.api_key:
            session_data = self._discover_session()
            
        api_key = self.api_key
        if not api_key and session_data:
            api_key = session_data.get('api_key')
            # Update settings if we found it in cache
            if api_key:
                self.settings.kite.api_key = api_key
                self.api_key = api_key # Update instance var too
        
        if not api_key:
            # Try to get from env var directly if settings failed
            api_key = os.environ.get("KITE_API_KEY")
            
        if not api_key:
            logger.warning("Kite API Key not found. Client will not be initialized.")
            return None
            
        kite = KiteConnect(api_key=api_key)
        
        if session_data:
            access_token = session_data.get('access_token')
            if access_token:
                kite.set_access_token(access_token)
                self.settings.kite.access_token = access_token
            
        return kite

    def _discover_session(self) -> Optional[Dict[str, Any]]:
        """Scan for any valid session file in the data directory."""
        try:
            db_path = Path(self.settings.database.stocks_path)
            data_dir = db_path.parent
            
            # Look for .kite_session_*.json
            for file_path in data_dir.glob(".kite_session_*.json"):
                try:
                    with open(file_path, 'r') as f:
                        data = json.load(f)
                    
                    # Check if valid for today
                    if data.get('date') == date.today().isoformat():
                        logger.info(f"Discovered valid session file: {file_path.name}")
                        return data
                except Exception:
                    continue
                    
            return None
        except Exception as e:
            logger.warning(f"Failed to discover sessions: {e}")
            return None

    def load_session(self) -> Optional[Dict[str, Any]]:
        """Load session data from file if valid for today."""
        if not self.session_file.exists():
            return None
            
        try:
            with open(self.session_file, 'r') as f:
                data = json.load(f)
                
            session_date = data.get('date')
            
            if session_date == date.today().isoformat():
                logger.info("Loaded valid session from cache")
                return data
            else:
                logger.info("Session expired or invalid")
                return None
        except Exception as e:
            logger.warning(f"Failed to load session: {e}")
            return None

    def is_session_valid(self) -> bool:
        """Check if a valid session exists for today."""
        return self.load_session() is not None



    def save_session(self, access_token: str, api_key: Optional[str] = None, api_secret: Optional[str] = None):
        """Save access token and credentials to session file."""
        try:
            # Ensure directory exists
            self.session_file.parent.mkdir(parents=True, exist_ok=True)
            
            # Load existing data to preserve fields
            existing_data = {}
            if self.session_file.exists():
                try:
                    with open(self.session_file, 'r') as f:
                        existing_data = json.load(f)
                except:
                    pass
            
            data = {
                'date': date.today().isoformat(),
                'access_token': access_token,
                'api_key': api_key or self.api_key or existing_data.get('api_key'),
                'api_secret': api_secret or self.settings.kite.api_secret or existing_data.get('api_secret')
            }
            
            with open(self.session_file, 'w') as f:
                json.dump(data, f)
            logger.info("Session saved to cache")
        except Exception as e:
            logger.error(f"Failed to save session: {e}")

    def authenticate(self, request_token: str, api_secret: Optional[str] = None, api_key: Optional[str] = None) -> str:
        """
        Authenticate using request token and return access token.
        Updates the settings with the new access token.
        """
        # If API key is provided, update it and re-initialize
        if api_key:
            self.api_key = api_key
            self.kite = self._initialize_kite()
            
        # Try to get secret from arg, then settings, then cached session
        secret = api_secret or self.settings.kite.api_secret
        
        if not secret:
            # Try to load any valid session (even if expired) to get the secret
            db_path = Path(self.settings.database.stocks_path)
            data_dir = db_path.parent
            
            # Use specific session file if api_key is known
            if self.api_key and self.session_file.exists():
                 try:
                    with open(self.session_file, 'r') as f:
                        data = json.load(f)
                    secret = data.get('api_secret')
                 except:
                     pass
            
            # If still not found, try to discover from any session file
            if not secret:
                for file_path in data_dir.glob(".kite_session_*.json"):
                    try:
                        with open(file_path, 'r') as f:
                            data = json.load(f)
                        if data.get('api_secret'):
                            secret = data.get('api_secret')
                            logger.info(f"Using discovered API Secret from {file_path.name}")
                            break
                    except:
                        continue
        
        if not secret:
            raise ValueError("Kite API Secret not configured")
            
        if not self.kite:
             raise ValueError("Kite client not initialized (missing API Key)")

        data = self.kite.generate_session(request_token, api_secret=secret)
        access_token = data["access_token"]
        self.kite.set_access_token(access_token)
        
        self.save_session(access_token, api_key=self.api_key, api_secret=secret)
        return access_token
    
    def set_access_token(self, access_token: str):
        """Set access token directly."""
        if not self.kite:
             raise ValueError("Kite client not initialized (missing API Key)")
             
        self.kite.set_access_token(access_token)
        self.save_session(access_token, api_key=self.api_key)

    def _instruments(self, exchange: str = "NSE") -> List[Dict[str, Any]]:
        """Instrument dump for an exchange, cached PER exchange (NSE/MCX/… don't collide)."""
        if not hasattr(self, '_instruments_cache'):
            self._instruments_cache: Dict[str, List[Dict[str, Any]]] = {}
        if exchange not in self._instruments_cache:
            logger.info(f"Fetching instruments list for {exchange}...")
            self._instruments_cache[exchange] = self.kite.instruments(exchange)
        return self._instruments_cache[exchange]

    def get_instrument_token(self, symbol: str, exchange: str = "NSE") -> Optional[int]:
        """Get instrument token for a symbol on an exchange."""
        for instrument in self._instruments(exchange):
            if instrument['tradingsymbol'] == symbol:
                return instrument['instrument_token']
        return None

    def fetch_historical(self, symbol: str, start_date: date, end_date: date,
                        interval: str = "day", asset_type: str = "stock",
                        exchange: str = "NSE", continuous: bool = False) -> pd.DataFrame:
        """Fetch historical OHLC for a symbol on an exchange (NSE default; MCX for commodities).

        ``continuous=True`` asks Kite to stitch a continuous futures series across rolls
        (only meaningful for a futures instrument token).
        """
        if not self.kite:
             raise ValueError("Kite client not initialized")

        token = self.get_instrument_token(symbol, exchange)
        if not token:
            logger.error(f"Instrument token not found for {symbol} on {exchange}")
            return pd.DataFrame()

        logger.info(f"Fetching data for {exchange}:{symbol} ({token}) from {start_date} to {end_date}")

        all_records = []
        current_start = start_date

        chunk_days = 1800
        if interval == "minute":
            chunk_days = 60
        elif interval in ["3minute", "5minute", "10minute", "15minute"]:
            chunk_days = 100
        elif interval in ["30minute", "60minute"]:
            chunk_days = 365

        while current_start <= end_date:
            current_end = min(current_start + timedelta(days=chunk_days), end_date)

            try:
                logger.debug(f"Fetching chunk: {current_start} to {current_end}")
                chunk_records = self.kite.historical_data(
                    token,
                    current_start,
                    current_end,
                    interval,
                    continuous=continuous,
                    oi=True
                )
                all_records.extend(chunk_records)
            except Exception as e:
                logger.error(f"Failed to fetch chunk {current_start} to {current_end}: {e}")
                raise e

            current_start = current_end + timedelta(days=1)

        df = pd.DataFrame(all_records)
        if df.empty:
            return df

        df['symbol'] = symbol
        df['date'] = pd.to_datetime(df['date']).dt.date

        return df

    def get_quote(self, symbols: List[str], exchange: str = "NSE") -> Dict[str, Any]:
        """Get live quotes for a list of symbols (prefix unqualified ones with ``exchange``)."""
        if not self.kite:
             raise ValueError("Kite client not initialized")

        formatted_symbols = []
        for s in symbols:
            if ":" in s:
                formatted_symbols.append(s)
            else:
                formatted_symbols.append(f"{exchange}:{s}")

        return self.kite.quote(formatted_symbols)

    def search_instruments(self, query: str, exchange: str = "NSE") -> List[Dict[str, Any]]:
        """Search for instruments matching the query."""
        if not self.kite:
             raise ValueError("Kite client not initialized")

        instruments = self._instruments(exchange)

        results = []
        query = query.upper()
        
        for instrument in instruments:
            if query in instrument['tradingsymbol'] or query in instrument.get('name', '').upper():
                results.append({
                    'symbol': instrument['tradingsymbol'],
                    'name': instrument.get('name', ''),
                    'token': instrument['instrument_token'],
                    'exchange': instrument['exchange'],
                    'type': instrument['instrument_type']
                })
                
        results.sort(key=lambda x: (x['symbol'] != query, len(x['symbol'])))
        return results[:20]
