"""Logging configuration setup with structured logging support."""

import logging
import logging.config
import sys
import json
from datetime import datetime
from typing import Dict, Any
from pathlib import Path

from .settings import get_settings


class StructuredFormatter(logging.Formatter):
    """Custom formatter for structured JSON logging."""
    
    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno
        }
        
        # Add exception info if present
        if record.exc_info:
            log_entry["exception"] = self.formatException(record.exc_info)
        
        # Add extra fields
        if hasattr(record, 'extra_fields'):
            log_entry.update(record.extra_fields)
        
        # Add context fields if present
        context_fields = ['download_id', 'symbol', 'trade_date', 'request_id', 'user_id']
        for field in context_fields:
            if hasattr(record, field):
                log_entry[field] = getattr(record, field)
        
        return json.dumps(log_entry, default=str)


class ContextFilter(logging.Filter):
    """Filter to add context information to log records."""
    
    def __init__(self, context: Dict[str, Any] = None):
        super().__init__()
        self.context = context or {}
    
    def filter(self, record: logging.LogRecord) -> bool:
        # Add context fields to the record
        for key, value in self.context.items():
            setattr(record, key, value)
        return True


class ColoredFormatter(logging.Formatter):
    """Colored console formatter for better readability."""
    
    COLORS = {
        'DEBUG': '\033[36m',     # Cyan
        'INFO': '\033[32m',      # Green  
        'WARNING': '\033[33m',   # Yellow
        'ERROR': '\033[31m',     # Red
        'CRITICAL': '\033[35m',  # Magenta
        'RESET': '\033[0m'       # Reset
    }
    
    def format(self, record: logging.LogRecord) -> str:
        # Add color to level name
        level_color = self.COLORS.get(record.levelname, '')
        record.levelname = f"{level_color}{record.levelname}{self.COLORS['RESET']}"
        
        # Format the record
        formatted = super().format(record)
        
        return formatted


def setup_logging(settings=None, enable_colors: bool = None) -> None:
    """Setup logging configuration."""
    if settings is None:
        settings = get_settings()
    
    # Determine if colors should be enabled
    if enable_colors is None:
        enable_colors = sys.stdout.isatty()  # Enable colors if output is a terminal
    
    # Create log directory if needed
    if settings.logging.file_enabled:
        Path(settings.logging.file_path).parent.mkdir(parents=True, exist_ok=True)
    
    # Configure logging
    config = {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {
            "standard": {
                "format": settings.logging.format,
                "datefmt": settings.logging.date_format
            },
            "colored": {
                "()": ColoredFormatter,
                "format": settings.logging.format,
                "datefmt": settings.logging.date_format
            },
            "json": {
                "()": StructuredFormatter
            }
        },
        "handlers": {},
        "loggers": {
            "": {  # root logger
                "level": settings.logging.level,
                "handlers": []
            },
            # Specific loggers
            "skas_data": {
                "level": settings.logging.level,
                "handlers": [],
                "propagate": False
            },
            "aiohttp": {
                "level": "WARNING",
                "handlers": [],
                "propagate": True
            },
            "urllib3": {
                "level": "WARNING", 
                "handlers": [],
                "propagate": True
            }
        }
    }
    
    # Add console handler
    if settings.logging.console_enabled:
        formatter = "json" if settings.logging.json_format else ("colored" if enable_colors else "standard")
        
        config["handlers"]["console"] = {
            "class": "logging.StreamHandler",
            "level": settings.logging.level,
            "formatter": formatter,
            "stream": "ext://sys.stdout"
        }
        
        config["loggers"][""]["handlers"].append("console")
        config["loggers"]["skas_data"]["handlers"].append("console")
    
    # Add file handler
    if settings.logging.file_enabled:
        config["handlers"]["file"] = {
            "class": "logging.handlers.RotatingFileHandler",
            "level": settings.logging.level,
            "formatter": "json" if settings.logging.json_format else "standard",
            "filename": settings.logging.file_path,
            "maxBytes": _parse_size(settings.logging.file_max_size),
            "backupCount": settings.logging.file_backup_count,
            "encoding": "utf-8"
        }
        
        config["loggers"][""]["handlers"].append("file")
        config["loggers"]["skas_data"]["handlers"].append("file")
    
    # Apply configuration
    logging.config.dictConfig(config)
    
    # Log startup message
    logger = logging.getLogger("skas_data.config")
    logger.info(f"Logging configured: level={settings.logging.level}, "
               f"file_enabled={settings.logging.file_enabled}, "
               f"console_enabled={settings.logging.console_enabled}")


def _parse_size(size_str: str) -> int:
    """Parse size string like '100MB' to bytes."""
    size_str = size_str.upper()
    if size_str.endswith('KB'):
        return int(size_str[:-2]) * 1024
    elif size_str.endswith('MB'):
        return int(size_str[:-2]) * 1024 * 1024
    elif size_str.endswith('GB'):
        return int(size_str[:-2]) * 1024 * 1024 * 1024
    else:
        return int(size_str)


def get_logger(name: str, context: Dict[str, Any] = None) -> logging.Logger:
    """Get logger with optional context."""
    logger = logging.getLogger(name)
    
    if context:
        # Add context filter
        context_filter = ContextFilter(context)
        logger.addFilter(context_filter)
    
    return logger


def log_function_call(func_name: str, args: tuple = None, kwargs: dict = None, 
                     duration: float = None, success: bool = True, 
                     error: Exception = None):
    """Log function call with structured data."""
    logger = logging.getLogger("skas_data.function_calls")
    
    log_data = {
        "function": func_name,
        "success": success
    }
    
    if args:
        log_data["args_count"] = len(args)
    
    if kwargs:
        log_data["kwargs_keys"] = list(kwargs.keys())
    
    if duration is not None:
        log_data["duration_ms"] = round(duration * 1000, 2)
    
    if error:
        log_data["error_type"] = type(error).__name__
        log_data["error_message"] = str(error)
    
    # Use extra to add structured data
    extra = {"extra_fields": log_data}
    
    if success:
        logger.debug(f"Function {func_name} completed successfully", extra=extra)
    else:
        logger.error(f"Function {func_name} failed: {error}", extra=extra)


def log_download_event(event_type: str, symbol: str = None, trade_date=None, 
                      records_count: int = None, error: str = None, **kwargs):
    """Log download-related events with structured data."""
    logger = logging.getLogger("skas_data.downloads")
    
    log_data = {
        "event_type": event_type
    }
    
    if symbol:
        log_data["symbol"] = symbol
    
    if trade_date:
        log_data["trade_date"] = str(trade_date)
    
    if records_count is not None:
        log_data["records_count"] = records_count
    
    if error:
        log_data["error"] = error
    
    # Add any additional fields
    log_data.update(kwargs)
    
    extra = {"extra_fields": log_data}
    
    if error:
        logger.error(f"Download event: {event_type}", extra=extra)
    else:
        logger.info(f"Download event: {event_type}", extra=extra)


def log_performance_metric(metric_name: str, value: float, unit: str = "", 
                          context: Dict[str, Any] = None):
    """Log performance metrics."""
    logger = logging.getLogger("skas_data.performance")
    
    log_data = {
        "metric_name": metric_name,
        "value": value,
        "unit": unit,
        "timestamp": datetime.utcnow().isoformat()
    }
    
    if context:
        log_data["context"] = context
    
    extra = {"extra_fields": log_data}
    logger.info(f"Performance metric: {metric_name}={value}{unit}", extra=extra)