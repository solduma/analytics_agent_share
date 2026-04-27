import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from simple_term_menu import TerminalMenu

from analytics_agent_core.port_utils import kill_port, killports
from analytics_agent_core.settings import get_core_setting_section

_MODULE_ORDER = ["UI", "API", "Redis", "Chroma", "LDAP"]

_logging_cfg = get_core_setting_section("logging")
_LOG_BASE = Path(_logging_cfg.get("log_path", "logs"))
_RUN_DIR = _LOG_BASE / f"qa_{datetime.now().strftime('%Y%m%dT%H%M%S')}"


def _log_path(name: str) -> Path:
    """Return the log file path for a named service within the current run directory."""
    return _RUN_DIR / f"{name.lower()}.log"


_MODULE_START_CMD: dict[str, list[str]] = {
    "UI": ["uv", "run", "ui"],
    "API": ["uv", "run", "api"],
    "Redis": ["uv", "run", "redis"],
    "Chroma": ["uv", "run", "chroma"],
    "LDAP": ["uv", "run", "ldap"],
}


def _get_ports() -> dict[str, int]:
    """Return the bound port for each service module."""
    ports = get_core_setting_section("ports")
    return {
        "UI": int(ports.get("ui", 8001)),
        "API": int(ports.get("api", 8000)),
        "Redis": int(ports.get("redis", 6379)),
        "Chroma": int(ports.get("chroma", 8011)),
        "LDAP": int(ports.get("ldap", 3890)),
    }


def _pids_on_port(port: int) -> list[str]:
    result = subprocess.run(["lsof", "-ti", f":{port}"], capture_output=True, text=True)
    return result.stdout.strip().splitlines()


