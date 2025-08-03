"""Unit tests for database management functionality."""

import pytest
import tempfile
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from src.skas_data.core.database import DatabaseManager
from tests.fixtures.test_databases import TestDatabaseManagerUtil, populate_test_database
from tests.fixtures.sample_data import create_test_options_data


class TestDatabaseManager:
    """Test database manager functionality."""
    
    def test_database_initialization(self):
        """Test database initialization creates all tables."""
        with TestDatabaseManagerUtil() as db:
            conn = db.get_connection()
            try:
                # Check that all tables exist (DuckDB uses different system tables)
                tables = conn.execute(
                    "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
                ).fetchall()
                table_names = [row[0] for row in tables]
                
                expected_tables = [
                    'options_data',
                    'data_coverage', 
                    'download_status',
                    'data_metadata'
                ]
                
                for table in expected_tables:
                    assert table in table_names, f"Table {table} not found"
            
            finally:
                conn.close()
    
    def test_database_file_creation(self):
        """Test database file is created in specified location."""
        temp_dir = tempfile.mkdtemp()
        db_path = os.path.join(temp_dir, "test.db")
        
        try:
            db = DatabaseManager(db_path)
            assert Path(db_path).exists(), "Database file not created"
            
            # Verify it's a valid database
            conn = db.get_connection()
            conn.execute("SELECT 1").fetchone()
            conn.close()
        
        finally:
            if Path(db_path).exists():
                os.unlink(db_path)
            os.rmdir(temp_dir)
    
    def test_data_directory_creation(self):
        """Test data directory is created if it doesn't exist."""
        temp_dir = tempfile.mkdtemp()
        db_path = os.path.join(temp_dir, "nested", "dir", "test.db")
        
        try:
            db = DatabaseManager(db_path)
            assert Path(db_path).parent.exists(), "Data directory not created"
            assert Path(db_path).exists(), "Database file not created"
        
        finally:
            if Path(db_path).exists():
                os.unlink(db_path)
            # Clean up nested directories
            import shutil
            shutil.rmtree(temp_dir)
    
    def test_get_symbols_with_data_empty(self):
        """Test getting symbols from empty database."""
        with TestDatabaseManagerUtil() as db:
            symbols = db.get_symbols_with_data()
            assert symbols == [], "Expected empty list for empty database"
    
    def test_get_symbols_with_data_populated(self):
        """Test getting symbols from populated database."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY", "BANKNIFTY"])
            
            symbols = db.get_symbols_with_data()
            assert set(symbols) == {"NIFTY", "BANKNIFTY"}
            assert symbols == sorted(symbols), "Symbols should be sorted"
    
    def test_get_date_range_for_symbol_no_data(self):
        """Test getting date range for symbol with no data."""
        with TestDatabaseManagerUtil() as db:
            result = db.get_date_range_for_symbol("NIFTY")
            assert result is None, "Expected None for symbol with no data"
    
    def test_get_date_range_for_symbol_with_data(self):
        """Test getting date range for symbol with data."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=5)
            
            result = db.get_date_range_for_symbol("NIFTY")
            assert result is not None, "Expected date range for symbol with data"
            assert len(result) == 2, "Expected tuple with start and end date"
            assert result[0] <= result[1], "Start date should be <= end date"
    
    def test_check_data_exists_false(self):
        """Test checking data existence returns False for missing data."""
        with TestDatabaseManagerUtil() as db:
            today = date.today()
            exists = db.check_data_exists("NIFTY", today)
            assert not exists, "Expected False for non-existent data"
    
    def test_check_data_exists_true(self):
        """Test checking data existence returns True for existing data."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=1)
            
            # Get a date that should have data
            symbols = db.get_symbols_with_data()
            assert "NIFTY" in symbols
            
            date_range = db.get_date_range_for_symbol("NIFTY")
            test_date = date_range[0]
            
            exists = db.check_data_exists("NIFTY", test_date)
            assert exists, "Expected True for existing data"
    
    def test_get_missing_dates_no_gaps(self):
        """Test getting missing dates when there are no gaps."""
        with TestDatabaseManagerUtil() as db:
            # Add continuous data for 5 days
            today = date.today()
            start_date = today - timedelta(days=4)
            
            # Add data for each weekday
            test_data = create_test_options_data(["NIFTY"], days=5)
            
            conn = db.get_connection()
            try:
                for record in test_data:
                    if record['symbol'] == 'NIFTY':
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
                conn.commit()
            finally:
                conn.close()
            
            # Get date range from data
            date_range = db.get_date_range_for_symbol("NIFTY")
            missing_dates = db.get_missing_dates("NIFTY", date_range[0], date_range[1])
            
            # Should have no missing dates within the range
            weekends_in_range = [d for d in missing_dates if d.weekday() >= 5]
            assert len(weekends_in_range) == len(missing_dates), \
                "Missing dates should only be weekends"
    
    def test_create_download_session(self):
        """Test creating download session."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=5)
            end_date = date.today() - timedelta(days=1)
            
            download_id = db.create_download_session("NIFTY", start_date, end_date)
            
            assert download_id is not None, "Download ID should not be None"
            assert len(download_id) > 0, "Download ID should not be empty"
            
            # Verify session was created
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT * FROM download_status WHERE download_id = ?",
                    [download_id]
                ).fetchone()
                
                assert result is not None, "Download session not found"
                assert result[1] == "NIFTY", "Symbol mismatch"
                assert result[4] == "pending", "Initial status should be pending"
            
            finally:
                conn.close()
    
    def test_update_download_progress(self):
        """Test updating download progress."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=3)
            end_date = date.today() - timedelta(days=1)
            current_date = date.today() - timedelta(days=2)
            
            download_id = db.create_download_session("NIFTY", start_date, end_date)
            
            # Update progress
            db.update_download_progress(
                download_id, current_date, "in_progress"
            )
            
            # Verify update
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT status, current_date, completed_dates, progress_percent FROM download_status WHERE download_id = ?",
                    [download_id]
                ).fetchone()
                
                assert result[0] == "in_progress", "Status not updated"
                assert result[1] == current_date, "Current date not updated"
                assert result[2] == 1, "Completed dates should be incremented"
                assert result[3] > 0, "Progress percent should be > 0"
            
            finally:
                conn.close()
    
    def test_update_download_progress_with_error(self):
        """Test updating download progress with error."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=2)
            end_date = date.today() - timedelta(days=1)
            current_date = date.today() - timedelta(days=1)
            
            download_id = db.create_download_session("NIFTY", start_date, end_date)
            
            # Update with error
            error_msg = "Network timeout"
            db.update_download_progress(
                download_id, current_date, "failed", error_msg
            )
            
            # Verify error was recorded
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT status, error_message, failed_dates FROM download_status WHERE download_id = ?",
                    [download_id]
                ).fetchone()
                
                assert result[0] == "failed", "Status should be failed"
                assert result[1] == error_msg, "Error message not recorded"
                assert result[2] == 1, "Failed dates should be incremented"
            
            finally:
                conn.close()
    
    def test_get_incomplete_downloads_empty(self):
        """Test getting incomplete downloads from empty database."""
        with TestDatabaseManagerUtil() as db:
            incomplete = db.get_incomplete_downloads()
            assert incomplete == [], "Expected empty list for no downloads"
    
    def test_get_incomplete_downloads_with_data(self):
        """Test getting incomplete downloads with various statuses."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=5)
            end_date = date.today() - timedelta(days=1)
            
            # Create downloads with different statuses
            pending_id = db.create_download_session("NIFTY", start_date, end_date)
            
            in_progress_id = db.create_download_session("BANKNIFTY", start_date, end_date)
            db.update_download_progress(in_progress_id, start_date, "in_progress")
            
            completed_id = db.create_download_session("RELIANCE", start_date, end_date)
            db.update_download_progress(completed_id, end_date, "completed")
            
            # Get incomplete downloads
            incomplete = db.get_incomplete_downloads()
            
            # Should only return pending and in_progress
            incomplete_ids = [d['download_id'] for d in incomplete]
            assert pending_id in incomplete_ids, "Pending download not returned"
            assert in_progress_id in incomplete_ids, "In-progress download not returned"
            assert completed_id not in incomplete_ids, "Completed download should not be returned"
    
    def test_add_metadata_record(self):
        """Test adding metadata record."""
        with TestDatabaseManagerUtil() as db:
            test_date = date.today()
            
            db.add_metadata_record(
                symbol="NIFTY",
                trade_date=test_date,
                source_url="https://example.com/data.zip",
                file_hash="abc123",
                record_count=1500,
                validation_status="valid",
                data_quality_score=1.0
            )
            
            # Verify record was added
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT * FROM data_metadata WHERE symbol = ? AND trade_date = ?",
                    ["NIFTY", test_date]
                ).fetchone()
                
                assert result is not None, "Metadata record not found"
                assert result[1] == "NIFTY", "Symbol mismatch"
                assert result[3] == "https://example.com/data.zip", "Source URL mismatch"
                assert result[5] == "abc123", "File hash mismatch"
                assert result[6] == 1500, "Record count mismatch"
            
            finally:
                if hasattr(db, '_close_connection'):
                    db._close_connection(conn)
                else:
                    conn.close()
    
    def test_update_coverage_info(self):
        """Test updating coverage information."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=5)
            end_date = date.today() - timedelta(days=1)
            
            db.update_coverage_info(
                symbol="NIFTY",
                start_date=start_date,
                end_date=end_date,
                record_count=1500,
                gap_dates=[]
            )
            
            # Verify coverage was recorded
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT * FROM data_coverage WHERE symbol = ?",
                    ["NIFTY"]
                ).fetchone()
                
                assert result is not None, "Coverage record not found"
                assert result[1] == start_date, "Start date mismatch"
                assert result[2] == end_date, "End date mismatch"
                assert result[4] == False, "Has gaps should be False"
                assert result[6] == 1500, "Record count mismatch"
            
            finally:
                conn.close()
    
    def test_update_coverage_info_with_gaps(self):
        """Test updating coverage information with gaps."""
        with TestDatabaseManagerUtil() as db:
            start_date = date.today() - timedelta(days=5)
            end_date = date.today() - timedelta(days=1)
            gap_date = date.today() - timedelta(days=3)
            
            db.update_coverage_info(
                symbol="NIFTY",
                start_date=start_date,
                end_date=end_date,
                record_count=1200,
                gap_dates=[gap_date]
            )
            
            # Verify coverage with gaps
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT has_gaps, gap_dates FROM data_coverage WHERE symbol = ?",
                    ["NIFTY"]
                ).fetchone()
                
                assert result[0] == True, "Has gaps should be True"
                assert gap_date.isoformat() in result[1], "Gap date not recorded"
            
            finally:
                conn.close()


