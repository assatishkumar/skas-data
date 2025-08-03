"""Data coverage management with smart gap detection and download optimization."""

from datetime import datetime, date, timedelta
from typing import List, Dict, Tuple, Optional, Set
import logging
from dataclasses import dataclass
from .database import DatabaseManager

logger = logging.getLogger(__name__)


@dataclass
class DateRange:
    """Represents a date range."""
    start_date: date
    end_date: date
    
    def __post_init__(self):
        if self.start_date > self.end_date:
            raise ValueError("Start date cannot be after end date")
    
    def contains(self, check_date: date) -> bool:
        """Check if date is within this range."""
        return self.start_date <= check_date <= self.end_date
    
    def overlaps(self, other: 'DateRange') -> bool:
        """Check if this range overlaps with another."""
        return not (self.end_date < other.start_date or self.start_date > other.end_date)
    
    def merge(self, other: 'DateRange') -> 'DateRange':
        """Merge this range with another overlapping/adjacent range."""
        return DateRange(
            min(self.start_date, other.start_date),
            max(self.end_date, other.end_date)
        )
    
    def days_count(self) -> int:
        """Get number of days in this range."""
        return (self.end_date - self.start_date).days + 1
    
    def weekdays_count(self) -> int:
        """Get number of weekdays in this range."""
        count = 0
        current = self.start_date
        while current <= self.end_date:
            if current.weekday() < 5:  # Monday=0, Friday=4
                count += 1
            current += timedelta(days=1)
        return count
    
    def split_at_gaps(self, gap_dates: List[date]) -> List['DateRange']:
        """Split this range at gap dates, returning continuous sub-ranges."""
        if not gap_dates:
            return [self]
        
        # Sort gap dates and filter to only those within this range
        relevant_gaps = sorted([d for d in gap_dates if self.contains(d)])
        if not relevant_gaps:
            return [self]
        
        ranges = []
        current_start = self.start_date
        
        for gap_date in relevant_gaps:
            # If there's a range before the gap
            if current_start < gap_date:
                ranges.append(DateRange(current_start, gap_date - timedelta(days=1)))
            # Move start to after the gap
            current_start = gap_date + timedelta(days=1)
        
        # Add final range if there's data after the last gap
        if current_start <= self.end_date:
            ranges.append(DateRange(current_start, self.end_date))
        
        return ranges


@dataclass
class CoverageGap:
    """Represents a gap in data coverage."""
    symbol: str
    start_date: date
    end_date: date
    gap_type: str  # 'missing_historical', 'missing_recent', 'internal_gap'
    priority: int  # 1=highest, 5=lowest
    estimated_records: int = 0
    
    @property
    def days_count(self) -> int:
        return (self.end_date - self.start_date).days + 1
    
    @property
    def weekdays_count(self) -> int:
        count = 0
        current = self.start_date
        while current <= self.end_date:
            if current.weekday() < 5:
                count += 1
            current += timedelta(days=1)
        return count


@dataclass 
class CoverageReport:
    """Comprehensive coverage report for a symbol."""
    symbol: str
    earliest_date: Optional[date]
    latest_date: Optional[date]
    total_records: int
    coverage_ranges: List[DateRange]
    gaps: List[CoverageGap]
    coverage_percentage: float
    last_updated: datetime
    
    @property
    def has_data(self) -> bool:
        return self.total_records > 0
    
    @property
    def has_gaps(self) -> bool:
        return len(self.gaps) > 0
    
    @property
    def continuous_coverage_days(self) -> int:
        """Get days of continuous coverage (largest range)."""
        if not self.coverage_ranges:
            return 0
        return max(r.days_count() for r in self.coverage_ranges)


