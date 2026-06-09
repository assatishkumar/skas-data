import click
import logging
from datetime import date, datetime
from ..data_manager import SkasData
from ..utils.date_utils import parse_date_string

logger = logging.getLogger(__name__)

def get_manager():
    """Factory to create SkasData."""
    return SkasData()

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
    """Download historical data for one or more symbols (comma-separated)."""
    symbols = [s.strip().upper() for s in symbol.split(',')]
    
    manager = get_manager()
    
    # Parse dates if provided
    start_dt = datetime.strptime(start_date, '%Y-%m-%d').date() if start_date else None
    end_dt = datetime.strptime(end_date, '%Y-%m-%d').date() if end_date else None
    
    click.echo(f"🔄 Syncing {asset_type} data for {', '.join(symbols)}...")
    
    for sym in symbols:
        try:
            # get_prices handles syncing automatically
            df = manager.get_prices(sym, start_dt, end_dt, asset_type=asset_type)
            
            if not df.empty:
                min_date = df['date'].min()
                max_date = df['date'].max()
                click.echo(f"✅ {sym}: {len(df)} records ({min_date} to {max_date})")
            else:
                click.echo(f"⚠️  {sym}: No data found.")
        except Exception as e:
            click.echo(f"❌ {sym}: Error - {str(e)}")
            logger.error(f"Failed to download {sym}: {e}")

@stocks_cli.command()
@click.option('--symbol', required=True, help='Symbol to view')
@click.option('--start-date', help='Start date (YYYY-MM-DD)')
@click.option('--end-date', help='End date (YYYY-MM-DD)')
@click.option('--type', 'asset_type', type=click.Choice(['stock', 'etf', 'mf']), default='stock', help='Asset type')
def history(symbol: str, start_date: str, end_date: str, asset_type: str):
    """View historical data from cache for one or more symbols (comma-separated)."""
    symbols = [s.strip().upper() for s in symbol.split(',')]
    manager = get_manager()

    for sym in symbols:
        try:
            # If no dates provided, show coverage stats
            if not start_date and not end_date:
                stats = manager.get_coverage_stats(sym, asset_type=asset_type)
                if not stats:
                    click.echo(f"⚠️  No data found for {sym} ({asset_type})")
                    continue
                    
                click.echo(f"\n📊 Data Coverage for {sym} ({asset_type})")
                click.echo(f"Total Records: {stats['total_records']}")
                click.echo(f"Range: {stats['start_date']} to {stats['end_date']}")
                click.echo("\n📅 Yearly Breakdown:")
                
                # Print header
                click.echo(f"{'Year':<6} | {'Records':<8} | {'Range':<25}")
                click.echo("-" * 45)
                
                for year_stat in stats['yearly_stats']:
                    range_str = f"{year_stat['min_date']} to {year_stat['max_date']}"
                    click.echo(f"{year_stat['year']:<6} | {year_stat['count']:<8} | {range_str:<25}")
                continue
    
            # Existing logic for viewing data
            if not start_date:
                click.echo(f"❌ {sym}: Start date is required when viewing specific history.")
                continue
                
            start_dt = datetime.strptime(start_date, '%Y-%m-%d').date()
            end_dt = datetime.strptime(end_date, '%Y-%m-%d').date() if end_date else date.today()
            
            click.echo(f"\n📈 History for {sym} ({start_dt} to {end_dt})")
            df = manager.get_prices(sym, start_dt, end_dt, asset_type=asset_type)
            
            if df.empty:
                click.echo(f"⚠️  {sym}: No data found.")
                continue
                
            click.echo(df.to_string(index=False))
            
        except Exception as e:
            click.echo(f"❌ {sym}: Error: {str(e)}")
            logger.exception(f"History view failed for {sym}")

@stocks_cli.command()
@click.argument('query')
@click.option('--exchange', default='NSE', help='Exchange to search (NSE, BSE, NFO, CDS, MCX)')
def search(query: str, exchange: str):
    """Search for instruments."""
    try:
        manager = get_manager()
        
        click.echo(f"🔍 Searching for '{query}' in {exchange}...")
        results = manager.search_instruments(query, exchange)
        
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

@stocks_cli.command()
@click.argument('symbols', nargs=-1, required=True)
@click.option('--exchange', default='NSE', help='Default exchange (NSE, BSE, NFO, CDS, MCX)')
def price(symbols: tuple, exchange: str):
    """Get live quotes for symbols."""
    try:
        manager = get_manager()
        
        # Prepend exchange if not present in symbol
        query_symbols = []
        for s in symbols:
            s = s.upper()
            if ":" not in s:
                query_symbols.append(f"{exchange}:{s}")
            else:
                query_symbols.append(s)
                
        click.echo(f"📈 Fetching live prices for: {', '.join(query_symbols)}")
        quotes = manager.get_quote(query_symbols)
        
        if not quotes:
            click.echo("⚠️  No data received.")
            return
            
        click.echo("-" * 80)
        click.echo(f"{'Symbol':<20} | {'LTP':<10} | {'Change %':<10} | {'OHLC':<30}")
        click.echo("-" * 80)
        
        for symbol, data in quotes.items():
            ltp = data.get('last_price', 0)
            ohlc = data.get('ohlc', {})
            open_p = ohlc.get('open', 0)
            high_p = ohlc.get('high', 0)
            low_p = ohlc.get('low', 0)
            close_p = ohlc.get('close', 0)
            
            # Calculate change if not provided
            change_pct = 0.0
            if close_p > 0:
                change_pct = ((ltp - close_p) / close_p) * 100
                
            color = "green" if change_pct >= 0 else "red"
            change_str = click.style(f"{change_pct:+.2f}%", fg=color)
            
            ohlc_str = f"O:{open_p} H:{high_p} L:{low_p} C:{close_p}"
            
            click.echo(f"{symbol:<20} | {ltp:<10} | {change_str:<10} | {ohlc_str:<30}")
            
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("Price fetch failed")
@stocks_cli.command()
@click.option('--type', 'asset_type', type=click.Choice(['stock', 'etf', 'mf']), default='stock', help='Asset type')
def list(asset_type: str):
    """List all cached symbols."""
    try:
        manager = get_manager()
        symbols = manager.list_cached_symbols(asset_type)
        
        if not symbols:
            click.echo(f"⚠️  No {asset_type} symbols found in cache.")
            return
            
        click.echo(f"📋 Cached {asset_type} symbols ({len(symbols)}):")
        click.echo("-" * 40)
        
        # Print comfortably in columns or just list
        for sym in symbols:
            click.echo(sym)
            
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("List failed")

@stocks_cli.command()
@click.option('--type', 'asset_type', type=click.Choice(['stock', 'etf', 'mf']), default='stock', help='Asset type')
def refresh(asset_type: str):
    """Refresh data for all cached symbols to the latest available date."""
    try:
        manager = get_manager()
        click.echo(f"🔄 Refreshing all cached {asset_type} symbols...")
        
        results = manager.refresh_cache(asset_type)
        
        if not results:
            click.echo(f"⚠️  No {asset_type} symbols found in cache to refresh.")
            return

        success_count = 0
        error_count = 0
        
        click.echo("-" * 40)
        for sym, status in results.items():
            if status == "Updated":
                click.echo(f"✅ {sym}: {status}")
                success_count += 1
            else:
                click.echo(f"❌ {sym}: {status}")
                error_count += 1
                
        click.echo("-" * 40)
        click.echo(f"Summary: {success_count} updated, {error_count} failed.")
        
    except Exception as e:
        click.echo(f"❌ Error: {str(e)}")
        logger.exception("Refresh failed")
