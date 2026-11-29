"""The concierge CLI. Jobs and the concierge session call this, not the API.

One typer app; each module adds its commands to it.
"""

import typer

app = typer.Typer(add_completion=False, help="Claude messaging concierge")

from concierge.cli import messaging, operate, thread  # noqa: E402,F401 - registers the commands
