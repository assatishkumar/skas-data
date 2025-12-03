"""CLI command implementations for NSE options data management."""

import asyncio
import click
import logging
from datetime import datetime, date, timedelta
from typing import List, Optional
from pathlib import Path

from ..core.database import DatabaseManager
from ..core.coverage_manager import DataCoverageManager
from ..core.async_collector import AsyncNSECollector
from ..utils.date_utils import parse_date_string, get_trading_days_between
from .progress import (DownloadProgressTracker, format_coverage_report, print_table,
                      format_analysis_report, print_analysis_summary, print_analysis_table, 
                      prompt_download_confirmation)

logger = logging.getLogger(__name__)


class CLIContext:
    """Shared context for CLI commands."""
    
    def __init__(self, db_path: str = "data/nse_options.db", 
                 max_concurrent: int = 5, rate_limit: float = 1.0):
        self.db_path = db_path
        self.max_concurrent = max_concurrent
        self.rate_limit = rate_limit
        self.db_manager: Optional[DatabaseManager] = None
        self.coverage_manager: Optional[DataCoverageManager] = None
    
    def get_db_manager(self) -> DatabaseManager:
        """Get database manager instance."""
        if not self.db_manager:
            self.db_manager = DatabaseManager(self.db_path)
        return self.db_manager
    
    def get_coverage_manager(self) -> DataCoverageManager:
        """Get coverage manager instance."""
        if not self.coverage_manager:
            self.coverage_manager = DataCoverageManager(self.get_db_manager())
        return self.coverage_manager


# Global CLI context
cli_context = CLIContext()


@click.group(name="options")
@click.option('--db-path', default="data/nse_options.db", 
              help='Path to DuckDB database file')
@click.option('--max-concurrent', default=5, 
              help='Maximum concurrent downloads')
@click.option('--rate-limit', default=1.0, type=float,
              help='Rate limit (requests per second)')
@click.option('--verbose', '-v', is_flag=True, 
              help='Enable verbose logging')
def options_cli(db_path: str, max_concurrent: int, rate_limit: float, verbose: bool):
    """NSE Options Data Management CLI."""
    # Setup logging
    log_level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    
    # Update context
    cli_context.db_path = db_path
    cli_context.max_concurrent = max_concurrent
    cli_context.rate_limit = rate_limit
    
    # Ensure database is initialized
    cli_context.get_db_manager()


@options_cli.command()
@click.option('--symbols', required=True, 
              help='Comma-separated list of symbols (e.g., NIFTY,BANKNIFTY)')
@click.option('--start-date', required=True,
              help='Start date (YYYY-MM-DD format)')
@click.option('--end-date', 
              help='End date (YYYY-MM-DD, defaults to yesterday)')
@click.option('--resume', is_flag=True,
              help='Resume from last incomplete download')
@click.option('--analyze-only', is_flag=True,
              help='Only analyze the date range, do not download')
@click.option('--force', is_flag=True,
              help='Force download all dates, skip duplicate checking')
@click.option('--yes', is_flag=True,
              help='Auto-confirm download without prompting')
