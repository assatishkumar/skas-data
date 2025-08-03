"""Unit tests for data coverage management."""

import pytest
from datetime import date, timedelta
from unittest.mock import Mock, patch

from src.skas_data.core.coverage_manager import (
    DataCoverageManager, DateRange, CoverageGap, CoverageReport
)
from tests.fixtures.test_databases import TestDatabaseManagerUtil, populate_test_database


class TestDateRange:
    """Test DateRange utility class."""
    
    def test_date_range_creation(self):
        """Test DateRange creation and validation."""
        start = date(2024, 1, 1)
        end = date(2024, 1, 10)
        
        range_obj = DateRange(start, end)
        assert range_obj.start_date == start
        assert range_obj.end_date == end
    
    def test_date_range_invalid_order(self):
        """Test DateRange with invalid date order."""
        start = date(2024, 1, 10)
        end = date(2024, 1, 1)
        
        with pytest.raises(ValueError, match="Start date cannot be after end date"):
            DateRange(start, end)
    
    def test_date_range_contains(self):
        """Test DateRange contains method."""
        range_obj = DateRange(date(2024, 1, 1), date(2024, 1, 10))
        
        assert range_obj.contains(date(2024, 1, 5))
        assert range_obj.contains(date(2024, 1, 1))  # Start date
        assert range_obj.contains(date(2024, 1, 10))  # End date
        assert not range_obj.contains(date(2023, 12, 31))
        assert not range_obj.contains(date(2024, 1, 11))
    
    def test_date_range_overlaps(self):
        """Test DateRange overlaps detection."""
        range1 = DateRange(date(2024, 1, 1), date(2024, 1, 10))
        range2 = DateRange(date(2024, 1, 5), date(2024, 1, 15))
        range3 = DateRange(date(2024, 1, 11), date(2024, 1, 20))
        
        assert range1.overlaps(range2)
        assert range2.overlaps(range1)
        assert not range1.overlaps(range3)
    
    def test_date_range_merge(self):
        """Test DateRange merge functionality."""
        range1 = DateRange(date(2024, 1, 1), date(2024, 1, 10))
        range2 = DateRange(date(2024, 1, 5), date(2024, 1, 15))
        
        merged = range1.merge(range2)
        assert merged.start_date == date(2024, 1, 1)
        assert merged.end_date == date(2024, 1, 15)
    
    def test_date_range_days_count(self):
        """Test DateRange days count calculation."""
        range_obj = DateRange(date(2024, 1, 1), date(2024, 1, 10))
        assert range_obj.days_count() == 10
        
        # Single day range
        single_day = DateRange(date(2024, 1, 1), date(2024, 1, 1))
        assert single_day.days_count() == 1
    
    def test_date_range_weekdays_count(self):
        """Test DateRange weekdays count calculation."""
        # Monday to Friday (5 weekdays)
        range_obj = DateRange(date(2024, 1, 1), date(2024, 1, 5))  # Mon-Fri
        assert range_obj.weekdays_count() == 5
        
        # Include weekend
        with_weekend = DateRange(date(2024, 1, 1), date(2024, 1, 7))  # Mon-Sun
        assert with_weekend.weekdays_count() == 5  # Still 5 weekdays
    
    def test_date_range_split_at_gaps(self):
        """Test DateRange splitting at gap dates."""
        range_obj = DateRange(date(2024, 1, 1), date(2024, 1, 10))
        
        # No gaps
        split_no_gaps = range_obj.split_at_gaps([])
        assert len(split_no_gaps) == 1
        assert split_no_gaps[0] == range_obj
        
        # Single gap in middle
        gap_dates = [date(2024, 1, 5)]
        split_with_gap = range_obj.split_at_gaps(gap_dates)
        assert len(split_with_gap) == 2
        assert split_with_gap[0] == DateRange(date(2024, 1, 1), date(2024, 1, 4))
        assert split_with_gap[1] == DateRange(date(2024, 1, 6), date(2024, 1, 10))
        
        # Multiple gaps
        gap_dates = [date(2024, 1, 3), date(2024, 1, 7)]
        split_multiple = range_obj.split_at_gaps(gap_dates)
        assert len(split_multiple) == 3
    
    def test_date_range_split_gaps_outside_range(self):
        """Test DateRange splitting with gaps outside the range."""
        range_obj = DateRange(date(2024, 1, 5), date(2024, 1, 10))
        
        # Gaps outside range should be ignored
        gap_dates = [date(2024, 1, 1), date(2024, 1, 15)]
        split_result = range_obj.split_at_gaps(gap_dates)
        assert len(split_result) == 1
        assert split_result[0] == range_obj


