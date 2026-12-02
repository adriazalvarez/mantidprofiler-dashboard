"""Dummy algorithms with known costs, called like a typical script.

Needs no data. Run it with python, under mantidprofiler, or in the Workbench script editor. Linux only.
"""

import hashlib
import mmap
import os
import tempfile
import threading
import time
from contextlib import contextmanager

from mantid.api import AlgorithmFactory, AlgorithmManager, AlgoTimeRegister, PythonAlgorithm

MIB = 1024**2
BUSY = 0.5  # seconds of computing
FILE_MIB = 64  # size of the dummy file
MEMORY_MIB = 256  # memory held by DummyMemory
DATA_FILE = os.path.join(tempfile.gettempdir(), f"dummy_{os.getpid()}.bin")

notes = []  # one entry per algorithm executed
current = threading.local()


# ---------------------------------------------------------------- taking notes


def clocks():
    """Wall and CPU times (ns), bytes read and written, and memory in use (bytes), from the system."""
    with open("/proc/self/io") as f:
        io = dict(line.split(": ") for line in f.read().splitlines())
    with open("/proc/self/statm") as f:
        rss = int(f.read().split()[1]) * mmap.PAGESIZE
    return {
        "wall": time.time_ns(),
        "process_cpu": time.process_time_ns(),
        "thread_cpu": time.thread_time_ns(),
        "read": int(io["rchar"]),
        "written": int(io["wchar"]),
        "rss": rss,
    }


def execute(alg, parent=None):
    """Execute an algorithm and note the times just outside it."""
    outer = getattr(current, "note", None)
    note = {"name": alg.name(), "parent": parent, "thread": threading.get_ident(), "tid": threading.get_native_id()}
    current.note = note
    notes.append(note)
    note["outside_start"] = time.time_ns()
    try:
        alg.execute()
    finally:
        note["outside_end"] = time.time_ns()
        current.note = outer


@contextmanager
def noted():
    """Note the clocks just inside PyExec, at its start and end."""
    note = current.note
    note["inside_start"] = clocks()
    try:
        yield note
    finally:
        note["inside_end"] = clocks()


def compute(seconds):
    """Keep one CPU busy. Runs outside Python's lock, so threads compute in parallel."""
    buffer = bytes(MIB)
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        hashlib.sha256(buffer).digest()


# Dummy algorithms

class DummyGrandchild(PythonAlgorithm):
    """Computes."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            compute(BUSY)


class DummyChild(PythonAlgorithm):
    """Computes, then runs DummyGrandchild."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            compute(BUSY)
            execute(self.createChildAlgorithm("DummyGrandchild"), parent=self.name())


class DummyParent(PythonAlgorithm):
    """Computes, runs DummyChild, then sleeps in a section timed by hand (dummyTimer)."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted() as note:
            compute(BUSY)
            execute(self.createChildAlgorithm("DummyChild"), parent=self.name())
            begin = time.time_ns()
            time.sleep(BUSY)
            end = time.time_ns()
            AlgoTimeRegister.addTime("dummyTimer", begin, end)
            note["dummyTimer"] = [begin, end]


class DummyBackground(PythonAlgorithm):
    """Sleeps. Run on another thread during DummyParent, without being its child."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            time.sleep(BUSY)


class DummyWorker(PythonAlgorithm):
    """Computes for the given time."""

    def PyInit(self):
        self.declareProperty("Seconds", BUSY)

    def PyExec(self):
        with noted():
            compute(self.getProperty("Seconds").value)


class DummyParallel(PythonAlgorithm):
    """Runs two DummyWorker on each of up to four threads at once, its own included."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            threads = []
            for n in range(max(2, min(4, len(os.sched_getaffinity(0))))):
                workers = []
                for seconds in (0.4 + 0.06 * n, 0.43 + 0.06 * n): 
                    worker = self.createChildAlgorithm("DummyWorker")
                    worker.setProperty("Seconds", seconds)
                    workers.append(worker)
                threads.append(threading.Thread(target=self.loop, args=(workers,)))
            for thread in threads[1:]:
                thread.start()
            threads[0].run()  # on this thread
            for thread in threads[1:]:
                thread.join()

    def loop(self, workers):
        """The work of one thread."""
        for worker in workers:
            execute(worker, parent=self.name())


class DummyWrite(PythonAlgorithm):
    """Writes the dummy file with plain system calls."""

    def PyInit(self):
        pass

    def PyExec(self):
        block = os.urandom(4 * MIB)
        with noted():
            file = os.open(DATA_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC)
            for _ in range(FILE_MIB // 4):
                os.write(file, block)
                time.sleep(0.03)
            os.close(file)


class DummyRead(PythonAlgorithm):
    """Reads the dummy file with plain system calls."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            file = os.open(DATA_FILE, os.O_RDONLY)
            while os.read(file, 4 * MIB):
                time.sleep(0.03)
            os.close(file)


class DummyMemory(PythonAlgorithm):
    """Takes memory, holds it, and gives it back."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted() as note:
            block = mmap.mmap(-1, MEMORY_MIB * MIB)  # from the system, so that closing it frees it
            for i in range(MEMORY_MIB):
                block[i * MIB : (i + 1) * MIB] = b"\1" * MIB
            note["hold_start"] = clocks()
            time.sleep(BUSY)
            note["hold_end"] = clocks()
            block.close()


class DummyFails(PythonAlgorithm):
    """Computes, then raises an error."""

    def PyInit(self):
        pass

    def PyExec(self):
        with noted():
            compute(BUSY)
            raise RuntimeError("deliberate error")


ALGORITHMS = (
    DummyGrandchild,
    DummyChild,
    DummyParent,
    DummyBackground,
    DummyWorker,
    DummyParallel,
    DummyWrite,
    DummyRead,
    DummyMemory,
    DummyFails,
)


# ---------------------------------------------------------------- the script


def call(name):
    """Create an algorithm by name and execute it."""
    alg = AlgorithmManager.createUnmanaged(name)
    alg.initialize()
    alg.setRethrows(True)
    execute(alg)


def main():
    """Load, reduce, fit and save, with pauses in between."""
    for algorithm in ALGORITHMS:
        AlgorithmFactory.subscribe(algorithm)
    notes.clear()

    # the raw data
    time.sleep(0.5)
    call("DummyWrite")
    time.sleep(0.3)
    call("DummyRead")

    # the reduction, while something else runs in the background
    time.sleep(0.4)
    background = threading.Timer(0.2, call, args=("DummyBackground",))
    background.start()
    call("DummyParent")
    background.join()
    time.sleep(0.3)
    call("DummyMemory")

    # the fits, the first of which goes wrong
    time.sleep(0.5)
    try:
        call("DummyFails")
    except RuntimeError as error:
        print("DummyFails:", error)
    time.sleep(0.3)
    call("DummyParallel")

    # the result
    time.sleep(0.4)
    call("DummyWrite")
    time.sleep(0.5)

    os.remove(DATA_FILE)


if __name__ == "__main__" or "codeeditor" in __name__:  # the latter in the Workbench script editor
    main()