def download(symbols: str, start_date: str, end_date: str, resume: bool, 
           analyze_only: bool, force: bool, yes: bool):
    """Download historical options data for specified symbols and date range."""
    
    async def run_download():
        # Parse inputs
        symbol_list = [s.strip().upper() for s in symbols.split(',')]
        start_dt = parse_date_string(start_date)
        end_dt = parse_date_string(end_date) if end_date else date.today() - timedelta(days=1)
        
        if start_dt > end_dt:
            click.echo("❌ Start date cannot be after end date", err=True)
            return
        
        # Validate symbols
        if not symbol_list:
            click.echo("❌ No symbols provided", err=True)
            return
        
        click.echo(f"📅 Download range: {start_dt} to {end_dt}")
        click.echo(f"📊 Symbols: {', '.join(symbol_list)}")
        
        async with AsyncNSECollector(
            cli_context.get_db_manager(),
            max_concurrent=cli_context.max_concurrent,
            rate_limit=cli_context.rate_limit
        ) as collector:
            
            # Analyze date range first
            click.echo("🔍 Analyzing date range...")
            analysis = await collector.analyze_date_range(start_dt, end_dt, symbol_list)
            
            if analyze_only:
                # Just show analysis and exit
                click.echo(format_analysis_report(analysis))
                print_analysis_table(analysis)
                return
            
            # Check if we need to download anything
            if not force and analysis.days_missing_data == 0:
                print_analysis_summary(analysis)
                click.echo("✅ All requested data already exists!")
                return
            
            # Show analysis summary and prompt for confirmation unless auto-confirmed
            if not yes and not force:
                if not prompt_download_confirmation(analysis):
                    click.echo("❌ Download cancelled by user")
                    return
            else:
                # Show summary even when auto-confirming
                print_analysis_summary(analysis)
            
            # Setup progress tracking
            missing_days = len(analysis.missing_dates) if not force else len(get_trading_days_between(start_dt, end_dt))
            progress_tracker = DownloadProgressTracker()
            collector.set_progress_callback(progress_tracker.on_download_result)
            progress_tracker.start(missing_days)
            
            if resume:
                # Resume incomplete downloads first
                click.echo("🔄 Checking for incomplete downloads...")
                resume_stats = await collector.resume_failed_downloads()
                if resume_stats.total_dates > 0:
                    click.echo(f"✅ Resumed {resume_stats.completed_dates} dates")
            
            # Perform download with analysis
            skip_existing = not force
            stats = await collector.download_date_range(
                start_dt, end_dt, symbol_list, 
                skip_existing=skip_existing, analysis=analysis
            )
            
            progress_tracker.finish(stats)
            
            if stats.failed_dates > 0:
                click.echo(f"\n⚠️  {stats.failed_dates} dates failed to download")
                click.echo("Use 'resume' command to retry failed downloads")
    
    asyncio.run(run_download())


@options_cli.command()
@click.option('--symbols', required=True,
              help='Comma-separated list of symbols or "ALL"')
@click.option('--start-date',
              help='Start date for gap detection (defaults to 1 year ago)')
@click.option('--end-date',
              help='End date for gap detection (defaults to yesterday)')
def smart(symbols: str, start_date: str, end_date: str):
    """Smart incremental download - detects and fills gaps automatically."""
    
    async def run_smart_download():
        # Parse symbols
        if symbols.upper() == "ALL":
            db_manager = cli_context.get_db_manager()
            symbol_list = db_manager.get_symbols_with_data()
            if not symbol_list:
                click.echo("❌ No symbols found in database. Use 'download' command first.")
                return
        else:
            symbol_list = [s.strip().upper() for s in symbols.split(',')]
        
        # Parse dates
        end_dt = parse_date_string(end_date) if end_date else date.today() - timedelta(days=1)
        start_dt = parse_date_string(start_date) if start_date else end_dt - timedelta(days=365)
        
        click.echo(f"🧠 Smart download for: {', '.join(symbol_list)}")
        click.echo(f"📅 Gap detection range: {start_dt} to {end_dt}")
        
        # Check coverage and show gaps
        coverage_manager = cli_context.get_coverage_manager()
        total_gaps = 0
        
        for symbol in symbol_list:
            report = coverage_manager.get_coverage_report(symbol, start_dt, end_dt)
            if report.gaps:
                click.echo(f"\n📊 {symbol}: {len(report.gaps)} gaps found ({report.coverage_percentage:.1f}% coverage)")
                total_gaps += len(report.gaps)
        
        if total_gaps == 0:
            click.echo("✅ No gaps found - all data is up to date!")
            return
        
        click.echo(f"\n🔧 Total gaps to fill: {total_gaps}")
        
        # Confirm before proceeding
        if not click.confirm("Proceed with smart download?"):
            return
        
        # Setup progress tracking
        progress_tracker = DownloadProgressTracker()
        
        async with AsyncNSECollector(
            cli_context.get_db_manager(),
            max_concurrent=cli_context.max_concurrent,
            rate_limit=cli_context.rate_limit
        ) as collector:
            
            collector.set_progress_callback(progress_tracker.on_download_result)
            
            # Perform smart incremental download
            stats = await collector.smart_incremental_download(
                symbol_list, start_dt, end_dt
            )
            
            if stats.total_dates > 0:
                progress_tracker.finish(stats)
            else:
                click.echo("✅ No missing data found!")
    
    asyncio.run(run_smart_download())


