import click
import logging
from ..providers.kite_provider import KiteProvider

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
        provider = KiteProvider(api_key=api_key)
        
        # If API key was passed and not in settings, we might have an issue if provider didn't init kite
        # But KiteProvider handles this logic.
        
        access_token = provider.authenticate(request_token, api_secret=api_secret)
        click.echo(f"✅ Login successful! Access token cached.")
        
    except Exception as e:
        click.echo(f"❌ Login failed: {str(e)}")
        logger.exception("Login failed")
