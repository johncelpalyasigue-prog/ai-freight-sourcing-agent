import sys
from pathlib import Path

for _p in (Path(__file__).resolve().parent, Path(r"C:\FreightAgent\hermes-profiles\freight-automation\scripts")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from _freight_job_runner import run_alibaba_autochat

raise SystemExit(run_alibaba_autochat())
