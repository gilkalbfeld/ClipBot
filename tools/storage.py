"""Where clip files live: GitHub releases. A release holds at most 1000 files (4 per clip), so when one
fills up the next one is opened automatically: clips, clips-2, clips-3… and live-clips, live-clips-2…

    python tools/storage.py upload clips output/*_vertical.mp4 ...   # uploads to the newest release with room
"""
import json
import re
import subprocess
import sys

PREFIXES = ["live-clips", "clips"]   # live first (same order the code always used)
LIMIT = 1000


def _releases():
    out = subprocess.run(["gh", "api", "--paginate", "repos/{owner}/{repo}/releases?per_page=100",
                          "-q", '.[] | {tag: .tag_name, n: (.assets | length)}'],
                         check=True, capture_output=True, text=True).stdout
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def _num(tag, prefix):
    m = re.fullmatch(re.escape(prefix) + r"(?:-(\d+))?", tag)
    return None if not m else int(m.group(1) or 1)


def tags():
    """Every clip release, e.g. ['live-clips', 'live-clips-2', 'clips', 'clips-2']."""
    rel = _releases()
    out = []
    for p in PREFIXES:
        mine = sorted((r for r in rel if _num(r["tag"], p) is not None), key=lambda r: _num(r["tag"], p))
        out += [r["tag"] for r in mine]
    return out or list(PREFIXES)


def target(prefix, n_files):
    """The release to put n_files new files in (creates the next one when the last is full)."""
    mine = sorted((r for r in _releases() if _num(r["tag"], prefix) is not None),
                  key=lambda r: _num(r["tag"], prefix))
    if mine and mine[-1]["n"] + n_files <= LIMIT:
        return mine[-1]["tag"]
    k = _num(mine[-1]["tag"], prefix) + 1 if mine else 1
    tag = prefix if k == 1 else f"{prefix}-{k}"
    subprocess.run(["gh", "release", "create", tag, "--title", f"{prefix} {k}",
                    "--notes", "Clip files (opened automatically when the last one filled up)"], check=True)
    return tag


def _clip_id(path):
    name = path.rsplit("/", 1)[-1]
    return re.sub(r"(_vertical\.mp4|_post\.txt|_thumb\.jpg|\.json)$", "", name)


def upload(prefix, files):
    """Uploads files, keeping each clip's files together, and opening a new release when needed."""
    groups = {}
    for f in files:
        groups.setdefault(_clip_id(f), []).append(f)
    pending = list(groups.values())
    while pending:
        tag = target(prefix, len(pending[0]))
        room = LIMIT - next((r["n"] for r in _releases() if r["tag"] == tag), 0)
        batch = []
        while pending and len(batch) + len(pending[0]) <= room:
            batch += pending.pop(0)
        subprocess.run(["gh", "release", "upload", tag, *batch, "--clobber"], check=True)
        print(f"uploaded {len(batch)} file(s) to {tag}")


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "upload":
        upload(sys.argv[2], sys.argv[3:])
    elif len(sys.argv) == 2 and sys.argv[1] == "tags":
        print("\n".join(tags()))
    else:
        sys.exit(__doc__)
