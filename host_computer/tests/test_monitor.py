import csv
import json
from pathlib import Path
import tempfile
import unittest

from rx75_host.configuration import load_settings
from rx75_host.models import Sample
from rx75_host.services.monitor import Monitor
from rx75_host.sources.simulator import SimulatorSource


class MonitorTest(unittest.TestCase):
    def setUp(self):
        self.now = 1_000_000_000
        self.settings = load_settings("simulator")
        self.monitor = Monitor("simulator", self.settings, clock=lambda: self.now)
        self.source = SimulatorSource(self.settings, self.monitor.ingest)

    def emit(self, scenario="normal", after_ms=0):
        self.now += after_ms * 1_000_000
        self.source.set_scenario(scenario)
        self.source._emit(self.now, 1_000_000_000)

    def test_left_disconnect_and_recovery_are_independent(self):
        self.emit()
        self.assertEqual(self.monitor.snapshot()["arms"]["left"]["self_check"], "pass")

        self.emit("left_offline", after_ms=350)
        state = self.monitor.snapshot()
        self.assertEqual(state["arms"]["left"]["status"], "stale")
        self.assertIn("ARM-001", {fault["code"] for fault in state["arms"]["left"]["faults"]})
        self.assertEqual(state["arms"]["right"]["self_check"], "pass")

        self.emit(after_ms=20)
        state = self.monitor.snapshot()
        self.assertEqual(state["arms"]["left"]["self_check"], "pass")
        self.assertEqual(state["arms"]["left"]["faults"], [])
        self.assertIn(("left", "ARM-001", "cleared"), {
            (event["arm"], event["code"], event["action"]) for event in state["events"]
        })

    def test_wrench_and_joint_alarms(self):
        self.emit()
        self.emit("right_force_loss", after_ms=350)
        arms = self.monitor.snapshot()["arms"]
        self.assertEqual(arms["right"]["status"], "online")
        self.assertEqual(arms["right"]["streams"]["wrench"]["status"], "stale")
        self.assertEqual([item["code"] for item in arms["right"]["faults"]], ["FT-001"])

        self.emit("left_joint_fault", after_ms=20)
        fault, = self.monitor.snapshot()["arms"]["left"]["faults"]
        self.assertEqual((fault["code"], fault["raw_codes"]), ("ARM-004", (0xF001,)))
        self.emit("left_near_limit", after_ms=20)
        fault, = self.monitor.snapshot()["arms"]["left"]["faults"]
        self.assertEqual(fault["code"], "ARM-002")

    def test_logs_transient_errors_without_snapshot(self):
        self.emit()
        self.emit("left_joint_fault", after_ms=1)
        self.emit(after_ms=1)
        events = self.monitor.snapshot()["events"]
        self.assertEqual([event["action"] for event in events if event["code"] == "ARM-004"],
                         ["raised", "cleared"])

    def test_does_not_clear_old_code_on_loss_and_rejects_old_sample(self):
        self.emit("left_joint_fault")
        self.monitor.snapshot()
        self.emit("left_offline", after_ms=350)
        self.monitor.ingest(Sample("left", "joint_errors", (0,) * 7, 999_999_999))
        faults = self.monitor.snapshot()["arms"]["left"]["faults"]
        self.assertIn(("ARM-004", (0xF001,)), {(f["code"], f["raw_codes"]) for f in faults})

    def test_ros_delivery_is_unverified_and_disabled_force_has_no_alarm(self):
        settings = load_settings("ros2")
        monitor = Monitor("ros2", settings, clock=lambda: self.now)
        for stream, values in (("joints", (0,) * 7), ("joint_errors", (0,) * 7), ("arm_errors", ())):
            monitor.ingest(Sample("left", stream, values, self.now))
        left = monitor.snapshot()["arms"]["left"]
        self.assertEqual(left["status"], "receiving")
        self.assertEqual(left["self_check"], "unverified")
        self.assertEqual(left["streams"]["wrench"]["status"], "unsupported")
        self.assertEqual(left["power_status"], "unknown")

    def test_display_statistics_counts_each_sample_once(self):
        self.emit()
        joints = self.monitor.snapshot()["arms"]["left"]["streams"]["joints"]
        self.now += 80_000_000
        display = {"arms": {"left": {"streams": {"joints": joints}}}}
        self.monitor.record_display(display)
        self.now += 40_000_000
        self.monitor.record_display(display)
        stats = self.monitor.display_statistics()["left"]
        self.assertEqual((stats["count"], stats["max_ms"], stats["p99_ms"]), (1, 80.0, 80.0))

    def test_event_journal_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            journal, export = (Path(tmp) / name for name in ("events.jsonl", "events.csv"))
            monitor = Monitor("simulator", self.settings, journal, clock=lambda: self.now)
            try:
                source = SimulatorSource(self.settings, monitor.ingest)
                source.set_scenario("left_joint_fault")
                source._emit(self.now, self.now)
                monitor.snapshot()
                monitor.export_events(export)
            finally:
                monitor.close()
            events = [json.loads(line) for line in journal.read_text(encoding="utf-8").splitlines()]
            fault = next(event for event in events if event["code"] == "ARM-004")
            self.assertEqual(fault["raw_codes"], [0xF001])
            with export.open(encoding="utf-8-sig", newline="") as file:
                fault = next(event for event in csv.DictReader(file) if event["code"] == "ARM-004")
            self.assertEqual(fault["raw_codes"], "0xF001")


if __name__ == "__main__":
    unittest.main()
