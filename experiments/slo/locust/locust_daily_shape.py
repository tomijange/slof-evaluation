"""
DRAFT. A daily load curve for the shop: the users follow daily_load.json hour by hour instead of a fixed count

Locust uses a LoadTestShape of any of its locust files and then ignores --users and --spawn-rate, also with
--autostart, as oxn starts it. The day is replayed over the same minutes of the run as the intensity of the carbon_*
treatments, so hour h of the load meets hour h of the grid. Before the replay the load holds the first hour, after it
the last, until --run-time ends the run.

The times in daily_load.json belong to its run_time. The shape scales them by the --run-time Locust gets, so a run
sped up with --time-factor keeps the load in step with the treatments. The hours are steps, like the hourly intensity
with interpolation: step.

Add this file to locust_files next to the files with the user classes, and daily_load.json to data_files. The
browser users of locust_otel_demo.py have a fixed_count and run in every hour; the shape sets the total.
"""

import json
import re
from pathlib import Path
from typing import Optional, Tuple

from locust import LoadTestShape

CURVE = Path(__file__).with_name("daily_load.json")


def seconds(text: str) -> float:
    """Seconds of a duration like 70m, 1h10m or 30s"""
    parts = re.fullmatch(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?", text.strip())
    if not parts or not any(parts.groups()):
        raise ValueError(f"Expected a duration like 1h10m, got {text}")
    hours, minutes, secs = (int(part or 0) for part in parts.groups())
    return hours * 3600 + minutes * 60 + secs


class DailyLoad(LoadTestShape):
    def __init__(self) -> None:
        super().__init__()
        self.curve = json.loads(CURVE.read_text())
        self.hourly = [float(share) for share in self.curve["hourly"]]
        if len(self.hourly) != 24:
            raise ValueError(f"{CURVE.name}: expected 24 hourly shares, got {len(self.hourly)}")
        self.scale: Optional[float] = None

    def _scale(self) -> float:
        """How much shorter this run is than the run_time of the curve, 1 for a full run"""
        if self.scale is None:
            run_time = getattr(self.runner.environment.parsed_options, "run_time", None) if self.runner else None
            self.scale = run_time / seconds(self.curve["run_time"]) if run_time else 1.0
        return self.scale

    def users_at(self, t: float) -> int:
        """The users t seconds into the run"""
        scale = self._scale()
        start = seconds(self.curve["start"]) * scale
        hour_length = seconds(self.curve["replay_over"]) * scale / 24
        hour = min(max(int((t - start) // hour_length), 0), 23)
        return max(1, round(self.hourly[hour] * self.curve["peak_users"]))

    def tick(self) -> Optional[Tuple[int, float]]:
        # --run-time stops the run, so the shape never ends it itself
        return self.users_at(self.get_run_time()), float(self.curve["spawn_rate"])