@options_cli.command()
@click.option('--date',
              help='Specific date to update (defaults to yesterday)')
@click.option('--symbols',
              help='Comma-separated list of symbols (defaults to all symbols in DB)')
def update(date: str, symbols: str):
    """Download latest data for recent dates."""
    
    async def run_update():
        # Parse date
        update_date = parse_date_string(date) if date else date.today() - timedelta(days=1)
        
        # Parse symbols
        if symbols:
            symbol_list = [s.strip().upper() for s in symbols.split(',')]
        else:
            db_manager = cli_context.get_db_manager()
            symbol_list = db_manager.get_symbols_with_data()
            if not symbol_list:
                click.echo("❌ No symbols found in database")
                return
        
        click.echo(f"🔄 Updating data for {update_date}")
        click.echo(f"📊 Symbols: {', '.join(symbol_list)}")
        
        progress_tracker = DownloadProgressTracker()
        
        async with AsyncNSECollector(
            cli_context.get_db_manager(),
            max_concurrent=cli_context.max_concurrent,
            rate_limit=cli_context.rate_limit
        ) as collector:
            
            collector.set_progress_callback(progress_tracker.on_download_result)
            progress_tracker.start(1)
            
            stats = await collector.download_date_range(
                update_date, update_date, symbol_list
            )
            
            progress_tracker.finish(stats)
    
    asyncio.run(run_update())


@options_cli.command()
def resume():
    """Resume any failed or incomplete downloads."""
    
    async def run_resume():
        click.echo("🔍 Checking for incomplete downloads...")
        
        progress_tracker = DownloadProgressTracker()
        
        async with AsyncNSECollector(
            cli_context.get_db_manager(),
            max_concurrent=cli_context.max_concurrent,
            rate_limit=cli_context.rate_limit
        ) as collector:
            
            collector.set_progress_callback(progress_tracker.on_download_result)
            
            stats = await collector.resume_failed_downloads()
            
            if stats.total_dates > 0:
                progress_tracker.finish(stats)
            else:
                click.echo("✅ No incomplete downloads found")
    
    asyncio.run(run_resume())


@options_cli.command()
@click.option('--symbol', required=True,
              help='Symbol to check coverage for')
@click.option('--start-date',
              help='Start date for coverage check')
@click.option('--end-date', 
              help='End date for coverage check')
@click.option('--show-gaps', is_flag=True, default=True,
              help='Show detailed gap information')
def coverage(symbol: str, start_date: str, end_date: str, show_gaps: bool):
    """Show data coverage report for a symbol."""
    symbol = symbol.upper()
    
    # Parse dates
    end_dt = parse_date_string(end_date) if end_date else date.today() - timedelta(days=1)
    start_dt = parse_date_string(start_date) if start_date else end_dt - timedelta(days=365)
    
    coverage_manager = cli_context.get_coverage_manager()
    report = coverage_manager.get_coverage_report(symbol, start_dt, end_dt)
    
    click.echo(format_coverage_report(report, show_gaps))


@options_cli.command()
@click.option('--symbols',
              help='Comma-separated list of symbols or "ALL"')
@click.option('--max-days', default=365, type=int,
              help='Maximum days of history to check for gaps')
