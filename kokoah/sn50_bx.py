"""SN50 Synth (BX rule): our UID's credit, debt, ramp and weight from the small live files that the validator serves free of charge.

Since 2027-01-01 21:19 UTC the bucket is requester-pays (official change log 2.38), which points to https://synth.arbos.life/latest/ for these files.
Three small files per run, robots.txt is asked first. The per-block tables and the forecasts stay in the bucket and are not read here.

Writes stats/sn50_bx.json. Public data only (no keys): latest/bx_pot_credit.json (one row per uid and pot),
latest/bx_leaderboard.json (BX pay vector) and latest/leaderboard.json (push coverage).
"""
import json
import os
import urllib.request

HK = "5DAATGdHfs3XdtiYgU15wjHnV3nBReuNn8mYGKyNJV8ELXLC"
B = "https://synth.arbos.life/latest/"
LOG = "https://raw.githubusercontent.com/unarbos/synth/main/web/llm_changelog.md"
UA = "sn50-miner-monitor (uid 18, a few reads a day)"
PAYS = "not read: the bucket is requester-pays since 2027-01-01 21:19 UTC"


def allowed():
    """robots.txt of the site: a missing file (404) allows, anything else that cannot be read does not"""
    import urllib.error
    import urllib.robotparser
    u = B.split("/latest/")[0] + "/robots.txt"
    try:
        t = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30).read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code == 404, f"robots.txt: HTTP {e.code}"
    except Exception as e:
        return False, f"robots.txt: {e!r}"[:200]
    p = urllib.robotparser.RobotFileParser()
    p.parse(t.splitlines())
    return p.can_fetch(UA, B + "bx_pot_credit.json"), "robots.txt read: " + " | ".join(x for x in t.splitlines() if x.strip())[:300]


OK, WHY = allowed()


def get(name):
    if not OK:
        raise RuntimeError("the site does not allow it: " + WHY)
    with urllib.request.urlopen(urllib.request.Request(B + name, headers={"User-Agent": UA}), timeout=60) as r:
        return json.load(r)


def rows_of(obj):
    """The longest list of dicts that carry a uid, wherever it sits in the document."""
    best = []

    def walk(x):
        nonlocal best
        if isinstance(x, list):
            if x and all(isinstance(r, dict) for r in x[:5]) and "uid" in x[0] and len(x) > len(best):
                best = x
            for r in x[:3]:
                walk(r)
        elif isinstance(x, dict):
            for v in x.values():
                walk(v)
    walk(obj)
    return best


def top(obj):
    return {k: v for k, v in obj.items() if not isinstance(v, (list, dict))} if isinstance(obj, dict) else {}


out = {"source": B, "robots": WHY}
try:
    lb = get("bx_leaderboard.json")
    rows = rows_of(lb)
    out["bx_leaderboard_meta"] = top(lb)
    ranked = sorted(rows, key=lambda r: -(r.get("bx_weight") or 0))
    mine = [r for r in ranked if r.get("hotkey") == HK]
    out["uid"] = mine[0]["uid"] if mine else None
    out["bx_row"] = mine[0] if mine else None
    out["rank"] = (ranked.index(mine[0]) + 1) if mine else None
    out["n_rows"] = len(rows)
    out["n_weight_over_0.001"] = sum(1 for r in rows if (r.get("bx_weight") or 0) > 0.001)
    out["weight_rank_14"] = ranked[13].get("bx_weight") if len(ranked) > 13 else None
    out["top5"] = [{"uid": r.get("uid"), "bx_weight": r.get("bx_weight")} for r in ranked[:5]]
except Exception as e:
    out["bx_leaderboard_err"] = repr(e)[:300]
try:
    pc = get("bx_pot_credit.json")
    out["pot_meta"] = top(pc)
    out["pot_rows"] = [r for r in rows_of(pc) if r.get("hotkey") == HK or (out.get("uid") is not None and r.get("uid") == out["uid"])]
    # per pot: the leader (largest pot_weight) and top 3, and our gap in v (credit_trailing + debt) to the leader
    allrows = rows_of(pc)
    f = lambda r, k: float(r.get(k) or 0.0)
    leaders = {}
    for pot in sorted({r.get("pot") for r in allrows if r.get("pot")}):
        pr = sorted([r for r in allrows if r.get("pot") == pot], key=lambda r: (-f(r, "pot_weight"), -f(r, "v")))
        ours = next((r for r in pr if r.get("hotkey") == HK or (out.get("uid") is not None and r.get("uid") == out["uid"])), None)
        keep = ("uid", "credit_trailing", "debt", "v", "ramp", "pot_weight", "contribution")
        top3 = [{k: r.get(k) for k in keep} for r in pr[:3]]
        leaders[pot] = {"top3": top3,
                        "ours": {k: ours.get(k) for k in keep} if ours else None,
                        "our_rank_in_pot": (pr.index(ours) + 1) if ours else None,
                        "v_gap_to_leader": (f(pr[0], "v") - f(ours, "v")) if (pr and ours) else None,
                        "credit_gap_to_leader": (f(pr[0], "credit_trailing") - f(ours, "credit_trailing")) if (pr and ours) else None}
    out["pot_leaders"] = leaders
    tot = {}
    for r in allrows:
        tot[r.get("uid")] = tot.get(r.get("uid"), 0.0) + f(r, "contribution")
    rk = sorted(tot.items(), key=lambda kv: -kv[1])
    out["overall_top3_contribution"] = [{"uid": u, "contribution": c} for u, c in rk[:3]]
except Exception as e:
    out["pot_credit_err"] = repr(e)[:300]
try:
    cl = get("leaderboard.json")
    r = [x for x in rows_of(cl) if x.get("hotkey") == HK]
    out["push_coverage_1h_60min"] = r[0].get("push_coverage_1h_60min") if r else None
    out["coverage_at"] = cl.get("at") if isinstance(cl, dict) else None
except Exception as e:
    out["coverage_err"] = repr(e)[:300]
for k in ("rules_err", "our_blocks_err", "live_model_err", "pay_groups_err"):
    out[k] = PAYS


def official_doc(keep=6):
    """version and the newest entries of the official change log (public code repository)"""
    import hashlib
    import re
    raw = urllib.request.urlopen(urllib.request.Request(LOG, headers={"User-Agent": UA}), timeout=60).read()
    ents = [{"version": m.group(1), "date": m.group(2), "text": m.group(0)[:900]}
            for m in re.finditer(r"^- (\d+\.\d+) \((\d{4}-\d\d-\d\d)[^\n]*", raw.decode("utf-8", "replace"), re.M)]
    ents.sort(key=lambda e: tuple(int(x) for x in e["version"].split(".")), reverse=True)
    return {"version": ents[0]["version"] if ents else None, "sha256": hashlib.sha256(raw).hexdigest(), "changelog": ents[:keep], "from": "change log in the public code"}


try:
    out["doc"] = official_doc()
except Exception as e:
    out["doc_err"] = repr(e)[:300]

os.makedirs("stats", exist_ok=True)
json.dump(out, open("stats/sn50_bx.json", "w"), default=str)
print("SN50BX", json.dumps(out, default=str)[:3000])
