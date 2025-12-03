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

#### Options Data
```bash
# Download historical options data
skas-data options download --symbols NIFTY,BANKNIFTY --start-date 2024-01-01 --end-date 2024-01-31

# Smart incremental download
skas-data options smart --symbols NIFTY

# Check coverage
skas-data options coverage --symbol NIFTY
```

#### Stock Prices (Requires Kite API)
```bash
# Login to Kite (caches access token for the day)
skas-data kite login --request-token <REQUEST_TOKEN>

# Download stock prices (Smart Download)
skas-data download --symbol RELIANCE

# Download with specific range
skas-data download --symbol RELIANCE --start-date 2024-01-01

# Download ETF data
skas-data download --symbol NIFTYBEES --type etf

# View history
skas-data history --symbol RELIANCE

# Search for symbols
skas-data search "NIFTY 50"
```

## Configuration

### Environment Variables
- `NSE_DB_PATH`: Database file path
- `KITE_API_KEY`: Zerodha Kite API Key
- `KITE_API_SECRET`: Zerodha Kite API Secret
- `KITE_ACCESS_TOKEN`: Zerodha Kite Access Token (optional, if already generated)

### config/config.yaml
```yaml
default:
  database:
    path: "data/nse_options.db"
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