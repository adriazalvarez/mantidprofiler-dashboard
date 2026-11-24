"""Call tree of algorithm records.

The timing file has no parent information, so the tree is inferred: a record is the child of the
innermost record on the *same thread* whose time interval contains it. Nesting by thread fixes the
main problem of nesting by time only, where algorithms running concurrently on other threads (for
example CheckMantidVersion at startup) were attached to whatever happened to be running.

Known limitation: child algorithms that Mantid runs on worker threads (e.g. inside a parallel loop)
become roots of their own thread instead of children of the algorithm that started them. Exact
nesting would need Mantid's AlgoTimeRegister to record the parent.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def nest(records: pd.DataFrame) -> pd.DataFrame:
    """Return a copy of ``records`` with ``record_id``, ``parent`` (record_id or -1) and ``depth``.

    Needs columns thread_id, start, end. Within a thread, records are visited in start order (ties:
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
                depth[i] = depth[stack[-1]] + 1
            stack.append(i)
    out.insert(0, "record_id", np.arange(n, dtype=np.int64))
    out["parent"] = parent
    out["depth"] = depth
    return out