def fill_gaps(symbols: str, max_days: int):
    """Find and fill all missing dates for specified symbols."""
    
    async def run_fill_gaps():
        # Parse symbols
        if not symbols or symbols.upper() == "ALL":
            db_manager = cli_context.get_db_manager()
            symbol_list = db_manager.get_symbols_with_data()
            if not symbol_list:
                click.echo("❌ No symbols found in database")
                return
        else:
            symbol_list = [s.strip().upper() for s in symbols.split(',')]
        
        click.echo(f"🔍 Checking for gaps in: {', '.join(symbol_list)}")
        
        # Get priority download queue
        coverage_manager = cli_context.get_coverage_manager()
        gaps = coverage_manager.get_priority_download_queue(symbol_list, max_days)
        
        if not gaps:
            click.echo("✅ No gaps found!")
            return
        
        # Show gap summary
        click.echo(f"\n📊 Found {len(gaps)} gaps to fill:")
        for i, gap in enumerate(gaps[:10], 1):
            priority_emoji = "🔴" if gap.priority == 1 else "🟡" if gap.priority == 2 else "🟢"
            click.echo(f"  {i}. {gap.symbol}: {gap.start_date} to {gap.end_date} "
                      f"({gap.weekdays_count} days) {priority_emoji}")
        
        if len(gaps) > 10:
            click.echo(f"  ... and {len(gaps) - 10} more gaps")
        
        if not click.confirm("\nProceed with filling gaps?"):
            return
        
        progress_tracker = DownloadProgressTracker()
        
        async with AsyncNSECollector(
            cli_context.get_db_manager(),
            max_concurrent=cli_context.max_concurrent,
            rate_limit=cli_context.rate_limit
        ) as collector:
            
            collector.set_progress_callback(progress_tracker.on_download_result)
            
            stats = await collector.smart_incremental_download(
                symbol_list,
                date.today() - timedelta(days=max_days),
                date.today() - timedelta(days=1)
            )
            
            if stats.total_dates > 0:
                progress_tracker.finish(stats)
            else:
                click.echo("✅ All gaps filled!")
    
    asyncio.run(run_fill_gaps())


@options_cli.command()
@click.option('--date',
              help='Specific date to validate')
@click.option('--symbols',
              help='Comma-separated list of symbols to validate')
def validate(date: str, symbols: str):
    """Validate data quality for specified date and symbols."""
    # Parse inputs
    validate_date = parse_date_string(date) if date else date.today() - timedelta(days=1)
    
    if symbols:
        symbol_list = [s.strip().upper() for s in symbols.split(',')]
    else:
        db_manager = cli_context.get_db_manager()
        symbol_list = db_manager.get_symbols_with_data()
    
    click.echo(f"🔍 Validating data for {validate_date}")
    
    db_manager = cli_context.get_db_manager()
    conn = db_manager.get_connection()
    
    try:
        validation_results = []
        
        for symbol in symbol_list:
            # Check if data exists
            result = conn.execute(
                "SELECT COUNT(*) FROM options_data WHERE symbol = ? AND trade_date = ?",
                [symbol, validate_date]
            ).fetchone()
            
            record_count = result[0] if result else 0
            
            if record_count == 0:
                status = "❌ No data"
                issues = ["No records found"]
            else:
                # Check for data quality issues
                issues = []
                
                # Check for negative values
                result = conn.execute('''
                    SELECT COUNT(*) FROM options_data 
                    WHERE symbol = ? AND trade_date = ? 
                    AND (strike_price <= 0 OR contracts < 0 OR open_interest < 0)
                ''', [symbol, validate_date]).fetchone()
                
                if result[0] > 0:
                    issues.append(f"{result[0]} records with invalid values")
                
                # Check for missing prices
                result = conn.execute('''
                    SELECT COUNT(*) FROM options_data 
                    WHERE symbol = ? AND trade_date = ? 
                    AND (close IS NULL OR ltp IS NULL)
                ''', [symbol, validate_date]).fetchone()
                
                if result[0] > 0:
                    issues.append(f"{result[0]} records with missing prices")
                
                # Check expiry dates
                result = conn.execute('''
                    SELECT COUNT(*) FROM options_data 
                    WHERE symbol = ? AND trade_date = ? 
                    AND expiry_date < trade_date
                ''', [symbol, validate_date]).fetchone()
                
                if result[0] > 0:
                    issues.append(f"{result[0]} records with invalid expiry dates")
                
                status = "✅ Valid" if not issues else "⚠️ Issues found"
            
            validation_results.append([
                symbol,
                record_count,
                status,
                "; ".join(issues) if issues else "None"
            ])
        
        # Display results
        print_table(
            headers=["Symbol", "Records", "Status", "Issues"],
            rows=validation_results,
            title=f"Data Validation Report - {validate_date}"
        )
        
    finally:
        conn.close()


