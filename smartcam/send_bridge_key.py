"""
Sends ONLY the bridge key to fedora over Taildrop, where JARVIS reads it, then deletes the local copy.
Never prints the key. Run once Tailscale is connected:  py smartcam\\send_bridge_key.py
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bridge  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
path = os.path.join(HERE, "bridge-key.txt")
try:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(bridge.key() + "\n")
    r = subprocess.run([bridge.TAILSCALE, "file", "cp", path, "fedora:"], capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        print("key sent to fedora")
    else:
        print("could not send the key:", (r.stderr or r.stdout).strip()[:200])
        sys.exit(1)
finally:
    if os.path.exists(path):
        os.remove(path)
