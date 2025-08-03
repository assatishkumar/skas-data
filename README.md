# NSE Options Data Management System

A comprehensive Python application for downloading, storing, and analyzing NSE (National Stock Exchange) historical options data with smart incremental downloads, coverage tracking, and production-ready features.

## Features

### Core Functionality
- **Smart Incremental Downloads**: Automatically detects data gaps and downloads only missing data
- **DuckDB Storage**: High-performance columnar database optimized for analytics
- **Coverage Tracking**: Tracks data availability and identifies gaps across symbols and date ranges
- **Async Downloads**: Concurrent downloads with rate limiting and retry logic
- **Data Validation**: Comprehensive validation rules with quality scoring
- **Resume Capability**: Resume interrupted downloads from where they left off

### CLI Interface
- **Historical Downloads**: Download data for specific symbols and date ranges
- **Smart Gap Filling**: Automatically detect and fill missing data
- **Coverage Reports**: Detailed analysis of data availability
- **Data Validation**: Validate data quality and integrity
- **Export Functions**: Export data in multiple formats (CSV, Parquet, JSON)
- **System Status**: Monitor downloads and database statistics

### REST API
- **FastAPI Interface**: Modern async API with automatic documentation
- **Options Chain Data**: Retrieve options chains for specific dates and symbols
- **Price History**: Get historical price data for specific contracts
- **Analytics Endpoints**: Daily summaries and strike analysis
- **Export API**: Programmatic data export
- **Health Monitoring**: System health and status endpoints

### Production Features
- **Docker Support**: Full containerization with compose configurations
- **Configuration Management**: YAML-based config with environment overrides
- **Structured Logging**: JSON logging with rotation and monitoring
- **Error Handling**: Comprehensive error handling and recovery
- **Rate Limiting**: Configurable rate limiting for API endpoints
- **Monitoring Ready**: Prometheus and Grafana integration support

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

```bash
# Download historical data
nse-data download --symbols NIFTY,BANKNIFTY --start-date 2024-01-01 --end-date 2024-01-31

# Smart incremental download (detects gaps automatically)
nse-data smart --symbols NIFTY

# Check coverage
nse-data coverage --symbol NIFTY

# Get system status
nse-data status

# Start API server
nse-data api
```

### Docker Usage

```bash
# Start the application stack
docker-compose up -d

# Run CLI commands in container
docker-compose run --rm nse-data-cli status

# Development environment with hot reload
docker-compose -f docker-compose.dev.yaml up
```

## Configuration

The application uses YAML configuration files with environment variable overrides:

### config/config.yaml
```yaml
default:
  database:
    path: "data/nse_options.db"
  download:
    max_concurrent: 5
    rate_limit: 1.0
  api:
    host: "0.0.0.0"
    port: 8000
```

### Environment Variables
- `NSE_DB_PATH`: Database file path
- `NSE_LOG_LEVEL`: Logging level (DEBUG, INFO, WARNING, ERROR)
- `NSE_MAX_CONCURRENT`: Maximum concurrent downloads
- `NSE_RATE_LIMIT`: Rate limit (requests per second)
- `NSE_API_HOST`: API server host
- `NSE_API_PORT`: API server port

## CLI Commands

### Download Commands
```bash
# Download specific date range
nse-data download --symbols NIFTY,BANKNIFTY --start-date 2024-01-01 --end-date 2024-01-31

# Smart incremental download
nse-data smart --symbols NIFTY --start-date 2023-01-01

# Update latest data
nse-data update --date yesterday

# Resume failed downloads
nse-data resume

# Fill all gaps
nse-data fill-gaps --symbols ALL
```

### Analysis Commands
```bash
# Coverage report
nse-data coverage --symbol NIFTY --start-date 2024-01-01

# Data validation
nse-data validate --symbols NIFTY --date 2024-01-15

# System status
nse-data status

# Export data
nse-data export --symbol NIFTY --start-date 2024-01-01 --end-date 2024-01-31 --output data.csv
```