@options_cli.command()
def status():
    """Show overall system status and statistics."""
    db_manager = cli_context.get_db_manager()
    conn = db_manager.get_connection()
    
    try:
        click.echo("\n" + "="*60)
        click.echo("SYSTEM STATUS")
        click.echo("="*60)
        
        # Database info
        db_size = Path(cli_context.db_path).stat().st_size / (1024 * 1024)  # MB
        click.echo(f"📁 Database: {cli_context.db_path} ({db_size:.1f} MB)")
        
        # Record counts
        result = conn.execute("SELECT COUNT(*) FROM options_data").fetchone()
        total_records = result[0] if result else 0
        click.echo(f"📊 Total records: {total_records:,}")
        
        # Symbol count
        result = conn.execute("SELECT COUNT(DISTINCT symbol) FROM options_data").fetchone()
        symbol_count = result[0] if result else 0
        click.echo(f"📈 Unique symbols: {symbol_count}")
        
        # Date range
        result = conn.execute("SELECT MIN(trade_date), MAX(trade_date) FROM options_data").fetchone()
        if result and result[0]:
            click.echo(f"📅 Date range: {result[0]} to {result[1]}")
        
        # Recent activity
        yesterday = date.today() - timedelta(days=1)
        result = conn.execute(
            "SELECT COUNT(DISTINCT symbol) FROM options_data WHERE trade_date = ?",
            [yesterday]
        ).fetchone()
        recent_symbols = result[0] if result else 0
        click.echo(f"🔄 Recent data ({yesterday}): {recent_symbols} symbols")
        
        # Download status
        result = conn.execute('''
            SELECT status, COUNT(*) 
            FROM download_status 
            GROUP BY status
        ''').fetchall()
        
        if result:
            click.echo(f"\n📥 Download sessions:")
            for status, count in result:
                emoji = {"completed": "✅", "failed": "❌", "in_progress": "🔄", "pending": "⏳"}.get(status, "❓")
                click.echo(f"  {emoji} {status}: {count}")
        
        # Coverage summary
        result = conn.execute('''
            SELECT symbol, earliest_date, latest_date, total_records
            FROM coverage_summary
            ORDER BY total_records DESC
            LIMIT 10
        ''').fetchall()
        
        if result:
            click.echo(f"\n🏆 Top symbols by record count:")
            for symbol, earliest, latest, records in result:
                click.echo(f"  📊 {symbol}: {records:,} records ({earliest} to {latest})")
    
    finally:
        conn.close()


@options_cli.command()
@click.option('--symbol', required=True,
              help='Symbol to export data for')
@click.option('--start-date', required=True,
              help='Start date for export')
@click.option('--end-date',
              help='End date for export (defaults to yesterday)')
@click.option('--output', '-o', required=True,
              help='Output file path (.csv or .parquet)')
@click.option('--format', 'file_format',
              type=click.Choice(['csv', 'parquet'], case_sensitive=False),
              help='Output format (auto-detected from extension if not specified)')
def export(symbol: str, start_date: str, end_date: str, output: str, file_format: str):
    """Export data for backtesting and analysis."""
    symbol = symbol.upper()
    start_dt = parse_date_string(start_date)
    end_dt = parse_date_string(end_date) if end_date else date.today() - timedelta(days=1)
    
    # Auto-detect format from extension
    if not file_format:
        ext = Path(output).suffix.lower()
        if ext == '.csv':
            file_format = 'csv'
        elif ext == '.parquet':
            file_format = 'parquet'
        else:
            click.echo("❌ Cannot detect format from extension. Please specify --format", err=True)
            return
    
    click.echo(f"📤 Exporting {symbol} data from {start_dt} to {end_dt}")
    
    db_manager = cli_context.get_db_manager()
    conn = db_manager.get_connection()
    
    try:
        # Query data
        df = conn.execute('''
            SELECT * FROM options_data 
            WHERE symbol = ? AND trade_date BETWEEN ? AND ?
            ORDER BY trade_date, expiry_date, strike_price, option_type
        ''', [symbol, start_dt, end_dt]).df()
        
        if df.empty:
            click.echo("❌ No data found for the specified criteria")
            return
        
        # Ensure output directory exists
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        
        # Export data
        if file_format == 'csv':
            df.to_csv(output, index=False)
        elif file_format == 'parquet':
            df.to_parquet(output, index=False)
        
        click.echo(f"✅ Exported {len(df):,} records to {output}")
        
    finally:
        conn.close()


if __name__ == '__main__':
    options_cli()