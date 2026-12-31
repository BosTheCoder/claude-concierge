default:
    @just --list

test:
    uv run pytest -q

up:
    uv run python -m concierge.cli ensure-up

jobs:
    uv run python -m concierge.cli jobs

# The Remote Control server — this machine in the Claude app's device list.
rc-server:
    uv run python -m concierge.cli rc-server

# The session dashboard — every Claude process on the box, in a page.
dash:
    uv run python -m concierge.cli dash

# The app with made-up threads, to try it or take screenshots. Spawns nothing, sends no alerts.
demo port="8765":
    uv run python -m concierge.demo {{port}}

# How good thread search is, on a file of real searches (concierge/app/find_eval.py). Run it before and after changing find.py.
search-eval file:
    uv run python -m concierge.app.find_eval {{file}}
