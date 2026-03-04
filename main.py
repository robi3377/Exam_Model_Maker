"""
Exam Model Generator — Project Launcher

Usage (from project root):
    python main.py

The server will start at http://localhost:8000
"""
import subprocess
import sys
import os
from pathlib import Path

BACKEND_DIR = Path(__file__).parent / "backend"


if __name__ == "__main__":
    os.chdir(BACKEND_DIR)
    subprocess.run(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--reload",
            "--host",
            "0.0.0.0",
            "--port",
            "8000",
        ],
        check=True,
    )
