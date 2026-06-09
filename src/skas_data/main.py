import click
from .cli.commands import options_cli
from .cli.stocks_commands import stocks_cli, download, history, search, price, list as list_cmd, refresh
from .cli.kite_commands import kite_cli

@click.group()
def main_cli():
    """SKAS Data Management CLI."""
    pass

main_cli.add_command(options_cli)
main_cli.add_command(stocks_cli)
main_cli.add_command(kite_cli)

# Register stocks commands as top-level commands
main_cli.add_command(download)
main_cli.add_command(history)
main_cli.add_command(search)
main_cli.add_command(price)
main_cli.add_command(list_cmd, name="list")
main_cli.add_command(refresh)

def main():
    """Main entry point for CLI application."""
    main_cli()

if __name__ == "__main__":
    main()