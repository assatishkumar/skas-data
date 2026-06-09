import duckdb
import pandas as pd
import logging
from datetime import date, datetime
from typing import List, Optional, Dict, Any
from pathlib import Path
from .config.settings import get_settings

logger = logging.getLogger(__name__)

class StorageBackend:
    """
    Manages DuckDB storage for stock, ETF, and MF data.
    """
    def __init__(self, db_path: Optional[str] = None):
        self.settings = get_settings()
        self.db_path = db_path or self.settings.database.stocks_path
        
        # Ensure directory exists
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.setup_database()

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

    def save_prices(self, df: pd.DataFrame, asset_type: str = "stock"):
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
            save_df = df[columns].copy()
        elif asset_type == "mf":
            # MF might just have close (NAV)
            if 'nav' not in df.columns and 'close' in df.columns:
                df['nav'] = df['close']
            columns = ['date', 'symbol', 'nav']
            save_df = df[columns].copy()
            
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
        
        conn.close()
        logger.info(f"Saved {len(df)} records to {table_name}")

    def get_prices(self, symbol: str, start_date: date, end_date: date, asset_type: str = "stock") -> pd.DataFrame:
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
    def list_symbols(self, asset_type: str = "stock") -> List[str]:
        """List all cached symbols for a given asset type."""
        conn = duckdb.connect(self.db_path)
        
        table_name = "stock_prices"
        if asset_type == "etf":
            table_name = "etf_prices"
        elif asset_type == "mf":
            table_name = "mf_navs"
            
        try:
            # Check if table exists first
            exists = conn.execute(f"SELECT count(*) FROM information_schema.tables WHERE table_name = '{table_name}'").fetchone()[0]
            if not exists:
                conn.close()
                return []

            symbols = conn.execute(f"SELECT DISTINCT symbol FROM {table_name} ORDER BY symbol").fetchall()
            conn.close()
            return [row[0] for row in symbols]
        except Exception as e:
            logger.error(f"Failed to list symbols: {e}")
            conn.close()
            return []