class DataCoverageManager:
    """Manages data coverage tracking and gap detection for smart incremental downloads."""
    
    def __init__(self, db_manager: DatabaseManager):
        self.db = db_manager
    
    def get_coverage_report(self, symbol: str, target_start_date: date = None, 
                          target_end_date: date = None) -> CoverageReport:
        """Generate comprehensive coverage report for a symbol."""
        logger.info(f"Generating coverage report for {symbol}")
        
        # Get existing date range
        existing_range = self.db.get_date_range_for_symbol(symbol)
        
        if not existing_range:
            # No data exists
            gaps = []
            if target_start_date and target_end_date:
                gaps = [CoverageGap(
                    symbol=symbol,
                    start_date=target_start_date,
                    end_date=target_end_date,
                    gap_type='missing_historical',
                    priority=1
                )]
            
            return CoverageReport(
                symbol=symbol,
                earliest_date=None,
                latest_date=None,
                total_records=0,
                coverage_ranges=[],
                gaps=gaps,
                coverage_percentage=0.0,
                last_updated=datetime.now()
            )
        
        earliest_date, latest_date = existing_range
        
        # Set default target dates if not provided
        if not target_start_date:
            target_start_date = earliest_date
        if not target_end_date:
            target_end_date = date.today() - timedelta(days=1)  # Yesterday
        
        # Find gaps and coverage ranges
        gaps = self._find_gaps(symbol, target_start_date, target_end_date, 
                             earliest_date, latest_date)
        coverage_ranges = self._get_coverage_ranges(symbol, target_start_date, target_end_date)
        
        # Calculate coverage percentage
        total_target_days = self._count_weekdays(target_start_date, target_end_date)
        gap_days = sum(gap.weekdays_count for gap in gaps)
        coverage_percentage = ((total_target_days - gap_days) / total_target_days * 100) if total_target_days > 0 else 0
        
        # Get total records
        conn = self.db.get_connection()
        try:
            result = conn.execute(
                "SELECT COUNT(*) FROM options_data WHERE symbol = ?", 
                [symbol]
            ).fetchone()
            total_records = result[0] if result else 0
        finally:
            conn.close()
        
        return CoverageReport(
            symbol=symbol,
            earliest_date=earliest_date,
            latest_date=latest_date,
            total_records=total_records,
            coverage_ranges=coverage_ranges,
            gaps=gaps,
            coverage_percentage=coverage_percentage,
            last_updated=datetime.now()
        )
    
    def _find_gaps(self, symbol: str, target_start: date, target_end: date,
                  existing_start: date, existing_end: date) -> List[CoverageGap]:
        """Find all gaps in coverage for a symbol."""
        gaps = []
        
        # Gap before existing data (historical gap)
        if target_start < existing_start:
            gaps.append(CoverageGap(
                symbol=symbol,
                start_date=target_start,
                end_date=existing_start - timedelta(days=1),
                gap_type='missing_historical',
                priority=2  # Medium priority
            ))
        
        # Gap after existing data (recent gap)
        if target_end > existing_end:
            gaps.append(CoverageGap(
                symbol=symbol,
                start_date=existing_end + timedelta(days=1),
                end_date=target_end,
                gap_type='missing_recent',
                priority=1  # High priority - recent data
            ))
        
        # Internal gaps (missing dates within existing range)
        internal_start = max(target_start, existing_start)
        internal_end = min(target_end, existing_end)
        
        if internal_start <= internal_end:
            missing_dates = self.db.get_missing_dates(symbol, internal_start, internal_end)
            if missing_dates:
                # Group consecutive missing dates into ranges
                gap_ranges = self._group_consecutive_dates(missing_dates)
                for gap_start, gap_end in gap_ranges:
                    gaps.append(CoverageGap(
                        symbol=symbol,
                        start_date=gap_start,
                        end_date=gap_end,
                        gap_type='internal_gap',
                        priority=3  # Lower priority - internal gaps
                    ))
        
        return gaps
    
    def _get_coverage_ranges(self, symbol: str, start_date: date, end_date: date) -> List[DateRange]:
        """Get continuous coverage ranges for a symbol."""
        conn = self.db.get_connection()
        try:
            # Get all dates with data
            result = conn.execute('''
                SELECT DISTINCT trade_date 
                FROM options_data 
                WHERE symbol = ? AND trade_date BETWEEN ? AND ?
                ORDER BY trade_date
            ''', [symbol, start_date, end_date]).fetchall()
            
            if not result:
                return []
            
            dates_with_data = [row[0] for row in result]
            return self._group_consecutive_date_ranges(dates_with_data)
            
        finally:
            conn.close()
    
    def _group_consecutive_dates(self, dates: List[date]) -> List[Tuple[date, date]]:
        """Group consecutive dates into ranges."""
        if not dates:
            return []
        
        sorted_dates = sorted(dates)
        ranges = []
        start = sorted_dates[0]
        end = sorted_dates[0]
        
        for i in range(1, len(sorted_dates)):
            current = sorted_dates[i]
            # Check if current date is consecutive (accounting for weekends)
            if self._is_next_business_day(end, current):
                end = current
            else:
                ranges.append((start, end))
                start = current
                end = current
        
        ranges.append((start, end))
        return ranges
    
    def _group_consecutive_date_ranges(self, dates: List[date]) -> List[DateRange]:
        """Group consecutive dates into DateRange objects."""
        ranges = self._group_consecutive_dates(dates)
        return [DateRange(start, end) for start, end in ranges]
    
    def _is_next_business_day(self, date1: date, date2: date) -> bool:
        """Check if date2 is the next business day after date1."""
        next_day = date1 + timedelta(days=1)
        while next_day.weekday() >= 5:  # Skip weekends
            next_day += timedelta(days=1)
        return next_day == date2
    
    def _count_weekdays(self, start_date: date, end_date: date) -> int:
        """Count weekdays between two dates (inclusive)."""
        count = 0
        current = start_date
        while current <= end_date:
            if current.weekday() < 5:
                count += 1
            current += timedelta(days=1)
        return count
    
    def get_download_ranges(self, symbol: str, start_date: date, end_date: date = None) -> List[DateRange]:
        """Get optimized date ranges to download, merging consecutive missing dates."""
        if not end_date:
            end_date = date.today() - timedelta(days=1)
        
        logger.info(f"Calculating download ranges for {symbol} from {start_date} to {end_date}")
        
        coverage_report = self.get_coverage_report(symbol, start_date, end_date)
        
        # Convert gaps to download ranges, prioritizing by type and date
        download_ranges = []
        
        # Sort gaps by priority and date
        sorted_gaps = sorted(coverage_report.gaps, key=lambda g: (g.priority, g.start_date))
        
        for gap in sorted_gaps:
            # Only include weekdays in download ranges
            weekday_ranges = self._extract_weekday_ranges(gap.start_date, gap.end_date)
            download_ranges.extend(weekday_ranges)
        
        # Merge adjacent ranges to optimize downloads
        return self._merge_adjacent_ranges(download_ranges)
    
    def _extract_weekday_ranges(self, start_date: date, end_date: date) -> List[DateRange]:
        """Extract weekday-only ranges from a date range."""
        ranges = []
        current = start_date
        range_start = None
        
        while current <= end_date:
            if current.weekday() < 5:  # Weekday
                if range_start is None:
                    range_start = current
            else:  # Weekend
                if range_start is not None:
                    ranges.append(DateRange(range_start, current - timedelta(days=1)))
                    range_start = None
            current += timedelta(days=1)
        
        # Add final range if it ends on a weekday
        if range_start is not None:
            ranges.append(DateRange(range_start, end_date))
        
        return ranges
    
    def _merge_adjacent_ranges(self, ranges: List[DateRange]) -> List[DateRange]:
        """Merge adjacent or overlapping date ranges."""
        if not ranges:
            return []
        
        # Sort ranges by start date
        sorted_ranges = sorted(ranges, key=lambda r: r.start_date)
        merged = [sorted_ranges[0]]
        
        for current in sorted_ranges[1:]:
            last_merged = merged[-1]
            
            # Check if ranges are adjacent or overlapping
            if current.start_date <= last_merged.end_date + timedelta(days=1):
                # Merge ranges
                merged[-1] = DateRange(
                    last_merged.start_date,
                    max(last_merged.end_date, current.end_date)
                )
            else:
                merged.append(current)
        
        return merged
    
    def update_coverage(self, symbol: str, downloaded_dates: List[date], 
                       record_counts: Dict[date, int] = None):
        """Update coverage tracking after successful downloads."""
        if not downloaded_dates:
            return
        
        logger.info(f"Updating coverage for {symbol} with {len(downloaded_dates)} dates")
        
        # Group dates into ranges
        ranges = self._group_consecutive_date_ranges(downloaded_dates)
        
        for date_range in ranges:
            total_records = 0
            if record_counts:
                current = date_range.start_date
                while current <= date_range.end_date:
                    total_records += record_counts.get(current, 0)
                    current += timedelta(days=1)
            
            # Find any gaps within this range
            gap_dates = self.db.get_missing_dates(symbol, date_range.start_date, date_range.end_date)
            
            self.db.update_coverage_info(
                symbol=symbol,
                start_date=date_range.start_date,
                end_date=date_range.end_date,
                record_count=total_records,
                gap_dates=gap_dates
            )
    
    def get_symbols_needing_updates(self, max_days_old: int = 1) -> List[str]:
        """Get symbols that need recent data updates."""
        cutoff_date = date.today() - timedelta(days=max_days_old)
        
        conn = self.db.get_connection()
        try:
            result = conn.execute('''
                SELECT DISTINCT symbol 
                FROM options_data o1
                WHERE (
                    SELECT MAX(trade_date) 
                    FROM options_data o2 
                    WHERE o2.symbol = o1.symbol
                ) < ?
                ORDER BY symbol
            ''', [cutoff_date]).fetchall()
            
            return [row[0] for row in result]
        finally:
            conn.close()
    
    def get_priority_download_queue(self, symbols: List[str] = None, 
                                  max_history_days: int = 365) -> List[CoverageGap]:
        """Get prioritized list of gaps to download."""
        if symbols is None:
            symbols = self.db.get_symbols_with_data()
            if not symbols:
                return []
        
        all_gaps = []
        end_date = date.today() - timedelta(days=1)
        start_date = end_date - timedelta(days=max_history_days)
        
        for symbol in symbols:
            coverage_report = self.get_coverage_report(symbol, start_date, end_date)
            all_gaps.extend(coverage_report.gaps)
        
        # Sort by priority and date (recent gaps first within same priority)
        return sorted(all_gaps, key=lambda g: (g.priority, -g.start_date.toordinal()))
    
    def estimate_download_time(self, ranges: List[DateRange], 
                             avg_seconds_per_day: float = 2.0) -> float:
        """Estimate download time for given ranges."""
        total_days = sum(r.weekdays_count() for r in ranges)
        return total_days * avg_seconds_per_day