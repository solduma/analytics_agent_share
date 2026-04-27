"""Unit tests for OTP subprocess helper in login_router.py."""

import subprocess
from types import SimpleNamespace
from unittest.mock import patch

from analytics_agent_api.auth.login_router import _call_otp_subprocess


def test_call_otp_subprocess_returns_zero_on_success_stdout():
    """4.4: _call_otp_subprocess returns '0' when subprocess stdout is '0'."""
    completed = SimpleNamespace(stdout="0\n")
    env = {
        "OTP_JAR_PATH": "packages/api/lib/otp-cli.jar",
        "OTP_COMPANY_CODE": "tcapital",
        "OTP_ASSTSQ": "asstsq",
    }

    with (
        patch.dict("os.environ", env, clear=False),
        patch("subprocess.run", return_value=completed) as run_mock,
    ):
        result = _call_otp_subprocess(user_id="alice", otp="123456", client_ip="127.0.0.1")

    assert result == "0"
    run_mock.assert_called_once_with(
        [
            "java",
            "-jar",
            "packages/api/lib/otp-cli.jar",
            "tcapital",
            "alice",
            "123456",
            "asstsq",
            "127.0.0.1",
        ],
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_call_otp_subprocess_returns_6000_on_failure_stdout():
    """4.5: _call_otp_subprocess returns '6000' when subprocess stdout is '6000'."""
    completed = SimpleNamespace(stdout="6000\n")

    with patch("subprocess.run", return_value=completed):
        result = _call_otp_subprocess(user_id="alice", otp="000000", client_ip="127.0.0.1")

    assert result == "6000"


def test_call_otp_subprocess_returns_error_on_timeout():
    """4.6: _call_otp_subprocess returns 'error' when subprocess.run times out."""
    with patch("subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="java", timeout=10)):
        result = _call_otp_subprocess(user_id="alice", otp="000000", client_ip="127.0.0.1")

    assert result == "error"


def test_call_otp_subprocess_returns_error_on_exception():
    """4.6: _call_otp_subprocess returns 'error' when subprocess.run raises."""
    with patch("subprocess.run", side_effect=RuntimeError("boom")):
        result = _call_otp_subprocess(user_id="alice", otp="000000", client_ip="127.0.0.1")

    assert result == "error"
