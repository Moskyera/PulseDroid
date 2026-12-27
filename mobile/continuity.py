"""Use Linux suspend-aware elapsed time when the host exposes it."""
import time


def clocks():
    active = time.monotonic()
    try:
        elapsed = time.clock_gettime(time.CLOCK_BOOTTIME)
    except (AttributeError, OSError, ValueError):
        return active, None
    return elapsed, elapsed - active


class ResumeWatch:
    """Distinguish a scheduling pause from kernel-reported suspend time."""
    def __init__(self):
        self.previous = self.offset = None

    def update(self, elapsed, offset):
        gap = elapsed - self.previous if self.previous is not None else 0
        slept = offset - self.offset if self.offset is not None and offset is not None else 0
        self.previous, self.offset = elapsed, offset
        return max(0, gap), max(0, slept)
