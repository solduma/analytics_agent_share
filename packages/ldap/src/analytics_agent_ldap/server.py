"""Entry points for the local OpenLDAP development server."""

import subprocess
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def start() -> None:
    """Start the local OpenLDAP development server (ldap://localhost:3890)."""
    subprocess.run(["bash", str(_SCRIPTS / "start.sh")], check=True)


def stop() -> None:
    """Stop the local OpenLDAP development server."""
    subprocess.run(["bash", str(_SCRIPTS / "stop.sh")], check=True)
