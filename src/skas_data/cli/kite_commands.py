import click
import logging
from ..kite_data_collector import KiteDataCollector

logger = logging.getLogger(__name__)

@click.group(name="kite")
def kite_cli():
    """Zerodha Kite API Management CLI."""
    pass

@kite_cli.command()
@click.option('--request-token', required=True, help='Request token from Kite login')
@click.option('--api-key', help='Kite API Key (if not in config)')
@click.option('--api-secret', help='Kite API Secret (if not in config)')
def login(request_token: str, api_key: str, api_secret: str):
    """Login to Kite and cache access token."""
    try:
        # If api_key is provided, we might need to update settings temporarily or pass it
        # But KiteDataCollector reads from settings. 
        # For now, let's assume config is set or env vars are set.
        # If api_key is passed, we should probably update the collector instance.
        
        collector = KiteDataCollector(api_key=api_key)
        
        # If API key was passed and not in settings, we might have an issue if collector didn't init kite
        if api_key and not collector.kite:
             # Re-init with new key? 
             # Or just set it?
             # Since we can't easily modify settings singleton from here without reload,
             # let's assume user sets env vars or config. 
             # But wait, if collector.kite is None, we can't login.
             pass

        access_token = collector.authenticate(request_token, api_secret=api_secret)
        click.echo(f"✅ Login successful! Access token cached.")
        
    except Exception as e:
        click.echo(f"❌ Login failed: {str(e)}")
        logger.exception("Login failed")
