"""Configuration settings management with environment variable support."""

import os
import yaml
from pathlib import Path
from typing import Dict, Any, Optional, List
from dataclasses import dataclass, field
from datetime import timedelta, date


@dataclass
class DatabaseConfig:
    """Database configuration."""
    path: str = str(Path.home() / ".skas_data" / "data" / "nse_options.db")
    stocks_path: str = str(Path.home() / ".skas_data" / "data" / "stocks_data.db")
    backup_enabled: bool = False
    backup_path: str = str(Path.home() / ".skas_data" / "data" / "backups")
    backup_retention_days: int = 7
    
    @classmethod
    def from_dict(cls, data: dict) -> 'DatabaseConfig':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class DownloadConfig:
    """Download configuration."""
    max_concurrent: int = 5
    rate_limit: float = 1.0
    timeout: float = 30.0
    retry_attempts: int = 3
    retry_delay: float = 1.0
    retry_exponential_base: float = 2.0
    retry_max_delay: float = 60.0
    circuit_breaker_threshold: int = 5
    circuit_breaker_timeout: float = 60.0
    user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    
    @classmethod
    def from_dict(cls, data: dict) -> 'DownloadConfig':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class NSEConfig:
    """NSE-specific configuration."""
    # Legacy format (before July 8, 2024)
    old_base_url: str = "https://archives.nseindia.com/content/historical/DERIVATIVES"
    old_data_format: str = "fo{date}bhav.csv.zip"
    
    # UDiFF format (from July 8, 2024 onwards)
    udiff_base_url: str = "https://nsearchives.nseindia.com/content/fo"
    udiff_data_format: str = "BhavCopy_NSE_FO_0_0_0_{date}_F_0000.csv.zip"
    udiff_cutoff_date: str = "2024-07-08"  # Format transition date
    
    # Alternative URL patterns for UDiFF fallback
    udiff_alternative_urls: List[str] = field(default_factory=lambda: [
        "https://nsearchives.nseindia.com/content/derivatives/{filename}",
        "https://nsearchives.nseindia.com/archives/fo/mkt/fo{date}.zip",
        "https://nsearchives.nseindia.com/content/fo/fo_udiff_{date}.csv.zip"
    ])
    
    # Common settings
    supported_instruments: List[str] = field(default_factory=lambda: ['OPTIDX', 'OPTSTK'])
    max_history_years: int = 5
    trading_hours_start: str = "09:15"
    trading_hours_end: str = "15:30"
    
    # Enhanced headers for UDiFF format
    enhanced_user_agent: str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
    
    @property
    def udiff_cutoff_date_obj(self) -> date:
        """Get UDiFF cutoff date as date object."""
        return date.fromisoformat(self.udiff_cutoff_date)
    
    @classmethod
    def from_dict(cls, data: dict) -> 'NSEConfig':
        # Set defaults for backward compatibility
        if 'supported_instruments' not in data:
            data['supported_instruments'] = ['OPTIDX', 'OPTSTK']
        if 'udiff_alternative_urls' not in data:
            data['udiff_alternative_urls'] = [
                "https://nsearchives.nseindia.com/content/derivatives/{filename}",
                "https://nsearchives.nseindia.com/archives/fo/mkt/fo{date}.zip",
                "https://nsearchives.nseindia.com/content/fo/fo_udiff_{date}.csv.zip"
            ]
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class LoggingConfig:
    """Logging configuration settings."""
    level: str = "INFO"
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    date_format: str = "%Y-%m-%d %H:%M:%S"
    file_enabled: bool = True
    file_path: str = str(Path.home() / ".skas_data" / "logs" / "nse_data.log")
    file_max_size: str = "100MB"
    file_backup_count: int = 5
    console_enabled: bool = True
    json_format: bool = False
    
    @classmethod
    def from_dict(cls, data: dict) -> 'LoggingConfig':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class APIConfig:
    """FastAPI configuration settings."""
    host: str = "0.0.0.0"
    port: int = 8000
    debug: bool = False
    title: str = "NSE Options Data API"
    description: str = "API for NSE historical options data"
    version: str = "1.0.0"
    docs_url: str = "/docs"
    redoc_url: str = "/redoc"
    cors_origins: List[str] = field(default_factory=lambda: ["*"])
    rate_limit_enabled: bool = True
    rate_limit_requests: int = 100
    rate_limit_window: int = 60  # seconds
    
    @classmethod
    def from_dict(cls, data: dict) -> 'APIConfig':
        if 'cors_origins' not in data:
            data['cors_origins'] = ["*"]
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class MonitoringConfig:
    """Monitoring and metrics configuration."""
    enabled: bool = False
    metrics_port: int = 9090
    health_check_interval: int = 60
    alert_webhook_url: Optional[str] = None
    prometheus_enabled: bool = False
    jaeger_enabled: bool = False
    jaeger_agent_host: str = "localhost"
    jaeger_agent_port: int = 6831
    
    @classmethod
    def from_dict(cls, data: dict) -> 'MonitoringConfig':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


