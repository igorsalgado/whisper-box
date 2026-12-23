"""Exclusão entre inferências pesadas; os observadores continuam leves."""
import fcntl
import time
from contextlib import contextmanager

from .config import log


@contextmanager
def inference_slot(settings, engine=None, stop=None):
    """O SO libera a trava inclusive se um processo/container for interrompido."""
    with (settings.state / "inference.lock").open("a") as lock:
        waiting = False
        while True:
            if stop is not None and stop.is_set():
                raise SystemExit(0)
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if engine and not waiting:
                    log("inference_waiting", engine=engine)
                waiting = True
                if stop is None:
                    time.sleep(.2)
                else:
                    stop.wait(.2)
        try:
            if engine:
                log("inference_acquired", engine=engine)
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            if engine:
                log("inference_released", engine=engine)
