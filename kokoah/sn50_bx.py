"""SN50 Synth (BX rule): our UID's credit, debt, ramp and weight from the validator's public S3 bucket.

Writes stats/sn50_bx.json. Public data only (no keys): latest/bx_pot_credit.json (one row per uid and pot),
latest/bx_leaderboard.json (BX pay vector) and latest/leaderboard.json (push coverage).
"""
import json
import os
import urllib.request

HK = "5DAATGdHfs3XdtiYgU15wjHnV3nBReuNn8mYGKyNJV8ELXLC"
B = "https://sn50-validator-test-450480.s3.us-east-2.amazonaws.com/v1/latest/"


def get(name):
    with urllib.request.urlopen(B + name, timeout=60) as r:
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


out = {}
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
RULE_COLS = ("value_fn", "absent_fit", "min_fit_share", "pub_min_fit_share", "recent_fit_share", "thin_eval_share",
             "lam_pub", "mix_iters", "nco", "spec_sigma", "rows_fit")


def _norm(v):
    if v is None:
        return None
    if isinstance(v, float):
        return None if v != v else round(v, 6)
    if isinstance(v, (bool, int, str)):
        return v
    try:
        return round(float(v), 6)
    except Exception:
        return str(v)


try:
    import io
    import pyarrow.parquet as pq
    raw = urllib.request.urlopen(B.replace("latest/", "") + "bx_pot_credit/blocks_meta.parquet", timeout=120).read()
    mrows = pq.read_table(io.BytesIO(raw)).to_pylist()
    rules = {}
    for pot in sorted({str(r.get("pot")) for r in mrows if r.get("pot") is not None}):
        pr = sorted([r for r in mrows if str(r.get("pot")) == pot and str(r.get("skipped")).lower() not in ("true", "1")],
                    key=lambda r: r.get("block_start") or 0)
        if not pr:
            continue
        last = pr[-1]
        rules[pot] = {"block": last.get("block_start_utc"), "status": last.get("status"),
                      **{c: _norm(last.get(c)) for c in RULE_COLS}}
        rules[pot]["final_override_last12"] = [f"{r.get('block_start_utc')}:{r.get('final_override')}" for r in pr[-12:]
                                               if r.get("final_override") not in (None, "") and str(r.get("final_override")) != "nan"]
    out["rules"] = rules
except Exception as e:
    out["rules_err"] = repr(e)[:300]


def our_blocks(rows, uid, n=8):
    res = {}
    for pot in sorted({str(r.get("pot")) for r in rows}):
        pr = [r for r in rows if str(r.get("pot")) == pot]
        last = sorted({r["block_start"] for r in pr})[-n:]
        out_ = []
        for b in last:
            br = [r for r in pr if r["block_start"] == b and r.get("credit") is not None]
            me = [r for r in br if r.get("uid") == uid]
            if not br:
                continue
            best = max(br, key=lambda r: r["credit"])
            c = me[0]["credit"] if me else None
            out_.append({"block": br[0].get("block_start_utc"), "status": br[0].get("status"), "credit": None if c is None else round(float(c), 3),
                         "rank": None if c is None else 1 + sum(1 for r in br if r["credit"] > c), "players": len(br),
                         "best_uid": best.get("uid"), "best_credit": round(float(best["credit"]), 3)})
        res[pot] = out_
    return res


def model_share(df, horizons):
    """{rounds, new_model, previous_model, previous_by_asset} from the binned counts of our key"""
    import numpy as np
    if not len(df):
        return {"rounds": 0}
    a = []
    for h in horizons:
        c = df[[f"h{h}_b{b:02d}" for b in range(32)]].to_numpy(float)
        left, right = c[:, 1:15], c[:, 30:16:-1]
        a.append(np.abs(left - right).sum(1) / np.maximum((left + right).sum(1), 1))
    old = np.min(a, axis=0) > 0.02
    return {"rounds": int(len(df)), "new_model": int((~old).sum()), "previous_model": int(old.sum()),
            "previous_by_asset": {k: int(v) for k, v in df["asset"][old].value_counts().items()}}


