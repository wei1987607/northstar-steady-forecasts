"""Sandbox entrypoint for Northstar Steady Forecasts.

make.fun runs this offline (no network, no secrets): it copies the
bind-by-receipt file PREDICTED.json from the repository root to the
output directory, where the scorer reads the predicted.gg handle and
signed bind order. Live trading happens outside the sandbox in
bot.py against api.predicted.gg.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def main() -> int:
    bot_dir = Path(os.environ.get("MAKEFUN_BOT_DIR", "/bot"))
    output_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    output_dir.mkdir(parents=True, exist_ok=True)
    src = bot_dir / "PREDICTED.json"
    if not src.is_file():
        print(f"PREDICTED.json missing in {bot_dir}", file=sys.stderr)
        return 1
    shutil.copyfile(src, output_dir / "PREDICTED.json")
    print("PREDICTED.json copied for northstar-steady-forecasts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
