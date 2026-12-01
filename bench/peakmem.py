"""Run a command and report the peak resident memory of its whole process tree (1 s polling).

Used for the memory figures in bench/RESULTS.md. psutil is not a project dependency::

    uv run --with psutil python bench/peakmem.py uv run python bench/run.py --sizes 10000 ...

Prints one ``PEAKMEM`` line: exit code, peak RSS of the tree, and the lowest system-wide
available memory seen during the run.
"""

import subprocess
import sys
import time

import psutil

proc = subprocess.Popen(sys.argv[1:])
root = psutil.Process(proc.pid)
peak = 0
low_free = 1 << 62
while proc.poll() is None:
    try:
        procs = [root, *root.children(recursive=True)]
        rss = sum(p.memory_info().rss for p in procs if p.is_running())
    except psutil.Error:
        rss = 0
    peak = max(peak, rss)
    low_free = min(low_free, psutil.virtual_memory().available)
    time.sleep(1)
print(
    f"PEAKMEM exit={proc.returncode} peak_rss_gb={peak / 2**30:.2f} "
    f"min_available_gb={low_free / 2**30:.2f} total_gb={psutil.virtual_memory().total / 2**30:.1f}",
    flush=True,
)
sys.exit(proc.returncode)
