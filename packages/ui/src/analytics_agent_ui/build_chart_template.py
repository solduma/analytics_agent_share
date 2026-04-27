import subprocess
from pathlib import Path


def main() -> None:
    """Build the Chart.js custom element bundles for Chainlit."""
    root = Path(__file__).resolve().parents[2] / "chart_template"
    subprocess.run(["npm", "run", "build"], cwd=root, check=True)
    subprocess.run(["npm", "run", "build:custom-elements"], cwd=root, check=True)


if __name__ == "__main__":
    main()
