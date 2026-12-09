"""Shared, dependency-free WSL command configuration."""

from dataclasses import dataclass

# Fixed shell code only: user-provided paths are passed directly to wsl.exe.
# A login shell loads the Linux user's profile before resolving PATH.
DISCOVER_CODEX = '''
if command -v codex >/dev/null 2>&1; then
    exec codex app-server --listen stdio://
fi
for executable in "$HOME/.local/bin/codex" "$HOME/.npm-global/bin/codex"; do
    if [ -x "$executable" ]; then
        exec "$executable" app-server --listen stdio://
    fi
done
printf '%s\\n' 'Codex not found; install it in WSL or supply --codex-path.' >&2
exit 127
'''


@dataclass(frozen=True)
class WslConfig:
    distro: str | None = None
    user: str | None = None
    codex_path: str | None = None

    def command(self) -> list[str]:
        command = ["wsl.exe"]
        if self.distro:
            command.extend(["-d", self.distro])
        if self.user:
            command.extend(["-u", self.user])
        command.append("--exec")
        if self.codex_path:
            command.extend([self.codex_path, "app-server", "--listen", "stdio://"])
        else:
            command.extend(["sh", "-lc", DISCOVER_CODEX])
        return command


def add_connection_arguments(parser):
    parser.add_argument("--distro", help="WSL distribution (default: WSL's default)")
    parser.add_argument("--user", help="Linux user (default: the distribution's default)")
    parser.add_argument("--codex-path", help="Codex executable path (default: auto-discover in WSL)")