class TestDatabaseEdgeCases:
    """Test database edge cases and error conditions."""
    
    def test_invalid_database_path(self):
        """Test handling of invalid database path."""
        # Try to create database in non-existent directory with no permissions
        invalid_path = "/root/forbidden/test.db"
        
        # This should not raise an exception during initialization
        # but might fail on first use depending on system
        try:
            db = DatabaseManager(invalid_path)
            # If it succeeds in creating, that's also fine
        except (PermissionError, OSError):
            # Expected on systems where /root is not accessible
            pass
    
    def test_database_corruption_handling(self):
        """Test handling of database corruption scenarios."""
        # Create a temporary file with invalid content
        temp_file = tempfile.NamedTemporaryFile(suffix='.db', delete=False)
        temp_file.write(b"This is not a valid DuckDB database")
        temp_file.close()
        
        try:
            # This should handle the corruption gracefully
            # DuckDB will raise an IOException for invalid files during connection
            with pytest.raises((Exception, OSError)):
                db = DatabaseManager(temp_file.name)
        
        finally:
            os.unlink(temp_file.name)
    
    def test_concurrent_access(self):
        """Test concurrent access to database."""
        with TestDatabaseManagerUtil() as db:
            import threading
            import time
            
            results = []
            errors = []
            
            def worker(worker_id):
                try:
                    # Each worker tries to add data
                    test_date = date.today() - timedelta(days=worker_id)
                    
                    db.add_metadata_record(
                        symbol=f"TEST{worker_id}",
                        trade_date=test_date,
                        record_count=worker_id * 100
                    )
                    
                    results.append(worker_id)
                except Exception as e:
                    errors.append((worker_id, str(e)))
            
            # Start multiple threads
            threads = []
            for i in range(5):
                thread = threading.Thread(target=worker, args=(i,))
                threads.append(thread)
                thread.start()
            
            # Wait for all threads
            for thread in threads:
                thread.join()
            
            # Check results
            assert len(errors) == 0, f"Concurrent access errors: {errors}"
            assert len(results) == 5, f"Expected 5 results, got {len(results)}"
    
    def test_memory_database(self):
        """Test in-memory database functionality."""
        db = DatabaseManager(":memory:")
        
        # Should work like regular database
        symbols = db.get_symbols_with_data()
        assert symbols == []
        
        # Add some data
        db.add_metadata_record(
            symbol="TEST",
            trade_date=date.today(),
            record_count=100
        )
        
        # Verify data exists
        conn = db.get_connection()
        try:
            result = conn.execute(
                "SELECT COUNT(*) FROM data_metadata"
            ).fetchone()
            assert result[0] == 1
        finally:
            conn.close()
    
    def test_large_dataset_handling(self):
        """Test handling of large datasets."""
        with TestDatabaseManagerUtil() as db:
            # Insert a large number of records
            conn = db.get_connection()
            try:
                # Insert 1000 records
                for i in range(1000):
                    trade_date = date.today() - timedelta(days=i % 30)
                    
                    conn.execute('''
                        INSERT INTO options_data 
                        (trade_date, symbol, expiry_date, strike_price, option_type,
                         open, high, low, close, ltp, settle_price, contracts, 
                         value_in_lakh, open_interest, change_in_oi)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', [
                        trade_date, "NIFTY", trade_date + timedelta(days=7),
                        21000 + i, "CE", 100, 110, 90, 105, 105, 105,
                        1000, 105, 5000, 100
                    ])
                
                conn.commit()
                
                # Verify count
                result = conn.execute("SELECT COUNT(*) FROM options_data").fetchone()
                assert result[0] == 1000, "Not all records inserted"
                
            finally:
                conn.close()