"""Small Windows window and tray UI."""

import argparse
import math
import sys
import time

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QLabel, QMainWindow, QMenu, QProgressBar, QPushButton, QSystemTrayIcon,
    QVBoxLayout, QWidget,
)

from .backend import UsageClient
from .config import WslConfig, add_connection_arguments
from .usage import UsageState, reset_countdown

REFRESH_MS = 5 * 60 * 1000
MANUAL_COOLDOWN_SECONDS = 5


def app_icon():
    pixmap = QPixmap(32, 32)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#182332"))
    painter.drawRoundedRect(0, 0, 32, 32, 7, 7)
    painter.setBrush(QColor("#62d4b2"))
    painter.drawRoundedRect(6, 8, 20, 6, 2, 2)
    painter.drawRoundedRect(6, 18, 13, 6, 2, 2)
    painter.end()
    return QIcon(pixmap)


class MonitorWindow(QMainWindow):
    def __init__(self, client):
        super().__init__()
        self.client = client
        self.state = UsageState()
        self.exiting = False
        self.refresh_available_at = 0.0
        self.setWindowTitle("Codex Usage")
        self.setWindowIcon(app_icon())
        self.setMinimumWidth(360)
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        self.labels = []
        self.bars = []
        for title in ("5-hour", "Weekly"):
            label = QLabel(f"{title} usage (Resets in unknown) - ??%")
            bar = QProgressBar()
            bar.setRange(0, 1000)
            bar.setTextVisible(False)
            bar.setFixedHeight(14)
            bar.setAccessibleName(f"{title} usage consumed")
            bar.setEnabled(False)
            bar.reset()
            layout.addWidget(label)
            layout.addWidget(bar)
            self.labels.append(label)
            self.bars.append(bar)
        self.status = QLabel("Waiting for usage…")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.refresh_button = QPushButton("Refresh")
        self.refresh_button.clicked.connect(self.manual_refresh)
        layout.addWidget(self.refresh_button)
        self.setCentralWidget(content)

        self.exit_action = QAction("Exit", self)
        self.exit_action.triggered.connect(self.exit_app)
        self.menuBar().addMenu("App").addAction(self.exit_action)
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.tray.setToolTip("Codex Usage")
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Show usage", self.restore)
        self.tray_menu.addSeparator()
        self.tray_menu.addAction(self.exit_action)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._activated)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()

        self.client.received.connect(self._received)
        self.client.failed.connect(self._failed)
        self.client.busy_changed.connect(lambda _: self.render())
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setInterval(REFRESH_MS)
        self.refresh_timer.timeout.connect(self.client.refresh)
        self.refresh_timer.start()
        self.tray_check = QTimer(self)
        self.tray_check.setInterval(5000)
        self.tray_check.timeout.connect(self._check_tray)
        self.tray_check.start()
        self.display_timer = QTimer(self)
        self.display_timer.setInterval(250)
        self.display_timer.timeout.connect(self.render)
        self.display_timer.start()
        QTimer.singleShot(0, self.client.refresh)

    def _received(self, usage):
        self.state.accept(usage)
        self.render()

    def _failed(self, message):
        self.state.fail(message)
        self.render()

    def manual_refresh(self):
        if self.exiting or self.client.busy or time.monotonic() < self.refresh_available_at:
            return
        self.refresh_available_at = time.monotonic() + MANUAL_COOLDOWN_SECONDS
        self.client.refresh()
        self.render()

    def render(self):
        cooldown = max(0, math.ceil(self.refresh_available_at - time.monotonic()))
        self.refresh_button.setEnabled(not self.client.busy and cooldown == 0)
        self.refresh_button.setText(
            f"Refresh ({cooldown}s)" if cooldown else
            "Refreshing…" if self.client.busy else "Refresh"
        )
        if self.state.usage is not None:
            for label, bar, title, value, resets_at in zip(
                self.labels, self.bars, ("5-hour", "Weekly"),
                (self.state.usage.five_hour, self.state.usage.weekly),
                (self.state.usage.five_hour_resets_at, self.state.usage.weekly_resets_at),
            ):
                countdown = reset_countdown(resets_at, time.time())
                label.setText(f"{title} usage (Resets in {countdown}) - {value:g}%")
                bar.setEnabled(True)
                bar.setValue(round(value * 10))
                bar.setAccessibleDescription(f"{value:g}% consumed")
        if self.state.updated_at:
            text = "Last updated: " + self.state.updated_at.strftime("%Y-%m-%d %H:%M:%S %Z")
            if self.state.error:
                text = "Stale · " + text + "\n" + self.state.error
        else:
            text = self.state.error or "Waiting for usage…"
        if self.client.busy:
            text += "\nUpdating…"
        self.status.setText(text)
        self.tray.setToolTip("\n".join(label.text() for label in self.labels))

    def _check_tray(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            if not self.tray.isVisible():
                self.tray.show()
        elif not self.isVisible() and not self.exiting:
            self.restore()

    def _activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def restore(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def closeEvent(self, event):
        if self.exiting:
            event.accept()
            return
        event.ignore()
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
            self.hide()
        else:
            self.status.setText(self.status.text() + "\nTray unavailable; use App → Exit to quit.")

    def exit_app(self):
        self.exiting = True
        self.refresh_timer.stop()
        self.tray_check.stop()
        self.display_timer.stop()
        self.tray.hide()
        self.client.stop()
        QApplication.instance().quit()


def main():
    parser = argparse.ArgumentParser(description="Monitor consumed Codex usage from WSL.")
    add_connection_arguments(parser)
    args = parser.parse_args()
    app = QApplication([sys.argv[0]])
    app.setApplicationName("Codex Usage Monitor")
    app.setQuitOnLastWindowClosed(False)
    client = UsageClient(WslConfig(args.distro, args.user, args.codex_path).command())
    app.aboutToQuit.connect(client.stop)
    window = MonitorWindow(client)
    window.show()
    return app.exec()
