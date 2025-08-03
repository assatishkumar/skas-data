"""Test database fixtures and utilities."""

import tempfile
import os
from pathlib import Path
from typing import Generator, List, Dict, Any
import pytest
from datetime import date, datetime

from src.skas_data.core.database import DatabaseManager
from .sample_data import create_test_options_data, create_test_coverage_data, create_test_download_sessions


class TestDatabaseManagerUtil:
    """Database manager for testing with cleanup."""
    
    def __init__(self, db_path: str = None):
        if db_path is None:
            # Create temporary database with proper cleanup
            self.temp_dir = tempfile.mkdtemp()
            self.db_path = os.path.join(self.temp_dir, "test.db")
            self.temp_file = None
        else:
            self.db_path = db_path
            self.temp_file = None
            self.temp_dir = None
        
        self.db_manager = DatabaseManager(self.db_path)
    
    def __enter__(self):
        return self.db_manager
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        if self.temp_dir:
            try:
                import shutil
                shutil.rmtree(self.temp_dir)
            except OSError:
                pass
    
    def cleanup(self):
        """Manually cleanup the database file."""
        if self.temp_dir:
            try:
                import shutil
                shutil.rmtree(self.temp_dir)
            except OSError:
                pass


@pytest.fixture
def test_db():
    """Pytest fixture for test database."""
    with TestDatabaseManagerUtil() as db:
        yield db


@pytest.fixture
def memory_db():
    """Pytest fixture for in-memory database."""
    db_manager = DatabaseManager(":memory:")
    yield db_manager


@pytest.fixture
def populated_test_db():
    """Pytest fixture for pre-populated test database."""
    with TestDatabaseManagerUtil() as db:
        # Add sample data
        populate_test_database(db)
        yield db


def populate_test_database(db_manager: DatabaseManager, 
                         symbols: List[str] = None, 
                         days: int = 10):
    """Populate database with test data."""
    if symbols is None:
        symbols = ["NIFTY", "BANKNIFTY", "RELIANCE"]
    
    # Add options data
    options_data = create_test_options_data(symbols, days)
    
    conn = db_manager.get_connection()
    try:
        # Insert options data
        for record in options_data:
            conn.execute('''
                INSERT INTO options_data 
                (trade_date, symbol, expiry_date, strike_price, option_type,
                 open, high, low, close, ltp, settle_price, contracts, 
                 value_in_lakh, open_interest, change_in_oi)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', [
                record['trade_date'], record['symbol'], record['expiry_date'],
                record['strike_price'], record['option_type'], record['open'],
                record['high'], record['low'], record['close'], record['ltp'],
                record['settle_price'], record['contracts'], record['value_in_lakh'],
                record['open_interest'], record['change_in_oi']
            ])
        
        # Add coverage data
        coverage_data = create_test_coverage_data()
        for coverage in coverage_data:
            db_manager.update_coverage_info(
                symbol=coverage['symbol'],
                start_date=coverage['start_date'],
                end_date=coverage['end_date'],
                record_count=coverage['record_count'],
                gap_dates=coverage['gap_dates']
            )
        
        # Add download sessions
        download_sessions = create_test_download_sessions()
        for session in download_sessions:
            conn.execute('''
                INSERT INTO download_status
                (download_id, symbol, start_date, end_date, status, 
                 progress_percent, total_dates, completed_dates, failed_dates,
                 current_date, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', [
                session['download_id'], session['symbol'], session['start_date'],
                session['end_date'], session['status'], session['progress_percent'],
                session['total_dates'], session['completed_dates'], 
                session['failed_dates'], session.get('current_date'),
                session.get('error_message')
            ])
        
        conn.commit()
        
    finally:
        conn.close()


def create_empty_test_db() -> TestDatabaseManagerUtil:
    """Create empty test database."""
    return TestDatabaseManagerUtil()


