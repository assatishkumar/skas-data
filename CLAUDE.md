# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Essential Commands

### Development Setup
```bash
# Install the package in development mode with all dependencies
pip install -e ".[dev]"

# This enables the CLI command `nse-data` and installs dev tools
```

### Testing Commands
```bash
# Run all tests
pytest

# Run specific test file
pytest tests/unit/test_database.py

# Run with coverage report
pytest --cov=src --cov-report=html

# Run specific test function
pytest tests/unit/test_database.py::TestDatabaseManager::test_add_metadata_record -v
```

### Code Quality
```bash
# Format code
black src tests
isort src tests

# Type checking
mypy src

# Linting
flake8 src tests
```

### CLI Usage
```bash
# Core CLI commands (after pip install -e ".[dev]")
nse-data --help
nse-data download --symbols NIFTY --start-date 2024-01-01 --end-date 2024-01-31
nse-data smart --symbols NIFTY  # Smart gap detection and filling
nse-data coverage --symbol NIFTY
nse-data status
nse-data api  # Start FastAPI server
```

### Docker Development
```bash
# Development environment with hot reload
docker-compose -f docker-compose.dev.yaml up

# Production deployment
docker-compose up -d

# Run CLI commands in container
docker-compose run --rm nse-data-cli status
```

## Architecture Overview

This is a comprehensive NSE (National Stock Exchange) options data management system with four core architectural pillars:

### 1. Database Layer (`src/skas_data/core/database.py`)
- **DatabaseManager**: Handles DuckDB operations with special memory database connection management
- **DuckDB-specific considerations**: 
  - Memory databases require persistent connections (`self._connection`)
  - Uses sequences instead of AUTO_INCREMENT (`CREATE SEQUENCE`, `nextval()`)
  - Manual upsert logic (no ON CONFLICT support)
  - Different system tables (`information_schema.tables` vs `sqlite_master`)
- **Schema**: 4 main tables - `options_data`, `data_coverage`, `download_status`, `data_metadata`

### 2. Smart Gap Detection (`src/skas_data/core/coverage_manager.py`)
- **DataCoverageManager**: Implements intelligent gap detection algorithms
- **DateRange**: Utility class for date range operations with weekday calculations
- **CoverageGap**: Represents missing data with priority-based downloading
- **Key Algorithm**: Analyzes existing data coverage, identifies gaps, optimizes download ranges by merging consecutive dates

### 3. Async Data Collection (`src/skas_data/core/async_collector.py`)
- **AsyncNSECollector**: Handles concurrent downloads with rate limiting
- **Rate limiting and retry logic**: Built-in circuit breaker patterns
- **Download session management**: Resumable downloads with progress tracking

### 4. Multi-Interface Access
- **CLI Interface** (`src/skas_data/cli/`): Click-based commands with progress tracking
- **REST API** (`src/skas_data/api/`): FastAPI with automatic OpenAPI docs
- **Configuration Management** (`src/skas_data/config/`): YAML-based config with environment overrides

## Key Implementation Details

### DuckDB Compatibility
This codebase has been specifically adapted for DuckDB (columnar database) instead of SQLite:
- Memory databases need connection persistence
- ID generation uses sequences, not auto-increment
- Upsert operations require manual SELECT-then-UPDATE/INSERT logic
- JSON validation is stricter than SQLite

### Smart Incremental Downloads
The system implements sophisticated gap detection:
1. **Gap Analysis**: Scans existing data to find missing date ranges
2. **Range Optimization**: Merges consecutive missing dates into download batches
3. **Priority Queueing**: Downloads recent gaps first, then historical data
4. **Resume Capability**: Can continue interrupted downloads

### Data Flow Architecture
```
NSE Archives → AsyncNSECollector → DataValidator → DatabaseManager → DuckDB
                     ↓
            Progress Tracking → DataCoverageManager → Smart Gap Analysis
```

### Testing Strategy
- **Database Tests**: Extensive DuckDB compatibility testing with both file and memory databases
- **Coverage Manager Tests**: Gap detection algorithms and date range operations
- **Test Fixtures**: `tests/fixtures/test_databases.py` provides `TestDatabaseManagerUtil` for database testing
- **Mock Data**: `tests/fixtures/sample_data.py` creates realistic test datasets

## Common Development Patterns

### Database Connection Management
```python
# For file databases - connections are opened/closed per operation
# For memory databases - single persistent connection maintained
conn = db_manager.get_connection()
try:
    # Database operations
    pass
finally:
    db_manager._close_connection(conn)  # Handles memory vs file databases
```

### Testing Database Operations
```python
# Use TestDatabaseManagerUtil for consistent test database handling
from tests.fixtures.test_databases import TestDatabaseManagerUtil

with TestDatabaseManagerUtil() as db:
    # Test database operations
    # Automatically handles cleanup
```

### Configuration Access
```python
from skas_data.config.settings import get_settings
settings = get_settings()  # Loads from config.yaml + env variables
```

## Critical Notes for Development

### DuckDB-Specific Requirements
- Always use `TestDatabaseManagerUtil` for database tests
- Memory database tests require special connection handling
- Sequence-based ID generation instead of AUTO_INCREMENT
- Manual upsert patterns required (check-then-insert/update)

### CLI Development
- Entry point defined in `pyproject.toml` as `nse-data = "skas_data.main:main"`
- Commands use shared `CLIContext` for database management
- Progress tracking built into download operations

### API Development
- FastAPI app with lifespan management for startup/shutdown
- Automatic OpenAPI documentation at `/docs`
- CORS and GZIP middleware pre-configured
- Structured error handling with custom error responses

### Testing Requirements
- Must run `pip install -e ".[dev]"` before running tests
- Database tests verify DuckDB compatibility specifically
- Coverage manager tests include edge cases for gap detection algorithms
- All tests designed to work with both memory and file databases