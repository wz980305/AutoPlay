"""CarPlay ended from the box's own page (review 2026-12-27).

Whenever CarPlay was in use, that page answered 「请先断开」: to adding an iPhone, to another iPhone's turn, to deleting the
one in use, to the reset and to an upgrade. Nothing could disconnect it, so the owner took the iPhone off the Wi-Fi by
hand, and on the drive of 2026-12-20 it did not come back after the upgrade until the box had been unplugged.

The page leaves a request in the supervisor's directory (tmpfs) and the receiver, which looks every two seconds
(CarPlayServer.endAsked), ends the session. Nobody is invited while the request holds: until a moment, or until CarPlay
is asked for again on either page. An iPhone given the turn meanwhile (pairing-request.json) ends it as well.
"""
import secrets
import time
from pathlib import Path

import state as state_files

FILE = "release-request.json"   # run-receiver.py names it to the receiver
ENDING = 10                     # s the receiver may take: it looks every 2 s, then says goodbye to the iPhone


def ask(run, seconds=None):
    """End CarPlay, and invite nobody for `seconds` (None: until it is asked for)."""
    Path(run).mkdir(mode=0o700, parents=True, exist_ok=True)
    state_files.save_json(Path(run) / FILE, {"id": secrets.token_hex(8), "until": None if seconds is None else
                                             round(time.monotonic() + seconds, 3)}, sync=False)


def over(run):
    """What it was for is done, or given up."""
    (Path(run) / FILE).unlink(missing_ok=True)


def end(run, active, seconds=None, limit=ENDING, clock=time.monotonic, sleep=time.sleep):
    """End CarPlay and wait until it has; active() says whether it is in use. False when it did not end in time (the
    request is withdrawn then)."""
    ask(run, seconds)
    deadline = clock() + limit
    while active():
        if clock() >= deadline:
            over(run)
            return False
        sleep(0.2)
    return True
