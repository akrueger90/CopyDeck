"""Telling when drives come and go."""
import select
import threading
import time
from typing import Callable

RESUME_CHECK_SECONDS = 5


def _time_asleep() -> float:
    # Only BOOTTIME keeps counting while the device sleeps
    return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)


def watch(on_change: Callable[[], None], stop: threading.Event) -> None:
    """Call on_change after every change of the mounted drives and after the
    device wakes up, until stop is set. Runs in its own thread.

    The kernel flags /proc/self/mounts when the mount table changes. Unlike
    drive events on D-Bus, this comes once a drive can really be used, or no
    longer can.
    """
    with open("/proc/self/mounts", "rb") as mounts:
        poller = select.poll()
        poller.register(mounts, select.POLLPRI | select.POLLERR)
        asleep = _time_asleep()
        while not stop.is_set():
            changed = bool(poller.poll(RESUME_CHECK_SECONDS * 1000))
            woke_up = _time_asleep() - asleep > 1
            asleep = _time_asleep()
            if stop.is_set():
                break
            if changed:
                time.sleep(0.3)  # mounts often come in groups
            if changed or woke_up:
                on_change()
