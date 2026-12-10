from contextlib import closing
import threading
import time

from ...models import ToolSample


class PollingTool:
    """Own one transport for the lifetime of a polling session."""

    def __init__(self, device_id, settings, connect, read, on_sample, on_error):
        self.device_id = device_id
        self.settings = settings
        self.connect = connect
        self.read = read
        self.on_sample = on_sample
        self.on_error = on_error
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name=self.device_id, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def _run(self):
        period = self.settings["poll_ms"] / 1000
        while not self._stop.is_set():
            try:
                with closing(self.connect(self.settings)) as transport:
                    while not self._stop.is_set():
                        started = time.monotonic()
                        for data in self.read(transport, self.settings):
                            if self._stop.is_set():
                                return
                            self.on_sample(ToolSample(self.device_id, data, time.monotonic_ns()))
                        self.on_error(self.device_id, None)
                        self._stop.wait(max(0, period - (time.monotonic() - started)))
            except (OSError, RuntimeError, ValueError, ImportError) as error:
                self.on_error(self.device_id, str(error))
                self._stop.wait(max(period, 0.5))
