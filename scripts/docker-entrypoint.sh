#!/bin/bash
# Docker entrypoint script for NSE Options Data Application

set -e

# Default values
DEFAULT_COMMAND="api"
DEFAULT_LOG_LEVEL="INFO"

# Parse command line arguments
COMMAND=${1:-$DEFAULT_COMMAND}
shift 2>/dev/null || true

# Setup logging
export NSE_LOG_LEVEL=${NSE_LOG_LEVEL:-$DEFAULT_LOG_LEVEL}

# Create necessary directories
mkdir -p /app/data /app/logs /app/exports

# Initialize database if it doesn't exist
if [ ! -f "${NSE_DB_PATH:-/app/data/nse_options.db}" ]; then
    echo "Initializing database..."
    python -c "from skas_data.core.database import DatabaseManager; DatabaseManager('${NSE_DB_PATH:-/app/data/nse_options.db}')"
fi

# Execute command based on first argument
case "$COMMAND" in
    "api")
        echo "Starting API server..."
        exec python -m uvicorn skas_data.api.app:app \
            --host "${NSE_API_HOST:-0.0.0.0}" \
            --port "${NSE_API_PORT:-8000}" \
            --log-level info
        ;;
    
    "worker")
        echo "Starting background worker..."
        exec python -m skas_data.cli.commands resume
        ;;
    
    "cli")
        echo "Running CLI command: $@"
        exec python -m skas_data.cli.commands "$@"
        ;;
    
    "download")
        echo "Starting download: $@"
        exec python -m skas_data.cli.commands download "$@"
        ;;
    
    "smart")
        echo "Starting smart download: $@"
        exec python -m skas_data.cli.commands smart "$@"
        ;;
    
    "coverage")
        echo "Getting coverage report: $@"
        exec python -m skas_data.cli.commands coverage "$@"
        ;;
    
    "status")
        echo "Getting system status..."
        exec python -m skas_data.cli.commands status
        ;;
    
    "validate")
        echo "Validating data: $@"
        exec python -m skas_data.cli.commands validate "$@"
        ;;
    
    "export")
        echo "Exporting data: $@"
        exec python -m skas_data.cli.commands export "$@"
        ;;
    
    "shell")
        echo "Starting interactive shell..."
        exec /bin/bash
        ;;
    
    "test")
        echo "Running tests..."
        exec python -m pytest tests/ -v
        ;;
    
    *)
        echo "Unknown command: $COMMAND"
        echo "Available commands:"
        echo "  api      - Start API server (default)"
        echo "  worker   - Start background worker"
        echo "  cli      - Run CLI commands"
        echo "  download - Download historical data"
        echo "  smart    - Smart incremental download"
        echo "  coverage - Get coverage report"
        echo "  status   - Get system status"
        echo "  validate - Validate data"
        echo "  export   - Export data"
        echo "  shell    - Interactive shell"
        echo "  test     - Run tests"
        exit 1
        ;;
esac