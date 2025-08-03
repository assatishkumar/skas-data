"""Async NSE Options Data Collector with rate limiting and concurrent downloads."""

import asyncio
import aiohttp
import pandas as pd
import zipfile
import io
import hashlib
import logging
from datetime import datetime, date, timedelta
from typing import List, Optional, Dict, Tuple, Callable, Set, NamedTuple
from dataclasses import dataclass
from pathlib import Path

from .database import DatabaseManager
from .coverage_manager import DataCoverageManager, DateRange
from ..utils.retry import retry_on_network_error, CircuitBreaker
from ..utils.date_utils import is_weekday, format_date_for_nse
from ..config.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass
class DownloadResult:
    """Result of a download operation."""
    symbol: str
    trade_date: date
    success: bool
    records_count: int = 0
    error_message: str = None
    file_hash: str = None
    download_time: float = 0.0
    source_url: str = None


@dataclass
class DownloadStats:
    """Statistics for a download session."""
    total_dates: int = 0
    completed_dates: int = 0
    failed_dates: int = 0
    skipped_dates: int = 0
    total_records: int = 0
    total_time: float = 0.0
    average_time_per_date: float = 0.0
    
    @property
    def success_rate(self) -> float:
        total_attempted = self.completed_dates + self.failed_dates
        return (self.completed_dates / total_attempted * 100) if total_attempted > 0 else 0.0


class DateCoverage(NamedTuple):
    """Coverage info for a specific date."""
    trade_date: date
    has_data: bool
    symbol_coverage: Dict[str, bool]  # symbol -> has_data
    record_count: int = 0


@dataclass
class DateRangeAnalysis:
    """Analysis of a date range before downloading."""
    start_date: date
    end_date: date
    symbols: List[str]
    total_trading_days: int
    days_with_data: int
    days_missing_data: int
    coverage_details: List[DateCoverage]
    estimated_download_time: float = 0.0
    
    @property
    def coverage_percentage(self) -> float:
        """Calculate overall coverage percentage."""
        if self.total_trading_days == 0:
            return 100.0
        return (self.days_with_data / self.total_trading_days) * 100.0
    
    @property
    def missing_dates(self) -> List[date]:
        """Get list of dates that need downloading."""
        return [dc.trade_date for dc in self.coverage_details if not dc.has_data]
    
    @property
    def existing_dates(self) -> List[date]:
        """Get list of dates that already have data."""
        return [dc.trade_date for dc in self.coverage_details if dc.has_data]


class RateLimiter:
    """Token bucket rate limiter for async operations."""
    
    def __init__(self, rate: float, capacity: int = None):
        self.rate = rate  # tokens per second
        self.capacity = capacity or int(rate * 2)  # bucket capacity
        self.tokens = self.capacity
        self.last_update = asyncio.get_event_loop().time()
        self._lock = asyncio.Lock()
    
    async def acquire(self, tokens: int = 1) -> None:
        """Acquire tokens from the bucket, waiting if necessary."""
        async with self._lock:
            now = asyncio.get_event_loop().time()
            
            # Add tokens based on elapsed time
            elapsed = now - self.last_update
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
            self.last_update = now
            
            # Wait if not enough tokens
            if self.tokens < tokens:
                wait_time = (tokens - self.tokens) / self.rate
                await asyncio.sleep(wait_time)
                self.tokens = 0
            else:
                self.tokens -= tokens


