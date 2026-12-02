"""Parsers for the raw files written during a profiled Mantid run.

Three formats, written by two different programs. They are the contract between this package
and its producers, so any change on their side needs a matching change here:

- timings:  Mantid's AlgoTimeRegister (Framework/API/src/AlgoTimeRegister.cpp), enabled with
            ``performancelog.write = On``; file name from ``performancelog.filename``.
                START_POINT: <epoch ns> MAX_THREAD: <n>
                ThreadID=<id>, AlgorithmName=<name>, StartTime=<ns>, EndTime=<ns>
            Start/end times are nanoseconds relative to START_POINT.
- cpu:      mantidprofiler's psrecord monitor (default mantidprofile.txt).
                START_TIME: <epoch s>
                <epoch s> <cpu %> <rss MiB> <vms MiB> [pthread(id=.., user_time=.., system_time=..), ...]
            cpu % is psutil's cpu_percent: the average since the previous sample, 100 = one core.
- disk:     mantidprofiler's disk monitor (default mantiddisk.txt).
                START_TIME: <epoch s>
                <epoch s> <read_chars> <write_chars> <read_bytes> <write_bytes>
            Each value is the average rate since the previous sample, in Gbit/s, or in GB/s when
            mantidprofiler ran with --bytes. The file does not say which, so the importer asks.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

DEFAULT_TIMINGS = "algotimeregister.out"
DEFAULT_CPU = "mantidprofile.txt"
DEFAULT_DISK = "mantiddisk.txt"

_HEADER_RE = re.compile(r"START_POINT:\s*(\d+)\s+MAX_THREAD:\s*(\d+)")
_RECORD_RE = re.compile(r"ThreadID=([^,]+),\s*AlgorithmName=([^,]+),\s*StartTime=(\d+),\s*EndTime=(\d+)")
_THREAD_RE = re.compile(r"id=(\d+),\s*user_time=([0-9.eE+-]+),\s*system_time=([0-9.eE+-]+)")


@dataclass
class Timings:
    start_point_ns: int  # epoch time of Mantid's time zero, in ns
    max_threads: int
    records: pd.DataFrame  # thread_id, name, start_ns, end_ns (ns relative to start_point_ns)
    skipped_lines: int  # lines that were neither the header nor a record


@dataclass
class SampledLog:
    start_epoch: float | None  # START_TIME line, if present
    samples: pd.DataFrame  # column "t" is epoch seconds
    skipped_lines: int = 0  # lines that could not be read, e.g. one cut off when the monitor stopped


def parse_timings(path: Path | str) -> Timings:
    """Mantid's performance log: the header and one row per algorithm record."""
    start_point = None
    max_threads = 0
    threads: list[str] = []
    names: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    skipped = 0
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            header = _HEADER_RE.search(line)
            if header:
                if start_point is not None:
                    raise ValueError(f"{path}: more than one START_POINT header; files from several runs?")
                start_point, max_threads = int(header[1]), int(header[2])
                continue
            record = _RECORD_RE.search(line)
            if record:
                threads.append(record[1].strip())
                names.append(record[2].strip())
                starts.append(int(record[3]))
                ends.append(int(record[4]))
            else:
                skipped += 1
    if start_point is None:
        raise ValueError(f"{path}: no START_POINT header, is this an AlgoTimeRegister file?")

    records = pd.DataFrame(
        {
            "thread_id": pd.array(threads, dtype="string"),
            "name": pd.array(names, dtype="string"),
            "start_ns": np.array(starts, dtype=np.int64),
            "end_ns": np.array(ends, dtype=np.int64),
        }
    )
    return Timings(start_point_ns=start_point, max_threads=max_threads, records=records, skipped_lines=skipped)


def parse_cpu_log(path: Path | str) -> SampledLog:
    """CPU/memory log. Adds the number of active threads (threads whose CPU times changed since
    the previous sample) and the total number of threads, as mantidprofiler does."""
    start_epoch = None
    rows = []
    skipped = 0
    previous: dict[int, tuple[float, float]] = {}
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("START_TIME:"):
                start_epoch = float(line.split()[-1])
                continue
            fields = line.split(None, 4)
            try:
                t, cpu, rss, vms = (float(value) for value in fields[:4])
            except ValueError:
                skipped += 1
                continue
            threads = {
                int(tid): (float(user), float(system))
                for tid, user, system in _THREAD_RE.findall(fields[4] if len(fields) > 4 else "")
            }
            active = sum(1 for tid, times in threads.items() if previous.get(tid) != times)
            rows.append((t, cpu, rss, vms, active, len(threads)))
            previous = threads
    columns = ["t", "cpu_percent", "rss_mb", "vms_mb", "active_threads", "total_threads"]
    return SampledLog(start_epoch, pd.DataFrame(rows, columns=columns), skipped)


def parse_disk_log(path: Path | str) -> SampledLog:
    """Disk log: the four rates of each sample, in the unit mantidprofiler wrote them."""
    start_epoch = None
    rows = []
    skipped = 0
    with open(path) as handle:
        for line in handle:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("START_TIME:"):
                start_epoch = float(line.split()[-1])
                continue
            try:
                row = [float(value) for value in line.split()[:5]]
            except ValueError:
                row = []
            if len(row) < 5:
                skipped += 1
                continue
            rows.append(row)
    columns = ["t", "read_chars", "write_chars", "read_bytes", "write_bytes"]
    return SampledLog(start_epoch, pd.DataFrame(rows, columns=columns), skipped)
