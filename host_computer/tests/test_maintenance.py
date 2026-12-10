import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from rx75_host.configuration import load_settings
from rx75_host.models import GripperState, Sample, ToolSample
from rx75_host.services.monitor import Monitor
from rx75_host.services.reports import export_configuration, export_report


class MaintenanceTest(unittest.TestCase):
    def test_receive_rate_counts_only_valid_distinct_recent_samples(self):
        now = 3_000_000_000
        monitor = Monitor("simulator", load_settings("simulator"), clock=lambda: now)
        joints = (0.0,) * 7
        for stamp in (now - 40_000_000, now - 20_000_000, now, now, now - 10_000_000):
            monitor.ingest(Sample("left", "joints", joints, stamp))
        monitor.ingest(Sample("left", "joints", (0.0,), now + 1))
        self.assertEqual(monitor.receive_rates(), {"left": {"joints": 50.0}})
        now += 2_100_000_000
        self.assertEqual(monitor.receive_rates(), {})

    def test_config_copy_round_trips_and_snapshot_includes_tool_data(self):
        settings = load_settings("simulator")
        monitor = Monitor("simulator", settings, clock=lambda: 100_000_000)
        monitor.ingest_tool(ToolSample("left_gripper", GripperState(240, 60.0), 100_000_000))
        with TemporaryDirectory() as folder:
            config = Path(folder) / "config.json"
            export_configuration(config, {**settings, "scenario": "left_offline"})
            self.assertEqual(load_settings("simulator", config), settings)
            report = Path(folder) / "snapshot.json"
            export_report(report, monitor.snapshot(), monitor.display_statistics(), monitor.receive_rates())
            payload = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(payload["format_version"], 1)
        data = payload["snapshot"]["tools"]["left_gripper"]["groups"]["position"]["sample"]["data"]
        self.assertEqual(data, {"encoder": 240, "opening_percent": 60.0})
        self.assertEqual(payload["display_latency"]["unit"], "ms")


if __name__ == "__main__":
    unittest.main()
