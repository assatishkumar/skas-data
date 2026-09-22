# SKAS Data Management System

A comprehensive Python application for downloading, storing, and analyzing NSE (National Stock Exchange) historical options and stock data.

## Features

### Core Functionality
- **Options Data**: Download and cache historical options data from NSE.
- **Stock Prices**: Download and cache historical stock, ETF, and Mutual Fund NAV data using Zerodha Kite API.
- **Smart Incremental Downloads**: Automatically detects data gaps and downloads only missing data.
- **DuckDB Storage**: High-performance columnar database optimized for analytics.

### CLI Interface
- **Options Management**: `skas-data options ...`
- **Stock Management**: `skas-data stocks ...`
- **Utilities**: `list`, `refresh`, `search`, `price`, `kite`

## Quick Start

### Installation

```bash
# Clone the repository
git clone <repository-url>
cd skas-data

# Install with development dependencies
pip install -e ".[dev]"
```

### Basic Usage

#### Data Storage
By default, all data (DuckDB databases) and session files are stored in `~/.skas_data/data/`. Logs are stored in `~/.skas_data/logs/`. This ensures consistent access regardless of which directory you run the CLI from.

#### Stock Prices (Requires Kite API)
```bash
# Login to Kite (caches access token for the day)
skas-data kite login --request-token <REQUEST_TOKEN>

# Download stock prices (Smart Download)
# Note: Use double quotes for multiple symbols OR symbols with special characters (like M&M)
skas-data download --symbol "RELIANCE, TCS, M&M"

# Refresh all cached symbols to the latest available date
skas-data refresh

# List all symbols currently in your local cache
skas-data list
skas-data list --type etf

# Download with specific range
skas-data download --symbol "RELIANCE, INFY" --start-date 2024-01-01

# View history coverage or data
skas-data history --symbol "RELIANCE, TCS"

# Search for symbols
skas-data search "NIFTY 50"

# Get live prices
skas-data price RELIANCE "NIFTY 50"
```

### Programmatic Access

You can use `SkasData` directly in your Python scripts.

#### 1. Initialization
```python
from skas_data import SkasData

# Initialize (Automatically loads cached session if available)
# API Key is optional if set in env vars (KITE_API_KEY) or config
data = SkasData(api_key="your_api_key")
```

#### 2. Efficient Authentication
Use the `is_session_valid()` check to avoid unnecessary logins. This allows you to run scripts frequently while only logging in once per day.

```python
if not data.is_session_valid():
    print("Session expired. Logging in...")
    # Get request_token from Kite login redirect
    data.login(request_token="request_token_here", api_secret="your_api_secret")
else:
    print("Using cached session.")
```

#### 3. Fetching Data
The `get_prices` method automatically handles caching. It checks the local database first, fetches missing data from Kite, saves it, and returns the complete dataset.

```python
from datetime import date

df = data.get_prices(
    symbol="RELIANCE",
    start_date=date(2024, 1, 1),
    end_date=date(2024, 1, 31),
    asset_type="stock" # or "etf", "mf"
)
print(df.head())
```

#### 4. Cache Utilities
```python
# List cached symbols
symbols = data.list_cached_symbols(asset_type="stock")

# Refresh all cached symbols
data.refresh_cache(asset_type="stock")
```

#### 5. Live Quotes & Search
```python
# Get live quotes
quotes = data.get_quote(["RELIANCE", "INFY"])
print(quotes["NSE:RELIANCE"]["last_price"])

# Search instruments
results = data.search_instruments("NIFTY 50")
print(results[0])
```

#### 6. Cache Only Mode
Use `cache_only=True` to run without any API credentials. This is useful for offline analysis or when you don't have a Kite account.

```python
# Initialize in cache-only mode (No API key required)
data = SkasData(cache_only=True)

# Fetch data (Will ONLY read from local DB)
# If data is missing, it will return what is available without attempting to fetch from Kite.
df = data.get_prices("RELIANCE")
```

## Configuration

The default storage location is `~/.skas_data`. You can override this using environment variables:
- `NSE_STOCKS_DB_PATH`: Path to the stocks DuckDB file.
- `NSE_DB_PATH`: Path to the options DuckDB file.

### config/config.yaml
```yaml
default:
  kite:
    api_key: "your_api_key"
    api_secret: "your_api_secret"
```

## Development

### Setup Development Environment
```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest
```

## Configuration

Copy `config/config.example.yaml` to `config/config.yaml` (untracked) and fill in the
Kite `api_key` / `api_secret`, or set `NSE_KITE_API_KEY` / `NSE_KITE_API_SECRET` in the
environment — the environment outranks the file. Never commit `config/config.yaml`.
