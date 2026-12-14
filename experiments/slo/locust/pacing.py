"""
Open-loop wait times for Locust users: the rate of a user does not depend on how fast the SUE answers

Locust's between(low, high) waits after a task is done, so a user starts its tasks every task time plus think time.
A slow SUE then gets fewer requests, and a setup that slows the shop down also lowers its own load. paced(low, high)
waits from the start of the last task instead: a user starts a task every low to high seconds, at random, however long
its tasks take. A task that takes longer than its interval delays only the next one, which starts right away, and the
schedule goes on from there without making up for it.

A data file of the spec, next to the locust files: Locust puts the folder of a locust file on sys.path.
"""

import random
import time
from collections.abc import Callable
from typing import Any

NEXT_START = "_paced_next_start"
"""The attribute of a user that holds when its current task was due to start, in time.monotonic() seconds"""


def paced(low: float, high: float) -> Callable[[Any], float]:
    """A wait_time that starts a task every low to high seconds, at random, counted from the start of the last one"""

    def wait_time(user: Any) -> float:
        now = time.monotonic()
        # before the first wait, the task that just ended started about now
        due = getattr(user, NEXT_START, now) + random.uniform(low, high)
        next_start = max(now, due)
        setattr(user, NEXT_START, next_start)
        return next_start - now

    return wait_time
