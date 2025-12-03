"""FastAPI endpoint definitions for NSE options data API."""

import asyncio
from datetime import date, datetime, timedelta
from typing import List, Optional, Dict, Any
from pathlib import Path
import logging

from fastapi import APIRouter, HTTPException, Depends, Query, BackgroundTasks
from fastapi.responses import FileResponse, StreamingResponse
import pandas as pd

from ..core.database import DatabaseManager
from ..core.coverage_manager import DataCoverageManager
from ..core.async_collector import AsyncNSECollector
from ..config.settings import get_settings
from .models import (
    OptionsChainRequest, OptionsChainResponse, OptionsHistoryRequest, OptionsHistoryResponse,
    CoverageReportRequest, CoverageReport, DownloadRequest, DownloadSession,
    SystemStatus, DataValidationResult, HealthCheck, ErrorResponse,
    PaginationParams, FilterParams, ExportRequest, SymbolInfo, DateRange
)

logger = logging.getLogger(__name__)

# Create router
router = APIRouter()

# Global instances (will be initialized in app startup)
db_manager: Optional[DatabaseManager] = None
coverage_manager: Optional[DataCoverageManager] = None


def get_db_manager() -> DatabaseManager:
    """Dependency to get database manager."""
    global db_manager
    if db_manager is None:
        settings = get_settings()
        db_manager = DatabaseManager(settings.get_database_url())
    return db_manager


def get_coverage_manager() -> DataCoverageManager:
    """Dependency to get coverage manager."""
    global coverage_manager
    if coverage_manager is None:
        coverage_manager = DataCoverageManager(get_db_manager())
    return coverage_manager


# Health check endpoint
@router.get("/health", response_model=HealthCheck)
async def health_check(db: DatabaseManager = Depends(get_db_manager)):
    """Health check endpoint."""
    start_time = datetime.now()
    
    try:
        # Test database connectivity
        conn = db.get_connection()
        conn.execute("SELECT 1").fetchone()
        conn.close()
        database_accessible = True
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        database_accessible = False
    
    return HealthCheck(
        timestamp=datetime.now(),
        database_accessible=database_accessible,
        uptime_seconds=(datetime.now() - start_time).total_seconds()
    )


# System status endpoint
@router.get("/status", response_model=SystemStatus)
async def get_system_status(db: DatabaseManager = Depends(get_db_manager)):
    """Get comprehensive system status."""
    settings = get_settings()
    
    conn = db.get_connection()
    try:
        # Database info
        db_path = settings.get_database_url()
        db_size = 0
        if db_path != ":memory:" and Path(db_path).exists():
            db_size = Path(db_path).stat().st_size / (1024 * 1024)  # MB
        
        # Record counts
        result = conn.execute("SELECT COUNT(*) FROM options_data").fetchone()
        total_records = result[0] if result else 0
        
        # Symbol count
        result = conn.execute("SELECT COUNT(DISTINCT symbol) FROM options_data").fetchone()
        symbol_count = result[0] if result else 0
        
        # Date range
        result = conn.execute("SELECT MIN(trade_date), MAX(trade_date) FROM options_data").fetchone()
        date_range = None
        if result and result[0]:
            date_range = DateRange(start_date=result[0], end_date=result[1])
        
        # Recent activity
        yesterday = date.today() - timedelta(days=1)
        result = conn.execute(
            "SELECT COUNT(DISTINCT symbol) FROM options_data WHERE trade_date = ?",
            [yesterday]
        ).fetchone()
        recent_symbols = result[0] if result else 0
        
        # Download sessions
        result = conn.execute(
            "SELECT status, COUNT(*) FROM download_status GROUP BY status"
        ).fetchall()
        download_sessions = {status: count for status, count in result}
        
        # Top symbols
        result = conn.execute('''
            SELECT symbol, MIN(trade_date) as earliest, MAX(trade_date) as latest, COUNT(*) as records
            FROM options_data
            GROUP BY symbol
            ORDER BY records DESC
            LIMIT 10
        ''').fetchall()
        
        top_symbols = [
            SymbolInfo(
                symbol=row[0],
                earliest_date=row[1],
                latest_date=row[2],
                total_records=row[3]
            )
            for row in result
        ]
        
        return SystemStatus(
            database_path=db_path,
            database_size_mb=db_size,
            total_records=total_records,
            unique_symbols=symbol_count,
            date_range=date_range,
            recent_data_symbols=recent_symbols,
            download_sessions=download_sessions,
            top_symbols=top_symbols
        )
    
    finally:
        conn.close()


# Symbols endpoint
@router.get("/symbols", response_model=List[str])
async def get_symbols(db: DatabaseManager = Depends(get_db_manager)):
    """Get list of available symbols."""
    return db.get_symbols_with_data()


