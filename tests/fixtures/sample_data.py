"""Sample data fixtures for testing."""

import pandas as pd
from datetime import datetime, date, timedelta
from typing import List, Dict, Any
import io
import zipfile


def create_sample_bhav_data(trade_date: date, symbols: List[str] = None, 
                           option_count_per_symbol: int = 10) -> pd.DataFrame:
    """Create sample bhav copy data for testing."""
    if symbols is None:
        symbols = ["NIFTY", "BANKNIFTY", "RELIANCE"]
    
    data = []
    
    for symbol in symbols:
        # Base strike price varies by symbol
        base_strikes = {
            "NIFTY": 21000,
            "BANKNIFTY": 45000,
            "RELIANCE": 2500
        }
        base_strike = base_strikes.get(symbol, 1000)
        
        # Generate option contracts
        for i in range(option_count_per_symbol):
            strike_offset = (i - option_count_per_symbol // 2) * 50
            strike_price = base_strike + strike_offset
            
            # Generate both CE and PE
            for option_type in ["CE", "PE"]:
                # Calculate expiry (next Thursday)
                expiry_date = trade_date + timedelta(days=(3 - trade_date.weekday()) % 7 + 7)
                
                # Sample option data
                row = {
                    "INSTRUMENT": "OPTIDX" if symbol in ["NIFTY", "BANKNIFTY"] else "OPTSTK",
                    "SYMBOL": symbol,
                    "EXPIRY_DT": expiry_date.strftime("%d-%b-%Y"),
                    "STRIKE_PR": strike_price,
                    "OPTION_TYP": option_type,
                    "OPEN": strike_price * 0.05 + i,
                    "HIGH": strike_price * 0.06 + i,
                    "LOW": strike_price * 0.04 + i,
                    "CLOSE": strike_price * 0.05 + i,
                    "SETTLE_PR": strike_price * 0.05 + i,
                    "CONTRACTS": 1000 + i * 100,
                    "VAL_INLAKH": (1000 + i * 100) * (strike_price * 0.05 + i) / 100000,
                    "OPEN_INT": 5000 + i * 500,
                    "CHG_IN_OI": (-100 + i * 20) if i % 2 else (100 + i * 20)
                }
                data.append(row)
    
    return pd.DataFrame(data)


def create_sample_csv_zip(trade_date: date, symbols: List[str] = None) -> bytes:
    """Create sample CSV zip file for testing downloads."""
    df = create_sample_bhav_data(trade_date, symbols)
    
    # Create CSV content
    csv_buffer = io.StringIO()
    df.to_csv(csv_buffer, index=False)
    csv_content = csv_buffer.getvalue().encode('utf-8')
    
    # Create zip file
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
        filename = f"fo{trade_date.strftime('%d%b%Y').upper()}bhav.csv"
        zip_file.writestr(filename, csv_content)
    
    return zip_buffer.getvalue()


def create_malformed_bhav_data(trade_date: date) -> pd.DataFrame:
    """Create malformed bhav data for testing error handling."""
    data = [
        {
            "INSTRUMENT": "OPTIDX",
            "SYMBOL": "NIFTY",
            "EXPIRY_DT": "invalid-date",  # Invalid date format
            "STRIKE_PR": -100,  # Negative strike
            "OPTION_TYP": "CE",
            "OPEN": None,  # Missing price
            "HIGH": 150,
            "LOW": 120,
            "CLOSE": 140,
            "SETTLE_PR": 140,
            "CONTRACTS": -50,  # Negative contracts
            "VAL_INLAKH": 100,
            "OPEN_INT": 1000,
            "CHG_IN_OI": 50
        },
        {
            "INSTRUMENT": "OPTIDX",
            "SYMBOL": "",  # Empty symbol
            "EXPIRY_DT": trade_date.strftime("%d-%b-%Y"),
            "STRIKE_PR": 21000,
            "OPTION_TYP": "XX",  # Invalid option type
            "OPEN": 145,
            "HIGH": 155,
            "LOW": 135,
            "CLOSE": 150,
            "SETTLE_PR": 150,
            "CONTRACTS": 1000,
            "VAL_INLAKH": 150,
            "OPEN_INT": 2000,
            "CHG_IN_OI": -100
        }
    ]
    
    return pd.DataFrame(data)


def create_test_coverage_data() -> List[Dict[str, Any]]:
    """Create test data for coverage tracking."""
    today = date.today()
    return [
        {
            "symbol": "NIFTY",
            "start_date": today - timedelta(days=10),
            "end_date": today - timedelta(days=8),
            "has_gaps": False,
            "gap_dates": None,
            "record_count": 1500
        },
        {
            "symbol": "NIFTY", 
            "start_date": today - timedelta(days=5),
            "end_date": today - timedelta(days=1),
            "has_gaps": True,
            "gap_dates": [today - timedelta(days=3)],
            "record_count": 1200
        },
        {
            "symbol": "BANKNIFTY",
            "start_date": today - timedelta(days=7),
            "end_date": today - timedelta(days=1),
            "has_gaps": False,
            "gap_dates": None,
            "record_count": 2000
        }
    ]


def create_test_options_data(symbols: List[str] = None, days: int = 5) -> List[Dict[str, Any]]:
    """Create test options data for database testing."""
    if symbols is None:
        symbols = ["NIFTY", "BANKNIFTY"]
    
    data = []
    base_date = date.today() - timedelta(days=days)
    
    for i in range(days):
        trade_date = base_date + timedelta(days=i)
        
        # Skip weekends
        if trade_date.weekday() >= 5:
            continue
        
        for symbol in symbols:
            base_strike = 21000 if symbol == "NIFTY" else 45000
            
            for j in range(5):  # 5 strikes per symbol per day
                strike_price = base_strike + (j - 2) * 100
                
                for option_type in ["CE", "PE"]:
                    expiry_date = trade_date + timedelta(days=7)
                    
                    record = {
                        "trade_date": trade_date,
                        "symbol": symbol,
                        "expiry_date": expiry_date,
                        "strike_price": strike_price,
                        "option_type": option_type,
                        "open": 100 + j * 10,
                        "high": 110 + j * 10,
                        "low": 90 + j * 10,
                        "close": 105 + j * 10,
                        "ltp": 105 + j * 10,
                        "settle_price": 105 + j * 10,
                        "contracts": 1000 + j * 100,
                        "value_in_lakh": (1000 + j * 100) * (105 + j * 10) / 100000,
                        "open_interest": 5000 + j * 500,
                        "change_in_oi": 100 + j * 50
                    }
                    data.append(record)
    
    return data


def create_test_download_sessions() -> List[Dict[str, Any]]:
    """Create test download session data."""
    today = date.today()
    return [
        {
            "download_id": "test-download-1",
            "symbol": "NIFTY",
            "start_date": today - timedelta(days=10),
            "end_date": today - timedelta(days=5),
            "status": "completed",
            "progress_percent": 100.0,
            "total_dates": 4,
            "completed_dates": 4,
            "failed_dates": 0
        },
        {
            "download_id": "test-download-2", 
            "symbol": "BANKNIFTY",
            "start_date": today - timedelta(days=7),
            "end_date": today - timedelta(days=3),
            "status": "in_progress",
            "progress_percent": 60.0,
            "current_date": today - timedelta(days=5),
            "total_dates": 3,
            "completed_dates": 2,
            "failed_dates": 0
        },
        {
            "download_id": "test-download-3",
            "symbol": "RELIANCE",
            "start_date": today - timedelta(days=5),
            "end_date": today - timedelta(days=1),
            "status": "failed",
            "progress_percent": 25.0,
            "total_dates": 3,
            "completed_dates": 0,
            "failed_dates": 1,
            "error_message": "Network timeout"
        }
    ]


class MockHTTPResponse:
    """Mock HTTP response for testing."""
    
    def __init__(self, content: bytes, status: int = 200, headers: Dict[str, str] = None):
        self.content = content
        self.status = status
        self.headers = headers or {}
    
    async def read(self) -> bytes:
        return self.content
    
    def raise_for_status(self):
        if self.status >= 400:
            raise Exception(f"HTTP {self.status}")


def create_network_error_sequence() -> List[Exception]:
    """Create sequence of network errors for testing retry logic."""
    import aiohttp
    import asyncio
    
    return [
        aiohttp.ClientTimeout(),
        aiohttp.ClientConnectorError(None, OSError("Connection refused")),
        asyncio.TimeoutError("Request timeout"),
        aiohttp.ClientResponseError(None, None, status=503, message="Service unavailable"),
        ConnectionError("Network unreachable")
    ]


def create_test_metadata_records() -> List[Dict[str, Any]]:
    """Create test metadata records."""
    today = date.today()
    return [
        {
            "symbol": "NIFTY",
            "trade_date": today - timedelta(days=1),
            "source_url": "https://example.com/data1.zip",
            "file_hash": "abc123def456",
            "record_count": 1500,
            "validation_status": "valid",
            "validation_errors": None,
            "data_quality_score": 1.0
        },
        {
            "symbol": "BANKNIFTY",
            "trade_date": today - timedelta(days=1),
            "source_url": "https://example.com/data2.zip", 
            "file_hash": "def456ghi789",
            "record_count": 1200,
            "validation_status": "warning",
            "validation_errors": ["Missing some strikes"],
            "data_quality_score": 0.95
        },
        {
            "symbol": "RELIANCE",
            "trade_date": today - timedelta(days=2),
            "source_url": "https://example.com/data3.zip",
            "file_hash": "ghi789jkl012",
            "record_count": 0,
            "validation_status": "invalid",
            "validation_errors": ["No data available", "Parse error"],
            "data_quality_score": 0.0
        }
    ]