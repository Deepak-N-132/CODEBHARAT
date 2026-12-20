"""Run the disposable test_seed_app HTTP server on port 8001 (avoids colliding with FastAPI on 8000)."""

import os
import sys
from http.server import HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEST_SEED_DIR = ROOT / "test_seed_app"

if not (TEST_SEED_DIR / "shop.db").is_file():
    print("Seeding test_seed_app first...")
    import subprocess

    subprocess.check_call([sys.executable, str(TEST_SEED_DIR / "seed.py")])

sys.path.insert(0, str(TEST_SEED_DIR))
os.chdir(TEST_SEED_DIR)

import app as seed_app  # noqa: E402

if __name__ == "__main__":
    port = int(os.environ.get("SEED_APP_PORT", "8001"))
    print(f"Disposable seed app running on http://127.0.0.1:{port}")
    HTTPServer(("127.0.0.1", port), seed_app.H).serve_forever()
