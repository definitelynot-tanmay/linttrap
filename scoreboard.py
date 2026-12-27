"""Score every tool on the same random cases. Same flags as fuzz.py.
Counts statement shapes, not cases: case totals only reflect how often the generator happened to pick a shape."""
import json, os, random, time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import psycopg
import fuzz
from fuzz import A, explore, plan, shrink, start
from linters import BIN, NO_DB, check, lint_all, lint_with_db, warns
from space import build
TOOLS = list(BIN); ROWS = int(os.environ.get("TWIN_ROWS", 20_000))   # verdicts were the same at 1.1M rows (checked with TWIN_ROWS)

def shape(kind):
    """Fold variants that carry the same danger, so one gap is not counted several times.
    None = two independent dangers in one statement: catching one would hide missing the other."""
    if "+" in kind and any(x in kind for x in ("volatile", "f()", "(domain)")): return None
    for x in ("+check", "+unique"):
        if x in kind: return "add column " + x
    if "+references" in kind: return "add column default +references" if "default" in kind else "add column +references"
    return "add column (domain)" if "(domain)" in kind else kind

def twin_test(job):
    i, t = job; res = {}
    for side in ("fast", "slow"):
        db = f"twin{i}_{side}"; base = f"host=127.0.0.1 port={A.port} user=postgres client_encoding=utf8 dbname="
        with psycopg.connect(base + "postgres", autocommit=True) as c: c.execute(f"create database {db}")
        with psycopg.connect(base + db, autocommit=True) as c:
            c.execute(build(t[side + "_schema"], ROWS)); c.execute("analyze")
            c.execute(f"alter database {db} set timezone='{t[side + '_schema']['timezone']}'")
        res[side] = {k: sorted(warns(k, v)) for k, v in lint_with_db(t["sql"], A.port, db).items()}
        with psycopg.connect(base + "postgres", autocommit=True) as c: c.execute(f"drop database {db}")
    return {**t, "db": res}

if __name__ == "__main__":
    t0 = time.time(); jobs = plan(); fired = lint_all(list(jobs)); check(fired); w = {t: {s: bool(warns(t, r)) for s, r in fired[t].items()} for t in TOOLS}
    with ProcessPoolExecutor(4, initializer=start) as ex: runs = list(ex.map(explore, jobs.values(), chunksize=4))
    slow_sql, fast_sql, pool, judged = defaultdict(set), defaultdict(set), {}, 0
    for kind, sql, res in runs:
        if shape(kind) is None: continue
        good = [(c, r) for c, r in res if r["ok"]]; judged += len(good); fast = [c for c, r in good if not r["slow"]]
        for c, r in good:
            (slow_sql if r["slow"] else fast_sql)[shape(kind)].add(sql)
            if r["slow"]: pool.setdefault((shape(kind), r["work"], tuple(r["tables"])), []).append((kind, sql, c, fast))
    always = sorted(set(slow_sql) - set(fast_sql)); never = sorted(set(fast_sql) - set(slow_sql)); depends = sorted(set(slow_sql) & set(fast_sql))
    def caught(t, s): v = [w[t][q] for q in slow_sql[s]]; return "yes" if all(v) else "partly" if any(v) else "no"
    table = {s: {t: caught(t, s) for t in TOOLS} for s in always + depends}
    false = {t: [s for s in never if any(w[t][q] for q in fast_sql[s])] for t in TOOLS}
    # up to 4 minimal twin pairs per schema-dependent shape and effect
    todo = [x for (s, *_), m in sorted(pool.items()) if s in depends for x in random.Random(0).sample(m, min(4, len(m)))]
    with ProcessPoolExecutor(4, initializer=start) as ex: pairs = [p for p in ex.map(shrink, todo) if p["fast_schema"]]
    uniq = {}
    for p in pairs: uniq.setdefault((p["sql"], json.dumps(p["cause"])), p)
    pairs = list(uniq.values())
    with ThreadPoolExecutor(3) as ex: pairs = list(ex.map(twin_test, enumerate(pairs)))
    DBT = [t for t in TOOLS if t not in NO_DB]
    right = {t: [bool(p["db"]["slow"][t]) and not p["db"]["fast"][t] for p in pairs] for t in DBT}
    units = defaultdict(list)   # one unit per schema-dependent shape
    for i, p in enumerate(pairs): units[shape(p["kind"])].append(i)
    def told(t, ix): v = [right[t][i] for i in ix]; return "yes" if all(v) else "partly" if any(v) else "no"
    tw = {u: {t: told(t, ix) for t in DBT} for u, ix in units.items()}
    json.dump(dict(seed=A.seed, migrations=len(jobs), judged=judged, always=always, depends=depends, never=never, table=table, false_alarms=false, twin_table=tw, twins=pairs,
                   score={t: dict(always=sum(table[s][t] == "yes" for s in always), depends=sum(table[s][t] == "yes" for s in depends), false=len(false[t]),
                                  twins=sum(v[t] == 'yes' for v in tw.values()) if t in right else None) for t in TOOLS}), open(A.out + ".json", "w"), indent=1)
    print(f"seed {A.seed}: {judged} judged cases, {len(jobs)} migrations, {len(always)} always-slow / {len(depends)} schema-dependent / {len(never)} never-slow shapes, {round(time.time()-t0)}s")
    print(f"{'':40}" + "".join(f"{t:>19}" for t in TOOLS))
    for n, f in [("always slow: warned", lambda t: f"{sum(table[s][t]=='yes' for s in always)}/{len(always)}"), ("schema-dependent: warned", lambda t: f"{sum(table[s][t]=='yes' for s in depends)}/{len(depends)}"),
                 ("never slow: warned anyway", lambda t: f"{len(false[t])}/{len(never)}"), ("twins told apart, with db access", lambda t: f"{sum(v[t] == 'yes' for v in tw.values())}/{len(tw)}" if t in right else "can't")]:
        print(f"{n:40}" + "".join(f"{f(t):>19}" for t in TOOLS))
    print("\nNOT FULLY CAUGHT")
    for s in always + depends:
        if any(v != "yes" for v in table[s].values()): print(f"  {'always ' if s in always else 'depends'} {s:32}" + "".join(f"{table[s][t]:>19}" for t in TOOLS))
    print("\nWARNED, NEVER SLOW:", json.dumps(false))
    print(f"\nTWINS TOLD APART, WITH DATABASE ACCESS ({len(pairs)} pairs; yes = every pair: warned on the slow twin, quiet on the fast one)")
    for u, v in tw.items(): print(f"  {u:40}" + "".join(f"{v[t]:>19}" for t in DBT))
