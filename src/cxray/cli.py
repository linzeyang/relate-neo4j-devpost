"""cli.py"""

import click

from cxray import __version__


@click.group()
@click.version_option(__version__, prog_name="cxray", message="%(prog)s %(version)s")
def cli() -> None:
    """Query CPython's C core as a graph, with file:line citations"""


def main(argv: list[str] | None = None) -> int:
    try:
        cli.main(args=argv, prog_name="cxray", standalone_mode=False)
    except click.exceptions.Exit as exc:
        return exc.exit_code
    except click.exceptions.ClickException as exc:
        exc.show()
        return exc.exit_code
    return 0
