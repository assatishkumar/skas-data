"""Retry logic utilities with exponential backoff."""

import asyncio
import random
import logging
from typing import Callable, Any, Optional, List, Type
from functools import wraps

logger = logging.getLogger(__name__)


class RetryExhausted(Exception):
    """Raised when all retry attempts are exhausted."""
    pass


class CircuitBreakerOpen(Exception):
    """Raised when circuit breaker is open."""
    pass


class AsyncRetry:
    """Async retry decorator with exponential backoff and jitter."""
    
    def __init__(self,
                 max_attempts: int = 3,
                 base_delay: float = 1.0,
                 max_delay: float = 60.0,
                 exponential_base: float = 2.0,
                 jitter: bool = True,
                 exceptions: tuple = (Exception,),
                 on_retry: Optional[Callable] = None):
        self.max_attempts = max_attempts
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_base = exponential_base
        self.jitter = jitter
        self.exceptions = exceptions
        self.on_retry = on_retry
    
    def __call__(self, func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exception = None
            
            for attempt in range(1, self.max_attempts + 1):
                try:
                    return await func(*args, **kwargs)
                except self.exceptions as e:
                    last_exception = e
                    
                    if attempt == self.max_attempts:
                        logger.error(f"All {self.max_attempts} retry attempts exhausted for {func.__name__}")
                        raise RetryExhausted(f"Failed after {self.max_attempts} attempts: {str(e)}") from e
                    
                    # Calculate delay with exponential backoff
                    delay = min(
                        self.base_delay * (self.exponential_base ** (attempt - 1)),
                        self.max_delay
                    )
                    
                    # Add jitter to prevent thundering herd
                    if self.jitter:
                        delay = delay * (0.5 + random.random() * 0.5)
                    
                    logger.warning(f"Attempt {attempt} failed for {func.__name__}: {e}. "
                                 f"Retrying in {delay:.2f} seconds...")
                    
                    if self.on_retry:
                        await self.on_retry(attempt, e, delay)
                    
                    await asyncio.sleep(delay)
            
            raise last_exception
        
        return wrapper


class CircuitBreaker:
    """Circuit breaker pattern implementation for async functions."""
    
    def __init__(self,
                 failure_threshold: int = 5,
                 recovery_timeout: float = 60.0,
                 expected_exception: Type[Exception] = Exception):
        self.failure_threshold = failure_threshold
        self.recovery_timeout = recovery_timeout
        self.expected_exception = expected_exception
        
        self.failure_count = 0
        self.last_failure_time = None
        self.state = 'closed'  # 'closed', 'open', 'half_open'
    
    async def __call__(self, func):
        """Call function through circuit breaker."""
        # Check if we should attempt to recover
        if self.state == 'open':
            if (self.last_failure_time and 
                asyncio.get_event_loop().time() - self.last_failure_time > self.recovery_timeout):
                self.state = 'half_open'
                logger.info(f"Circuit breaker for {func.__name__} moving to half-open state")
            else:
                raise CircuitBreakerOpen(f"Circuit breaker is open for {func.__name__}")
        
        try:
            result = await func()
            
            # Reset on success
            if self.state == 'half_open':
                self.state = 'closed'
                self.failure_count = 0
                logger.info(f"Circuit breaker for {func.__name__} recovered and closed")
            
            return result
            
        except self.expected_exception as e:
            self.failure_count += 1
            self.last_failure_time = asyncio.get_event_loop().time()
            
            if self.failure_count >= self.failure_threshold:
                self.state = 'open'
                logger.error(f"Circuit breaker opened for {func.__name__} after {self.failure_count} failures")
            
            raise e


def retry_on_http_error(max_attempts: int = 3, base_delay: float = 1.0):
    """Decorator for retrying HTTP-related errors."""
    import aiohttp
    
    return AsyncRetry(
        max_attempts=max_attempts,
        base_delay=base_delay,
        exceptions=(aiohttp.ClientError, asyncio.TimeoutError, ConnectionError)
    )


def retry_on_network_error(max_attempts: int = 3, base_delay: float = 2.0):
    """Decorator for retrying network-related errors."""
    import aiohttp
    
    return AsyncRetry(
        max_attempts=max_attempts,
        base_delay=base_delay,
        max_delay=30.0,
        exceptions=(
            aiohttp.ClientError, 
            asyncio.TimeoutError, 
            ConnectionError,
            OSError  # DNS resolution errors, etc.
        )
    )