def _wait_for_port(port: int, timeout: float = 20.0, interval: float = 0.5) -> bool:
    """Poll until a process binds the given port or timeout is reached. Returns True if port came up."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _pids_on_port(port):
            return True
        time.sleep(interval)
    return False


def get_service_statuses() -> dict[str, tuple[bool, list[str]]]:
    """Return active status and PID list for each service module."""
    ports = _get_ports()
    return {name: (bool(pids := _pids_on_port(port)), pids) for name, port in ports.items()}


def status_header() -> str:
    """Return a formatted status block showing active/inactive state for all modules."""
    ports = _get_ports()
    statuses = get_service_statuses()
    lines = ["  ── Service Status ──────────────────"]
    for name in _MODULE_ORDER:
        active, pids = statuses[name]
        port_label = f":{ports[name]:<5}"
        if active:
            pid_str = ", ".join(pids[:2])
            lines.append(f"  🟢  {name:<8} {port_label}  active  (pid {pid_str})")
        else:
            lines.append(f"  🔴  {name:<8} {port_label}  inactive")
    lines.append("  ────────────────────────────────────")
    return "\n".join(lines)


def run_command(command):
    """Run a shell command and wait for user input before returning to the menu."""
    try:
        print(f"\n🚀 Running: {command}\n")
        subprocess.run(command, shell=True, check=True)
        print("\n✅ Done.\n")
    except subprocess.CalledProcessError as e:
        print(f"\n❌ Error: {e}\n")
    except KeyboardInterrupt:
        print("\n⚠️  Stopped.\n")
    input("Press Enter to return to menu...")


def show_menu(options, title="Select an option"):
    """Display a terminal menu with a live status header and return the selected index, or None on ESC."""
    header = status_header()
    full_title = f"\n{header}\n\n  {title}  (ESC to go back)"
    menu = TerminalMenu(
        options,
        title=full_title,
        cycle_cursor=True,
        clear_screen=True,
        shortcut_key_highlight_style=("fg_cyan", "bold"),
        menu_cursor_style=("fg_green", "bold"),
        menu_highlight_style=("bg_gray", "fg_yellow"),
    )
    return menu.show()


def manual_menu():
    """Show the Manual submenu for toggling individual service modules on/off."""
    back_idx = len(_MODULE_ORDER)

    while True:
        statuses = get_service_statuses()
        options = []
        for i, name in enumerate(_MODULE_ORDER, 1):
            active, _ = statuses[name]
            icon = _MODULE_ICONS[name]
            options.append(f"[{i}] {icon}  {name}")
        options.append("[b] 🔙  Back")

        idx = show_menu(options, "🔍  Manual  (per module control)")
        if idx is None or idx == back_idx:
            return

        name = _MODULE_ORDER[idx]
        active, _ = statuses[name]
        ports = _get_ports()

        if active:
            kill_port(ports[name])
        else:
            with open(_log_path(name), "ab") as lf:
                subprocess.Popen(
                    _MODULE_START_CMD[name],
                    stdout=lf,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
            if not _wait_for_port(ports[name]):
                print(f"\n⚠️  {name} did not bind port {ports[name]} within 20s — check the log.\n")
                input("Press Enter to continue...")


def test_menu():
    """Show the test submenu for running unit or e2e tests."""
    options = [
        "[1] 🔬  Unit Test",
        "[2] 🌐  E2E Test",
        "[b] 🔙  Back",
    ]
    while True:
        idx = show_menu(options, "🧪  Test")
        if idx is None or idx == 2:
            return
        if idx == 0:
            run_command("uv run pytest tests/unit/")
        elif idx == 1:
            run_command("uv run pytest tests/e2e/")


_MODULE_ICONS: dict[str, str] = {
    "UI": "💻",
    "API": "🌐",
    "Redis": "💾",
    "Chroma": "🧠",
    "LDAP": "🔒",
}

_LOG_ICONS: dict[str, str] = {
    "all": "📋",
    **_MODULE_ICONS,
}


def kill_menu():
    """Show the Kill Ports submenu for terminating individual or all service ports."""
    while True:
        statuses = get_service_statuses()
        ports = _get_ports()
        active_count = sum(1 for name in _MODULE_ORDER if statuses[name][0])
        options = [f"[1] 💀  Kill All  ({active_count} active)"]
        for i, name in enumerate(_MODULE_ORDER, 2):
            active, _ = statuses[name]
            icon = _MODULE_ICONS[name]
            status_str = "active" if active else "inactive"
            options.append(f"[{i}] {icon}  {name:<8} :{ports[name]:<5}  {status_str}")
        options.append("[b] 🔙  Back")

        back_idx = len(_MODULE_ORDER) + 1
        idx = show_menu(options, "💀  Kill Ports")
        if idx is None or idx == back_idx:
            return

        if idx == 0:
            for port in ports.values():
                kill_port(port)
        else:
            kill_port(ports[_MODULE_ORDER[idx - 1]])


def logs_menu():
    """Show the Logs submenu for tailing per-module log files from the current run."""
    all_names = ["all", *_MODULE_ORDER]
    while True:
        options = []
        max_name_len = max(len(n) for n in all_names)
        for i, name in enumerate(all_names, 1):
            log = _log_path(name)
            icon = _LOG_ICONS.get(name, "📄")
            suffix = "  (no log yet)" if not log.exists() else ""
            options.append(f"[{i}] {icon}  {name:<{max_name_len}}{suffix}")
        options.append("[b] 🔙  Back")

        idx = show_menu(options, f"🪵  Logs  ({_RUN_DIR.name})")
        if idx is None or idx == len(all_names):
            return

        name = all_names[idx]
        log = _log_path(name)
        if log.exists():
            run_command(f"tail -f '{log}'")
        else:
            run_command(f"echo 'No log yet for {name} — start the service first'")


def main():
    """Entry point for the Analytics Agent interactive CLI menu."""
    _RUN_DIR.mkdir(parents=True, exist_ok=True)
    options = [
        "[1] 🚀  E2E QA  (Recommended)",
        "[2] 🔍  Manual  (per module control)",
        "[3] 🧪  Tests",
        "[4] 📜  Logs",
        "[5] 💀  Kill Ports",
        "[e] 🚪  Exit",
    ]
    while True:
        idx = show_menu(options, "🤖  Analytics Agent")
        if idx is None or idx == 5:
            killports()
            print("\nGoodbye! 👋\n")
            sys.exit(0)
        if idx == 0:
            _RUN_DIR.mkdir(parents=True, exist_ok=True)
            killports()
            for svc in _MODULE_ORDER:
                with open(_log_path(svc), "ab") as lf:
                    subprocess.Popen(
                        _MODULE_START_CMD[svc],
                        stdout=lf,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
            ports = _get_ports()
            for svc in _MODULE_ORDER:
                _wait_for_port(ports[svc])
        elif idx == 1:
            manual_menu()
        elif idx == 2:
            test_menu()
        elif idx == 3:
            logs_menu()
        elif idx == 4:
            kill_menu()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        killports()
        print("\nGoodbye! 👋\n")
        sys.exit(0)
