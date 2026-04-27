"""Entry point for running the ChromaDB API server via `uv run chroma`."""

import sys
from pathlib import Path


def main() -> None:
    """Start the ChromaDB HTTP API server."""
    script_dir = Path(__file__).parent
    project_root = script_dir.parents[3]

    from analytics_agent_worker.agent.settings import get_worker_setting_section

    chroma_cfg = get_worker_setting_section("chroma")
    data_dir = Path(chroma_cfg.get("data_dir") or project_root / "db" / "chromadb" / "dev" / ".chroma_dev")
    host = chroma_cfg.get("host", "127.0.0.1")
    port = str(chroma_cfg.get("port", 8011))

    data_dir.mkdir(parents=True, exist_ok=True)

    print("Starting Chroma API server")
    print(f"  host: {host}")
    print(f"  port: {port}")
    print(f"  path: {data_dir}")

    from chromadb.cli.cli import app

    sys.argv = ["chroma", "run", "--host", host, "--port", port, "--path", str(data_dir)]
    app()


if __name__ == "__main__":
    main()
