#!/usr/bin/env python3
"""Trigger the publish-episode GitHub Action for one episode date.

    dispatch_publish.py <YYYY-MM-DD>

Sends a workflow_dispatch to .github/workflows/publish-episode.yml in
psoukie/south-whidbey-sunrise. The token must be a fine-grained PAT
scoped to that single repo with Actions: read and write — it can start
this workflow and nothing else of consequence.

Credential: read from the SUNRISE_DISPATCH_TOKEN environment variable
until the token is registered in the Secure Vault as a custom
connector, at which point this script switches to the same surrogate
exchange r2_object.py uses. The token is never printed or stored here.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = (
    "https://api.github.com/repos/psoukie/south-whidbey-sunrise"
    "/actions/workflows/publish-episode.yml/dispatches"
)


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    token = os.environ.get("SUNRISE_DISPATCH_TOKEN")
    if not token:
        print("SUNRISE_DISPATCH_TOKEN is not set", file=sys.stderr)
        return 2
    body = json.dumps({"ref": "main", "inputs": {"date": argv[1]}}).encode()
    request = urllib.request.Request(API, data=body, method="POST")
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/vnd.github+json")
    request.add_header("X-GitHub-Api-Version", "2022-11-28")
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            print(json.dumps({"dispatched": argv[1], "status": response.status}))
    except urllib.error.HTTPError as err:
        print(
            json.dumps(
                {
                    "http_error": err.code,
                    "body": err.read().decode("utf-8", "replace")[:500],
                }
            )
        )
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
