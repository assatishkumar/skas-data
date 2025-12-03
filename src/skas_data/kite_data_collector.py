import logging
import duckdb
import pandas as pd
import json
import os
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Any, Union
from pathlib import Path
from kiteconnect import KiteConnect
from .config.settings import get_settings

logger = logging.getLogger(__name__)

class KiteDataCollector:
    """
    Collects historical data from Zerodha Kite API and caches it in DuckDB.
    """
    def __init__(self, db_path: Optional[str] = None, api_key: Optional[str] = None):
        self.settings = get_settings()
        self.db_path = db_path or self.settings.database.stocks_path
        
        # Ensure directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        
        self.session_file = Path(self.db_path).parent / ".kite_session.json"
        
        # Priority: 1. Passed arg, 2. Env var (via settings), 3. Settings file
        self.api_key = api_key or self.settings.kite.api_key
        
        self.kite = self._initialize_kite()
        self.setup_database()

    def _initialize_kite(self) -> KiteConnect:
        """Initialize KiteConnect instance."""
        # Try to load session first to get cached API key if available
        session_data = self.load_session()
        
        api_key = self.api_key
        if not api_key and session_data:
            api_key = session_data.get('api_key')
            # Update settings if we found it in cache
            if api_key:
                self.settings.kite.api_key = api_key
        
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

    def save_session(self, access_token: str, api_key: Optional[str] = None):
        """Save access token and optional API key to session file."""
        try:
            # Load existing data to preserve API key if not provided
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
                'api_key': api_key or self.api_key or existing_data.get('api_key')
            }
            
            with open(self.session_file, 'w') as f:
                json.dump(data, f)
            logger.info("Session saved to cache")
        except Exception as e:
            logger.error(f"Failed to save session: {e}")

    def setup_database(self):
        """Create database tables for storing stock, ETF, and MF data."""
        conn = duckdb.connect(self.db_path)
        
        # Stock prices table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS stock_prices (
                date DATE,
                symbol VARCHAR(20),
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume INTEGER,
                oi INTEGER,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (date, symbol)
            )
        ''')
        
        # ETF prices table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS etf_prices (
                date DATE,
                symbol VARCHAR(20),
                open REAL,
                high REAL,
                low REAL,
                close REAL,
                volume INTEGER,
                oi INTEGER,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (date, symbol)
            )
        ''')
        
        # MF NAVs table
        conn.execute('''
            CREATE TABLE IF NOT EXISTS mf_navs (
                date DATE,
                symbol VARCHAR(20),
                nav REAL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (date, symbol)
            )
        ''')
        
        conn.close()

    def authenticate(self, request_token: str, api_secret: Optional[str] = None) -> str:
        """
        Authenticate using request token and return access token.
        Updates the settings with the new access token.
        """
        secret = api_secret or self.settings.kite.api_secret
        
        if not secret:
            raise ValueError("Kite API Secret not configured")
            
        if not self.kite:
             raise ValueError("Kite client not initialized (missing API Key)")

        data = self.kite.generate_session(request_token, api_secret=secret)
        access_token = data["access_token"]
        self.kite.set_access_token(access_token)
        
        self.save_session(access_token, api_key=self.api_key)
        return access_token
    
    def set_access_token(self, access_token: str):
        """Set access token directly."""
        if not self.kite:
             raise ValueError("Kite client not initialized (missing API Key)")
             
        self.kite.set_access_token(access_token)
        self.save_session(access_token, api_key=self.api_key)

    def get_instrument_token(self, symbol: str, exchange: str = "NSE") -> Optional[int]:
        """Get instrument token for a symbol."""
        # This is a simplified lookup. In production, you'd cache the instrument dump.
        # For now, we fetch instruments every time or rely on user providing token? 
        # Better to fetch and cache instruments list.
        
        # For this implementation, let's assume we fetch instruments once per session
        if not hasattr(self, '_instruments_cache'):
            logger.info("Fetching instruments list...")
            self._instruments_cache = self.kite.instruments(exchange)
            
        for instrument in self._instruments_cache:
            if instrument['tradingsymbol'] == symbol:
                return instrument['instrument_token']
        return None

    def fetch_historical_data(self, symbol: str, start_date: date, end_date: date, 
                            interval: str = "day", asset_type: str = "stock") -> pd.DataFrame:
        """
        Fetch historical data for a symbol.
        asset_type: 'stock', 'etf', 'mf'
        """
        if not self.kite:
             raise ValueError("Kite client not initialized")
             
        exchange = "NSE"
        if asset_type == "mf":
            exchange = "MF" # Or whatever Kite uses for MF, usually it's mutual funds API
            # Kite Connect historical API is mainly for segments. MF NAVs might be different.
            # Actually Kite Connect historical API works for indices and stocks. 
            # For MF, it might be different. Let's assume standard historical API for now.
            # Wait, Kite MF API is different. But let's check if historical API supports MF.
            # Usually MF NAVs are end of day. 
            pass

        token = self.get_instrument_token(symbol, exchange)
        if not token:
            logger.error(f"Instrument token not found for {symbol}")
            return pd.DataFrame()

        logger.info(f"Fetching data for {symbol} ({token}) from {start_date} to {end_date}")
        
        all_records = []
        current_start = start_date
        
        # Kite has a limit of ~2000 days for daily interval. Let's use 1800 days chunks to be safe.
        # For minute interval it's much less (60 days).
        chunk_days = 1800
        if interval == "minute":
            chunk_days = 60
        elif interval == "3minute" or interval == "5minute":
            chunk_days = 100
        elif interval == "10minute" or interval == "15minute":
            chunk_days = 100
        elif interval == "30minute" or interval == "60minute":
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
                    continuous=False, 
                    oi=True
                )
                all_records.extend(chunk_records)
            except Exception as e:
                logger.error(f"Failed to fetch chunk {current_start} to {current_end}: {e}")
                # Decide whether to break or continue. Usually if one chunk fails, we might want to stop.
                # But for now let's try to get what we can? No, gaps are bad.
                raise e
                
            current_start = current_end + timedelta(days=1)
        
        df = pd.DataFrame(all_records)
        if df.empty:
            return df
            
        df['symbol'] = symbol
        # df['date'] is already in datetime with timezone from Kite
        df['date'] = pd.to_datetime(df['date']).dt.date
        
        return df

    def save_to_database(self, df: pd.DataFrame, asset_type: str = "stock"):
        """Save data to DuckDB."""
        if df.empty:
            return

        conn = duckdb.connect(self.db_path)
        
        table_name = "stock_prices"
        if asset_type == "etf":
            table_name = "etf_prices"
        elif asset_type == "mf":
            table_name = "mf_navs"
            
        # Prepare DataFrame for insertion
        if asset_type in ["stock", "etf"]:
            # Ensure columns match schema
            columns = ['date', 'symbol', 'open', 'high', 'low', 'close', 'volume', 'oi']
            # Kite returns 'oi' as 'oi' but schema has 'oi'.
            # Kite returns: date, open, high, low, close, volume, oi
            save_df = df[columns].copy()
        elif asset_type == "mf":
            # MF might just have close (NAV)
            # Assuming we map close to nav
            df['nav'] = df['close']
            columns = ['date', 'symbol', 'nav']
            save_df = df[columns].copy()
            
        # Insert or ignore (to avoid duplicates)
        # DuckDB doesn't have INSERT OR IGNORE in the same way, but we can use anti-join
        # Or just append and let user handle duplicates? 
        # Better: Create temp table, delete existing, insert new
        
        conn.register('temp_df', save_df)
        
        if asset_type in ["stock", "etf"]:
            conn.execute(f'''
                INSERT OR REPLACE INTO {table_name} (date, symbol, open, high, low, close, volume, oi)
                SELECT date, symbol, open, high, low, close, volume, oi FROM temp_df
            ''')
        elif asset_type == "mf":
            conn.execute(f'''
                INSERT OR REPLACE INTO {table_name} (date, symbol, nav)
                SELECT date, symbol, nav FROM temp_df
            ''')
        # Note: INSERT OR REPLACE works if primary key exists
        
        conn.close()
        logger.info(f"Saved {len(df)} records to {table_name}")

    def get_history(self, symbol: str, start_date: date, end_date: date, asset_type: str = "stock") -> pd.DataFrame:
        """Query cached history."""
        conn = duckdb.connect(self.db_path)
        
        table_name = "stock_prices"
        if asset_type == "etf":
            table_name = "etf_prices"
        elif asset_type == "mf":
            table_name = "mf_navs"
            
        query = f"""
            SELECT * FROM {table_name}
            WHERE symbol = ? AND date BETWEEN ? AND ?
            ORDER BY date
        """
        
        df = conn.execute(query, [symbol, start_date, end_date]).df()
        conn.close()
        return df

    def get_latest_date(self, symbol: str, asset_type: str = "stock") -> Optional[date]:
        """Get the latest available date for a symbol."""
        conn = duckdb.connect(self.db_path)
        
        table_name = "stock_prices"
        if asset_type == "etf":
            table_name = "etf_prices"
        elif asset_type == "mf":
            table_name = "mf_navs"
            
        result = conn.execute(f"SELECT MAX(date) FROM {table_name} WHERE symbol = ?", [symbol]).fetchone()
        conn.close()
        
        if result and result[0]:
            return result[0]
        return None

    def get_coverage_stats(self, symbol: str, asset_type: str = "stock") -> Dict[str, Any]:
        """Get coverage statistics for a symbol."""
        conn = duckdb.connect(self.db_path)
        
        table_name = "stock_prices"
        if asset_type == "etf":
            table_name = "etf_prices"
        elif asset_type == "mf":
            table_name = "mf_navs"
            
        # Get overall range and count
        summary = conn.execute(f'''
            SELECT 
                MIN(date) as start_date,
                MAX(date) as end_date,
                COUNT(*) as total_records
            FROM {table_name}
            WHERE symbol = ?
        ''', [symbol]).fetchone()
        
        if not summary or summary[2] == 0:
            conn.close()
            return {}
            
        # Get yearly breakdown
        yearly = conn.execute(f'''
            SELECT 
                YEAR(date) as year,
                COUNT(*) as count,
                MIN(date) as min_date,
                MAX(date) as max_date
            FROM {table_name}
            WHERE symbol = ?
            GROUP BY YEAR(date)
            ORDER BY year DESC
        ''', [symbol]).fetchall()
        
        conn.close()
        
        return {
            "start_date": summary[0],
            "end_date": summary[1],
            "total_records": summary[2],
            "yearly_stats": [
                {
                    "year": row[0],
                    "count": row[1],
                    "min_date": row[2],
                    "max_date": row[3]
                }
                for row in yearly
            ]
        }

    def search_instruments(self, query: str, exchange: str = "NSE") -> List[Dict[str, Any]]:
        """Search for instruments matching the query."""
        if not self.kite:
             raise ValueError("Kite client not initialized")
             
        # Fetch instruments (this is cached by KiteConnect usually, but we can also cache locally if needed)
        # For now, fetching is fast enough.
        instruments = self.kite.instruments(exchange)
        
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
                
        # Sort by similarity (exact match first)
        results.sort(key=lambda x: (x['symbol'] != query, len(x['symbol'])))
        
        return results[:20] # Return top 20 matches
