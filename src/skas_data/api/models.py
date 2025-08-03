"""Pydantic models for API request/response serialization."""

from datetime import date, datetime
from typing import List, Optional, Dict, Any, Union
from pydantic import BaseModel, Field, validator
from enum import Enum


class OptionType(str, Enum):
    """Option type enumeration."""
    CALL = "CE"
    PUT = "PE"


class InstrumentType(str, Enum):
    """Instrument type enumeration."""
    OPTIDX = "OPTIDX"  # Option Index
    OPTSTK = "OPTSTK"  # Option Stock


class ValidationStatus(str, Enum):
    """Data validation status."""
    VALID = "valid"
    INVALID = "invalid"
    WARNING = "warning"


class DownloadStatus(str, Enum):
    """Download session status."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"


class GapType(str, Enum):
    """Data gap type."""
    MISSING_HISTORICAL = "missing_historical"
    MISSING_RECENT = "missing_recent"
    INTERNAL_GAP = "internal_gap"


class OptionsDataRecord(BaseModel):
    """Individual options data record."""
    trade_date: date
    symbol: str
    expiry_date: date
    strike_price: float
    option_type: OptionType
    open: Optional[float] = None
    high: Optional[float] = None
    low: Optional[float] = None
    close: Optional[float] = None
    ltp: Optional[float] = None
    settle_price: Optional[float] = None
    contracts: Optional[int] = None
    value_in_lakh: Optional[float] = None
    open_interest: Optional[int] = None
    change_in_oi: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        json_encoders = {
            date: lambda v: v.isoformat(),
            datetime: lambda v: v.isoformat()
        }


class OptionsChainRequest(BaseModel):
    """Request model for options chain data."""
    symbol: str = Field(..., description="Symbol to get options chain for")
    trade_date: date = Field(..., description="Trading date")
    expiry_date: Optional[date] = Field(None, description="Specific expiry date filter")
    option_type: Optional[OptionType] = Field(None, description="Option type filter")
    min_strike: Optional[float] = Field(None, description="Minimum strike price")
    max_strike: Optional[float] = Field(None, description="Maximum strike price")

    @validator('symbol')
    def symbol_must_be_uppercase(cls, v):
        return v.upper()


class OptionsHistoryRequest(BaseModel):
    """Request model for options price history."""
    symbol: str = Field(..., description="Symbol")
    strike_price: float = Field(..., description="Strike price")
    expiry_date: date = Field(..., description="Expiry date")
    option_type: OptionType = Field(..., description="Option type")
    start_date: Optional[date] = Field(None, description="Start date for history")
    end_date: Optional[date] = Field(None, description="End date for history")

    @validator('symbol')
    def symbol_must_be_uppercase(cls, v):
        return v.upper()


class DateRangeRequest(BaseModel):
    """Request model for date range queries."""
    start_date: date = Field(..., description="Start date")
    end_date: date = Field(..., description="End date")

    @validator('end_date')
    def end_date_must_be_after_start_date(cls, v, values):
        if 'start_date' in values and v < values['start_date']:
            raise ValueError('end_date must be after start_date')
        return v


class CoverageReportRequest(BaseModel):
    """Request model for coverage report."""
    symbol: str = Field(..., description="Symbol to get coverage report for")
    start_date: Optional[date] = Field(None, description="Start date for coverage analysis")
    end_date: Optional[date] = Field(None, description="End date for coverage analysis")

    @validator('symbol')
    def symbol_must_be_uppercase(cls, v):
        return v.upper()


class DownloadRequest(BaseModel):
    """Request model for initiating downloads."""
    symbols: List[str] = Field(..., description="List of symbols to download")
    start_date: date = Field(..., description="Start date for download")
    end_date: date = Field(..., description="End date for download")
    smart_mode: bool = Field(False, description="Use smart incremental download")

    @validator('symbols')
    def symbols_must_be_uppercase(cls, v):
        return [s.upper() for s in v]


class DateRange(BaseModel):
    """Date range model."""
    start_date: date
    end_date: date


class CoverageGap(BaseModel):
    """Data coverage gap model."""
    symbol: str
    start_date: date
    end_date: date
    gap_type: GapType
    priority: int
    estimated_records: int = 0
    days_count: int
    weekdays_count: int


class CoverageReport(BaseModel):
    """Coverage report response model."""
    symbol: str
    earliest_date: Optional[date] = None
    latest_date: Optional[date] = None
    total_records: int
    coverage_ranges: List[DateRange]
    gaps: List[CoverageGap]
    coverage_percentage: float
    last_updated: datetime
    has_data: bool
    has_gaps: bool
    continuous_coverage_days: int


class DownloadSession(BaseModel):
    """Download session model."""
    download_id: str
    symbol: str
    start_date: date
    end_date: date
    status: DownloadStatus
    progress_percent: float
    current_date: Optional[date] = None
    total_dates: int
    completed_dates: int
    failed_dates: int
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None


class OptionsChainResponse(BaseModel):
    """Response model for options chain data."""
    symbol: str
    trade_date: date
    total_records: int
    data: List[OptionsDataRecord]


class OptionsHistoryResponse(BaseModel):
    """Response model for options history data."""
    symbol: str
    strike_price: float
    expiry_date: date
    option_type: OptionType
    total_records: int
    data: List[Dict[str, Any]]  # Simplified OHLC data


class SymbolInfo(BaseModel):
    """Symbol information model."""
    symbol: str
    total_records: int
    earliest_date: Optional[date] = None
    latest_date: Optional[date] = None
    last_updated: Optional[datetime] = None


class SystemStatus(BaseModel):
    """System status response model."""
    database_path: str
    database_size_mb: float
    total_records: int
    unique_symbols: int
    date_range: Optional[DateRange] = None
    recent_data_symbols: int
    download_sessions: Dict[str, int]
    top_symbols: List[SymbolInfo]


class DataValidationResult(BaseModel):
    """Data validation result model."""
    symbol: str
    trade_date: date
    record_count: int
    status: ValidationStatus
    issues: List[str]


class DownloadProgress(BaseModel):
    """Download progress model."""
    download_id: str
    symbol: str
    progress_percent: float
    current_item: str
    completed_items: int
    failed_items: int
    skipped_items: int
    total_items: int
    eta_seconds: Optional[float] = None
    items_per_second: float


class HealthCheck(BaseModel):
    """Health check response model."""
    status: str = "healthy"
    timestamp: datetime
    database_accessible: bool
    version: str = "1.0.0"
    uptime_seconds: float


class ErrorResponse(BaseModel):
    """Error response model."""
    error: str
    detail: Optional[str] = None
    timestamp: datetime


class PaginationParams(BaseModel):
    """Pagination parameters."""
    limit: int = Field(100, ge=1, le=10000, description="Number of records to return")
    offset: int = Field(0, ge=0, description="Number of records to skip")


class SortParams(BaseModel):
    """Sorting parameters."""
    sort_by: str = Field("trade_date", description="Field to sort by")
    sort_order: str = Field("asc", regex="^(asc|desc)$", description="Sort order")


class FilterParams(BaseModel):
    """Filtering parameters for options data."""
    symbols: Optional[List[str]] = Field(None, description="List of symbols to filter")
    start_date: Optional[date] = Field(None, description="Start date filter")
    end_date: Optional[date] = Field(None, description="End date filter")
    min_strike: Optional[float] = Field(None, description="Minimum strike price")
    max_strike: Optional[float] = Field(None, description="Maximum strike price")
    option_types: Optional[List[OptionType]] = Field(None, description="Option types to include")
    min_volume: Optional[int] = Field(None, description="Minimum volume filter")
    min_oi: Optional[int] = Field(None, description="Minimum open interest filter")

    @validator('symbols')
    def symbols_must_be_uppercase(cls, v):
        return [s.upper() for s in v] if v else v


class AggregationParams(BaseModel):
    """Aggregation parameters."""
    group_by: List[str] = Field(..., description="Fields to group by")
    aggregations: Dict[str, str] = Field(..., description="Aggregation functions")


class ExportRequest(BaseModel):
    """Export request model."""
    symbol: str = Field(..., description="Symbol to export")
    start_date: date = Field(..., description="Start date")
    end_date: date = Field(..., description="End date")
    format: str = Field("csv", regex="^(csv|parquet|json)$", description="Export format")
    include_metadata: bool = Field(False, description="Include metadata in export")

    @validator('symbol')
    def symbol_must_be_uppercase(cls, v):
        return v.upper()


class BulkOperationRequest(BaseModel):
    """Bulk operation request model."""
    operation: str = Field(..., description="Operation type")
    symbols: List[str] = Field(..., description="List of symbols")
    parameters: Dict[str, Any] = Field({}, description="Operation parameters")

    @validator('symbols')
    def symbols_must_be_uppercase(cls, v):
        return [s.upper() for s in v]


class BulkOperationResponse(BaseModel):
    """Bulk operation response model."""
    operation_id: str
    status: str
    total_items: int
    completed_items: int
    failed_items: int
    results: List[Dict[str, Any]]
    errors: List[str]