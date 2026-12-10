"""Check actual hand_tool code against an SDK substitute; no hardware is used."""

import os
from pathlib import Path
import subprocess
import sys
import unittest

BINARY = str(Path(sys.argv.pop(1)).resolve())


class HandToolTest(unittest.TestCase):
    def run_tool(self, action="open", ip="192.0.2.10", port="8080", failure="", extra=None):
        env = dict(os.environ, PA2_TEST_FAILURE=failure)
        return subprocess.run(
            [BINARY, action, ip, port, *(extra or [])], env=env, text=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
            timeout=5,
        )

    def test_open_register_protocol(self):
        result = self.run_tool()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "connect 192.0.2.10 8080", "modbus 1 115200 500", "usleep 100000",
            "Executing OPEN...",
            "write 1 1 0410 1720", "write 1 1 0411 1720",
            "write 1 1 0412 1720", "write 1 1 0413 1720",
            "write 1 1 0414 1400", "write 1 1 0415 875",
            "disconnect", "destroy",
        ])

    def test_close_register_protocol(self):
        result = self.run_tool("close", "192.0.2.20", "9000")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "connect 192.0.2.20 9000", "modbus 1 115200 500", "usleep 100000",
            "Executing CLOSE...",
            "write 1 1 0410 1000", "write 1 1 0411 1000",
            "write 1 1 0412 1000", "write 1 1 0413 900", "sleep 1",
            "write 1 1 0414 1300", "write 1 1 0415 1000",
            "disconnect", "destroy",
        ])

    def test_reference_test_action_defaults(self):
        result = self.run_tool("test")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [
            "connect 192.0.2.10 8080", "modbus 1 115200 50", "Executing TEST...",
            "--thumb1 (0x0414) = 1720", "write 1 1 0414 1720",
            "disconnect", "destroy",
        ])

    def test_reference_test_action_custom_values(self):
        result = self.run_tool("test", extra=["-i", "1", "2", "3", "4", "5", "6"])
        self.assertEqual(result.returncode, 0, result.stderr)
        protocol = [line for line in result.stdout.splitlines()
                    if line.startswith(("write ", "sleep "))]
        self.assertEqual(protocol, [
            "write 1 1 0410 1", "write 1 1 0411 2", "write 1 1 0412 3",
            "write 1 1 0413 4", "sleep 2",
            "write 1 1 0414 5", "write 1 1 0415 6",
        ])

    def test_each_finger_writes_only_its_register(self):
        for option, register in [("--little", "0410"), ("--ring", "0411"),
                                 ("--middle", "0412"), ("--index", "0413"),
                                 ("--thumb1", "0414"), ("--thumb2", "0415")]:
            with self.subTest(option=option):
                result = self.run_tool("test", extra=[option, "1720"])
                self.assertEqual(result.returncode, 0, result.stderr)
                writes = [line for line in result.stdout.splitlines() if line.startswith("write ")]
                self.assertEqual(writes, [f"write 1 1 {register} 1720"])
                self.assertNotIn("sleep ", result.stdout)

    def test_named_fingers_are_written_in_finger_order(self):
        result = self.run_tool("test", extra=[
            "--thumb2", "1100", "--index", "900", "--little", "1000",
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        protocol = [line for line in result.stdout.splitlines()
                    if line.startswith(("write ", "sleep "))]
        self.assertEqual(protocol, [
            "write 1 1 0410 1000", "write 1 1 0413 900",
            "sleep 2", "write 1 1 0415 1100",
        ])

    def test_invalid_test_values_never_connect(self):
        for values in (["-i", "1", "2"], ["--", "1", "2", "3", "4", "5", "6"],
                       ["-i", "1", "2", "3", "4", "65536", "6"],
                       ["--thumb1"], ["--thumb1", "-1"], ["--thumb1", "1720junk"],
                       ["--thumb1", "1720", "--thumb1", "1000"],
                       ["--thumb1", "65536"], ["--thumb1", ""]):
            with self.subTest(values=values):
                result = self.run_tool("test", extra=values)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_selected_finger_failure_stops_and_cleans_up(self):
        result = self.run_tool("test", failure="write",
                               extra=["--thumb1", "1720", "--thumb2", "1100"])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("write 1 1 0414 1720", result.stdout)
        self.assertNotIn("write 1 1 0415", result.stdout)
        self.assertEqual(result.stdout.splitlines()[-2:], ["disconnect", "destroy"])

    def test_invalid_input_never_connects(self):
        for action, ip, port in [
            ("invalid", "192.0.2.10", "8080"),
            ("open; echo injected", "192.0.2.10", "8080"),
            ("open", "192.0.2.10", "0"),
            ("open", "192.0.2.10", "65536"),
            ("open", "192.0.2.10", "8080junk"),
            ("open", "192.0.2.10", ""),
            ("open", "", "8080"),
        ]:
            with self.subTest(action=action, ip=ip, port=port):
                result = self.run_tool(action, ip, port)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, "")

    def test_connection_failures_never_write(self):
        for failure in ("init", "connect", "invalid_handle", "modbus"):
            with self.subTest(failure=failure):
                result = self.run_tool(failure=failure)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("write ", result.stdout)

    def test_failed_write_stops_action_and_cleans_up(self):
        for action in ("open", "close"):
            with self.subTest(action=action):
                result = self.run_tool(action, failure="write")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"write 1 1 0410 {1720 if action == 'open' else 1000}", result.stdout)
                self.assertNotIn("write 1 1 0411", result.stdout)
                self.assertTrue(result.stdout.endswith("disconnect\ndestroy\n"))


if __name__ == "__main__":
    unittest.main()
