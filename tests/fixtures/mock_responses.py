"""Mock HTTP responses for testing network operations."""

import aiohttp
import asyncio
from typing import Dict, Any, Optional, Callable
from unittest.mock import AsyncMock, MagicMock
from datetime import date
from .sample_data import create_sample_csv_zip


class MockSession:
    """Mock aiohttp session for testing."""
    
    def __init__(self):
        self.responses: Dict[str, Any] = {}
        self.call_count = 0
        self.request_history = []
        self.failure_sequence = []
        self.failure_index = 0
    
    def add_response(self, url_pattern: str, response_data: bytes, 
                    status: int = 200, delay: float = 0):
        """Add a mock response for a URL pattern."""
        self.responses[url_pattern] = {
            'data': response_data,
            'status': status,
            'delay': delay
        }
    
    def add_failure_sequence(self, failures: list):
        """Add a sequence of failures to simulate network issues."""
        self.failure_sequence = failures
        self.failure_index = 0
    
    async def get(self, url: str, **kwargs) -> 'MockResponse':
        """Mock GET request."""
        self.call_count += 1
        self.request_history.append({'url': url, 'kwargs': kwargs})
        
        # Check for programmed failures
        if (self.failure_sequence and 
            self.failure_index < len(self.failure_sequence)):
            failure = self.failure_sequence[self.failure_index]
            self.failure_index += 1
            raise failure
        
        # Find matching response
        for pattern, response_config in self.responses.items():
            if pattern in url:
                if response_config['delay'] > 0:
                    await asyncio.sleep(response_config['delay'])
                
                return MockResponse(
                    response_config['data'],
                    response_config['status']
                )
        
        # Default 404 response
        raise aiohttp.ClientResponseError(
            request_info=MagicMock(),
            history=(),
            status=404,
            message="Not Found"
        )
    
    async def close(self):
        """Mock session close."""
        pass
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()


class MockResponse:
    """Mock HTTP response."""
    
    def __init__(self, content: bytes, status: int = 200):
        self.content = content
        self.status = status
    
    async def read(self) -> bytes:
        return self.content
    
    def raise_for_status(self):
        if self.status >= 400:
            raise aiohttp.ClientResponseError(
                request_info=MagicMock(),
                history=(),
                status=self.status,
                message=f"HTTP {self.status}"
            )
    
    async def __aenter__(self):
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass


def create_nse_mock_session(available_dates: list = None, 
                           failing_dates: list = None,
                           symbols: list = None) -> MockSession:
    """Create mock session with NSE data responses."""
    session = MockSession()
    
    if available_dates is None:
        available_dates = []
    
    if failing_dates is None:
        failing_dates = []
    
    if symbols is None:
        symbols = ["NIFTY", "BANKNIFTY"]
    
    # Add successful responses
    for trade_date in available_dates:
        date_str = trade_date.strftime('%d%b%Y').upper()
        filename = f"fo{date_str}bhav.csv.zip"
        
        # Create sample data for this date
        sample_data = create_sample_csv_zip(trade_date, symbols)
        
        # Add response for this date
        url_pattern = filename
        session.add_response(url_pattern, sample_data, status=200)
    
    # Add 404 responses for failing dates
    for trade_date in failing_dates:
        date_str = trade_date.strftime('%d%b%Y').upper()
        filename = f"fo{date_str}bhav.csv.zip"
        
        url_pattern = filename
        session.add_response(url_pattern, b"", status=404)
    
    return session


def create_slow_mock_session(available_dates: list, delay: float = 2.0) -> MockSession:
    """Create mock session with slow responses for testing timeouts."""
    session = MockSession()
    
    for trade_date in available_dates:
        date_str = trade_date.strftime('%d%b%Y').upper()
        filename = f"fo{date_str}bhav.csv.zip"
        
        sample_data = create_sample_csv_zip(trade_date)
        session.add_response(filename, sample_data, status=200, delay=delay)
    
    return session


def create_unreliable_mock_session(available_dates: list, 
                                 failure_rate: float = 0.3) -> MockSession:
    """Create mock session with intermittent failures."""
    import random
    
    session = MockSession()
    
    failures = []
    for i, trade_date in enumerate(available_dates):
        if random.random() < failure_rate:
            # Add a network error
            failures.append(aiohttp.ClientConnectorError(
                None, OSError("Connection failed")
            ))
        
        date_str = trade_date.strftime('%d%b%Y').upper()
        filename = f"fo{date_str}bhav.csv.zip"
        sample_data = create_sample_csv_zip(trade_date)
        session.add_response(filename, sample_data, status=200)
    
    if failures:
        session.add_failure_sequence(failures)
    
    return session


class MockCircuitBreaker:
    """Mock circuit breaker for testing."""
    
    def __init__(self, fail_fast: bool = False):
        self.fail_fast = fail_fast
        self.call_count = 0
        self.state = 'closed'
    
    async def __call__(self, func):
        self.call_count += 1
        
        if self.fail_fast:
            from src.skas_data.utils.retry import CircuitBreakerOpen
            raise CircuitBreakerOpen("Circuit breaker is open")
        
        return await func()


class MockRateLimiter:
    """Mock rate limiter for testing."""
    
    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.acquire_count = 0
    
    async def acquire(self, tokens: int = 1):
        self.acquire_count += tokens
        if self.delay > 0:
            await asyncio.sleep(self.delay)


def create_network_error_responses() -> list:
    """Create various network error scenarios."""
    return [
        aiohttp.ClientTimeout(),
        aiohttp.ClientConnectorError(None, OSError("Connection refused")),
        aiohttp.ClientResponseError(
            request_info=MagicMock(),
            history=(),
            status=503,
            message="Service Unavailable"
        ),
        aiohttp.ClientResponseError(
            request_info=MagicMock(),
            history=(),
            status=429,
            message="Too Many Requests"
        ),
        asyncio.TimeoutError("Request timeout"),
        ConnectionError("Network unreachable"),
        OSError("DNS resolution failed")
    ]


class MockProgressCallback:
    """Mock progress callback for testing."""
    
    def __init__(self):
        self.calls = []
        self.success_count = 0
        self.failure_count = 0
    
    def __call__(self, result):
        self.calls.append(result)
        if result.success:
            self.success_count += 1
        else:
            self.failure_count += 1
    
    def get_results_for_symbol(self, symbol: str):
        return [r for r in self.calls if r.symbol == symbol]
    
    def get_results_for_date(self, trade_date: date):
        return [r for r in self.calls if r.trade_date == trade_date]