# Symbol info endpoint
@router.get("/symbols/{symbol}", response_model=SymbolInfo)
async def get_symbol_info(symbol: str, db: DatabaseManager = Depends(get_db_manager)):
    """Get detailed information about a specific symbol."""
    symbol = symbol.upper()
    
    conn = db.get_connection()
    try:
        # Check if symbol exists
        result = conn.execute(
            "SELECT COUNT(*) FROM options_data WHERE symbol = ?", [symbol]
        ).fetchone()
        
        if not result or result[0] == 0:
            raise HTTPException(status_code=404, detail=f"Symbol {symbol} not found")
        
        # Get symbol stats
        result = conn.execute('''
            SELECT 
                COUNT(*) as total_records,
                MIN(trade_date) as earliest_date,
                MAX(trade_date) as latest_date,
                MAX(updated_at) as last_updated
            FROM options_data 
            WHERE symbol = ?
        ''', [symbol]).fetchone()
        
        return SymbolInfo(
            symbol=symbol,
            total_records=result[0],
            earliest_date=result[1],
            latest_date=result[2],
            last_updated=result[3]
        )
    
    finally:
        conn.close()


# Options chain endpoint
@router.post("/options-chain", response_model=OptionsChainResponse)
async def get_options_chain(
    request: OptionsChainRequest,
    pagination: PaginationParams = Depends(),
    db: DatabaseManager = Depends(get_db_manager)
):
    """Get options chain data for a symbol and date."""
    conn = db.get_connection()
    try:
        # Build query
        where_conditions = ["symbol = ?", "trade_date = ?"]
        params = [request.symbol, request.trade_date]
        
        if request.expiry_date:
            where_conditions.append("expiry_date = ?")
            params.append(request.expiry_date)
        
        if request.option_type:
            where_conditions.append("option_type = ?")
            params.append(request.option_type.value)
        
        if request.min_strike:
            where_conditions.append("strike_price >= ?")
            params.append(request.min_strike)
        
        if request.max_strike:
            where_conditions.append("strike_price <= ?")
            params.append(request.max_strike)
        
        where_clause = " AND ".join(where_conditions)
        
        # Get total count
        count_query = f"SELECT COUNT(*) FROM options_data WHERE {where_clause}"
        result = conn.execute(count_query, params).fetchone()
        total_records = result[0] if result else 0
        
        # Get data with pagination
        data_query = f'''
            SELECT * FROM options_data 
            WHERE {where_clause}
            ORDER BY expiry_date, strike_price, option_type
            LIMIT ? OFFSET ?
        '''
        params.extend([pagination.limit, pagination.offset])
        
        df = conn.execute(data_query, params).df()
        
        # Convert to response format
        data = df.to_dict('records') if not df.empty else []
        
        return OptionsChainResponse(
            symbol=request.symbol,
            trade_date=request.trade_date,
            total_records=total_records,
            data=data
        )
    
    finally:
        conn.close()


# Options history endpoint
@router.post("/options-history", response_model=OptionsHistoryResponse)
async def get_options_history(
    request: OptionsHistoryRequest,
    db: DatabaseManager = Depends(get_db_manager)
):
    """Get price history for a specific option contract."""
    conn = db.get_connection()
    try:
        # Build query
        where_conditions = [
            "symbol = ?", "strike_price = ?", 
            "expiry_date = ?", "option_type = ?"
        ]
        params = [
            request.symbol, request.strike_price,
            request.expiry_date, request.option_type.value
        ]
        
        if request.start_date:
            where_conditions.append("trade_date >= ?")
            params.append(request.start_date)
        
        if request.end_date:
            where_conditions.append("trade_date <= ?")
            params.append(request.end_date)
        
        where_clause = " AND ".join(where_conditions)
        
        query = f'''
            SELECT trade_date, open, high, low, close, contracts, open_interest
            FROM options_data 
            WHERE {where_clause}
            ORDER BY trade_date
        '''
        
        df = conn.execute(query, params).df()
        
        if df.empty:
            raise HTTPException(
                status_code=404, 
                detail="No data found for the specified option contract"
            )
        
        data = df.to_dict('records')
        
        return OptionsHistoryResponse(
            symbol=request.symbol,
            strike_price=request.strike_price,
            expiry_date=request.expiry_date,
            option_type=request.option_type,
            total_records=len(data),
            data=data
        )
    
    finally:
        conn.close()


