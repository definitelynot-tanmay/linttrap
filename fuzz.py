"""LintTrap generator: random migrations x random schemas -> real Postgres verdict -> compare with a linter -> shrink.
usage: bash run.sh fuzz.py [--seed 1] [--migrations 1500] [--contexts 24]"""
import argparse, json, random, time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from judge import Judge
from linters import lint_all, warns
from space import FEATURES, PLAIN, random_context, random_migration
ap = argparse.ArgumentParser(); ap.add_argument("sock"); ap.add_argument("port")
ap.add_argument("--seed", type=int, default=1); ap.add_argument("--migrations", type=int, default=1500); ap.add_argument("--contexts", type=int, default=24)
ap.add_argument("--tool", default="Squawk"); ap.add_argument("--no-confirm", action="store_true"); ap.add_argument("--out", default="findings"); A = ap.parse_args()
J = None
def start():
    global J; import os; J = Judge(A.sock, A.port, f"w{os.getpid()}")

def explore(job):
    kind, sql, seed = job; rng = random.Random(seed)
    return kind, sql, [(c, J(c, sql)) for c in (random_context(rng) for _ in range(A.contexts))]

def is_(ctx, sql, slow):
    r = J(ctx, sql); return r["ok"] and r["slow"] == slow

def shrink(job):
    """From a slow schema, find a fast twin and remove every difference that does not matter."""
    kind, sql, slow, fasts = job; diff = lambda a, b: [f for f in FEATURES if a[f] != b[f]]
    fast = min(fasts, key=lambda f: len(diff(f, slow)), default=None)
    if fast is None:  # none sampled: try every one-feature neighbour
        fast = next((n for f in FEATURES for v in FEATURES[f] if v != slow[f] and is_(n := {**slow, f: v}, sql, False)), None)
    slow = dict(slow); changed = True
    while changed:
        changed = False
        for f in FEATURES:
            if fast and slow[f] != fast[f] and is_({**slow, f: fast[f]}, sql, True): slow[f] = fast[f]; changed = True
            same = not fast or slow[f] == fast[f]
            if same and slow[f] != PLAIN[f] and is_({**slow, f: PLAIN[f]}, sql, True) and (not fast or is_({**fast, f: PLAIN[f]}, sql, False)):
                slow[f] = PLAIN[f]; changed = True
                if fast: fast = {**fast, f: PLAIN[f]}
    r = J(slow, sql)
    return dict(kind=kind, sql=sql, cause={f: [fast[f], slow[f]] for f in diff(fast, slow)} if fast else {}, always_slow=fast is None,
                work=r["work"], lock=r["lock"], tables=r["tables"], slow_schema=slow, fast_schema=fast)

def confirm(f):
    s = [J.time_ms(f["slow_schema"], f["sql"], n) for n in (100_000, 1_000_000)]
    q = [J.time_ms(f["fast_schema"], f["sql"], n) for n in (100_000, 1_000_000)] if f["fast_schema"] else None
    return {**f, "slow_ms": s, "fast_ms": q}

def plan():
    rng = random.Random(A.seed); jobs = {}
    for _ in range(A.migrations):
        k, s = random_migration(rng); jobs.setdefault(s, (k, s, rng.random()))
    return jobs

if __name__ == "__main__":
    t0 = time.time(); jobs = plan()
    fired = lint_all(list(jobs))[A.tool]; warn = {s: sorted(warns(A.tool, r)) for s, r in fired.items()}
    with ProcessPoolExecutor(4, initializer=start) as ex: runs = list(ex.map(explore, jobs.values(), chunksize=4))
    tally, errors, missed, alarms, twins, flips = Counter(), Counter(), {}, defaultdict(lambda: [0, 0]), 0, 0
    for kind, sql, res in runs:
        good = [(c, r) for c, r in res if r["ok"]]; slow = [c for c, r in good if r["slow"]]; fast = [c for c, r in good if not r["slow"]]
        for _, r in res:
            if not r["ok"]: errors[r["stage"]] += 1
        w = bool(warn[sql]); twins += len(good) * (len(good) - 1) // 2; flips += len(slow) * len(fast)
        tally["correct"] += len(slow) if w else len(fast)
        if w: tally["FALSE ALARM"] += len(fast)
        else: tally["MISSED"] += len(slow)
        if w and fast: a = alarms[kind, tuple(warn[sql])]; a[0] += len(fast); a[1] += len(slow)
        if not w:  # grouped by what was read or rewritten, so rare causes are not crowded out when sampling
            for c, r in good:
                if r["slow"]: missed.setdefault((kind, r["work"], tuple(r["tables"])), []).append((kind, sql, c, fast))
    t1 = time.time(); todo = []
    for kind, m in sorted(missed.items()): todo += random.Random(0).sample(m, min(5, len(m)))
    with ProcessPoolExecutor(4, initializer=start) as ex: small = list(ex.map(shrink, todo))
    uniq = {}
    for f in small:  # one finding per statement shape + what Postgres had to read or rewrite; keep the simplest example
        k = (f["kind"].replace(" (domain)", "").replace(" default stable", ""), f["work"], tuple(f["tables"])); n = sum(f["slow_schema"][x] != PLAIN[x] for x in PLAIN)
        n = (not f["always_slow"], n, len(f["sql"])) if "+" in k[0] else (f["always_slow"], n, len(f["sql"]))
        if k not in uniq or n < uniq[k][0]: uniq[k] = (n, f)
    t2 = time.time()
    with ProcessPoolExecutor(2, initializer=start) as ex: found = [dict(f, slow_ms=None, fast_ms=None) for _, f in uniq.values()] if A.no_confirm else list(ex.map(confirm, [f for _, f in uniq.values()]))
    summary = dict(tool=A.tool, seed=A.seed, distinct_migrations=len(jobs), judged=sum(tally.values()), rejected_by_postgres=dict(errors), twins=twins, flips=flips,
                   verdicts=dict(tally), unique_misses=len(found), seconds=dict(explore=round(t1-t0), shrink=round(t2-t1), confirm=round(time.time()-t2)))
    fa = [dict(kind=k, rules=list(r), harmless=a, slow=b) for (k, r), (a, b) in sorted(alarms.items())]
    json.dump(dict(summary=summary, misses=found, false_alarms=fa), open(A.out + ".json", "w"), indent=1)
    print(json.dumps(summary)); print("\nMISSES")
    for f in sorted(found, key=lambda f: (f["always_slow"], f["kind"])):
        why = "ALWAYS SLOW (in every schema tried)" if f["always_slow"] else "; ".join(f"{k}: {a} -> {b}" for k, (a, b) in f["cause"].items())
        print(f"- {f['kind']}: {f['sql']}\n    {why} | {f['work']} of {','.join(f['tables'])} | slow {f['slow_ms']} ms vs fast {f['fast_ms']} ms at 100k/1M rows")
    print("\nWARNED ABOUT BLOCKING, NEVER SLOW IN ANY SCHEMA TRIED"); [print(f"- {x['kind']}: {','.join(x['rules'])} ({x['harmless']} schemas)") for x in fa if not x["slow"]]
