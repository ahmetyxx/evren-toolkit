"""Testleri calistirmak icin kucuk bir launcher (pytest dogrudan)."""
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
env = {"PYTHONPATH": str(root)}
p = subprocess.run([sys.executable, "-m", "pytest", "-q", *sys.argv[1:]], cwd=root)
raise SystemExit(p.returncode)
