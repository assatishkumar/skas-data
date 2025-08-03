"""
Test DuckDB database functionality with new architecture.
"""

import os
import tempfile
from datetime import datetime, date
import pytest
from skas_data.core.database import DatabaseManager


def test_duckdb_initialization():
    """Test that DuckDB database initializes correctly."""
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = os.path.join(temp_dir, "test_nse.db")
        db_manager = DatabaseManager(db_path)
        
        # Database file should be created
        assert os.path.exists(db_path)


def test_empty_queries():
    """Test queries on empty database return empty results."""
    with tempfile.TemporaryDirectory() as temp_dir:
        db_path = os.path.join(temp_dir, "test_nse.db")
        db_manager = DatabaseManager(db_path)
        
        # Test symbols query
        symbols = db_manager.get_symbols_with_data()
        assert len(symbols) == 0
        
        # Test date range query
        date_range = db_manager.get_date_range_for_symbol('NIFTY')
        assert date_range is None


def test_import_works():
    """Test that the module imports without errors."""
    # If we got here, import worked
    assert DatabaseManager is not None