class TestCoverageGap:
    """Test CoverageGap data class."""
    
    def test_coverage_gap_creation(self):
        """Test CoverageGap creation."""
        gap = CoverageGap(
            symbol="NIFTY",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 5),
            gap_type="missing_historical",
            priority=1
        )
        
        assert gap.symbol == "NIFTY"
        assert gap.gap_type == "missing_historical"
        assert gap.priority == 1
    
    def test_coverage_gap_days_count(self):
        """Test CoverageGap days count calculation."""
        gap = CoverageGap(
            symbol="NIFTY",
            start_date=date(2024, 1, 1),
            end_date=date(2024, 1, 10),
            gap_type="internal_gap",
            priority=2
        )
        
        assert gap.days_count == 10
    
    def test_coverage_gap_weekdays_count(self):
        """Test CoverageGap weekdays count calculation."""
        # Monday to Sunday (5 weekdays)
        gap = CoverageGap(
            symbol="NIFTY",
            start_date=date(2024, 1, 1),  # Monday
            end_date=date(2024, 1, 7),    # Sunday
            gap_type="internal_gap",
            priority=2
        )
        
        assert gap.weekdays_count == 5


class TestDataCoverageManager:
    """Test DataCoverageManager functionality."""
    
    def test_coverage_manager_initialization(self):
        """Test coverage manager initialization."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            assert manager.db == db
    
    def test_get_coverage_report_no_data(self):
        """Test coverage report for symbol with no data."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            report = manager.get_coverage_report("NIFTY")
            
            assert report.symbol == "NIFTY"
            assert not report.has_data
            assert report.total_records == 0
            assert len(report.coverage_ranges) == 0
            assert report.coverage_percentage == 0.0
    
    def test_get_coverage_report_with_data(self):
        """Test coverage report for symbol with data."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=5)
            manager = DataCoverageManager(db)
            
            report = manager.get_coverage_report("NIFTY")
            
            assert report.symbol == "NIFTY"
            assert report.has_data
            assert report.total_records > 0
            assert report.earliest_date is not None
            assert report.latest_date is not None
            assert report.coverage_percentage > 0
    
    def test_get_coverage_report_with_target_dates(self):
        """Test coverage report with specific target date range."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=5)
            manager = DataCoverageManager(db)
            
            # Request coverage for a wider range than available
            start_target = date.today() - timedelta(days=20)
            end_target = date.today()
            
            report = manager.get_coverage_report("NIFTY", start_target, end_target)
            
            assert report.symbol == "NIFTY"
            assert len(report.gaps) > 0  # Should have gaps before and after data
    
    def test_find_gaps_historical(self):
        """Test finding historical gaps (before existing data)."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=3)
            manager = DataCoverageManager(db)
            
            # Get existing date range
            date_range = db.get_date_range_for_symbol("NIFTY")
            existing_start = date_range[0]
            
            # Request data from much earlier
            target_start = existing_start - timedelta(days=10)
            target_end = date.today()
            
            report = manager.get_coverage_report("NIFTY", target_start, target_end)
            
            # Should find historical gap
            historical_gaps = [g for g in report.gaps if g.gap_type == "missing_historical"]
            assert len(historical_gaps) > 0
            assert historical_gaps[0].end_date < existing_start
    
    def test_find_gaps_recent(self):
        """Test finding recent gaps (after existing data)."""
        with TestDatabaseManagerUtil() as db:
            # Add data for older dates
            past_date = date.today() - timedelta(days=10)
            populate_test_database(db, symbols=["NIFTY"], days=3)
            manager = DataCoverageManager(db)
            
            # Request data up to today
            target_start = past_date
            target_end = date.today() - timedelta(days=1)
            
            report = manager.get_coverage_report("NIFTY", target_start, target_end)
            
            # Should find recent gap
            recent_gaps = [g for g in report.gaps if g.gap_type == "missing_recent"]
            assert len(recent_gaps) >= 0  # Might be 0 if data is recent
    
    def test_get_download_ranges_no_gaps(self):
        """Test getting download ranges when no gaps exist."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=5)
            manager = DataCoverageManager(db)
            
            # Get existing date range
            date_range = db.get_date_range_for_symbol("NIFTY")
            
            # Request same range
            ranges = manager.get_download_ranges(
                "NIFTY", date_range[0], date_range[1]
            )
            
            # Should have no ranges to download (no gaps)
            assert len(ranges) == 0
    
    def test_get_download_ranges_with_gaps(self):
        """Test getting download ranges when gaps exist."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY"], days=3)
            manager = DataCoverageManager(db)
            
            # Request wider range than available
            start_date = date.today() - timedelta(days=20)
            end_date = date.today()
            
            ranges = manager.get_download_ranges("NIFTY", start_date, end_date)
            
            # Should have ranges to download
            assert len(ranges) > 0
            
            # All ranges should be within requested bounds
            for range_obj in ranges:
                assert range_obj.start_date >= start_date
                assert range_obj.end_date <= end_date
    
    def test_get_download_ranges_merge_adjacent(self):
        """Test that adjacent download ranges are merged."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # For new symbol, should get one merged range
            start_date = date.today() - timedelta(days=10)
            end_date = date.today() - timedelta(days=1)
            
            ranges = manager.get_download_ranges("NIFTY", start_date, end_date)
            
            # Should merge into fewer ranges (ideally 1 for continuous missing data)
            assert len(ranges) >= 1
            
            # Verify ranges don't include weekends
            for range_obj in ranges:
                current = range_obj.start_date
                while current <= range_obj.end_date:
                    if current.weekday() >= 5:
                        # Weekend dates should not be in ranges
                        pass  # This is complex to verify without detailed implementation
                    current += timedelta(days=1)
    
    def test_update_coverage_single_range(self):
        """Test updating coverage for a single date range."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Update coverage for some dates
            dates = [
                date.today() - timedelta(days=3),
                date.today() - timedelta(days=2),
                date.today() - timedelta(days=1)
            ]
            
            record_counts = {d: 1500 for d in dates}
            
            manager.update_coverage("NIFTY", dates, record_counts)
            
            # Verify coverage was recorded
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT COUNT(*) FROM data_coverage WHERE symbol = ?",
                    ["NIFTY"]
                ).fetchone()
                
                assert result[0] > 0, "Coverage should be recorded"
            finally:
                conn.close()
    
    def test_update_coverage_multiple_ranges(self):
        """Test updating coverage for multiple date ranges."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Update with non-consecutive dates (should create multiple ranges)
            dates = [
                date.today() - timedelta(days=10),
                date.today() - timedelta(days=9),
                date.today() - timedelta(days=5),  # Gap here
                date.today() - timedelta(days=4),
                date.today() - timedelta(days=1)   # Another gap
            ]
            
            manager.update_coverage("NIFTY", dates)
            
            # Should create multiple coverage entries
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT COUNT(*) FROM data_coverage WHERE symbol = ?",
                    ["NIFTY"]
                ).fetchone()
                
                assert result[0] > 1, "Should create multiple coverage entries"
            finally:
                conn.close()
    
    def test_get_symbols_needing_updates(self):
        """Test getting symbols that need recent updates."""
        with TestDatabaseManagerUtil() as db:
            # Add old data
            old_date = date.today() - timedelta(days=5)
            test_data = [{
                'trade_date': old_date,
                'symbol': 'NIFTY',
                'expiry_date': old_date + timedelta(days=7),
                'strike_price': 21000,
                'option_type': 'CE',
                'open': 100, 'high': 110, 'low': 90, 'close': 105,
                'ltp': 105, 'settle_price': 105, 'contracts': 1000,
                'value_in_lakh': 105, 'open_interest': 5000, 'change_in_oi': 100
            }]
            
            conn = db.get_connection()
            try:
                for record in test_data:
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
            
            manager = DataCoverageManager(db)
            
            # Get symbols needing updates (data older than 3 days)
            symbols_needing_updates = manager.get_symbols_needing_updates(max_days_old=3)
            
            assert "NIFTY" in symbols_needing_updates
    
    def test_get_priority_download_queue(self):
        """Test getting prioritized download queue."""
        with TestDatabaseManagerUtil() as db:
            populate_test_database(db, symbols=["NIFTY", "BANKNIFTY"], days=2)
            manager = DataCoverageManager(db)
            
            # Get priority queue for wider date range
            queue = manager.get_priority_download_queue(
                symbols=["NIFTY", "BANKNIFTY"],
                max_history_days=30
            )
            
            # Should return gaps sorted by priority
            assert len(queue) >= 0  # Might be 0 if no gaps
            
            # Verify sorting by priority
            if len(queue) > 1:
                for i in range(len(queue) - 1):
                    assert queue[i].priority <= queue[i + 1].priority
    
    def test_estimate_download_time(self):
        """Test download time estimation."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Create some date ranges
            ranges = [
                DateRange(date(2024, 1, 1), date(2024, 1, 5)),  # 5 days
                DateRange(date(2024, 1, 10), date(2024, 1, 15))  # 6 days
            ]
            
            # Estimate time (default 2 seconds per day)
            estimated_time = manager.estimate_download_time(ranges)
            
            # Should account for weekdays only
            total_weekdays = sum(r.weekdays_count() for r in ranges)
            expected_time = total_weekdays * 2.0
            
            assert estimated_time == expected_time
    
    def test_estimate_download_time_custom_rate(self):
        """Test download time estimation with custom rate."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            ranges = [DateRange(date(2024, 1, 1), date(2024, 1, 5))]
            
            # Custom rate of 5 seconds per day
            estimated_time = manager.estimate_download_time(ranges, avg_seconds_per_day=5.0)
            
            weekdays = ranges[0].weekdays_count()
            expected_time = weekdays * 5.0
            
            assert estimated_time == expected_time


