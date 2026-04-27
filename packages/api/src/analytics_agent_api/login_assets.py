from pathlib import Path

_API_SRC = Path(__file__).resolve().parent

LOGIN_HTML_PATH = _API_SRC / "login.html"
LOGIN_STATIC_DIR = _API_SRC / "login_static"
LOGIN_PUBLIC_DIR = _API_SRC.parents[2] / "ui" / "src" / "analytics_agent_ui" / "public"
