"""Call tree of algorithm records.

The timing file has no parent information, so the tree is inferred: a record is the child of the
innermost record on the *same thread* whose time interval contains it. Nesting by thread fixes the
main problem of nesting by time only, where algorithms running concurrently on other threads (for
example CheckMantidVersion at startup) were attached to whatever happened to be running.

Children that Mantid runs on worker threads (a parallel loop) have no such record. They get their
parent from another thread when the timings show a loop: see ``_attach_worker_roots``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def _attach_worker_roots(
    names: np.ndarray, threads: np.ndarray, start: np.ndarray, end: np.ndarray, parent: np.ndarray
) -> None:
    """Give the roots that ran in another thread's parallel loop their parent (changes ``parent``).

    The thread that starts a loop also works in it, so the parent is the shortest record of another
    thread that contains the root and has a child with the same name on its own thread. Siblings that
    contain it by chance are left out: other roots of the same thread cross their start or end, which
    cannot happen to the real parent. A root without such a record stays a root.
    """
    hosts: dict[str, set[int]] = {}  # algorithm name -> records with a child of that name on their thread
    for child in np.flatnonzero(parent >= 0):
        hosts.setdefault(names[child], set()).add(int(parent[child]))

    roots = np.flatnonzero(parent < 0)
    roots = roots[np.argsort(start[roots], kind="stable")]
    for thread in np.unique(threads[roots]):
        mine = roots[threads[roots] == thread]  # one after the other, so only the last one before t can span t

        def spanned(t: np.ndarray, mine: np.ndarray = mine) -> np.ndarray:
            before = np.searchsorted(start[mine], t) - 1
            return (before >= 0) & (end[mine[before]] > t)

        for name in set(names[mine]) & hosts.keys():
            found = np.array(sorted(hosts[name]))
            found = found[(threads[found] != thread) & ~spanned(start[found]) & ~spanned(end[found])]
            for root in mine[names[mine] == name]:
                inside = found[(start[found] <= start[root]) & (end[found] >= end[root])]
                if len(inside):
                    parent[root] = inside[np.argmin(end[inside] - start[inside])]


def nest(records: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``records`` with ``record_id``, ``parent`` (record_id or -1) and ``depth``.

    Needs columns thread_id, name, start, end. Within a thread, records are visited in start order (ties:
    longest first) with a stack of open records, so this is O(n log n).
    """
    out = records.reset_index(drop=True).copy()
    n = len(out)
    parent = np.full(n, -1, dtype=np.int64)
    depth = np.zeros(n, dtype=np.int64)
    if n:
        thread_codes, _ = pd.factorize(out["thread_id"])
        start = out["start"].to_numpy()
        end = out["end"].to_numpy()
        order = np.lexsort((-end, start, thread_codes))  # last key is the primary sort key
        stack: list[int] = []
        current_thread = None
        for i in order:
            if thread_codes[i] != current_thread:
                stack = []
                current_thread = thread_codes[i]
            while stack and not (start[i] >= start[stack[-1]] and end[i] <= end[stack[-1]]):
                stack.pop()
            if stack:
                parent[i] = stack[-1]
            stack.append(i)
        _attach_worker_roots(out["name"].to_numpy(), thread_codes, start, end, parent)
        for i in np.lexsort((-end, start)):  # parents come before their children
            if parent[i] >= 0:
                depth[i] = depth[parent[i]] + 1
    out.insert(0, "record_id", np.arange(n, dtype=np.int64))
    out["parent"] = parent
    out["depth"] = depth
    return out
