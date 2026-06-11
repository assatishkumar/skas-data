import pandas as pd
import requests
import zipfile
import io
from datetime import datetime, timedelta, date as date_obj
import os
import duckdb
from typing import Optional, List
import time

class NSEOptionsDataCollector:
    """
    Collects historical options data from NSE bhav copies
    """
    def __init__(self, db_path: str = "data/nse_options.db"):
        self.db_path = db_path
        
        # NSE format configuration
        self.udiff_cutoff = date_obj(2024, 7, 8)
        self.old_base_url = "https://archives.nseindia.com/content/historical/DERIVATIVES"
        self.udiff_base_url = "https://nsearchives.nseindia.com/content/fo"
        
        # Enhanced headers for better compatibility
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive',
        }
        
        self.setup_database()

    def setup_database(self):
        """Ensure the canonical options schema exists.

        The canonical ``options_data`` schema (keyed on trade_date) is owned by
        ``core.database.DatabaseManager`` — delegate to it so the collector and the
        store never disagree on column names. The collector itself only downloads
        and parses; saves are routed through DatabaseManager.save_options.
        """
        from .core.database import DatabaseManager
        DatabaseManager(self.db_path)  # idempotent: creates schema if absent
    
    def get_download_urls(self, trade_date: date_obj) -> List[str]:
        """
        Get download URLs for a specific date based on format.
        
        Returns:
            List of URLs to try in order
        """
        if trade_date < self.udiff_cutoff:
            # Old format for dates before July 8, 2024
            year = trade_date.strftime('%Y')
            month = trade_date.strftime('%b').upper()
            date_str = trade_date.strftime('%d%b%Y').upper()
            filename = f"fo{date_str}bhav.csv.zip"
            url = f"{self.old_base_url}/{year}/{month}/{filename}"
            return [url]
        else:
            # New UDiFF format for dates from July 8, 2024 onwards
            date_str = trade_date.strftime("%Y%m%d")
            
            # Primary UDiFF URL patterns to try in order
            urls = [
                f"{self.udiff_base_url}/BhavCopy_NSE_FO_0_0_0_{date_str}_F_0000.csv.zip",
                f"https://nsearchives.nseindia.com/content/derivatives/BhavCopy_NSE_FO_0_0_0_{date_str}_F_0000.csv.zip",
                f"https://nsearchives.nseindia.com/archives/fo/mkt/fo{date_str}.zip",
                f"{self.udiff_base_url}/fo_udiff_{date_str}.csv.zip"
            ]
            return urls
    
    def download_bhav_copy(self, date: datetime) -> Optional[pd.DataFrame]:
        """Download and parse bhav copy for a specific date"""
        # Convert datetime to date for URL generation
        trade_date = date.date() if isinstance(date, datetime) else date
        
        # Get URLs to try based on format
        urls_to_try = self.get_download_urls(trade_date)
        format_type = 'udiff' if trade_date >= self.udiff_cutoff else 'old'
        
        print(f"Downloading data for {trade_date} using {format_type} format")
        
        # Try each URL until one succeeds
        last_error = None
        for url in urls_to_try:
            try:
                print(f"Trying URL: {url}")
                
                # Download file with enhanced headers
                response = requests.get(url, headers=self.headers, timeout=30)
                response.raise_for_status()
                
                # Extract and read CSV
                with zipfile.ZipFile(io.BytesIO(response.content)) as z:
                    # Get the first CSV file in the zip
                    csv_filename = [f for f in z.namelist() if f.endswith('.csv')][0]
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f)
                
                print(f"Successfully downloaded {len(df)} records from {url}")
                return df
                
            except requests.exceptions.RequestException as e:
                if hasattr(e, 'response') and e.response is not None and e.response.status_code == 404:
                    print(f"URL not found (404): {url}")
                    last_error = e
                    continue
                else:
                    print(f"HTTP error downloading from {url}: {e}")
                    last_error = e
                    continue
            except Exception as e:
                print(f"Error downloading from {url}: {e}")
                last_error = e
                continue
        
        # All URLs failed
        if last_error:
            print(f"Failed to download data for {trade_date} from all URLs")
            if hasattr(last_error, 'response') and last_error.response is not None and last_error.response.status_code == 404:
                print(f"No data available for {trade_date} (404 from all URLs)")
                return None
        
        return None
    
    # Target schema columns (match core.database.options_data payload).
    _OUT_COLUMNS = ['date', 'symbol', 'expiry_date', 'strike_price', 'option_type',
                    'open', 'high', 'low', 'close', 'ltp', 'settle_price',
                    'contracts', 'value_in_lakh', 'open_interest', 'change_in_oi']

    def process_options_data(self, df: pd.DataFrame, date: datetime) -> pd.DataFrame:
        """Filter & normalize options rows from a bhav copy of EITHER NSE format.

        Auto-detects the legacy format (INSTRUMENT/EXPIRY_DT/…) vs the UDiFF format
        (FinInstrmTp/XpryDt/…, used from 2024-07-08) by column presence and maps both
        to the same target schema (_OUT_COLUMNS).
        """
        is_udiff = 'FinInstrmTp' in df.columns or 'TckrSymb' in df.columns
        if is_udiff:
            # UDiFF: index/stock OPTIONS only (IDO=index option, STO=stock option).
            options_df = df[df['FinInstrmTp'].isin(['IDO', 'STO'])].copy()
            options_df['XpryDt'] = pd.to_datetime(options_df['XpryDt'])  # ISO yyyy-mm-dd
            options_df['date'] = date
            options_df = options_df.rename(columns={
                'TckrSymb': 'symbol', 'XpryDt': 'expiry_date', 'StrkPric': 'strike_price',
                'OptnTp': 'option_type', 'OpnPric': 'open', 'HghPric': 'high',
                'LwPric': 'low', 'ClsPric': 'close', 'SttlmPric': 'settle_price',
                'TtlTradgVol': 'contracts', 'TtlTrfVal': 'value_in_lakh',
                'OpnIntrst': 'open_interest', 'ChngInOpnIntrst': 'change_in_oi',
            })
            if 'LastPric' in df.columns:
                options_df['ltp'] = options_df['LastPric']
            else:
                options_df['ltp'] = options_df['close']
        else:
            # Legacy format (before 2024-07-08).
            options_df = df[df['INSTRUMENT'].isin(['OPTIDX', 'OPTSTK'])].copy()
            options_df['EXPIRY_DT'] = pd.to_datetime(options_df['EXPIRY_DT'], format='%d-%b-%Y')
            options_df['date'] = date
            options_df = options_df.rename(columns={
                'SYMBOL': 'symbol', 'EXPIRY_DT': 'expiry_date', 'STRIKE_PR': 'strike_price',
                'OPTION_TYP': 'option_type', 'OPEN': 'open', 'HIGH': 'high', 'LOW': 'low',
                'CLOSE': 'close', 'SETTLE_PR': 'settle_price', 'CONTRACTS': 'contracts',
                'VAL_INLAKH': 'value_in_lakh', 'OPEN_INT': 'open_interest',
                'CHG_IN_OI': 'change_in_oi',
            })
            options_df['ltp'] = options_df['close']

        # Fill any columns the source lacks, then return the normalized schema.
        for col in self._OUT_COLUMNS:
            if col not in options_df.columns:
                options_df[col] = None
        return options_df[self._OUT_COLUMNS]

    # Target futures schema (match core.database.futures_data payload; no strike/right).
    _FUT_OUT_COLUMNS = ['date', 'symbol', 'expiry_date', 'open', 'high', 'low', 'close',
                        'settle_price', 'contracts', 'value_in_lakh', 'open_interest',
                        'change_in_oi']

    def process_futures_data(self, df: pd.DataFrame, date: datetime) -> pd.DataFrame:
        """Filter & normalize index/stock FUTURES rows from a bhav copy of EITHER format.

        Mirrors ``process_options_data`` but keeps futures instrument types (IDF=index
        future, STF=stock future; legacy FUTIDX/FUTSTK) and drops strike/option-type.
        """
        is_udiff = 'FinInstrmTp' in df.columns or 'TckrSymb' in df.columns
        if is_udiff:
            fut_df = df[df['FinInstrmTp'].isin(['IDF', 'STF'])].copy()
            fut_df['XpryDt'] = pd.to_datetime(fut_df['XpryDt'])
            fut_df['date'] = date
            fut_df = fut_df.rename(columns={
                'TckrSymb': 'symbol', 'XpryDt': 'expiry_date', 'OpnPric': 'open',
                'HghPric': 'high', 'LwPric': 'low', 'ClsPric': 'close',
                'SttlmPric': 'settle_price', 'TtlTradgVol': 'contracts',
                'TtlTrfVal': 'value_in_lakh', 'OpnIntrst': 'open_interest',
                'ChngInOpnIntrst': 'change_in_oi',
            })
        else:
            fut_df = df[df['INSTRUMENT'].isin(['FUTIDX', 'FUTSTK'])].copy()
            fut_df['EXPIRY_DT'] = pd.to_datetime(fut_df['EXPIRY_DT'], format='%d-%b-%Y')
            fut_df['date'] = date
            fut_df = fut_df.rename(columns={
                'SYMBOL': 'symbol', 'EXPIRY_DT': 'expiry_date', 'OPEN': 'open',
                'HIGH': 'high', 'LOW': 'low', 'CLOSE': 'close', 'SETTLE_PR': 'settle_price',
                'CONTRACTS': 'contracts', 'VAL_INLAKH': 'value_in_lakh',
                'OPEN_INT': 'open_interest', 'CHG_IN_OI': 'change_in_oi',
            })

        for col in self._FUT_OUT_COLUMNS:
            if col not in fut_df.columns:
                fut_df[col] = None
        return fut_df[self._FUT_OUT_COLUMNS]
    
    def save_to_database(self, df: pd.DataFrame):
        """Save processed data to SQLite database"""
        conn = duckdb.connect(self.db_path)
        df.to_sql('options_data', conn, if_exists='append', index=False)
        conn.close()
    
    def collect_historical_data(self, start_date: datetime, end_date: datetime, 
                              symbols: Optional[List[str]] = None):
        """Collect historical data for a date range"""
        current_date = start_date
        total_days = (end_date - start_date).days + 1
        processed = 0
        
        while current_date <= end_date:
            # Skip weekends
            if current_date.weekday() in [5, 6]:
                current_date += timedelta(days=1)
                continue
            
            print(f"Processing {current_date.strftime('%Y-%m-%d')} "
                  f"({processed}/{total_days})...")
            
            # Download data
            df = self.download_bhav_copy(current_date)
            
            if df is not None:
                # Process options data
                options_df = self.process_options_data(df, current_date)
                
                # Filter by symbols if specified
                if symbols:
                    options_df = options_df[options_df['symbol'].isin(symbols)]
                
                # Save to database
                if not options_df.empty:
                    self.save_to_database(options_df)
                    print(f"  Saved {len(options_df)} option contracts")
            
            # Rate limiting
            time.sleep(1)
            
            current_date += timedelta(days=1)
            processed += 1
        
        print("Data collection complete!")
    
    def query_options_chain(self, symbol: str, date: datetime) -> pd.DataFrame:
        """Get options chain for a symbol on a specific date"""
        conn = duckdb.connect(self.db_path)
        query = """
            SELECT * FROM options_data 
            WHERE symbol = ? AND date = ?
            ORDER BY expiry_date, strike_price, option_type
        """
        df = conn.execute(query, [symbol, date]).df()
        conn.close()
        return df
    
    def get_option_history(self, symbol: str, strike: float, 
                          expiry: datetime, option_type: str) -> pd.DataFrame:
        """Get price history for a specific option contract"""
        conn = duckdb.connect(self.db_path)
        query = """
            SELECT date, open, high, low, close, contracts, open_interest
            FROM options_data 
            WHERE symbol = ? AND strike_price = ? 
            AND expiry_date = ? AND option_type = ?
            ORDER BY date
        """
        df = conn.execute(query, [symbol, strike, expiry, option_type]).df()
        conn.close()
        return df


# Usage example
if __name__ == "__main__":
    # Initialize collector
    collector = NSEOptionsDataCollector("data/nse_options.db")
    
    # Example 1: Collect historical data for NIFTY
    start_date = datetime(2024, 1, 1)
    end_date = datetime(2024, 1, 31)
    
    # Collect data for specific symbols
    collector.collect_historical_data(
        start_date, 
        end_date,
        symbols=['NIFTY', 'BANKNIFTY', 'RELIANCE']
    )
    
    # Example 2: Query options chain for a specific date
    nifty_chain = collector.query_options_chain('NIFTY', datetime(2024, 1, 15))
    print(f"\nNIFTY options chain on 2024-01-15:")
    print(nifty_chain.head())
    
    # Example 3: Get price history for a specific contract
    # Get history for NIFTY 21000 CE expiring on 25-Jan-2024
    contract_history = collector.get_option_history(
        'NIFTY', 
        21000, 
        datetime(2024, 1, 25),
        'CE'
    )
    print(f"\nNIFTY 21000 CE price history:")
    print(contract_history.head())