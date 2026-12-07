import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parent, Path(r"C:\FreightAgent\hermes-profiles\freight-automation\scripts")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _freight_job_runner import run_daily_learning

raise SystemExit(run_daily_learning())
