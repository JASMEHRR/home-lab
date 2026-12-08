r"""
Puts the phone page (port 8771) on the internet through a free Cloudflare quick tunnel.
The https address changes each time Jarvis starts; it is shown in Jarvis's window, saved to
smartcam\phone_link.txt and sent to Ascend's Home page. The link key and the passkey still guard it.
"""
import os
import re
import shutil
import subprocess
import threading
import time

import face
import phone

HERE = os.path.dirname(os.path.abspath(__file__))
URL = {"base": ""}


def exe():
    found = shutil.which("cloudflared")
    if found:
        return found
    for p in (r"C:\Program Files (x86)\cloudflared\cloudflared.exe", r"C:\Program Files\cloudflared\cloudflared.exe"):
        if os.path.exists(p):
            return p
    return None


def link():
    return f"{URL['base']}/?k={phone.key()}" if URL["base"] else ""


def run():
    while True:
        cf = exe()
        if not cf:
            print("Tunnel: cloudflared not installed", flush=True)
            return
        proc = subprocess.Popen([cf, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{phone.PORT}"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="ignore",
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        for line in proc.stdout:
            m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
            if m and m.group(0) != URL["base"]:
                URL["base"] = m.group(0)
                with open(os.path.join(HERE, "phone_link.txt"), "w") as f:
                    f.write(link() + "\n")
                print(f"Phone page from anywhere: {link()}", flush=True)
        URL["base"] = ""
        time.sleep(15)                                   # tunnel dropped: start a fresh one


def start():
    threading.Thread(target=run, daemon=True).start()
