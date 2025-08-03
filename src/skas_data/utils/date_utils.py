"""Date utility functions for handling trading days and date ranges."""

from datetime import datetime, date, timedelta
from typing import List, Generator, Optional
import calendar


def is_weekday(check_date: date) -> bool:
    """Check if date is a weekday (Monday-Friday)."""
    return check_date.weekday() < 5


def get_next_trading_day(from_date: date) -> date:
    """Get the next trading day (weekday) after the given date."""
    next_day = from_date + timedelta(days=1)
    while not is_weekday(next_day):
        next_day += timedelta(days=1)
    return next_day


def get_previous_trading_day(from_date: date) -> date:
    """Get the previous trading day (weekday) before the given date."""
    prev_day = from_date - timedelta(days=1)
    while not is_weekday(prev_day):
        prev_day -= timedelta(days=1)
    return prev_day


def get_trading_days_between(start_date: date, end_date: date) -> List[date]:
    """Get all trading days (weekdays) between start and end dates (inclusive)."""
    if start_date > end_date:
        return []
    
    trading_days = []
    current = start_date
    
    while current <= end_date:
        if is_weekday(current):
            trading_days.append(current)
        current += timedelta(days=1)
    
    return trading_days


def generate_trading_days(start_date: date, end_date: date) -> Generator[date, None, None]:
    """Generator for trading days between start and end dates."""
    current = start_date
    while current <= end_date:
        if is_weekday(current):
            yield current
        current += timedelta(days=1)


def count_trading_days(start_date: date, end_date: date) -> int:
    """Count trading days between start and end dates (inclusive)."""
    if start_date > end_date:
        return 0
    
    count = 0
    current = start_date
    while current <= end_date:
        if is_weekday(current):
            count += 1
        current += timedelta(days=1)
    
    return count


def get_month_trading_days(year: int, month: int) -> List[date]:
    """Get all trading days in a specific month."""
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    return get_trading_days_between(first_day, last_day)


def get_week_trading_days(year: int, week: int) -> List[date]:
    """Get all trading days in a specific week (ISO week)."""
    # Get Monday of the specified week
    jan_1 = date(year, 1, 1)
    if jan_1.weekday() == 0:  # Monday
        week_start = jan_1 + timedelta(weeks=week-1)
    else:
        # Find first Monday of the year
        days_to_monday = (7 - jan_1.weekday()) % 7
        if days_to_monday == 0:
            days_to_monday = 7
        first_monday = jan_1 + timedelta(days=days_to_monday)
        week_start = first_monday + timedelta(weeks=week-2)
    
    week_end = week_start + timedelta(days=6)
    return get_trading_days_between(week_start, week_end)


def parse_date_string(date_str: str) -> date:
    """Parse date string in various formats."""
    formats = [
        '%Y-%m-%d',
        '%d-%m-%Y', 
        '%d/%m/%Y',
        '%Y/%m/%d',
        '%d-%b-%Y',
        '%d%b%Y'
    ]
    
    # Handle special keywords
    date_str = date_str.lower().strip()
    if date_str in ['today']:
        return date.today()
    elif date_str in ['yesterday']:
        return date.today() - timedelta(days=1)
    elif date_str in ['last_trading_day']:
        return get_previous_trading_day(date.today())
    
    # Try parsing with different formats
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            continue
    
    raise ValueError(f"Unable to parse date string: {date_str}")


def format_date_for_nse(trade_date: date) -> str:
    """Format date for NSE URL (e.g., '01JAN2024')."""
    return trade_date.strftime('%d%b%Y').upper()


def get_date_range_chunks(start_date: date, end_date: date, chunk_size: int = 30) -> List[tuple]:
    """Split date range into chunks for batch processing."""
    chunks = []
    current_start = start_date
    
    while current_start <= end_date:
        current_end = min(current_start + timedelta(days=chunk_size-1), end_date)
        chunks.append((current_start, current_end))
        current_start = current_end + timedelta(days=1)
    
    return chunks


def get_trading_days_in_year(year: int) -> List[date]:
    """Get all trading days in a year."""
    start_date = date(year, 1, 1)
    end_date = date(year, 12, 31)
    return get_trading_days_between(start_date, end_date)


def get_last_n_trading_days(n: int, from_date: date = None) -> List[date]:
    """Get the last N trading days before the given date."""
    if from_date is None:
        from_date = date.today()
    
    trading_days = []
    current = from_date
    
    while len(trading_days) < n:
        if is_weekday(current):
            trading_days.append(current)
        current -= timedelta(days=1)
    
    return list(reversed(trading_days))


def get_quarter_dates(year: int, quarter: int) -> tuple:
    """Get start and end dates for a quarter."""
    if quarter not in [1, 2, 3, 4]:
        raise ValueError("Quarter must be 1, 2, 3, or 4")
    
    quarter_starts = {
        1: (1, 1),    # Q1: Jan-Mar
        2: (4, 1),    # Q2: Apr-Jun  
        3: (7, 1),    # Q3: Jul-Sep
        4: (10, 1)    # Q4: Oct-Dec
    }
    
    quarter_ends = {
        1: (3, 31),   # Q1: Jan-Mar
        2: (6, 30),   # Q2: Apr-Jun
        3: (9, 30),   # Q3: Jul-Sep  
        4: (12, 31)   # Q4: Oct-Dec
    }
    
    start_month, start_day = quarter_starts[quarter]
    end_month, end_day = quarter_ends[quarter]
    
    start_date = date(year, start_month, start_day)
    end_date = date(year, end_month, end_day)
    
    return start_date, end_date


def is_month_end(check_date: date) -> bool:
    """Check if date is the last trading day of the month."""
    last_day_of_month = date(check_date.year, check_date.month, 
                           calendar.monthrange(check_date.year, check_date.month)[1])
    
    # Find last trading day of the month
    while not is_weekday(last_day_of_month):
        last_day_of_month -= timedelta(days=1)
    
    return check_date == last_day_of_month


def get_expiry_dates_for_month(year: int, month: int) -> List[date]:
    """Get typical NSE option expiry dates for a month (last Thursday)."""
    # Find all Thursdays in the month
    first_day = date(year, month, 1)
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    
    thursdays = []
    current = first_day
    
    while current <= last_day:
        if current.weekday() == 3:  # Thursday
            thursdays.append(current)
        current += timedelta(days=1)
    
    # Return the last Thursday (typical monthly expiry)
    return [thursdays[-1]] if thursdays else []