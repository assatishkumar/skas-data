import click
import logging
from datetime import date, timedelta
from ..kite_data_collector import KiteDataCollector
from ..utils.date_utils import parse_date_string

logger = logging.getLogger(__name__)

@click.group(name="stocks")
def stocks_cli():
    """Stock Price Data Management CLI."""
    pass

@stocks_cli.command()
@click.option('--symbol', required=True, help='Symbol to download (e.g., RELIANCE)')
@click.option('--start-date', help='Start date (YYYY-MM-DD)')
@click.option('--end-date', help='End date (YYYY-MM-DD, defaults to yesterday)')
@click.option('--type', 'asset_type', type=click.Choice(['stock', 'etf', 'mf']), default='stock', help='Asset type')
def download(symbol: str, start_date: str, end_date: str, asset_type: str):
    """Download historical data for a symbol."""
    symbol = symbol.upper() # Moved symbol.upper() inside try block
    try:
        collector = KiteDataCollector()
        
        # Default end_date to today if not provided
        if not end_date:
            end_dt = date.today()
        else:
            end_dt = datetime.strptime(end_date, '%Y-%m-%d').date()
            
        # Smart start_date logic
        if not start_date:
            latest_date = collector.get_latest_date(symbol, asset_type=asset_type)
            if latest_date:
                start_dt = latest_date + timedelta(days=1)
                click.echo(f"ℹ️  Found existing data up to {latest_date}. Resuming download from {start_dt}")
            else:
                # Default to a reasonable history if no data exists (e.g., 10 years or user preference)
                # For now, let's default to 2010-01-01 as a "full history" attempt
                start_dt = date(2010, 1, 1)
                click.echo(f"ℹ️  No existing data found. Downloading full history from {start_dt}")
        else:
            start_dt = datetime.strptime(start_date, '%Y-%m-%d').date()
            
        if start_dt > end_dt:
            click.echo("✅ Data is already up to date.")
            return

        click.echo(f"⬇️  Downloading {asset_type} data for {symbol} from {start_dt} to {end_dt}")
        
        df = collector.fetch_historical_data(symbol, start_dt, end_dt, asset_type=asset_type)
        
        if df.empty:
            click.echo("⚠️  No data found for the specified range.")
            return
            
        collector.save_to_database(df, asset_type=asset_type)
        click.echo(f"✅ Successfully saved {len(df)} records.")
        
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("Download failed")

@stocks_cli.command()
@click.option('--symbol', required=True, help='Symbol to view')
@click.option('--start-date', help='Start date (YYYY-MM-DD)')
@click.option('--end-date', help='End date (YYYY-MM-DD)')
@click.option('--type', 'asset_type', type=click.Choice(['stock', 'etf', 'mf']), default='stock', help='Asset type')
def history(symbol: str, start_date: str, end_date: str, asset_type: str):
    """View historical data from cache."""
    symbol = symbol.upper() # Moved symbol.upper() inside try block
    try:
        collector = KiteDataCollector()
        
        # If no dates provided, show coverage stats
        if not start_date and not end_date:
            stats = collector.get_coverage_stats(symbol, asset_type=asset_type)
            if not stats:
                click.echo(f"⚠️  No data found for {symbol} ({asset_type})")
                return
                
            click.echo(f"\n📊 Data Coverage for {symbol} ({asset_type})")
            click.echo(f"Total Records: {stats['total_records']}")
            click.echo(f"Range: {stats['start_date']} to {stats['end_date']}")
            click.echo("\n📅 Yearly Breakdown:")
            
            # Print header
            click.echo(f"{'Year':<6} | {'Records':<8} | {'Range':<25}")
            click.echo("-" * 45)
            
            for year_stat in stats['yearly_stats']:
                range_str = f"{year_stat['min_date']} to {year_stat['max_date']}"
                click.echo(f"{year_stat['year']:<6} | {year_stat['count']:<8} | {range_str:<25}")
            return

        # Existing logic for viewing data
        if not start_date:
            click.echo("❌ Start date is required when viewing specific history.")
            return
            
        start_dt = datetime.strptime(start_date, '%Y-%m-%d').date()
        end_dt = datetime.strptime(end_date, '%Y-%m-%d').date() if end_date else date.today()
        
        df = collector.get_history(symbol, start_dt, end_dt, asset_type=asset_type)
        
        if df.empty:
            click.echo("⚠️  No data found in cache.")
            return
            
        click.echo(df.to_string(index=False))
        
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("History view failed")

@stocks_cli.command()
@click.argument('query')
@click.option('--exchange', default='NSE', help='Exchange to search (NSE, BSE, NFO, CDS, MCX)')
def search(query: str, exchange: str):
    """Search for instruments."""
    try:
        collector = KiteDataCollector()
        
        click.echo(f"🔍 Searching for '{query}' in {exchange}...")
        results = collector.search_instruments(query, exchange)
        
        if not results:
            click.echo("⚠️  No matches found.")
            return
            
        click.echo(f"✅ Found {len(results)} matches:")
        click.echo("-" * 80)
        click.echo(f"{'Symbol':<20} | {'Token':<10} | {'Type':<10} | {'Name'}")
        click.echo("-" * 80)
        
        for r in results:
            click.echo(f"{r['symbol']:<20} | {r['token']:<10} | {r['type']:<10} | {r['name']}")
            
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("Search failed")
