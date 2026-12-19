"""Shared helpers for the tests: put src/ on the path and generate synthetic frame streams."""

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "src"))


class FrameSim:
    """Feeds a tracker or monitor with synthetic frames in virtual time.

    ``target`` needs ``update(now, face_present, blinked)``. Blinks are emitted at a steady
    rate while the face is present. ``run`` returns nothing; ``t`` is the current virtual time.
    """

    def __init__(self, target, start: float = 1000.0, fps: int = 30) -> None:
        self.target = target
        self.t = start
        self.fps = fps
        self._bpm = None
        self._next_blink = None

    def run(self, seconds: float, bpm: float = 15.0, face: bool = True, on_frame=None) -> None:
        if bpm != self._bpm:
            self._bpm = bpm
            self._next_blink = self.t + 60.0 / bpm if bpm > 0 else None
        for _ in range(round(seconds * self.fps)):
            self.t += 1.0 / self.fps
            blinked = False
            if self._next_blink is not None:
                interval = 60.0 / bpm
                if self.t >= self._next_blink:
                    blinked = face
                    self._next_blink += interval
                    while self._next_blink < self.t:  # Skip blinks missed while the face was lost.
                        self._next_blink += interval
            self.target.update(self.t, face, blinked)
            if on_frame is not None:
                on_frame(self.t)

    def skip_blink(self) -> None:
        """Drop the next scheduled blink, simulating one missed blink."""
        self._next_blink += 60.0 / self._bpm
