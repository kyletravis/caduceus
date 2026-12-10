"""Serve the Hermes Webapp on the container's network so Compose can publish it.

The gateway hosts the Webapp on webapp.host:webapp.port. Upstream's default
host, 127.0.0.1, is unreachable through a published port, so Caduceus binds
it to every container interface on the fixed container port 9120. Compose
publishes that port on the host's localhost only (WEBAPP_PORT), and Hermes
puts its dashboard sign-in in front of any non-loopback bind.

A fresh install gets the Webapp on. Setting webapp.enabled: false in
config.yaml keeps it off; the host and port are still kept right for later.
"""
import subprocess

from hermes_cli.config import get_config_path, read_user_config_raw


HOST = "0.0.0.0"
PORT = 9120


def set_value(key: str, value: str) -> None:
    subprocess.run(["hermes", "config", "set", key, value], check=True,
                   stdout=subprocess.DEVNULL)


def main() -> None:
    # The file as written: the merged config reports upstream's enabled: false
    # for a file that never mentions the Webapp.
    block = (read_user_config_raw(get_config_path()) or {}).get("webapp") or {}
    changed = []
    if block.get("host") != HOST:
        set_value("webapp.host", HOST)
        changed.append(f"host {HOST}")
    if str(block.get("port")) != str(PORT):
        set_value("webapp.port", str(PORT))
        changed.append(f"port {PORT}")
    if "enabled" not in block:
        set_value("webapp.enabled", "true")
        changed.append("enabled")
    if changed:
        print(f"[caduceus] Webapp: set {', '.join(changed)}", flush=True)
    if block.get("enabled") is False:
        print("[caduceus] Webapp is off (webapp.enabled: false)", flush=True)


if __name__ == "__main__":
    main()
