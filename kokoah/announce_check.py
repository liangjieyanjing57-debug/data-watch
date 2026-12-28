"""Print the official GitHub announcements collected by announce_fetch.py (stats/announce.json in the newest
stats/latest.tgz on kokoah-paper-data). One ANNOUNCE line per subnet; releases and commits from the last 14 days."""
import difflib
import io
import json
import subprocess
import tarfile

import prev12

subprocess.run(["git", "fetch", "-q", "origin", "kokoah-paper-data"], check=False)
raw = subprocess.run(["git", "show", "origin/kokoah-paper-data:stats/latest.tgz"], capture_output=True, check=True).stdout
with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tf:
    names = [m for m in tf.getmembers() if m.name.endswith("stats/announce.json")]
    if not names:
        print("ANNOUNCE_ERR announce.json missing from stats/latest.tgz (workflow step failed or not yet run)")
        raise SystemExit(0)
    d = json.load(tf.extractfile(names[0]))
print("ANNOUNCE_AT", d.get("at_utc"), "window_days", d.get("days"))
for s in d["subnets"]:
    for src in s.get("sources") or [{}]:
        rel = src.get("releases") or []  # newest first; the reader judges dates
        print("ANNOUNCE", json.dumps({
            "netuid": s["netuid"], "role": s["role"], "name": s.get("name"), "site": s.get("site"),
            "repo": src.get("repo"), "moved_to": src.get("moved_to"), "pushed_at": src.get("pushed_at"),
            "err": src.get("err") or src.get("releases_err") or src.get("commits_err") or s.get("note"),
            "releases": [{k: r[k] for k in ("tag", "name", "at", "body")} for r in rel[:3]],
            "commits_14d": src.get("commits") or []}, ensure_ascii=False))


def provider(commit):
    r = subprocess.run(["git", "show", f"{commit}:stats/latest.tgz"], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(r), mode="r:gz") as t:
        m = [x for x in t.getmembers() if x.name.endswith("trajrl_provider.py.txt")]
        return t.extractfile(m[0]).read().decode("utf-8", "replace").splitlines() if m else None


try:
    c = prev12.pick(); new = provider(prev12.BRANCH); old = provider(c[0]) if c else None
    ver = lambda t: next((x for x in t if x.startswith("VERSION")), None) if t else None
    diff = [x for x in difflib.unified_diff(old or [], new or [], lineterm="", n=0) if x[:1] in "+-" and x[:3] not in ("+++", "---")] if old and new else None
    print("SN11_PROVIDER_SCRIPT", json.dumps({"now": ver(new), "before": ver(old), "compared_with": c[0] if c else None, "hours_older": c[2] if c else None,
                                              "changed_lines": None if diff is None else len(diff), "first_changes": (diff or [])[:40]}, ensure_ascii=False))
except Exception as e:
    print("SN11_PROVIDER_SCRIPT_ERR", repr(e)[:200])
