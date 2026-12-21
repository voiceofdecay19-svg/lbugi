import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
(root / "config").mkdir(exist_ok=True)

print("Installing requirements...")
subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(root / "requirements.txt")], check=True)

print("Installing Playwright browser (Chromium)...")
subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=True)

print("\n✅ Setup complete! Run 'python main.py' to start HEXED.")
print("   First launch asks for your Gemini key (and an optional OpenRouter key).")