@dataclass
class KiteConfig:
    """Zerodha Kite API configuration."""
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    access_token: Optional[str] = None
    request_timeout: float = 7.0
    pool_size: int = 10
    debug: bool = False
    
    @classmethod
    def from_dict(cls, data: dict) -> 'KiteConfig':
        return cls(**{k: v for k, v in data.items() if k in cls.__annotations__})


class Settings:
    """Main settings class that loads configuration from files and environment."""
    
    def __init__(self, config_path: Optional[str] = None, profile: str = "default"):
        self.profile = profile
        self.config_path = config_path or self._find_config_file()
        
        # Load configuration
        self._config_data = self._load_config()
        
        # Initialize configuration sections
        self.database = DatabaseConfig.from_dict(
            self._get_section("database", {})
        )
        self.download = DownloadConfig.from_dict(
            self._get_section("download", {})
        )
        self.nse = NSEConfig.from_dict(
            self._get_section("nse", {})
        )
        self.logging = LoggingConfig.from_dict(
            self._get_section("logging", {})
        )
        self.api = APIConfig.from_dict(
            self._get_section("api", {})
        )
        self.monitoring = MonitoringConfig.from_dict(
            self._get_section("monitoring", {})
        )
        self.kite = KiteConfig.from_dict(
            self._get_section("kite", {})
        )
        
        # Apply environment variable overrides
        self._apply_env_overrides()
    
    def _find_config_file(self) -> str:
        """Find configuration file in standard locations."""
        possible_paths = [
            "config/config.yaml",
            "config.yaml", 
            "config/config.yml",
            "config.yml",
            str(Path.home() / ".nse_data" / "config.yaml"),
            "/etc/nse_data/config.yaml"
        ]
        
        for path in possible_paths:
            if Path(path).exists():
                return path
        
        # Return default path even if it doesn't exist
        return "config/config.yaml"
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from YAML file."""
        if not Path(self.config_path).exists():
            return {}
        
        try:
            with open(self.config_path, 'r') as f:
                config = yaml.safe_load(f) or {}
            
            # Support profile-based configuration
            if self.profile != "default" and self.profile in config:
                # Merge profile-specific config with default
                default_config = config.get("default", {})
                profile_config = config.get(self.profile, {})
                
                merged_config = default_config.copy()
                merged_config.update(profile_config)
                return merged_config
            
            return config.get("default", config)
            
        except Exception as e:
            print(f"Warning: Could not load config from {self.config_path}: {e}")
            return {}
    
    def _get_section(self, section_name: str, default: Dict[str, Any]) -> Dict[str, Any]:
        """Get configuration section with defaults."""
        return self._config_data.get(section_name, default)
    
    def _apply_env_overrides(self):
        """Apply environment variable overrides."""
        # Database overrides
        if db_path := os.getenv("NSE_DB_PATH"):
            self.database.path = db_path
            
        if stocks_db_path := os.getenv("NSE_STOCKS_DB_PATH"):
            self.database.stocks_path = stocks_db_path
        
        # Download overrides
        if max_concurrent := os.getenv("NSE_MAX_CONCURRENT"):
            self.download.max_concurrent = int(max_concurrent)
        
        if rate_limit := os.getenv("NSE_RATE_LIMIT"):
            self.download.rate_limit = float(rate_limit)
        
        if timeout := os.getenv("NSE_TIMEOUT"):
            self.download.timeout = float(timeout)
        
        if user_agent := os.getenv("NSE_USER_AGENT"):
            self.download.user_agent = user_agent
        
        # Logging overrides
        if log_level := os.getenv("NSE_LOG_LEVEL"):
            self.logging.level = log_level.upper()
        
        if log_file := os.getenv("NSE_LOG_FILE"):
            self.logging.file_path = log_file
        
        # Kite credentials (2026-09-22): the environment outranks the file, so config/config.yaml
        # can stay UNTRACKED — a key pair once lived in this repository's history (rotated since)
        # and the repository is public.
        if kite_key := os.getenv("NSE_KITE_API_KEY"):
            self.kite.api_key = kite_key
        if kite_secret := os.getenv("NSE_KITE_API_SECRET"):
            self.kite.api_secret = kite_secret

        # API overrides
        if api_host := os.getenv("NSE_API_HOST"):
            self.api.host = api_host
        
        if api_port := os.getenv("NSE_API_PORT"):
            self.api.port = int(api_port)
        
        if api_debug := os.getenv("NSE_API_DEBUG"):
            self.api.debug = api_debug.lower() in ("true", "1", "yes")
        
        # Monitoring overrides
        if monitoring_enabled := os.getenv("NSE_MONITORING_ENABLED"):
            self.monitoring.enabled = monitoring_enabled.lower() in ("true", "1", "yes")
        
        if webhook_url := os.getenv("NSE_ALERT_WEBHOOK_URL"):
            self.monitoring.alert_webhook_url = webhook_url

        # Kite overrides
        if kite_api_key := os.getenv("KITE_API_KEY"):
            self.kite.api_key = kite_api_key
        
        if kite_api_secret := os.getenv("KITE_API_SECRET"):
            self.kite.api_secret = kite_api_secret
            
        if kite_access_token := os.getenv("KITE_ACCESS_TOKEN"):
            self.kite.access_token = kite_access_token
    
    def get_database_url(self) -> str:
        """Get complete database URL/path."""
        return self.database.path
    
    def get_log_config(self) -> Dict[str, Any]:
        """Get logging configuration for Python logging."""
        config = {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": self.logging.format,
                    "datefmt": self.logging.date_format
                }
            },
            "handlers": {},
            "loggers": {
                "": {  # root logger
                    "level": self.logging.level,
                    "handlers": []
                }
            }
        }
        
        # Add console handler
        if self.logging.console_enabled:
            config["handlers"]["console"] = {
                "class": "logging.StreamHandler",
                "level": self.logging.level,
                "formatter": "standard",
                "stream": "ext://sys.stdout"
            }
            config["loggers"][""]["handlers"].append("console")
        
        # Add file handler
        if self.logging.file_enabled:
            # Ensure log directory exists
            Path(self.logging.file_path).parent.mkdir(parents=True, exist_ok=True)
            
            config["handlers"]["file"] = {
                "class": "logging.handlers.RotatingFileHandler",
                "level": self.logging.level,
                "formatter": "standard",
                "filename": self.logging.file_path,
                "maxBytes": self._parse_size(self.logging.file_max_size),
                "backupCount": self.logging.file_backup_count
            }
            config["loggers"][""]["handlers"].append("file")
        
        return config
    
    def _parse_size(self, size_str: str) -> int:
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
    
    def save_config(self, path: Optional[str] = None):
        """Save current configuration to file."""
        save_path = path or self.config_path
        
        config_dict = {
            "database": {
                "path": self.database.path,
                "backup_enabled": self.database.backup_enabled,
                "backup_interval_hours": self.database.backup_interval_hours,
                "max_backups": self.database.max_backups,
                "connection_timeout": self.database.connection_timeout
            },
            "download": {
                "max_concurrent": self.download.max_concurrent,
                "rate_limit": self.download.rate_limit,
                "timeout": self.download.timeout,
                "retry_attempts": self.download.retry_attempts,
                "retry_delay": self.download.retry_delay,
                "retry_exponential_base": self.download.retry_exponential_base,
                "retry_max_delay": self.download.retry_max_delay,
                "circuit_breaker_threshold": self.download.circuit_breaker_threshold,
                "circuit_breaker_timeout": self.download.circuit_breaker_timeout,
                "user_agent": self.download.user_agent
            },
            "nse": {
                "old_base_url": self.nse.old_base_url,
                "old_data_format": self.nse.old_data_format,
                "udiff_base_url": self.nse.udiff_base_url,
                "udiff_data_format": self.nse.udiff_data_format,
                "udiff_cutoff_date": self.nse.udiff_cutoff_date,
                "udiff_alternative_urls": self.nse.udiff_alternative_urls,
                "supported_instruments": self.nse.supported_instruments,
                "max_history_years": self.nse.max_history_years,
                "trading_hours_start": self.nse.trading_hours_start,
                "trading_hours_end": self.nse.trading_hours_end,
                "enhanced_user_agent": self.nse.enhanced_user_agent
            },
            "logging": {
                "level": self.logging.level,
                "format": self.logging.format,
                "date_format": self.logging.date_format,
                "file_enabled": self.logging.file_enabled,
                "file_path": self.logging.file_path,
                "file_max_size": self.logging.file_max_size,
                "file_backup_count": self.logging.file_backup_count,
                "console_enabled": self.logging.console_enabled,
                "json_format": self.logging.json_format
            },
            "api": {
                "host": self.api.host,
                "port": self.api.port,
                "debug": self.api.debug,
                "title": self.api.title,
                "description": self.api.description,
                "version": self.api.version,
                "docs_url": self.api.docs_url,
                "redoc_url": self.api.redoc_url,
                "cors_origins": self.api.cors_origins,
                "rate_limit_enabled": self.api.rate_limit_enabled,
                "rate_limit_requests": self.api.rate_limit_requests,
                "rate_limit_window": self.api.rate_limit_window
            },
            "monitoring": {
                "enabled": self.monitoring.enabled,
                "metrics_port": self.monitoring.metrics_port,
                "health_check_interval": self.monitoring.health_check_interval,
                "alert_webhook_url": self.monitoring.alert_webhook_url,
                "prometheus_enabled": self.monitoring.prometheus_enabled,
                "jaeger_enabled": self.monitoring.jaeger_enabled,
                "jaeger_agent_host": self.monitoring.jaeger_agent_host,
                "jaeger_agent_port": self.monitoring.jaeger_agent_port
            },
            "kite": {
                "api_key": self.kite.api_key,
                "api_secret": self.kite.api_secret,
                "access_token": self.kite.access_token,
                "request_timeout": self.kite.request_timeout,
                "pool_size": self.kite.pool_size,
                "debug": self.kite.debug
            }
        }
        
        # Ensure directory exists
        Path(save_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(save_path, 'w') as f:
            yaml.dump(config_dict, f, default_flow_style=False, indent=2)


# Global settings instance
_settings: Optional[Settings] = None


def get_settings(config_path: Optional[str] = None, profile: str = "default") -> Settings:
    """Get global settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings(config_path, profile)
    return _settings


def reload_settings(config_path: Optional[str] = None, profile: str = "default") -> Settings:
    """Reload settings from configuration."""
    global _settings
    _settings = Settings(config_path, profile)
    return _settings