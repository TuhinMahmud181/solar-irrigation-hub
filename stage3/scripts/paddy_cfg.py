"""Harvest dates implied by the stage 1 crop calendar (transplant + field duration)."""
import sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "stage1" / "scripts"))
from config import SEASONS   # noqa: E402
def harvest_dates(year):
    return {s: pd.Timestamp(f"{year}-{v['transplant']}") + pd.Timedelta(days=sum(v["L"])) for s, v in SEASONS.items()}
