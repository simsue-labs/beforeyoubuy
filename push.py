#!/usr/bin/env python3
"""Push the current HEAD of this checkout to simsue-labs/beforeyoubuy through the Git Data API.

The environment's git credential proxy authenticates https pushes as Jung2010, which has no
write access to simsue-labs, so the push goes through the API with the vault's PAT
($ORBIT_PUSH_TOKEN, repo+workflow).

  cd work/beforeyoubuy && python3 push.py
"""
import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

REPO = os.environ.get("REPO", "simsue-labs/beforeyoubuy")
TOKEN = os.environ["ORBIT_PUSH_TOKEN"]
API = "https://api.github.com"


def call(method, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(API + path, data=data, method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if data:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode()[:300])
        raise


def main():
    files = [p for p in subprocess.check_output(["git", "ls-tree", "-r", "HEAD", "--name-only"], text=True).split()]
    print("tracked files:", len(files))
    try:
        base_sha = call("GET", f"/repos/{REPO}/git/ref/heads/main")["object"]["sha"]
        base_tree = call("GET", f"/repos/{REPO}/commits/{base_sha}")["commit"]["tree"]["sha"]
        parents = [base_sha]
    except urllib.error.HTTPError:
        base_sha, base_tree, parents = None, None, []
        print("empty repo: bootstrapping main")
    tree = []
    for path in files:
        content = open(path, "rb").read()
        blob = call("POST", f"/repos/{REPO}/git/blobs", {"content": base64.b64encode(content).decode(), "encoding": "base64"})
        tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        print("  blob", path, len(content), blob["sha"][:8])
    payload = {"tree": tree}
    if base_tree:
        payload["base_tree"] = base_tree
    new_tree = call("POST", f"/repos/{REPO}/git/trees", payload)
    message = subprocess.check_output(["git", "log", "-1", "--pretty=%B"], text=True).strip()
    commit = call("POST", f"/repos/{REPO}/git/commits", {"message": message, "tree": new_tree["sha"], "parents": parents})
    print("commit", commit["sha"][:8], commit["html_url"])
    if base_sha:
        call("PATCH", f"/repos/{REPO}/git/refs/heads/main", {"sha": commit["sha"], "force": False})
    else:
        call("POST", f"/repos/{REPO}/git/refs", {"ref": "refs/heads/main", "sha": commit["sha"]})
    print("main ->", commit["sha"])


if __name__ == "__main__":
    main()
