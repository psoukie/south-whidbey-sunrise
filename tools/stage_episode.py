#!/usr/bin/env python3
"""Stage an episode package into the Sunrise R2 bucket for the
publish-episode GitHub Action, and manage the staging area.

    stage_episode.py stage <YYYY-MM-DD>   upload the episode's text package
    stage_episode.py status               list what is currently staged
    stage_episode.py wipe                 delete everything staged

The staging area is ONE fixed prefix, staging/, in the show's bucket.
stage refuses (exit 2) if anything is already there: a leftover package
means a previous publish never finished its verify-and-wipe, and two
episodes must never mix. wipe is run by the production job only after
the episode has been verified live.

Uploads go through the custom.sunrise-r2 helper, so the R2 credential
stays in the Secure Vault; this script holds no secrets.
"""

import json
import os
import subprocess
import sys
import tempfile

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = os.path.expanduser(
    "~/workspace/custom-connectors/custom.sunrise-r2/bin/r2_object.py"
)
PREFIX = "staging/"


def helper(*args):
    out = subprocess.run(
        [sys.executable, HELPER, *args], capture_output=True, text=True
    )
    if out.returncode != 0:
        sys.stdout.write(out.stdout)
        sys.stderr.write(out.stderr)
        raise SystemExit(f"r2 helper failed: {' '.join(args)}")
    return json.loads(out.stdout.strip().splitlines()[-1])


def staged_keys():
    return helper("list", PREFIX)["keys"]


def do_status():
    print(json.dumps({"staged": staged_keys()}, indent=1))
    return 0


def do_wipe():
    keys = staged_keys()
    for key in keys:
        helper("delete", key)
    print(json.dumps({"wiped": keys}))
    return 0


def do_stage(date):
    ep_dir = os.path.join(PROJECT, "episodes", date)
    turns_dir = os.path.join(ep_dir, "turns")
    if not os.path.isdir(turns_dir):
        print(f"no episode folder: {ep_dir}", file=sys.stderr)
        return 2
    files = []  # (local path, staging key)
    for name in sorted(os.listdir(turns_dir)):
        if name.endswith(".txt"):
            files.append(
                (os.path.join(turns_dir, name), f"{PREFIX}turns/{name}")
            )
    for name in ("chapters.txt", "segments.txt"):
        path = os.path.join(ep_dir, name)
        if os.path.isfile(path):
            files.append((path, f"{PREFIX}{name}"))
    if not files:
        print("nothing to stage", file=sys.stderr)
        return 2
    existing = staged_keys()
    if existing:
        print(
            json.dumps({"refused": "staging not empty", "existing": existing}),
            file=sys.stderr,
        )
        return 2
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
        json.dump({"date": date}, fh)
        manifest = fh.name
    try:
        helper("put", f"{PREFIX}manifest.json", manifest)
        for local, key in files:
            helper("put", key, local)
    finally:
        os.unlink(manifest)
    print(json.dumps({"staged_for": date, "files": [k for _, k in files]}))
    return 0


def main(argv):
    if len(argv) == 2 and argv[1] == "status":
        return do_status()
    if len(argv) == 2 and argv[1] == "wipe":
        return do_wipe()
    if len(argv) == 3 and argv[1] == "stage":
        return do_stage(argv[2])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