def live_model(uid_hotkey=HK, days_back=5):
    import datetime as dt
    import io
    import urllib.error
    import pyarrow.parquet as pq
    res = {}
    for comp, hs in (("1h", (5, 15, 30, 60)), ("24h", (5, 30, 180, 1440))):
        for k in range(days_back):
            d = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=k)).strftime("%Y-%m-%d")
            try:
                raw = urllib.request.urlopen(B.replace("latest/", "") + f"bx_pot_credit/binned/competition={comp}/date={d}/counts.parquet", timeout=180).read()
            except urllib.error.HTTPError:
                continue
            t = pq.read_table(io.BytesIO(raw)).to_pandas()
            res[comp] = {"date": d, **model_share(t[t["hotkey"] == uid_hotkey].reset_index(drop=True), hs)}
            break
        else:
            res[comp] = {"err": f"no published forecasts in the last {days_back} days"}
    return res


def official_doc(keep=6):
    """version, commit, parameter hash and the newest change-log entries of the official document v1/llm.txt"""
    import hashlib
    import re
    raw = urllib.request.urlopen(B.replace("latest/", "") + "llm.txt", timeout=120).read()
    t = raw.decode("utf-8", "replace")
    ents = []
    for m in re.finditer(r"^- (\d+\.\d+) \((\d{4}-\d\d-\d\d)[^\n]*", t, re.M):
        ents.append({"version": m.group(1), "date": m.group(2), "text": m.group(0)[:900]})
    ents.sort(key=lambda e: tuple(int(x) for x in e["version"].split(".")), reverse=True)
    f = lambda k: (re.search(r"^" + k + r":\s*(\S+)", t, re.M) or [None, None])[1]
    return {"version": f("version") or (ents[0]["version"] if ents else None), "commit": f("code_commit"), "params_sha256": f("params_sha256"), "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "changelog": ents[:keep]}


def pay_groups(blocks, cur, at, hk=HK):
    """registrations whose published trailing credit is not the sum of their own matured blocks: they were pooled at pay
    time (rule 2.24, shifted copies). Returns the groups per pot and what it says about our key."""
    import datetime as dt
    now = dt.datetime.fromisoformat(str(at).replace("Z", "+00:00")).timestamp()
    tau = now // 43200 * 43200 - 5 * 43200
    mat = {"1h": 14 * 3600, "24h_crypto": 38 * 3600, "24h_eq": 38 * 3600}
    own = {}
    for r in blocks:
        b = r["block_start"]
        b = b.timestamp() if hasattr(b, "timestamp") else float(b)
        if r.get("credit") is not None and b >= tau and b + mat[str(r["pot"])] <= now:
            k = (str(r["pot"]), str(r["hotkey"]))
            own[k] = own.get(k, 0.0) + float(r["credit"])
    res = {"at_utc": at, "pots": {}, "ours": {}}
    for r in cur:
        pot, h = str(r.get("pot")), str(r.get("hotkey"))
        if pot not in mat:
            continue
        a, c = own.get((pot, h), 0.0), float(r.get("credit_trailing") or 0.0)
        if abs(a) > 0.02 and c == 0.0:
            res["pots"].setdefault(pot, []).append(r.get("uid"))
        if h == hk:
            res["ours"][pot] = {"own_blocks": round(a, 3), "published": round(c, 3), "pooled": bool(abs(a) > 0.02 and c == 0.0), "difference": round(c - a, 3)}
    return res


if __name__ == "__main__":
    try:
        raw = urllib.request.urlopen(B.replace("latest/", "") + "bx_pot_credit/blocks.parquet", timeout=120).read()
        out["our_blocks"] = our_blocks(pq.read_table(io.BytesIO(raw), columns=["pot", "block_start", "block_start_utc", "status", "uid", "credit"]).to_pylist(), out.get("uid"))
    except Exception as e:
        out["our_blocks_err"] = repr(e)[:300]
    try:
        out["live_model"] = live_model()
    except Exception as e:
        out["live_model_err"] = repr(e)[:300]
    try:
        out["doc"] = official_doc()
    except Exception as e:
        out["doc_err"] = repr(e)[:300]
    try:
        br = pq.read_table(io.BytesIO(raw), columns=["pot", "block_start", "hotkey", "uid", "credit"]).to_pylist()
        out["pay_groups"] = pay_groups(br, rows_of(pc), (out.get("pot_meta") or {}).get("at_utc"))
    except Exception as e:
        out["pay_groups_err"] = repr(e)[:300]

os.makedirs("stats", exist_ok=True)
json.dump(out, open("stats/sn50_bx.json", "w"), default=str)
print("SN50BX", json.dumps(out, default=str)[:3000])
