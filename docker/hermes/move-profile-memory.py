#!/usr/local/bin/python3 -I
"""Keep each named profile's Mnemosyne database in a Docker volume.

Mnemosyne opens <profile home>/mnemosyne/data/mnemosyne.db. For a named
profile that is under /opt/data/profiles, on the host bind mount, where SQLite
locking is unreliable on macOS and Windows. The default profile's database is
already in the hermes-mnemosyne-data volume.

Compose mounts this file into /etc/cont-init.d, so s6-overlay runs it as root
on every start of the hermes container, before any Hermes service starts. For
each named profile it makes mnemosyne/data a symlink to
/opt/profile-mnemosyne/<profile>, in the hermes-profile-mnemosyne-data volume:
  - A real mnemosyne/data directory is what Mnemosyne would open, so it is
    copied into the volume, checked file by file, then replaced by the link.
    Anything already in the volume for that profile is renamed aside first.
  - A link to another profile's directory comes from `hermes profile create
    --clone-all`, which copies symlinks as symlinks. The clone gets its own copy.
  - A profile that uses Mnemosyne but has no database yet gets the link, so
    its database starts out in the volume.
The volume is mounted outside /opt/data, so Hermes never clones or exports it.

Nothing else runs in this container yet, but `docker compose run hermes ...`
beside a running instance would run this too. Its gateway does not use
Mnemosyne in a real directory once this has run, so only a profile created
since the last start can be affected.
"""
from datetime import datetime, timezone
import hashlib
import os
from pathlib import Path
import re
import shutil
import sys

PROFILES = Path("/opt/data/profiles")
VOLUME = Path("/opt/profile-mnemosyne")
USES_MNEMOSYNE = re.compile(r"^\s+provider:\s*['\"]?mnemosyne['\"]?\s*$", re.MULTILINE)


def say(message):
    print(f"[caduceus] {message}", flush=True)


def chown_tree(path, uid, gid):
    os.lchown(path, uid, gid)
    for root, dirs, files in os.walk(path):
        for name in dirs + files:
            os.lchown(os.path.join(root, name), uid, gid)


def digest(path):
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def same_tree(source, copy):
    for root, _, files in os.walk(source):
        for name in files:
            original = Path(root, name)
            duplicate = copy / original.relative_to(source)
            if original.is_symlink() or not original.is_file():
                continue
            if not duplicate.is_file() or digest(original) != digest(duplicate):
                return False
    return True


def set_aside(path):
    if os.path.lexists(path):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        aside = path.with_name(f"{path.name}.replaced-{stamp}")
        path.rename(aside)
        say(f"kept the previous {path} as {aside}")


def copy_into_volume(source, target, uid, gid):
    """Copy a Mnemosyne data directory to target; return False if the copy differs."""
    partial = target.with_name(f".{target.name}.partial")
    shutil.rmtree(partial, ignore_errors=True)
    shutil.copytree(source, partial, symlinks=True)
    if not same_tree(source, partial):
        shutil.rmtree(partial, ignore_errors=True)
        return False
    chown_tree(partial, uid, gid)
    set_aside(target)
    partial.rename(target)
    return True


def point_at(link, target, uid, gid):
    link.parent.mkdir(exist_ok=True)
    os.lchown(link.parent, uid, gid)
    temporary = link.with_name(f".{link.name}.link")
    if os.path.lexists(temporary):
        temporary.unlink()
    temporary.symlink_to(target)
    os.lchown(temporary, uid, gid)
    temporary.replace(link)


def settle(profile, uid, gid):
    link = profile / "mnemosyne" / "data"
    target = VOLUME / profile.name

    if link.is_symlink():
        current = Path(os.readlink(link))
        if current == target:
            if not target.exists():
                target.mkdir()
                os.chown(target, uid, gid)
            return
        if current.parent != VOLUME:
            say(f"leaving {link} -> {current}: it does not point into {VOLUME}")
            return
        if not current.is_dir():
            say(f"{link} pointed at missing {current}; giving {profile.name} its own directory")
            set_aside(target)
            target.mkdir()
            os.chown(target, uid, gid)
        elif not copy_into_volume(current, target, uid, gid):
            say(f"warning: copying {current} for {profile.name} did not verify; left it shared")
            return
        else:
            say(f"{profile.name} shared {current.name}'s memory; it now has its own copy")
        point_at(link, target, uid, gid)
        return

    if link.is_dir():
        if not copy_into_volume(link, target, uid, gid):
            say(f"warning: the copy of {link} did not verify; leaving it on the bind mount")
            return
        moved = link.with_name("data.moved-to-volume")
        shutil.rmtree(moved, ignore_errors=True)
        link.rename(moved)
        point_at(link, target, uid, gid)
        shutil.rmtree(moved)
        say(f"moved {profile.name}'s Mnemosyne data into the volume at {target}")
        return

    config = profile / "config.yaml"
    if os.path.lexists(link) or not config.is_file():
        return
    if not USES_MNEMOSYNE.search(config.read_text(errors="replace")):
        return
    if not target.exists():
        target.mkdir()
        os.chown(target, uid, gid)
    point_at(link, target, uid, gid)
    say(f"{profile.name}'s Mnemosyne database will be created in the volume at {target}")


def main():
    if not VOLUME.is_dir() or not PROFILES.is_dir():
        return
    home = os.stat("/opt/data")
    os.chown(VOLUME, home.st_uid, home.st_gid)
    for profile in sorted(PROFILES.iterdir()):
        if profile.name.startswith(".") or profile.is_symlink() or not profile.is_dir():
            continue
        owner = os.stat(profile)
        try:
            settle(profile, owner.st_uid, owner.st_gid)
        except OSError as error:
            say(f"warning: cannot move {profile.name}'s Mnemosyne data: {error}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # never block the gateway from starting
        print(f"[caduceus] warning: profile memory move failed: {error}", file=sys.stderr)
