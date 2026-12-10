"""Offscreen Qt checks; actual Windows tray integration also needs a manual check."""

import importlib.util
import os
import sys
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HAS_QT = importlib.util.find_spec("PyQt6") is not None
if HAS_QT:
    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QSystemTrayIcon

    from usage_monitor.app import REFRESH_MS, MonitorWindow
    from usage_monitor.backend import UsageClient
    from usage_monitor.config import WslConfig
    from usage_monitor.usage import Usage

    class FakeClient(QObject):
        received = pyqtSignal(object)
        failed = pyqtSignal(str)
        busy_changed = pyqtSignal(bool)

        def __init__(self):
            super().__init__()
            self.busy = False
            self.calls = 0
            self.stopped = False

        def refresh(self):
            self.calls += 1

        def stop(self):
            self.stopped = True


# Exercise the actual process transport with a local JSON server, not live credentials.
SERVER = '''
import json, sys, time
for line in sys.stdin:
    m = json.loads(line)
    if m['method'] == 'initialize':
        print(json.dumps({'id': m['id'], 'result': {}}), flush=True)
    elif m['method'] == 'account/rateLimits/read':
        MODE
'''
SUCCESS = """print(json.dumps({'id': m['id'], 'result': {'rateLimits': {
            'primary': {'windowDurationMins': 300, 'usedPercent': 25},
            'secondary': {'windowDurationMins': 10080, 'usedPercent': 60}
        }}}), flush=True)"""


@unittest.skipUnless(HAS_QT, "PyQt6 is not installed")
class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait_until(self, predicate):
        deadline = time.monotonic() + 4
        while not predicate() and time.monotonic() < deadline:
            QTest.qWait(10)
        self.assertTrue(predicate(), "Timed out waiting for Qt signal")

    def test_wsl_arguments_preserve_paths_without_shell(self):
        command = WslConfig("Ubuntu", "alice", "/home/alice/my codex").command()
        self.assertEqual(command[0], "wsl.exe")
        self.assertIn("/home/alice/my codex", command)

    def test_protocol_reuses_process_and_reads_consumption(self):
        client = UsageClient([sys.executable, "-u", "-c", SERVER.replace("MODE", SUCCESS)])
        self.addCleanup(client.stop)
        results, errors = [], []
        client.received.connect(results.append)
        client.failed.connect(errors.append)
        client.refresh()
        client.refresh()  # Overlapping requests are ignored.
        self.wait_until(lambda: bool(results or errors))
        self.assertEqual(errors, [])
        self.assertEqual(results, [Usage(25, 60)])
        client.refresh()
        self.wait_until(lambda: len(results) == 2)

    def test_timeout_and_malformed_response(self):
        for response in ("time.sleep(5)", "print('not-json', flush=True)",
                         "print(json.dumps({'id': m['id'], 'error': "
                         "{'message': 'SECRET'}}), flush=True)"):
            with self.subTest(response=response):
                client = UsageClient(
                    [sys.executable, "-u", "-c", SERVER.replace("MODE", response)],
                    timeout_ms=500,
                )
                errors = []
                client.failed.connect(errors.append)
                try:
                    client.refresh()
                    self.wait_until(lambda: bool(errors))
                    self.assertFalse(client.busy)
                    self.assertNotIn("SECRET", errors[0])
                finally:
                    client.stop()

    def test_missing_executable_reports_failure(self):
        client = UsageClient(["nonexistent-usage-monitor-executable"])
        self.addCleanup(client.stop)
        errors = []
        client.failed.connect(errors.append)
        client.refresh()
        self.wait_until(lambda: bool(errors))

    def test_window_refresh_stale_data_and_no_tray_close(self):
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=False):
            client = FakeClient()
            window = MonitorWindow(client)
            self.addCleanup(window.deleteLater)
            window.show()
            QTest.qWait(20)
            self.assertEqual(client.calls, 1)
            self.assertEqual(window.refresh_timer.interval(), REFRESH_MS)
            self.assertEqual(REFRESH_MS, 300000)
            self.assertIn("??%", window.labels[0].text())
            self.assertFalse(window.bars[0].isEnabled())
            client.received.emit(Usage(25, 60))
            timestamp = window.state.updated_at
            client.failed.emit("Offline")
            self.assertEqual(window.state.updated_at, timestamp)
            self.assertIn("Stale", window.status.text())
            self.assertEqual(window.labels[0].text(), "5-hour usage (Resets in unknown) - 25%")
            window.close()
            self.assertTrue(window.isVisible())
            window.refresh_timer.timeout.emit()
            self.assertEqual(client.calls, 2)
            with patch.object(QApplication, "quit") as quit_app:
                window.exit_action.trigger()
                quit_app.assert_called_once()
            self.assertTrue(client.stopped)

    def test_tray_close_restore_and_background_refresh(self):
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=True), \
                patch.object(QSystemTrayIcon, "show"):
            client = FakeClient()
            window = MonitorWindow(client)
            self.addCleanup(window.deleteLater)
            window.show()
            QTest.qWait(20)
            window.close()
            self.assertFalse(window.isVisible())
            self.assertFalse(client.stopped)
            window.refresh_timer.timeout.emit()
            self.assertEqual(client.calls, 2)
            window.restore()
            self.assertTrue(window.isVisible())
            window.hide()
            with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=False):
                window._check_tray()
                self.assertTrue(window.isVisible())
            window.refresh_timer.stop()
            window.tray_check.stop()
            window.hide()


    def test_manual_refresh_cooldown_and_inflight_guard(self):
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=False):
            client = FakeClient()
            window = MonitorWindow(client)
            self.addCleanup(window.deleteLater)
            QTest.qWait(20)
            with patch("usage_monitor.app.time.monotonic", return_value=100):
                window.refresh_button.click()
                self.assertEqual(client.calls, 2)
                self.assertFalse(window.refresh_button.isEnabled())
                window.manual_refresh()
                self.assertEqual(client.calls, 2)
            with patch("usage_monitor.app.time.monotonic", return_value=104.99):
                window.render()
                self.assertFalse(window.refresh_button.isEnabled())
            with patch("usage_monitor.app.time.monotonic", return_value=105):
                client.busy = True
                window.render()
                window.manual_refresh()
                self.assertFalse(window.refresh_button.isEnabled())
                self.assertEqual(client.calls, 2)
                client.busy = False
                client.failed.emit("Offline")
                self.assertTrue(window.refresh_button.isEnabled())
                window.refresh_button.click()
                self.assertEqual(client.calls, 3)
            window.refresh_timer.stop()
            window.display_timer.stop()
            window.tray_check.stop()

    def test_reset_titles_tick_without_fetching(self):
        with patch.object(QSystemTrayIcon, "isSystemTrayAvailable", return_value=False):
            client = FakeClient()
            window = MonitorWindow(client)
            self.addCleanup(window.deleteLater)
            with patch("usage_monitor.app.time.time", return_value=1000):
                client.received.emit(Usage(38, 88, 4660, 91000))
                self.assertEqual(window.labels[0].text(),
                                 "5-hour usage (Resets in 1h 1m) - 38%")
                self.assertEqual(window.labels[1].text(),
                                 "Weekly usage (Resets in 1d 1h 0m) - 88%")
            calls = client.calls
            with patch("usage_monitor.app.time.time", return_value=4661):
                window.render()
                self.assertEqual(window.labels[0].text(),
                                 "5-hour usage (Resets in 0s) - 38%")
            self.assertEqual(client.calls, calls)
            window.refresh_timer.stop()
            window.display_timer.stop()
            window.tray_check.stop()
