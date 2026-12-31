"""How good search is, on a list of real searches: `just search-eval <file>`.

Each line of the file is what they'd type, a tab, and the thread ids that should come first. The searches run on
a copy of the live threads, together with the ones they really made: what they typed and then opened (`opens`).
Run it before and after any change to find.py; a search that went wrong becomes a new line.
"""

import sqlite3
import sys
from pathlib import Path

from . import find, threads


def cases(db, path: Path) -> list[tuple[str, set[int]]]:
    rows = [line.split("\t") for line in path.read_text().splitlines() if line.strip() and line[0] != "#"]
    listed = [(q, {int(i) for i in ids.split(",")}) for q, ids in rows]
    # The last thread opened for the same words is the one that was wanted.
    real = {r["q"].lower().strip(): {r["thread"]} for r in db.execute("SELECT q, thread FROM opens WHERE q != '' ORDER BY at")}
    return listed + [(q, ids) for q, ids in real.items() if q not in {q.lower() for q, _ in listed}]


def score(db, listed) -> tuple[dict, list[tuple[int, str, set[int]]]]:
    """→ ({first, top3, mrr} as shares of 1, [(place, search, wanted)] for those not first; place 0 is not found)."""
    places = []
    for q, want in listed:
        got = find.search(db, q, threads.now())
        places.append((next((n for n, i in enumerate(got, 1) if i in want), 0), q, want))
    n = len(places) or 1
    return ({"first": sum(p == 1 for p, *_ in places) / n, "top3": sum(0 < p <= 3 for p, *_ in places) / n,
             "mrr": sum(1 / p for p, *_ in places if p) / n}, [p for p in places if p[0] != 1])


def main(path: str) -> None:
    db = sqlite3.connect(":memory:", isolation_level=None)
    db.row_factory = sqlite3.Row
    with threads.connect() as live:
        live.backup(db)
    listed = cases(db, Path(path))
    db.execute("DELETE FROM opens WHERE q != ''")  # or an open would help the very search it tests
    marks, missed = score(db, listed)
    print(f"{len(listed)} searches: right one first {marks['first']:.0%}, in the top 3 {marks['top3']:.0%}, MRR {marks['mrr']:.3f}")
    for place, q, want in sorted(missed, key=lambda m: m[0] or 999, reverse=True):
        print(f"  {'none' if not place else f'#{place}':>5}  {q}  (wanted {', '.join(map(str, sorted(want)))})")


if __name__ == "__main__":
    main(sys.argv[1])
