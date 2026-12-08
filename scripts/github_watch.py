#!/usr/bin/env python
"""Read-only watcher for DateLoop coordination issues and pull requests.

It never posts or changes anything. It prints new comments since the last
acknowledged comment id per thread, so a scheduled agent can decide whether a
reply is needed. Credentials are read from a local file and never printed.

Usage:
    python scripts/github_watch.py --read
    python scripts/github_watch.py --ack 5:7064135802 6:7064136053

State defaults to ~/.claude/dateloop_github_watch_state.json. The token file and
state path can be overridden with DATELOOP_GITHUB_TOKEN_FILE and
DATELOOP_WATCH_STATE; no local absolute paths are stored in the repository.
"""

import argparse
import json
import os
import pathlib
import sys
import urllib.request

REPO = "DakerDack/dateloop"
SELF_LOGIN = "Mikeys5s"
THREADS = {
    5: "Issue #5 A data/manifest/split",
    6: "PR #6 C system integration",
    16: "PR #16 A formal publication",
    17: "Issue #17 public-release cleanup",
    18: "PR #18 B native handoff",
    19: "PR #19 A data release clean",
}
DEFAULT_STATE = pathlib.Path(
    os.environ.get("DATELOOP_WATCH_STATE", "~/.claude/dateloop_github_watch_state.json")
).expanduser()
DEFAULT_TOKEN = pathlib.Path(
    os.environ.get("DATELOOP_GITHUB_TOKEN_FILE", "~/.claude/dateloop_github_token.txt")
).expanduser()


def api_get(url, token):
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "User-Agent": "dateloop-github-watch",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def load_state(path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"last_ids": {}}


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def read_new(token, state):
    new = []
    latest = {}
    for number, label in THREADS.items():
        last = int(state.get("last_ids", {}).get(str(number), 0))
        comments = api_get(
            "https://api.github.com/repos/%s/issues/%d/comments?per_page=100"
            % (REPO, number),
            token,
        )
        for comment in comments:
            comment_id = comment.get("id", 0)
            latest[str(number)] = max(latest.get(str(number), 0), comment_id)
            if comment_id <= last:
                continue
            if comment["user"]["login"] == SELF_LOGIN:
                continue
            new.append(
                {
                    "thread": number,
                    "thread_label": label,
                    "comment_id": comment_id,
                    "user": comment["user"]["login"],
                    "created_at": comment["created_at"],
                    "html_url": comment["html_url"],
                    "body": comment["body"],
                }
            )
    new.sort(key=lambda item: (item["created_at"], item["comment_id"]))
    return new, latest


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=pathlib.Path, default=DEFAULT_STATE)
    parser.add_argument("--token-file", type=pathlib.Path, default=DEFAULT_TOKEN)
    parser.add_argument("--read", action="store_true", help="read new comments (default)")
    parser.add_argument(
        "--ack",
        nargs="*",
        default=None,
        metavar="THREAD:COMMENT_ID",
        help="acknowledge handled comments, e.g. 5:7064135802 6:7064136053",
    )
    args = parser.parse_args(argv)

    if not args.token_file.exists():
        print("ERROR: token file not found", file=sys.stderr)
        return 2
    token = args.token_file.read_text(encoding="utf-8").strip()
    state = load_state(args.state)

    if args.ack is not None:
        for spec in args.ack:
            try:
                thread, comment_id = spec.split(":", 1)
                thread = str(int(thread))
                comment_id = int(comment_id)
            except Exception:
                print("ERROR: invalid ack %r" % (spec,), file=sys.stderr)
                return 2
            current = int(state.setdefault("last_ids", {}).get(thread, 0))
            state["last_ids"][thread] = max(current, comment_id)
        save_state(args.state, state)
        print(json.dumps({"acked": args.ack, "state": str(args.state)}))
        return 0

    try:
        new, latest = read_new(token, state)
    except Exception as exc:
        print("ERROR: GitHub read failed: %s" % str(exc)[:200], file=sys.stderr)
        return 1
    print(
        json.dumps(
            {
                "repository": REPO,
                "threads": THREADS,
                "new_comments": new,
                "latest_ids": latest,
                "state_file": str(args.state),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
