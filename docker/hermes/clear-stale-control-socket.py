#!/usr/local/bin/python3 -I
"""Remove Hermes gateway control sockets left behind by an earlier container.

Compose mounts this file into /etc/cont-init.d, so s6-overlay runs it as root
on every start of the hermes container, before any Hermes service starts. That
includes restarts by Docker itself, which do not re-run hermes-init.

Hermes deletes a stale gateway.sock itself, but only when its own user can see
and remove the file. After a Docker Desktop update on 2026-11-30, the live
instance's leftover socket showed up as root-owned and the hermes user could
not see or remove it. Every gateway start then failed with EADDRINUSE and the
container never became healthy. Root can remove the file.

A socket that still accepts connections belongs to a running gateway, for
example when someone runs `docker compose run hermes ...` beside the live
container, so it is left in place.
"""
import glob
import os
import socket
import sys


def is_live(path):
    probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    probe.settimeout(2)
    try:
        probe.connect(path)
    except TimeoutError:
        return True  # something is bound there, just slow to answer
    except OSError:
        return False
    else:
        return True
    finally:
        probe.close()


def main(home):
    for path in [os.path.join(home, "gateway.sock"),
                 *glob.glob(os.path.join(home, "profiles", "*", "gateway.sock"))]:
        if is_live(path):
            print(f"[caduceus] {path} answers: leaving the running gateway's socket in place")
            continue
        try:
            os.unlink(path)
        except FileNotFoundError:
            continue
        except OSError as error:
            print(f"[caduceus] warning: cannot remove stale {path}: {error}", file=sys.stderr)
            continue
        print(f"[caduceus] removed stale gateway control socket {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/opt/data")
