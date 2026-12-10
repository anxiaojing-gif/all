import csv
from contextlib import contextmanager
import json
import os
import queue
from pathlib import Path
import tempfile
import threading

EVENT_FIELDS = ("timestamp", "arm", "code", "action", "detail", "raw_codes", "device_id", "source")


class EventJournal:
    def __init__(self, path):
        self.path = Path(path)
        self.error = None
        self._queue = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._write, name="RX75 event journal")
        self._thread.start()

    def submit(self, event):
        self._queue.put(event)

    def close(self):
        self._queue.put(None)
        self._thread.join()

    def _write(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8", buffering=1) as file:
                while (event := self._queue.get()) is not None:
                    file.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError as exc:
            self.error = str(exc)


@contextmanager
def atomic_output(path, *, encoding, newline=None):
    path = Path(path)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding=encoding, newline=newline, dir=path.parent, delete=False
        ) as file:
            temporary = Path(file.name)
            yield file
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def export_csv(path, events):
    with atomic_output(path, encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=EVENT_FIELDS)
        writer.writeheader()
        for event in events:
            row = dict(event)
            row["raw_codes"] = ", ".join(f"0x{code:X}" for code in event["raw_codes"])
            writer.writerow(row)