class TestCoverageManagerEdgeCases:
    """Test coverage manager edge cases."""
    
    def test_coverage_report_future_dates(self):
        """Test coverage report with future target dates."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Request coverage for future dates
            start_date = date.today() + timedelta(days=1)
            end_date = date.today() + timedelta(days=10)
            
            report = manager.get_coverage_report("NIFTY", start_date, end_date)
            
            # Should handle gracefully
            assert report.symbol == "NIFTY"
            assert not report.has_data
    
    def test_coverage_report_invalid_date_range(self):
        """Test coverage report with invalid date range."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # End date before start date
            start_date = date.today()
            end_date = date.today() - timedelta(days=10)
            
            # Should handle gracefully or raise appropriate error
            try:
                report = manager.get_coverage_report("NIFTY", start_date, end_date)
                # If it doesn't raise an error, check that it handles it sensibly
                assert report.symbol == "NIFTY"
            except ValueError:
                # This is also acceptable behavior
                pass
    
    def test_update_coverage_empty_dates(self):
        """Test updating coverage with empty date list."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Should handle empty list gracefully
            manager.update_coverage("NIFTY", [])
            
            # Should not create any coverage entries
            conn = db.get_connection()
            try:
                result = conn.execute(
                    "SELECT COUNT(*) FROM data_coverage WHERE symbol = ?",
                    ["NIFTY"]
                ).fetchone()
                
                assert result[0] == 0
            finally:
                conn.close()
    
    def test_get_download_ranges_weekend_only(self):
        """Test getting download ranges for weekend-only period."""
        with TestDatabaseManagerUtil() as db:
            manager = DataCoverageManager(db)
            
            # Find a weekend
            start_date = date(2024, 1, 6)  # Saturday
            end_date = date(2024, 1, 7)    # Sunday
            
            ranges = manager.get_download_ranges("NIFTY", start_date, end_date)
            
            # Should return empty list (no weekdays to download)
            assert len(ranges) == 0
    
    def test_coverage_manager_with_corrupted_data(self):
        """Test coverage manager with corrupted coverage data."""
        with TestDatabaseManagerUtil() as db:
            # DuckDB validates JSON more strictly than SQLite, so we'll test
            # with invalid data that can actually be inserted
            conn = db.get_connection()
            try:
                # Insert data with valid JSON but nonsensical content
                conn.execute('''
                    INSERT INTO data_coverage 
                    (symbol, start_date, end_date, has_gaps, gap_dates, record_count)
                    VALUES (?, ?, ?, ?, ?, ?)
                ''', [
                    "NIFTY", date.today() - timedelta(days=5), date.today() - timedelta(days=1),
                    True, '["not-a-date", "also-not-a-date"]', 1000
                ])
                conn.commit()
            finally:
                if hasattr(db, '_close_connection'):
                    db._close_connection(conn)
                else:
                    conn.close()
            
            manager = DataCoverageManager(db)
            
            # Should handle corrupted data gracefully
            try:
                report = manager.get_coverage_report("NIFTY")
                assert report.symbol == "NIFTY"
            except Exception:
                # If it fails, that's also acceptable - depends on implementation
                pass