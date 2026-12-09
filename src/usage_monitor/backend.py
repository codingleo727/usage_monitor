"""Asynchronous JSON protocol client; no blocking waits during monitoring."""

import json
from dataclasses import dataclass

from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSignal

from .usage import UsageError, parse_usage


@dataclass(frozen=True)
class WslConfig:
    distro: str = "Ubuntu"
    user: str = "leowe"
    codex_path: str = "/home/leowe/.local/bin/codex"

    def command(self) -> list[str]:
        return ["wsl.exe", "-d", self.distro, "-u", self.user, "--exec",
                self.codex_path, "app-server", "--listen", "stdio://"]


class UsageClient(QObject):
    received = pyqtSignal(object)
    failed = pyqtSignal(str)
    busy_changed = pyqtSignal(bool)

    def __init__(self, command: list[str], parent=None, timeout_ms=30_000):
        super().__init__(parent)
        self.command = command
        self.process = QProcess(self)
        # Do not retain or display potentially sensitive Codex diagnostics.
        self.process.setStandardErrorFile(QProcess.nullDevice())
        self.process.started.connect(self._initialize)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.errorOccurred.connect(self._process_error)
        self.process.finished.connect(self._finished)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(timeout_ms)
        self.timeout.timeout.connect(lambda: self._fail("Usage request timed out."))
        self.busy = False
        self.ready = False
        self.stopping = False
        self.buffer = bytearray()
        self.next_id = 0
        self.pending = None

    def refresh(self):
        if self.busy or self.stopping:
            return
        if self.process.state() != QProcess.ProcessState.NotRunning and not self.ready:
            return  # A failed process is still shutting down.
        self.busy = True
        self.busy_changed.emit(True)
        self.timeout.start()
        if self.ready:
            self._request("account/rateLimits/read")
        else:
            self.buffer.clear()
            self.process.start(self.command[0], self.command[1:])

    def _send(self, message):
        self.process.write((json.dumps(message) + "\n").encode("utf-8"))

    def _request(self, method, params=None):
        self.next_id += 1
        self.pending = (self.next_id, method)
        message = {"id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self._send(message)

    def _initialize(self):
        self._request("initialize", {"clientInfo": {
            "name": "usage_monitor", "version": "0.1.0"}})

    def _read(self):
        self.buffer.extend(bytes(self.process.readAllStandardOutput()))
        if len(self.buffer) > 1_048_576:
            self._fail("Usage response exceeded the size limit.")
            return
        while b"\n" in self.buffer:
            line, _, remaining = self.buffer.partition(b"\n")
            self.buffer = bytearray(remaining)
            if not line.strip():
                continue
            try:
                message = json.loads(line)
                if not isinstance(message, dict):
                    raise UsageError("Invalid Codex response.")
                if self.pending is None or message.get("id") != self.pending[0]:
                    continue  # Ignore unrelated notifications.
                if "error" in message:
                    raise UsageError("Codex could not read usage. Check your WSL Codex login.")
                method = self.pending[1]
                self.pending = None
                if method == "initialize":
                    if not isinstance(message.get("result"), dict):
                        raise UsageError("Invalid Codex initialization response.")
                    self._send({"method": "initialized"})
                    self.ready = True
                    self._request("account/rateLimits/read")
                else:
                    usage = parse_usage(message.get("result"))
                    self._complete()
                    self.received.emit(usage)
            except (ValueError, UnicodeError) as error:
                self._fail(str(error) if isinstance(error, UsageError)
                           else "Could not parse the Codex usage response.")
                return

    def _complete(self):
        self.timeout.stop()
        self.pending = None
        self.busy = False
        self.busy_changed.emit(False)

    def _fail(self, message):
        if self.stopping:
            return
        self.ready = False
        self._complete()
        self.process.kill()
        self.failed.emit(message)

    def _process_error(self, error):
        if self.busy:
            self._fail("Cannot communicate with Codex in WSL. Check the connection settings.")

    def _finished(self, *_):
        was_connected = self.ready
        self.ready = False
        if (self.busy or was_connected) and not self.stopping:
            self._fail("Codex disconnected. Retrying on the next refresh.")

    def stop(self):
        if self.stopping:
            return
        self.stopping = True
        self._complete()
        self.process.closeWriteChannel()
        # Bounded cleanup occurs only on explicit application exit.
        if not self.process.waitForFinished(1500):
            self.process.kill()
            self.process.waitForFinished(1000)