## API Endpoints

### Core Data Endpoints
- `GET /api/v1/symbols` - List available symbols
- `POST /api/v1/options-chain` - Get options chain data
- `POST /api/v1/options-history` - Get price history for specific contracts
- `POST /api/v1/coverage` - Get coverage reports
- `POST /api/v1/export` - Export data

### Management Endpoints
- `GET /api/v1/status` - System status
- `POST /api/v1/download/start` - Start background downloads
- `GET /api/v1/download/status` - Download progress
- `POST /api/v1/validate` - Data validation

### Analytics Endpoints
- `GET /api/v1/analytics/daily-summary` - Daily trading summaries
- `GET /api/v1/analytics/strike-analysis` - Strike price analysis

Visit `/docs` for interactive API documentation.

## Database Schema

### Main Tables
- **options_data**: Core options data with OHLC, volume, and OI
- **data_coverage**: Tracks data availability and gaps
- **download_status**: Manages download sessions and progress
- **data_metadata**: Audit trail and data quality metrics

### Key Features
- Primary key: (symbol, expiry_date, strike_price, option_type, trade_date)
- Optimized indexes for fast queries
- Views for common aggregations
- JSON support for flexible metadata

## Development

### Setup Development Environment
```bash
# Install development dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Code formatting
black src tests
isort src tests

# Type checking
mypy src

# Linting
flake8 src tests
```

### Running Tests
```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src --cov-report=html

# Run specific test files
pytest tests/unit/test_database.py

# Run integration tests
pytest tests/integration/
```

### Docker Development
```bash
# Development environment with hot reload
docker-compose -f docker-compose.dev.yaml up

# Run tests in container
docker-compose run --rm nse-data-dev test

# Access database browser
open http://localhost:8080

# Jupyter notebook for analysis
docker-compose --profile analysis up jupyter
```

## Architecture

### Core Components
- **DatabaseManager**: DuckDB operations and schema management
- **DataCoverageManager**: Gap detection and download optimization
- **AsyncNSECollector**: Async downloading with rate limiting and retries
- **DataValidator**: Data quality validation with configurable rules

### Smart Incremental Downloads
1. **Gap Detection**: Analyzes existing data to identify missing dates
2. **Range Optimization**: Merges consecutive missing dates into ranges
3. **Priority Queuing**: Downloads recent gaps first, then historical
4. **Resume Support**: Continues from interruption points

### Data Flow
```
NSE Archives → AsyncNSECollector → DataValidator → DatabaseManager → DuckDB
                     ↓
            Progress Tracking → Coverage Manager → Gap Analysis
```

## Monitoring and Logging

### Logging
- Structured JSON logging with rotation
- Configurable log levels and outputs
- Request/response logging for API
- Performance metrics logging

### Health Checks
- Database connectivity
- API endpoint health
- Download session monitoring
- Data freshness checks

### Metrics (Optional)
- Prometheus metrics export
- Grafana dashboards
- Download success rates
- API performance metrics

## Production Deployment

### Docker Compose
```bash
# Production deployment
docker-compose up -d

# With monitoring stack
docker-compose --profile monitoring up -d

# With reverse proxy
docker-compose --profile proxy up -d
```

### Environment Setup
1. Configure `config/config.yaml` for your environment
2. Set environment variables for sensitive data
3. Set up persistent volumes for data and logs
4. Configure reverse proxy and SSL if needed

### Scaling
- Use multiple worker containers for downloads
- Implement load balancing for API endpoints
- Consider database replication for high availability
- Monitor resource usage and adjust limits

## Contributing

1. Fork the repository
2. Create a feature branch
3. Write tests for new functionality
4. Ensure all tests pass
5. Submit a pull request

## License

MIT License - see LICENSE file for details.

## Support

- Create issues for bugs or feature requests
- Check existing documentation and examples
- Review logs for troubleshooting information