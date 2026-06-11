"""Enhanced database management with coverage tracking and schema management."""

import duckdb
import json
from datetime import datetime, date
from typing import List, Optional, Dict, Tuple, Any
from pathlib import Path
import logging

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Enhanced database manager with coverage tracking and schema management."""
    
    def __init__(self, db_path: str = "data/nse_options.db"):
        self.db_path = db_path
        self._connection = None  # For memory databases
        self.ensure_data_directory()
        self.setup_database()
    
    def ensure_data_directory(self):
        """Ensure the data directory exists."""
        if self.db_path != ":memory:":
            data_dir = Path(self.db_path).parent
            data_dir.mkdir(parents=True, exist_ok=True)
    
    def get_connection(self) -> duckdb.DuckDBPyConnection:
        """Get a database connection."""
        # For memory databases, reuse the same connection to maintain schema
        if self.db_path == ":memory:":
            if self._connection is None:
                self._connection = duckdb.connect(self.db_path)
            return self._connection
        else:
            return duckdb.connect(self.db_path)
    
    def close(self):
        """Close the database connection (for memory databases)."""
        if self._connection is not None:
            self._connection.close()
            self._connection = None
    
    def _close_connection(self, conn):
        """Helper method to close connection only for file databases."""
        if self.db_path != ":memory:":
            conn.close()
    
    def setup_database(self):
        """Create all database tables and indexes."""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        try:
            # Enhanced options data table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS options_data (
                    trade_date DATE NOT NULL,
                    symbol VARCHAR(20) NOT NULL,
                    expiry_date DATE NOT NULL,
                    strike_price REAL NOT NULL,
                    option_type VARCHAR(2) NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    ltp REAL,
                    settle_price REAL,
                    contracts INTEGER,
                    value_in_lakh REAL,
                    open_interest INTEGER,
                    change_in_oi INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (symbol, expiry_date, strike_price, option_type, trade_date)
                )
            ''')
            
            # Index/stock FUTURES table. Futures have no strike/right, so they need a
            # separate schema from options_data (whose PK includes strike_price/option_type).
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS futures_data (
                    trade_date DATE NOT NULL,
                    symbol VARCHAR(20) NOT NULL,
                    expiry_date DATE NOT NULL,
                    open REAL,
                    high REAL,
                    low REAL,
                    close REAL,
                    settle_price REAL,
                    contracts INTEGER,
                    value_in_lakh REAL,
                    open_interest INTEGER,
                    change_in_oi INTEGER,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (symbol, expiry_date, trade_date)
                )
            ''')

            # Data coverage tracking table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS data_coverage (
                    symbol VARCHAR(20) NOT NULL,
                    start_date DATE NOT NULL,
                    end_date DATE NOT NULL,
                    last_checked TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    has_gaps BOOLEAN DEFAULT FALSE,
                    gap_dates JSON,
                    record_count INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (symbol, start_date, end_date)
                )
            ''')
            
            # Download status for resumable downloads
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS download_status (
                    download_id VARCHAR(36) NOT NULL PRIMARY KEY,
                    symbol VARCHAR(20) NOT NULL,
                    start_date DATE NOT NULL,
                    end_date DATE NOT NULL,
                    status VARCHAR(20) NOT NULL,  -- 'pending', 'in_progress', 'completed', 'failed'
                    progress_percent REAL DEFAULT 0.0,
                    current_date DATE,
                    total_dates INTEGER,
                    completed_dates INTEGER DEFAULT 0,
                    failed_dates INTEGER DEFAULT 0,
                    error_message TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    completed_at TIMESTAMP
                )
            ''')
            
            # Data metadata for audit trail
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS data_metadata (
                    id INTEGER PRIMARY KEY,
                    symbol VARCHAR(20) NOT NULL,
                    trade_date DATE NOT NULL,
                    source_url VARCHAR(500),
                    download_timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    file_hash VARCHAR(64),
                    record_count INTEGER,
                    validation_status VARCHAR(20),  -- 'valid', 'invalid', 'warning'
                    validation_errors JSON,
                    data_quality_score REAL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            
            # Create sequence for data_metadata ID (DuckDB doesn't have AUTO_INCREMENT)
            cursor.execute('CREATE SEQUENCE IF NOT EXISTS data_metadata_id_seq START 1')
            
            # Create indexes for performance
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_options_symbol_date ON options_data(symbol, trade_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_options_expiry ON options_data(expiry_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_futures_symbol_date ON futures_data(symbol, trade_date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_coverage_symbol ON data_coverage(symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_download_status ON download_status(status, symbol)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_metadata_symbol_date ON data_metadata(symbol, trade_date)')
            
            # Create useful views
            cursor.execute('''
                CREATE OR REPLACE VIEW coverage_summary AS
                SELECT 
                    symbol,
                    MIN(start_date) as earliest_date,
                    MAX(end_date) as latest_date,
                    COUNT(*) as coverage_ranges,
                    SUM(record_count) as total_records,
                    SUM(CASE WHEN has_gaps THEN 1 ELSE 0 END) as ranges_with_gaps
                FROM data_coverage
                GROUP BY symbol
            ''')
            
            cursor.execute('''
                CREATE OR REPLACE VIEW daily_summary AS
                SELECT 
                    symbol,
                    trade_date,
                    COUNT(*) as total_contracts,
                    COUNT(DISTINCT expiry_date) as expiry_count,
                    COUNT(DISTINCT strike_price) as strike_count,
                    SUM(contracts) as total_volume,
                    SUM(value_in_lakh) as total_value,
                    SUM(open_interest) as total_oi
                FROM options_data
                GROUP BY symbol, trade_date
            ''')
            
            conn.commit()
            logger.info("Database schema created successfully")
            
        except Exception as e:
            logger.error(f"Error setting up database: {e}")
            raise
        finally:
            self._close_connection(conn)
    
    def get_symbols_with_data(self) -> List[str]:
        """Get list of symbols that have data in the database."""
        conn = self.get_connection()
        try:
            result = conn.execute("SELECT DISTINCT symbol FROM options_data ORDER BY symbol").fetchall()
            return [row[0] for row in result]
        finally:
            self._close_connection(conn)
    
    def get_date_range_for_symbol(self, symbol: str) -> Optional[Tuple[date, date]]:
        """Get the date range available for a symbol."""
        conn = self.get_connection()
        try:
            result = conn.execute(
                "SELECT MIN(trade_date), MAX(trade_date) FROM options_data WHERE symbol = ?",
                [symbol]
            ).fetchone()
            
            if result and result[0] and result[1]:
                return (result[0], result[1])
            return None
        finally:
            self._close_connection(conn)
    
    def check_data_exists(self, symbol: str, trade_date: date) -> bool:
        """Check if data exists for a symbol on a specific date."""
        conn = self.get_connection()
        try:
            result = conn.execute(
                "SELECT COUNT(*) FROM options_data WHERE symbol = ? AND trade_date = ?",
                [symbol, trade_date]
            ).fetchone()
            return result[0] > 0
        finally:
            self._close_connection(conn)
    
    def get_missing_dates(self, symbol: str, start_date: date, end_date: date) -> List[date]:
        """Get list of missing dates for a symbol in the given range."""
        conn = self.get_connection()
        try:
            # Generate date series and find missing dates
            result = conn.execute('''
                WITH RECURSIVE date_series AS (
                    SELECT ? as date_val
                    UNION ALL
                    SELECT date_val + INTERVAL 1 DAY
                    FROM date_series
                    WHERE date_val < ?
                ),
                weekdays AS (
                    SELECT date_val
                    FROM date_series
                    WHERE EXTRACT(DOW FROM date_val) NOT IN (0, 6)  -- Exclude weekends
                )
                SELECT w.date_val
                FROM weekdays w
                LEFT JOIN options_data od ON w.date_val = od.trade_date AND od.symbol = ?
                WHERE od.trade_date IS NULL
                ORDER BY w.date_val
            ''', [start_date, end_date, symbol]).fetchall()
            
            return [row[0] for row in result]
        finally:
            self._close_connection(conn)
    
    def update_coverage_info(self, symbol: str, start_date: date, end_date: date, 
                           record_count: int = 0, gap_dates: List[date] = None):
        """Update coverage information for a symbol."""
        conn = self.get_connection()
        try:
            gap_dates_json = json.dumps([d.isoformat() for d in gap_dates]) if gap_dates else None
            has_gaps = len(gap_dates) > 0 if gap_dates else False
            
            # DuckDB doesn't support ON CONFLICT, so we need to use INSERT OR REPLACE or manual logic
            # First check if record exists
            existing = conn.execute('''
                SELECT COUNT(*) FROM data_coverage 
                WHERE symbol = ? AND start_date = ? AND end_date = ?
            ''', [symbol, start_date, end_date]).fetchone()
            
            if existing[0] > 0:
                # Update existing record
                conn.execute('''
                    UPDATE data_coverage 
                    SET has_gaps = ?, gap_dates = ?, record_count = ?, 
                        updated_at = CURRENT_TIMESTAMP, last_checked = CURRENT_TIMESTAMP
                    WHERE symbol = ? AND start_date = ? AND end_date = ?
                ''', [has_gaps, gap_dates_json, record_count, symbol, start_date, end_date])
            else:
                # Insert new record
                conn.execute('''
                    INSERT INTO data_coverage 
                    (symbol, start_date, end_date, has_gaps, gap_dates, record_count)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', [symbol, start_date, end_date, has_gaps, gap_dates_json, record_count])
            
            conn.commit()
        finally:
            self._close_connection(conn)
    
    def create_download_session(self, symbol: str, start_date: date, end_date: date) -> str:
        """Create a new download session and return its ID."""
        import uuid
        download_id = str(uuid.uuid4())
        
        conn = self.get_connection()
        try:
            # Calculate total dates (weekdays only)
            total_dates = conn.execute('''
                WITH RECURSIVE date_series AS (
                    SELECT ? as date_val
                    UNION ALL
                    SELECT date_val + INTERVAL 1 DAY
                    FROM date_series
                    WHERE date_val < ?
                )
                SELECT COUNT(*)
                FROM date_series
                WHERE EXTRACT(DOW FROM date_val) NOT IN (0, 6)
            ''', [start_date, end_date]).fetchone()[0]
            
            conn.execute('''
                INSERT INTO download_status 
                (download_id, symbol, start_date, end_date, status, total_dates, current_date)
                VALUES (?, ?, ?, ?, 'pending', ?, ?)
            ''', [download_id, symbol, start_date, end_date, total_dates, start_date])
            
            conn.commit()
            return download_id
        finally:
            conn.close()
    
    def update_download_progress(self, download_id: str, current_date: date, 
                               status: str = 'in_progress', error_message: str = None):
        """Update download progress."""
        conn = self.get_connection()
        try:
            # Get current stats
            result = conn.execute(
                "SELECT completed_dates, failed_dates, total_dates FROM download_status WHERE download_id = ?",
                [download_id]
            ).fetchone()
            
            if not result:
                return
            
            completed_dates, failed_dates, total_dates = result
            
            if status == 'in_progress':
                completed_dates += 1
            elif status == 'failed':
                failed_dates += 1
            
            progress_percent = (completed_dates + failed_dates) / total_dates * 100 if total_dates > 0 else 0
            
            update_sql = '''
                UPDATE download_status 
                SET current_date = ?, status = ?, progress_percent = ?, 
                    completed_dates = ?, failed_dates = ?, updated_at = CURRENT_TIMESTAMP
            '''
            params = [current_date, status, progress_percent, completed_dates, failed_dates]
            
            if error_message:
                update_sql += ', error_message = ?'
                params.append(error_message)
            
            if status == 'completed':
                update_sql += ', completed_at = CURRENT_TIMESTAMP'
            
            update_sql += ' WHERE download_id = ?'
            params.append(download_id)
            
            conn.execute(update_sql, params)
            conn.commit()
        finally:
            self._close_connection(conn)
    
    def get_incomplete_downloads(self) -> List[Dict[str, Any]]:
        """Get list of incomplete downloads that can be resumed."""
        conn = self.get_connection()
        try:
            result = conn.execute('''
                SELECT download_id, symbol, start_date, end_date, current_date, 
                       progress_percent, completed_dates, total_dates
                FROM download_status 
                WHERE status IN ('pending', 'in_progress', 'failed')
                ORDER BY created_at DESC
            ''').fetchall()
            
            return [
                {
                    'download_id': row[0],
                    'symbol': row[1], 
                    'start_date': row[2],
                    'end_date': row[3],
                    'current_date': row[4],
                    'progress_percent': row[5],
                    'completed_dates': row[6],
                    'total_dates': row[7]
                }
                for row in result
            ]
        finally:
            conn.close()
    
    def add_metadata_record(self, symbol: str, trade_date: date, source_url: str = None,
                          file_hash: str = None, record_count: int = 0,
                          validation_status: str = 'valid', validation_errors: List[str] = None,
                          data_quality_score: float = 1.0):
        """Add metadata record for audit trail."""
        conn = self.get_connection()
        try:
            validation_errors_json = json.dumps(validation_errors) if validation_errors else None

            # Use sequence for ID generation in DuckDB
            conn.execute('''
                INSERT INTO data_metadata
                (id, symbol, trade_date, source_url, file_hash, record_count,
                 validation_status, validation_errors, data_quality_score)
                VALUES (nextval('data_metadata_id_seq'), ?, ?, ?, ?, ?, ?, ?, ?)
            ''', [symbol, trade_date, source_url, file_hash, record_count,
                  validation_status, validation_errors_json, data_quality_score])

            conn.commit()
        finally:
            self._close_connection(conn)

    # ---------------------------------------------------------------- options I/O
    # Columns persisted in options_data (in PK + payload order).
    _OPTION_COLS = [
        "trade_date", "symbol", "expiry_date", "strike_price", "option_type",
        "open", "high", "low", "close", "ltp", "settle_price",
        "contracts", "value_in_lakh", "open_interest", "change_in_oi",
    ]

    def save_options(self, df) -> int:
        """Upsert option rows into options_data; returns the number of rows written.

        Accepts a DataFrame whose columns match _OPTION_COLS (a ``date`` column is
        accepted as an alias for ``trade_date``). Upsert is keyed on the table PK
        (symbol, expiry_date, strike_price, option_type, trade_date) via DuckDB's
        INSERT OR REPLACE, so re-collecting a date is idempotent.
        """
        if df is None or len(df) == 0:
            return 0
        df = df.rename(columns={"date": "trade_date"}) if "trade_date" not in df.columns else df
        missing = [c for c in self._OPTION_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"save_options missing columns: {missing}")
        payload = df[self._OPTION_COLS]
        cols = ", ".join(self._OPTION_COLS)
        conn = self.get_connection()
        try:
            conn.register("_opt_tmp", payload)
            conn.execute(
                f"INSERT OR REPLACE INTO options_data ({cols}) SELECT {cols} FROM _opt_tmp"
            )
            conn.unregister("_opt_tmp")
            conn.commit()
            return len(payload)
        finally:
            self._close_connection(conn)

    def get_option_chain(self, symbol: str, on_date: date, expiry: date = None):
        """All contracts for ``symbol`` on ``on_date`` (optionally one expiry), as a DataFrame."""
        conn = self.get_connection()
        try:
            sql = "SELECT * FROM options_data WHERE symbol = ? AND trade_date = ?"
            params: list = [symbol.upper(), on_date]
            if expiry is not None:
                sql += " AND expiry_date = ?"
                params.append(expiry)
            sql += " ORDER BY expiry_date, strike_price, option_type"
            return conn.execute(sql, params).df()
        finally:
            self._close_connection(conn)

    def get_option_series(self, symbol: str, expiry: date, strike: float, option_type: str,
                          start_date: date = None, end_date: date = None):
        """Daily series for one option contract, as a DataFrame ordered by trade_date."""
        conn = self.get_connection()
        try:
            sql = ("SELECT * FROM options_data WHERE symbol = ? AND expiry_date = ? "
                   "AND strike_price = ? AND option_type = ?")
            params: list = [symbol.upper(), expiry, float(strike), option_type.upper()]
            if start_date is not None:
                sql += " AND trade_date >= ?"
                params.append(start_date)
            if end_date is not None:
                sql += " AND trade_date <= ?"
                params.append(end_date)
            sql += " ORDER BY trade_date"
            return conn.execute(sql, params).df()
        finally:
            self._close_connection(conn)

    def list_option_expiries(self, symbol: str, on_date: date = None) -> List[date]:
        """Distinct expiries for ``symbol`` (that traded on ``on_date`` if given)."""
        conn = self.get_connection()
        try:
            if on_date is not None:
                rows = conn.execute(
                    "SELECT DISTINCT expiry_date FROM options_data WHERE symbol = ? AND trade_date = ? ORDER BY expiry_date",
                    [symbol.upper(), on_date],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT expiry_date FROM options_data WHERE symbol = ? ORDER BY expiry_date",
                    [symbol.upper()],
                ).fetchall()
            return [r[0] for r in rows]
        finally:
            self._close_connection(conn)

    def options_coverage(self, symbol: str) -> Dict[str, Any]:
        """Coverage summary for an options underlying: date range, row + trading-day counts."""
        conn = self.get_connection()
        try:
            row = conn.execute(
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*), COUNT(DISTINCT trade_date) "
                "FROM options_data WHERE symbol = ?",
                [symbol.upper()],
            ).fetchone()
            return {
                "symbol": symbol.upper(),
                "start_date": row[0],
                "end_date": row[1],
                "total_records": row[2] or 0,
                "trading_days": row[3] or 0,
            }
        finally:
            self._close_connection(conn)

    # ---------------------------------------------------------------- futures I/O
    # Columns persisted in futures_data (PK + payload order; no strike/option_type).
    _FUTURE_COLS = [
        "trade_date", "symbol", "expiry_date",
        "open", "high", "low", "close", "settle_price",
        "contracts", "value_in_lakh", "open_interest", "change_in_oi",
    ]

    def save_futures(self, df) -> int:
        """Upsert futures rows into futures_data; returns the number of rows written.

        Mirrors ``save_options``: accepts a ``date`` column as an alias for
        ``trade_date`` and upserts on the PK (symbol, expiry_date, trade_date) via
        INSERT OR REPLACE, so re-collecting a date is idempotent.
        """
        if df is None or len(df) == 0:
            return 0
        df = df.rename(columns={"date": "trade_date"}) if "trade_date" not in df.columns else df
        missing = [c for c in self._FUTURE_COLS if c not in df.columns]
        if missing:
            raise ValueError(f"save_futures missing columns: {missing}")
        payload = df[self._FUTURE_COLS]
        cols = ", ".join(self._FUTURE_COLS)
        conn = self.get_connection()
        try:
            conn.register("_fut_tmp", payload)
            conn.execute(
                f"INSERT OR REPLACE INTO futures_data ({cols}) SELECT {cols} FROM _fut_tmp"
            )
            conn.unregister("_fut_tmp")
            conn.commit()
            return len(payload)
        finally:
            self._close_connection(conn)

    def get_future_series(self, symbol: str, expiry: date = None,
                          start_date: date = None, end_date: date = None):
        """Daily futures series for ``symbol`` as a DataFrame ordered by trade_date.

        With ``expiry`` → that single contract. Without ``expiry`` → a *front-month
        continuous* series: one row per trade_date, taking the nearest not-yet-expired
        contract (the natural line to chart).
        """
        conn = self.get_connection()
        try:
            params: list = [symbol.upper()]
            if expiry is not None:
                sql = "SELECT * FROM futures_data WHERE symbol = ? AND expiry_date = ?"
                params.append(expiry)
                if start_date is not None:
                    sql += " AND trade_date >= ?"; params.append(start_date)
                if end_date is not None:
                    sql += " AND trade_date <= ?"; params.append(end_date)
                sql += " ORDER BY trade_date"
            else:
                where = "symbol = ? AND expiry_date >= trade_date"
                if start_date is not None:
                    where += " AND trade_date >= ?"; params.append(start_date)
                if end_date is not None:
                    where += " AND trade_date <= ?"; params.append(end_date)
                sql = (
                    "SELECT * EXCLUDE (rn) FROM ("
                    "  SELECT *, ROW_NUMBER() OVER (PARTITION BY trade_date ORDER BY expiry_date) rn"
                    f"  FROM futures_data WHERE {where}"
                    ") WHERE rn = 1 ORDER BY trade_date"
                )
            return conn.execute(sql, params).df()
        finally:
            self._close_connection(conn)

    def list_future_underlyings(self) -> List[str]:
        """Symbols present in the futures store."""
        conn = self.get_connection()
        try:
            rows = conn.execute("SELECT DISTINCT symbol FROM futures_data ORDER BY symbol").fetchall()
            return [r[0] for r in rows]
        finally:
            self._close_connection(conn)

    def list_future_expiries(self, symbol: str, on_date: date = None) -> List[date]:
        """Distinct futures expiries for ``symbol`` (trading on ``on_date`` if given)."""
        conn = self.get_connection()
        try:
            if on_date is not None:
                rows = conn.execute(
                    "SELECT DISTINCT expiry_date FROM futures_data WHERE symbol = ? AND trade_date = ? ORDER BY expiry_date",
                    [symbol.upper(), on_date],
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT DISTINCT expiry_date FROM futures_data WHERE symbol = ? ORDER BY expiry_date",
                    [symbol.upper()],
                ).fetchall()
            return [r[0] for r in rows]
        finally:
            self._close_connection(conn)

    def futures_coverage(self, symbol: str) -> Dict[str, Any]:
        """Coverage summary for a futures underlying: date range, row + trading-day counts."""
        conn = self.get_connection()
        try:
            row = conn.execute(
                "SELECT MIN(trade_date), MAX(trade_date), COUNT(*), COUNT(DISTINCT trade_date) "
                "FROM futures_data WHERE symbol = ?",
                [symbol.upper()],
            ).fetchone()
            return {
                "symbol": symbol.upper(),
                "start_date": row[0],
                "end_date": row[1],
                "total_records": row[2] or 0,
                "trading_days": row[3] or 0,
            }
        finally:
            self._close_connection(conn)