class AsyncNSECollector:
    """Async NSE Options Data Collector with advanced features."""
    
    def __init__(self, 
                 db_manager: DatabaseManager,
                 max_concurrent: int = 5,
                 rate_limit: float = 1.0,  # requests per second
                 timeout: float = 30.0,
                 user_agent: str = None):
        self.db = db_manager
        self.coverage_manager = DataCoverageManager(db_manager)
        self.max_concurrent = max_concurrent
        self.rate_limiter = RateLimiter(rate_limit)
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        # Load configuration
        settings = get_settings()
        
        self.user_agent = user_agent or settings.nse.enhanced_user_agent
        
        # NSE format configuration
        self.udiff_cutoff = settings.nse.udiff_cutoff_date_obj
        
        # Base URLs for different formats
        self.old_base_url = settings.nse.old_base_url
        self.udiff_base_url = settings.nse.udiff_base_url
        self.udiff_alternative_patterns = settings.nse.udiff_alternative_urls
        
        self.session: Optional[aiohttp.ClientSession] = None
        self.circuit_breaker = CircuitBreaker(failure_threshold=3, recovery_timeout=300.0)
        
        # Progress tracking
        self.progress_callback: Optional[Callable] = None
        self.stats = DownloadStats()
    
    async def __aenter__(self):
        """Async context manager entry."""
        await self.start_session()
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.close_session()
    
    async def start_session(self):
        """Start HTTP session."""
        connector = aiohttp.TCPConnector(
            limit=self.max_concurrent * 2,
            limit_per_host=self.max_concurrent,
            ttl_dns_cache=300,
            use_dns_cache=True
        )
        
        headers = {
            'User-Agent': self.user_agent,
            'Accept': '*/*',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Connection': 'keep-alive'
        }
        
        self.session = aiohttp.ClientSession(
            connector=connector,
            timeout=self.timeout,
            headers=headers
        )
        
        logger.info(f"Started HTTP session with max_concurrent={self.max_concurrent}")
    
    async def close_session(self):
        """Close HTTP session."""
        if self.session:
            await self.session.close()
            self.session = None
            logger.info("Closed HTTP session")
    
    def get_download_urls(self, trade_date: date) -> List[Tuple[str, str]]:
        """
        Get download URLs for a specific date based on format.
        
        Returns:
            List of (url, format_type) tuples to try in order
        """
        if trade_date < self.udiff_cutoff:
            # Old format for dates before July 8, 2024
            year = trade_date.strftime('%Y')
            month = trade_date.strftime('%b').upper()
            date_str = format_date_for_nse(trade_date)
            filename = f"fo{date_str}bhav.csv.zip"
            url = f"{self.old_base_url}/{year}/{month}/{filename}"
            return [(url, 'old')]
        else:
            # New UDiFF format for dates from July 8, 2024 onwards
            date_str = trade_date.strftime("%Y%m%d")
            
            # Primary UDiFF URL
            primary_filename = f"BhavCopy_NSE_FO_0_0_0_{date_str}_F_0000.csv.zip"
            primary_url = f"{self.udiff_base_url}/{primary_filename}"
            urls = [(primary_url, 'udiff')]
            
            # Add alternative URL patterns from configuration
            for pattern in self.udiff_alternative_patterns:
                if '{filename}' in pattern:
                    url = pattern.format(filename=primary_filename)
                elif '{date}' in pattern:
                    url = pattern.format(date=date_str)
                else:
                    # Skip malformed patterns
                    continue
                urls.append((url, 'udiff'))
            
            return urls
    
    def set_progress_callback(self, callback: Callable[[DownloadResult], None]):
        """Set callback for progress updates."""
        self.progress_callback = callback
    
    async def analyze_date_range(self, start_date: date, end_date: date, 
                               symbols: List[str] = None) -> DateRangeAnalysis:
        """Analyze a date range to determine what data exists vs. needs downloading."""
        logger.info(f"Analyzing date range from {start_date} to {end_date}")
        
        # Get trading days in range
        from ..utils.date_utils import get_trading_days_between
        trading_days = get_trading_days_between(start_date, end_date)
        
        if not trading_days:
            return DateRangeAnalysis(
                start_date=start_date,
                end_date=end_date,
                symbols=symbols or [],
                total_trading_days=0,
                days_with_data=0,
                days_missing_data=0,
                coverage_details=[]
            )
        
        # Determine symbols to check
        if not symbols:
            # Get all symbols that have any data in the system
            conn = self.db.get_connection()
            try:
                result = conn.execute("SELECT DISTINCT symbol FROM options_data").fetchall()
                symbols = [row[0] for row in result]
            finally:
                self.db._close_connection(conn)
        
        if not symbols:
            symbols = []
        
        # Analyze each trading day
        coverage_details = []
        days_with_data = 0
        
        # Batch check for efficiency
        conn = self.db.get_connection()
        try:
            for trade_date in trading_days:
                # Check overall data existence for this date
                total_records = conn.execute(
                    "SELECT COUNT(*) FROM options_data WHERE trade_date = ?",
                    [trade_date]
                ).fetchone()[0]
                
                symbol_coverage = {}
                has_any_data = total_records > 0
                
                # Check per-symbol coverage if symbols specified
                if symbols and has_any_data:
                    for symbol in symbols:
                        symbol_count = conn.execute(
                            "SELECT COUNT(*) FROM options_data WHERE trade_date = ? AND symbol = ?",
                            [trade_date, symbol]
                        ).fetchone()[0]
                        symbol_coverage[symbol] = symbol_count > 0
                    
                    # Date has data if any requested symbol has data
                    has_any_data = any(symbol_coverage.values())
                
                coverage_details.append(DateCoverage(
                    trade_date=trade_date,
                    has_data=has_any_data,
                    symbol_coverage=symbol_coverage,
                    record_count=total_records
                ))
                
                if has_any_data:
                    days_with_data += 1
                    
        finally:
            self.db._close_connection(conn)
        
        days_missing_data = len(trading_days) - days_with_data
        
        # Estimate download time (rough estimate: 1-2 seconds per date)
        estimated_time = days_missing_data * 1.5
        
        analysis = DateRangeAnalysis(
            start_date=start_date,
            end_date=end_date,
            symbols=symbols,
            total_trading_days=len(trading_days),
            days_with_data=days_with_data,
            days_missing_data=days_missing_data,
            coverage_details=coverage_details,
            estimated_download_time=estimated_time
        )
        
        logger.info(f"Analysis complete: {days_with_data}/{len(trading_days)} days have data "
                   f"({analysis.coverage_percentage:.1f}% coverage)")
        
        return analysis
    
    @retry_on_network_error(max_attempts=3, base_delay=2.0)
    async def download_bhav_copy(self, trade_date: date) -> Optional[pd.DataFrame]:
        """Download and parse bhav copy for a specific date."""
        if not is_weekday(trade_date):
            logger.debug(f"Skipping weekend date: {trade_date}")
            return None
        
        # Rate limiting
        await self.rate_limiter.acquire()
        
        # Get URLs to try based on format
        urls_to_try = self.get_download_urls(trade_date)
        format_type = 'udiff' if trade_date >= self.udiff_cutoff else 'old'
        
        logger.debug(f"Downloading data for {trade_date} using {format_type} format")
        
        start_time = asyncio.get_event_loop().time()
        last_error = None
        
        # Try each URL until one succeeds
        for url, url_format in urls_to_try:
            try:
                logger.debug(f"Trying URL: {url}")
                
                # Download file without circuit breaker for individual requests
                # Circuit breaker should be at a higher level to avoid false triggers from 404s
                async with self.session.get(url) as response:
                    if response.status == 404:
                        raise aiohttp.ClientResponseError(
                            request_info=response.request_info,
                            history=response.history,
                            status=404,
                            message="Not Found"
                        )
                    response.raise_for_status()
                    content = await response.read()
                    source_url = url
                
                download_time = asyncio.get_event_loop().time() - start_time
                
                # Calculate file hash
                file_hash = hashlib.sha256(content).hexdigest()
                
                # Extract and read CSV
                with zipfile.ZipFile(io.BytesIO(content)) as z:
                    # Get the first CSV file in the zip
                    csv_filename = [f for f in z.namelist() if f.endswith('.csv')][0]
                    with z.open(csv_filename) as f:
                        df = pd.read_csv(f)
                
                logger.debug(f"Successfully downloaded {len(df)} records for {trade_date} in {download_time:.2f}s from {url}")
                
                return df, file_hash, source_url, download_time
                
            except aiohttp.ClientResponseError as e:
                if e.status == 404:
                    logger.debug(f"URL not found (404): {url}")
                    last_error = e
                    continue
                else:
                    logger.error(f"HTTP error downloading from {url}: {e}")
                    last_error = e
                    continue
            except Exception as e:
                logger.error(f"Error downloading from {url}: {e}")
                last_error = e
                continue
        
        # All URLs failed
        if last_error:
            if isinstance(last_error, aiohttp.ClientResponseError) and last_error.status == 404:
                logger.info(f"No data available for {trade_date} (404 from all URLs)")
                return None
            else:
                logger.error(f"Failed to download data for {trade_date} from all URLs")
                raise last_error
        
        return None
    
    def process_options_data(self, df: pd.DataFrame, trade_date: date) -> pd.DataFrame:
        """Filter and process only options data from bhav copy."""
        if df is None or df.empty:
            return pd.DataFrame()
        
        # Detect format based on columns
        is_udiff = 'FinInstrmTp' in df.columns
        
        if is_udiff:
            # UDiFF format processing
            logger.debug(f"Processing UDiFF format data for {trade_date}")
            
            # Filter for options data (STO and IDO in FinInstrmTp for UDiFF format)
            options_df = df[df['FinInstrmTp'].isin(['STO', 'IDO'])].copy()
            
            if options_df.empty:
                logger.warning(f"No options data found for {trade_date} in UDiFF format")
                return pd.DataFrame()
            
            # Process UDiFF data
            options_df['trade_date'] = trade_date
            
            # Convert dates
            options_df['expiry_date'] = pd.to_datetime(options_df['XpryDt']).dt.date
            
            # Rename UDiFF columns to standard format (excluding expiry_date which is already converted)
            column_mapping = {
                'TckrSymb': 'symbol',
                'StrkPric': 'strike_price',
                'OptnTp': 'option_type',
                'OpnPric': 'open',
                'HghPric': 'high', 
                'LwPric': 'low',
                'ClsPric': 'close',
                'LastPric': 'ltp',
                'SttlmPric': 'settle_price',
                'TtlTradgVol': 'contracts',
                'TtlTrfVal': 'value_in_lakh',
                'OpnIntrst': 'open_interest',
                'ChngInOpnIntrst': 'change_in_oi'
            }
            
        else:
            # Legacy format processing
            logger.debug(f"Processing legacy format data for {trade_date}")
            
            # Filter only options contracts (OPTIDX and OPTSTK)
            options_df = df[df['INSTRUMENT'].isin(['OPTIDX', 'OPTSTK'])].copy()
            
            if options_df.empty:
                logger.warning(f"No options data found for {trade_date} in legacy format")
                return pd.DataFrame()
            
            # Process legacy data
            options_df['trade_date'] = trade_date
            
            # Convert dates
            options_df['EXPIRY_DT'] = pd.to_datetime(options_df['EXPIRY_DT'], format='%d-%b-%Y').dt.date
            
            # Rename legacy columns to standard format
            column_mapping = {
                'SYMBOL': 'symbol',
                'EXPIRY_DT': 'expiry_date',
                'STRIKE_PR': 'strike_price',
                'OPTION_TYP': 'option_type',
                'OPEN': 'open',
                'HIGH': 'high',
                'LOW': 'low',
                'CLOSE': 'close',
                'SETTLE_PR': 'settle_price',
                'CONTRACTS': 'contracts',
                'VAL_INLAKH': 'value_in_lakh',
                'OPEN_INT': 'open_interest',
                'CHG_IN_OI': 'change_in_oi'
            }
            
            # Add LTP (using close price as proxy for legacy format)
            options_df['ltp'] = options_df['CLOSE']
        
        # Apply column mapping
        for old_col, new_col in column_mapping.items():
            if old_col in options_df.columns:
                options_df[new_col] = options_df[old_col]
        
        # Ensure we have the expiry_date from the processed data
        if 'expiry_date' not in options_df.columns:
            if is_udiff:
                options_df['expiry_date'] = pd.to_datetime(options_df['XpryDt']).dt.date
            else:
                options_df['expiry_date'] = options_df['EXPIRY_DT']
        
        # Select relevant columns and add timestamps
        columns = ['trade_date', 'symbol', 'expiry_date', 'strike_price', 'option_type',
                  'open', 'high', 'low', 'close', 'ltp', 'settle_price',
                  'contracts', 'value_in_lakh', 'open_interest', 'change_in_oi']
        
        processed_df = options_df[columns].copy()
        
        # Data validation
        processed_df = self.validate_and_clean_data(processed_df, trade_date)
        
        return processed_df
    
    def validate_and_clean_data(self, df: pd.DataFrame, trade_date: date) -> pd.DataFrame:
        """Validate and clean the processed data."""
        if df.empty:
            return df
        
        initial_count = len(df)
        
        # Remove rows with invalid strikes or negative values
        df = df[df['strike_price'] > 0]
        df = df[df['contracts'] >= 0]
        df = df[df['value_in_lakh'] >= 0]
        df = df[df['open_interest'] >= 0]
        
        # Remove rows with missing critical data
        df = df.dropna(subset=['symbol', 'expiry_date', 'strike_price', 'option_type'])
        
        # Validate option types
        df = df[df['option_type'].isin(['CE', 'PE'])]
        
        # Validate expiry dates (should be after trade date)
        df = df[df['expiry_date'] >= trade_date]
        
        final_count = len(df)
        
        if final_count < initial_count:
            logger.warning(f"Filtered out {initial_count - final_count} invalid records for {trade_date}")
        
        return df
    
    async def save_to_database(self, df: pd.DataFrame, symbol_filter: Set[str] = None) -> int:
        """Save processed data to database with optional symbol filtering."""
        if df.empty:
            return 0
        
        # Apply symbol filter if provided
        if symbol_filter:
            df = df[df['symbol'].isin(symbol_filter)]
        
        if df.empty:
            return 0
        
        # Use synchronous database operation in executor
        loop = asyncio.get_event_loop()
        
        def save_sync():
            conn = self.db.get_connection()
            try:
                # Create a copy to avoid SettingWithCopyWarning
                df_copy = df.copy()
                
                # Add timestamps
                df_copy['created_at'] = datetime.now()
                df_copy['updated_at'] = datetime.now()
                
                # Insert data using pandas to_sql (more reliable with DuckDB)
                df_copy.to_sql('options_data', conn, if_exists='append', index=False, method='multi')
                return len(df_copy)
            finally:
                self.db._close_connection(conn)
        
        return await loop.run_in_executor(None, save_sync)
    
    async def process_single_date(self, trade_date: date, symbols: Set[str] = None,
                                download_id: str = None) -> DownloadResult:
        """Process data for a single date."""
        logger.debug(f"Processing {trade_date}")
        
        try:
            # Check if data already exists
            if symbols:
                # Check if any of the requested symbols have data for this date
                has_data = any(self.db.check_data_exists(symbol, trade_date) for symbol in symbols)
            else:
                # Check if any data exists for this date
                conn = self.db.get_connection()
                try:
                    result = conn.execute(
                        "SELECT COUNT(*) FROM options_data WHERE trade_date = ?",
                        [trade_date]
                    ).fetchone()
                    has_data = result[0] > 0
                finally:
                    conn.close()
            
            if has_data:
                logger.debug(f"Data already exists for {trade_date}, skipping")
                return DownloadResult(
                    symbol="ALL",
                    trade_date=trade_date,
                    success=True,
                    records_count=0
                )
            
            # Download data
            download_result = await self.download_bhav_copy(trade_date)
            
            if download_result is None:
                return DownloadResult(
                    symbol="ALL",
                    trade_date=trade_date,
                    success=False,
                    error_message="No data available"
                )
            
            df, file_hash, source_url, download_time = download_result
            
            # Process data
            processed_df = self.process_options_data(df, trade_date)
            
            if processed_df.empty:
                return DownloadResult(
                    symbol="ALL",
                    trade_date=trade_date,
                    success=False,
                    error_message="No options data found after processing"
                )
            
            # Save to database
            records_saved = await self.save_to_database(processed_df, symbols)
            
            # Add metadata
            unique_symbols = processed_df['symbol'].unique()
            for symbol in unique_symbols:
                symbol_records = len(processed_df[processed_df['symbol'] == symbol])
                self.db.add_metadata_record(
                    symbol=symbol,
                    trade_date=trade_date,
                    source_url=source_url,
                    file_hash=file_hash,
                    record_count=symbol_records,
                    validation_status='valid',
                    data_quality_score=1.0
                )
            
            # Update download progress if tracking
            if download_id:
                self.db.update_download_progress(download_id, trade_date, 'in_progress')
            
            result = DownloadResult(
                symbol="ALL",
                trade_date=trade_date,
                success=True,
                records_count=records_saved,
                file_hash=file_hash,
                download_time=download_time,
                source_url=source_url
            )
            
            # Call progress callback
            if self.progress_callback:
                self.progress_callback(result)
            
            return result
            
        except Exception as e:
            error_msg = str(e)
            logger.error(f"Failed to process {trade_date}: {error_msg}")
            
            # Update download progress with error
            if download_id:
                self.db.update_download_progress(download_id, trade_date, 'failed', error_msg)
            
            result = DownloadResult(
                symbol="ALL",
                trade_date=trade_date,
                success=False,
                error_message=error_msg
            )
            
            if self.progress_callback:
                self.progress_callback(result)
            
            return result
    
    async def download_date_range(self, start_date: date, end_date: date,
                                symbols: List[str] = None, download_id: str = None,
                                skip_existing: bool = True, analysis: DateRangeAnalysis = None) -> DownloadStats:
        """Download data for a date range with concurrent processing."""
        logger.info(f"Starting download from {start_date} to {end_date}")
        
        if symbols:
            symbol_set = set(symbols)
            logger.info(f"Filtering for symbols: {symbols}")
        else:
            symbol_set = None
        
        # Use provided analysis or create one
        if not analysis:
            analysis = await self.analyze_date_range(start_date, end_date, symbols)
        
        # Determine which dates to process
        if skip_existing:
            trading_days = analysis.missing_dates
            logger.info(f"Skipping {analysis.days_with_data} existing days, downloading {len(trading_days)} missing days")
        else:
            from ..utils.date_utils import get_trading_days_between
            trading_days = get_trading_days_between(start_date, end_date)
            logger.info(f"Force download mode: processing all {len(trading_days)} days")
        
        if not trading_days:
            if skip_existing:
                logger.info("All data already exists, nothing to download")
            else:
                logger.warning("No trading days found in specified range")
            return DownloadStats()
        
        # Initialize stats
        self.stats = DownloadStats(total_dates=len(trading_days))
        
        # Create semaphore for concurrency control
        semaphore = asyncio.Semaphore(self.max_concurrent)
        
        async def process_with_semaphore(trade_date: date):
            async with semaphore:
                return await self.process_single_date(trade_date, symbol_set, download_id)
        
        # Process dates concurrently
        start_time = asyncio.get_event_loop().time()
        
        tasks = [process_with_semaphore(trade_date) for trade_date in trading_days]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        total_time = asyncio.get_event_loop().time() - start_time
        
        # Process results
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Task failed for {trading_days[i]}: {result}")
                self.stats.failed_dates += 1
            elif isinstance(result, DownloadResult):
                if result.success:
                    if result.records_count > 0:
                        self.stats.completed_dates += 1
                        self.stats.total_records += result.records_count
                    else:
                        self.stats.skipped_dates += 1
                else:
                    self.stats.failed_dates += 1
        
        self.stats.total_time = total_time
        self.stats.average_time_per_date = total_time / len(trading_days) if trading_days else 0
        
        # Update coverage information
        if symbols:
            for symbol in symbols:
                downloaded_dates = [r.trade_date for r in results 
                                  if isinstance(r, DownloadResult) and r.success and r.records_count > 0]
                if downloaded_dates:
                    self.coverage_manager.update_coverage(symbol, downloaded_dates)
        
        # Mark download as completed
        if download_id:
            self.db.update_download_progress(download_id, end_date, 'completed')
        
        logger.info(f"Download completed: {self.stats.completed_dates} successful, "
                   f"{self.stats.failed_dates} failed, {self.stats.skipped_dates} skipped")
        
        return self.stats
    
    async def smart_incremental_download(self, symbols: List[str], 
                                       start_date: date = None,
                                       end_date: date = None) -> DownloadStats:
        """Perform smart incremental download, only fetching missing data."""
        if not end_date:
            end_date = date.today() - timedelta(days=1)
        
        logger.info(f"Starting smart incremental download for {symbols}")
        
        all_stats = DownloadStats()
        
        for symbol in symbols:
            logger.info(f"Processing symbol: {symbol}")
            
            # Get download ranges for this symbol
            ranges = self.coverage_manager.get_download_ranges(symbol, start_date, end_date)
            
            if not ranges:
                logger.info(f"No missing data found for {symbol}")
                continue
            
            logger.info(f"Found {len(ranges)} date ranges to download for {symbol}")
            
            for date_range in ranges:
                # Create download session
                download_id = self.db.create_download_session(
                    symbol, date_range.start_date, date_range.end_date
                )
                
                # Download the range
                stats = await self.download_date_range(
                    date_range.start_date, 
                    date_range.end_date,
                    [symbol],
                    download_id
                )
                
                # Aggregate stats
                all_stats.total_dates += stats.total_dates
                all_stats.completed_dates += stats.completed_dates
                all_stats.failed_dates += stats.failed_dates
                all_stats.skipped_dates += stats.skipped_dates
                all_stats.total_records += stats.total_records
                all_stats.total_time += stats.total_time
        
        # Calculate average time
        if all_stats.total_dates > 0:
            all_stats.average_time_per_date = all_stats.total_time / all_stats.total_dates
        
        logger.info(f"Smart incremental download completed for {symbols}")
        return all_stats
    
    async def resume_failed_downloads(self) -> DownloadStats:
        """Resume any failed or incomplete downloads."""
        incomplete_downloads = self.db.get_incomplete_downloads()
        
        if not incomplete_downloads:
            logger.info("No incomplete downloads found")
            return DownloadStats()
        
        logger.info(f"Found {len(incomplete_downloads)} incomplete downloads to resume")
        
        all_stats = DownloadStats()
        
        for download_info in incomplete_downloads:
            download_id = download_info['download_id']
            symbol = download_info['symbol']
            start_date = download_info['start_date']
            end_date = download_info['end_date']
            current_date = download_info['current_date']
            
            logger.info(f"Resuming download {download_id} for {symbol} from {current_date}")
            
            # Resume from current date
            stats = await self.download_date_range(
                current_date,
                end_date,
                [symbol],
                download_id
            )
            
            # Aggregate stats
            all_stats.total_dates += stats.total_dates
            all_stats.completed_dates += stats.completed_dates
            all_stats.failed_dates += stats.failed_dates
            all_stats.skipped_dates += stats.skipped_dates
            all_stats.total_records += stats.total_records
            all_stats.total_time += stats.total_time
        
        # Calculate average time
        if all_stats.total_dates > 0:
            all_stats.average_time_per_date = all_stats.total_time / all_stats.total_dates
        
        logger.info("Resume completed")
        return all_stats