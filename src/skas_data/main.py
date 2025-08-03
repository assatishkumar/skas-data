"""
Main entry point for NSE Options Data Management application.
"""

from .cli.commands import cli


def hello_world() -> str:
    """Return a greeting message."""
    return "Hello, World!"


def main():
    """Main entry point for CLI application."""
    cli()


if __name__ == "__main__":
    main()