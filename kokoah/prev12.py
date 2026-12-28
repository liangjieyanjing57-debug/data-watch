"""Which earlier snapshot to compare with: the newest stats/latest.tgz that is at least ten hours older than the newest one
(snapshots are taken every two hours, the reader looks twice a day). Falls back to the oldest one that is available."""
import subprocess

BRANCH = "origin/kokoah-paper-data"


def pick(hours=10.0, branch=BRANCH):
    """(commit, unix time, hours older than the newest) or None"""
    out = subprocess.run(["git", "log", "--format=%h %ct", branch, "--", "stats/latest.tgz"], capture_output=True, text=True, check=True).stdout.split("\n")
    s = [(a, int(b)) for a, b in (x.split() for x in out if x.strip())]
    if len(s) < 2:
        return None
    c = next((x for x in s[1:] if s[0][1] - x[1] >= hours * 3600), s[-1])
    return c[0], c[1], round((s[0][1] - c[1]) / 3600, 1)