def create_corrupted_test_db() -> TestDatabaseManagerUtil:
    """Create test database with corrupted data."""
    db_test = TestDatabaseManagerUtil()
    
    # Add some corrupted data
    conn = db_test.db_manager.get_connection()
    try:
        # Insert invalid data that should fail validation
        invalid_records = [
            {
                'trade_date': date.today(),
                'symbol': '',  # Empty symbol
                'expiry_date': date.today(),
                'strike_price': -100,  # Negative strike
                'option_type': 'XX',  # Invalid option type
                'open': None,
                'high': None,
                'low': None,
                'close': None,
                'ltp': None,
                'settle_price': None,
                'contracts': -50,  # Negative contracts
                'value_in_lakh': None,
                'open_interest': -1000,  # Negative OI
                'change_in_oi': 0
            }
        ]
        
        for record in invalid_records:
            try:
                conn.execute('''
                    INSERT INTO options_data 
                    (trade_date, symbol, expiry_date, strike_price, option_type,
                     open, high, low, close, ltp, settle_price, contracts, 
                     value_in_lakh, open_interest, change_in_oi)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', [
                    record['trade_date'], record['symbol'], record['expiry_date'],
                    record['strike_price'], record['option_type'], record['open'],
                    record['high'], record['low'], record['close'], record['ltp'],
                    record['settle_price'], record['contracts'], record['value_in_lakh'],
                    record['open_interest'], record['change_in_oi']
                ])
            except Exception:
                # Some inserts might fail due to constraints, which is expected
                pass
        
        conn.commit()
        
    finally:
        conn.close()
    
    return db_test


def assert_database_state(db_manager: DatabaseManager, 
                         expected_records: int = None,
                         expected_symbols: List[str] = None,
                         expected_date_range: tuple = None):
    """Assert database state matches expectations."""
    conn = db_manager.get_connection()
    try:
        # Check record count
        if expected_records is not None:
            result = conn.execute("SELECT COUNT(*) FROM options_data").fetchone()
            actual_records = result[0] if result else 0
            assert actual_records == expected_records, \
                f"Expected {expected_records} records, got {actual_records}"
        
        # Check symbols
        if expected_symbols is not None:
            result = conn.execute(
                "SELECT DISTINCT symbol FROM options_data ORDER BY symbol"
            ).fetchall()
            actual_symbols = [row[0] for row in result]
            assert set(actual_symbols) == set(expected_symbols), \
                f"Expected symbols {expected_symbols}, got {actual_symbols}"
        
        # Check date range
        if expected_date_range is not None:
            result = conn.execute(
                "SELECT MIN(trade_date), MAX(trade_date) FROM options_data"
            ).fetchone()
            if result and result[0]:
                actual_range = (result[0], result[1])
                assert actual_range == expected_date_range, \
                    f"Expected date range {expected_date_range}, got {actual_range}"
    
    finally:
        conn.close()


def get_database_stats(db_manager: DatabaseManager) -> Dict[str, Any]:
    """Get database statistics for testing."""
    conn = db_manager.get_connection()
    try:
        stats = {}
        
        # Record counts
        result = conn.execute("SELECT COUNT(*) FROM options_data").fetchone()
        stats['total_records'] = result[0] if result else 0
        
        # Unique symbols
        result = conn.execute("SELECT COUNT(DISTINCT symbol) FROM options_data").fetchone()
        stats['unique_symbols'] = result[0] if result else 0
        
        # Date range
        result = conn.execute(
            "SELECT MIN(trade_date), MAX(trade_date) FROM options_data"
        ).fetchone()
        if result and result[0]:
            stats['date_range'] = (result[0], result[1])
        else:
            stats['date_range'] = None
        
        # Coverage entries
        result = conn.execute("SELECT COUNT(*) FROM data_coverage").fetchone()
        stats['coverage_entries'] = result[0] if result else 0
        
        # Download sessions
        result = conn.execute("SELECT COUNT(*) FROM download_status").fetchone()
        stats['download_sessions'] = result[0] if result else 0
        
        # Metadata records
        result = conn.execute("SELECT COUNT(*) FROM data_metadata").fetchone()
        stats['metadata_records'] = result[0] if result else 0
        
        return stats
    
    finally:
        conn.close()


class DatabaseStateCapture:
    """Capture database state for before/after comparisons."""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db_manager = db_manager
        self.initial_state = None
        self.final_state = None
    
    def capture_initial(self):
        """Capture initial database state."""
        self.initial_state = get_database_stats(self.db_manager)
    
    def capture_final(self):
        """Capture final database state."""
        self.final_state = get_database_stats(self.db_manager)
    
    def get_changes(self) -> Dict[str, Any]:
        """Get changes between initial and final state."""
        if not self.initial_state or not self.final_state:
            return {}
        
        changes = {}
        for key in self.initial_state:
            initial_val = self.initial_state[key]
            final_val = self.final_state[key]
            
            if initial_val != final_val:
                if isinstance(initial_val, (int, float)) and isinstance(final_val, (int, float)):
                    changes[key] = {'before': initial_val, 'after': final_val, 'delta': final_val - initial_val}
                else:
                    changes[key] = {'before': initial_val, 'after': final_val}
        
        return changes