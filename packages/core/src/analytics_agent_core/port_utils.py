"""Port management utilities shared across UI and API services."""

import contextlib
import os
import signal
import subprocess

from dotenv import load_dotenv

from analytics_agent_core.settings import get_core_setting_section

load_dotenv()


def kill_port(port: int) -> None:
    """Terminate any process currently listening on the given port."""
    result = subprocess.run(["lsof", "-ti", f":{port}"], capture_output=True, text=True)
    for pid_str in result.stdout.strip().splitlines():
        with contextlib.suppress(ProcessLookupError, ValueError):
            os.kill(int(pid_str), signal.SIGTERM)


def killports() -> None:
    """Kill any processes on all default service ports."""
    ports = get_core_setting_section("ports")
    kill_port(int(ports.get("api", 8000)))
    kill_port(int(ports.get("ui", 8001)))
    kill_port(int(ports.get("redis", 6379)))
    kill_port(int(ports.get("chroma", 8011)))
    kill_port(int(ports.get("ldap", 3890)))


def run_redis() -> None:
    """Start a Redis server on the configured port."""
    ports = get_core_setting_section("ports")
    subprocess.run(["redis-server", "--port", str(ports.get("redis", 6379))], check=True)


def run_all() -> None:
    """Kill default ports then launch UI, API, Redis, Chroma, and LDAP in parallel."""
    killports()
    procs = [
        subprocess.Popen(["uv", "run", "ui"]),
        subprocess.Popen(["uv", "run", "api"]),
        subprocess.Popen(["uv", "run", "redis"]),
        subprocess.Popen(["uv", "run", "chroma"]),
        subprocess.Popen(["uv", "run", "ldap"]),
    ]
    try:
        for p in procs:
            p.wait()
    except KeyboardInterrupt:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait()
