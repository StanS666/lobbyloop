#!/usr/bin/env python3
"""Stand-in for adb used by unit tests. Records argv and fakes wakefulness."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def main() -> int:
    args = sys.argv[1:]
    log_path = os.environ.get("ADB_LOG")
    if log_path:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(" ".join(args) + "\n")
    state_path = Path(os.environ.get("ADB_FAKE_STATE", "")) if os.environ.get("ADB_FAKE_STATE") else None
    if args[:1] == ["connect"]:
        print(f"connected to {args[1] if len(args) > 1 else 'tv'}")
        return 0
    if "get-state" in args:
        print("device")
        return 0
    joined = " ".join(args)
    if state_path is not None and "dumpsys" not in args:
        if "KEYCODE_POWER" in args and os.environ.get("ADB_IGNORE_POWER") != "1":
            if state_path.exists():
                current = state_path.read_text(encoding="utf-8").strip() or "Awake"
            else:
                current = os.environ.get("ADB_FAKE_WAKE", "Awake") or "Awake"
            state_path.write_text("Asleep" if current.lower() == "awake" else "Awake", encoding="utf-8")
        elif "cmd power sleep" in joined or ("keyevent" in args and args[-1] == "KEYCODE_SLEEP"):
            state_path.write_text("Asleep", encoding="utf-8")
        elif "cmd power wakeup" in joined or ("keyevent" in args and args[-1] == "KEYCODE_WAKEUP"):
            state_path.write_text("Awake", encoding="utf-8")
    if "dumpsys" in args:
        if state_path is not None and state_path.exists():
            wake = state_path.read_text(encoding="utf-8").strip()
        else:
            wake = os.environ.get("ADB_FAKE_WAKE", "Awake")
        if wake:
            print(f"mWakefulness={wake}")
        return 0
    print("ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