# Coverage report endpoint
@router.post("/coverage", response_model=CoverageReport)
async def get_coverage_report(
    request: CoverageReportRequest,
    coverage: DataCoverageManager = Depends(get_coverage_manager)
):
    """Get data coverage report for a symbol."""
    try:
        report = coverage.get_coverage_report(
            request.symbol, request.start_date, request.end_date
        )
        
        # Convert internal model to API model
        return CoverageReport(
            symbol=report.symbol,
            earliest_date=report.earliest_date,
            latest_date=report.latest_date,
            total_records=report.total_records,
            coverage_ranges=[
                DateRange(start_date=r.start_date, end_date=r.end_date)
                for r in report.coverage_ranges
            ],
            gaps=[
                {
                    "symbol": gap.symbol,
                    "start_date": gap.start_date,
                    "end_date": gap.end_date,
                    "gap_type": gap.gap_type,
                    "priority": gap.priority,
                    "estimated_records": gap.estimated_records,
                    "days_count": gap.days_count,
                    "weekdays_count": gap.weekdays_count
                }
                for gap in report.gaps
            ],
            coverage_percentage=report.coverage_percentage,
            last_updated=report.last_updated,
            has_data=report.has_data,
            has_gaps=report.has_gaps,
            continuous_coverage_days=report.continuous_coverage_days
        )
    
    except Exception as e:
        logger.error(f"Coverage report error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Download initiation endpoint
@router.post("/download/start", response_model=Dict[str, str])
async def start_download(
    request: DownloadRequest,
    background_tasks: BackgroundTasks,
    db: DatabaseManager = Depends(get_db_manager)
):
    """Start a background download task."""
    try:
        # Create download sessions for each symbol
        download_ids = []
        
        for symbol in request.symbols:
            download_id = db.create_download_session(
                symbol, request.start_date, request.end_date
            )
            download_ids.append(download_id)
        
        # Start background download task
        async def background_download():
            settings = get_settings()
            async with AsyncNSECollector(
                db,
                max_concurrent=settings.download.max_concurrent,
                rate_limit=settings.download.rate_limit
            ) as collector:
                
                if request.smart_mode:
                    await collector.smart_incremental_download(
                        request.symbols, request.start_date, request.end_date
                    )
                else:
                    await collector.download_date_range(
                        request.start_date, request.end_date, request.symbols
                    )
        
        background_tasks.add_task(background_download)
        
        return {
            "message": "Download started",
            "download_ids": download_ids,
            "symbols": request.symbols
        }
    
    except Exception as e:
        logger.error(f"Download start error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Download status endpoint
@router.get("/download/status", response_model=List[DownloadSession])
async def get_download_status(
    symbol: Optional[str] = Query(None, description="Filter by symbol"),
    status: Optional[str] = Query(None, description="Filter by status"),
    db: DatabaseManager = Depends(get_db_manager)
):
    """Get download session status."""
    conn = db.get_connection()
    try:
        # Build query
        where_conditions = []
        params = []
        
        if symbol:
            where_conditions.append("symbol = ?")
            params.append(symbol.upper())
        
        if status:
            where_conditions.append("status = ?")
            params.append(status)
        
        where_clause = ""
        if where_conditions:
            where_clause = "WHERE " + " AND ".join(where_conditions)
        
        query = f'''
            SELECT * FROM download_status 
            {where_clause}
            ORDER BY created_at DESC
            LIMIT 100
        '''
        
        df = conn.execute(query, params).df()
        
        if df.empty:
            return []
        
        return [DownloadSession(**row) for row in df.to_dict('records')]
    
    finally:
        conn.close()


# Data validation endpoint
@router.post("/validate", response_model=List[DataValidationResult])
async def validate_data(
    symbols: List[str],
    trade_date: date,
    db: DatabaseManager = Depends(get_db_manager)
):
    """Validate data quality for specified symbols and date."""
    results = []
    
    conn = db.get_connection()
    try:
        for symbol in symbols:
            symbol = symbol.upper()
            
            # Get record count
            result = conn.execute(
                "SELECT COUNT(*) FROM options_data WHERE symbol = ? AND trade_date = ?",
                [symbol, trade_date]
            ).fetchone()
            
            record_count = result[0] if result else 0
            
            if record_count == 0:
                results.append(DataValidationResult(
                    symbol=symbol,
                    trade_date=trade_date,
                    record_count=0,
                    status="invalid",
                    issues=["No records found"]
                ))
                continue
            
            # Check for data quality issues
            issues = []
            
            # Check for negative values
            result = conn.execute('''
                SELECT COUNT(*) FROM options_data 
                WHERE symbol = ? AND trade_date = ? 
                AND (strike_price <= 0 OR contracts < 0 OR open_interest < 0)
            ''', [symbol, trade_date]).fetchone()
            
            if result[0] > 0:
                issues.append(f"{result[0]} records with invalid values")
            
            # Check for missing prices
            result = conn.execute('''
                SELECT COUNT(*) FROM options_data 
                WHERE symbol = ? AND trade_date = ? 
                AND (close IS NULL OR ltp IS NULL)
            ''', [symbol, trade_date]).fetchone()
            
            if result[0] > 0:
                issues.append(f"{result[0]} records with missing prices")
            
            # Determine status
            if not issues:
                status = "valid"
            elif len(issues) <= 2:
                status = "warning"
            else:
                status = "invalid"
            
            results.append(DataValidationResult(
                symbol=symbol,
                trade_date=trade_date,
                record_count=record_count,
                status=status,
                issues=issues
            ))
    
    finally:
        conn.close()
    
    return results


# Export endpoint
@router.post("/export")
async def export_data(
    request: ExportRequest,
    db: DatabaseManager = Depends(get_db_manager)
):
    """Export data in various formats."""
    conn = db.get_connection()
    try:
        # Query data
        df = conn.execute('''
            SELECT * FROM options_data 
            WHERE symbol = ? AND trade_date BETWEEN ? AND ?
            ORDER BY trade_date, expiry_date, strike_price, option_type
        ''', [request.symbol, request.start_date, request.end_date]).df()
        
        if df.empty:
            raise HTTPException(
                status_code=404, 
                detail="No data found for the specified criteria"
            )
        
        # Generate filename
        filename = f"{request.symbol}_{request.start_date}_{request.end_date}.{request.format}"
        
        if request.format == "csv":
            # Create CSV response
            csv_data = df.to_csv(index=False)
            
            return StreamingResponse(
                iter([csv_data]),
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename={filename}"}
            )
        
        elif request.format == "parquet":
            # Create Parquet file
            import tempfile
            import os
            
            with tempfile.NamedTemporaryFile(suffix='.parquet', delete=False) as temp_file:
                df.to_parquet(temp_file.name, index=False)
                
                return FileResponse(
                    temp_file.name,
                    media_type="application/octet-stream",
                    filename=filename,
                    background=BackgroundTasks().add_task(os.unlink, temp_file.name)
                )
        
        elif request.format == "json":
            # Create JSON response
            json_data = df.to_json(orient='records', date_format='iso')
            
            return StreamingResponse(
                iter([json_data]),
                media_type="application/json",
                headers={"Content-Disposition": f"attachment; filename={filename}"}
            )
        
        else:
            raise HTTPException(status_code=400, detail="Unsupported format")
    
    finally:
        conn.close()


# Analytics endpoints
@router.get("/analytics/daily-summary")
async def get_daily_summary(
    symbol: str = Query(..., description="Symbol"),
    start_date: date = Query(..., description="Start date"),
    end_date: date = Query(..., description="End date"),
    db: DatabaseManager = Depends(get_db_manager)
):
    """Get daily summary analytics."""
    conn = db.get_connection()
    try:
        df = conn.execute('''
            SELECT 
                trade_date,
                COUNT(*) as total_contracts,
                COUNT(DISTINCT expiry_date) as expiry_count,
                COUNT(DISTINCT strike_price) as strike_count,
                SUM(contracts) as total_volume,
                SUM(value_in_lakh) as total_value,
                SUM(open_interest) as total_oi
            FROM options_data
            WHERE symbol = ? AND trade_date BETWEEN ? AND ?
            GROUP BY trade_date
            ORDER BY trade_date
        ''', [symbol.upper(), start_date, end_date]).df()
        
        return df.to_dict('records')
    
    finally:
        conn.close()


@router.get("/analytics/strike-analysis")
async def get_strike_analysis(
    symbol: str = Query(..., description="Symbol"),
    trade_date: date = Query(..., description="Trade date"),
    expiry_date: Optional[date] = Query(None, description="Expiry date"),
    db: DatabaseManager = Depends(get_db_manager)
):
    """Get strike price analysis."""
    conn = db.get_connection()
    try:
        where_conditions = ["symbol = ?", "trade_date = ?"]
        params = [symbol.upper(), trade_date]
        
        if expiry_date:
            where_conditions.append("expiry_date = ?")
            params.append(expiry_date)
        
        where_clause = " AND ".join(where_conditions)
        
        df = conn.execute(f'''
            SELECT 
                strike_price,
                option_type,
                SUM(contracts) as total_volume,
                SUM(open_interest) as total_oi,
                AVG(close) as avg_price,
                COUNT(*) as contract_count
            FROM options_data
            WHERE {where_clause}
            GROUP BY strike_price, option_type
            ORDER BY strike_price, option_type
        ''', params).df()
        
        return df.to_dict('records')
    
    finally:
        conn.close()


# Kite endpoints
from ..kite_data_collector import KiteDataCollector
from pydantic import BaseModel

class KiteLoginRequest(BaseModel):
    request_token: str
    api_secret: Optional[str] = None

@router.post("/kite/login")
async def kite_login(request: KiteLoginRequest):
    """Login to Kite and cache access token."""
    try:
        collector = KiteDataCollector()
        access_token = collector.authenticate(request.request_token, api_secret=request.api_secret)
        return {"status": "success", "access_token": access_token}
    except Exception as e:
        logger.error(f"Kite login error: {e}")
        raise HTTPException(status_code=400, detail=str(e))