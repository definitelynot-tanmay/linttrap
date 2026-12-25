"""Small trial: does Squawk agree with what real Postgres does?
usage: trial.py SOCKET_DIR PORT   (disposable Postgres, trust auth, user postgres)"""
import json, re, subprocess, sys, tempfile, os
from concurrent.futures import ThreadPoolExecutor
from cases import TWINS
SOCK, PORT = sys.argv[1:3]
SQUAWK = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".venv/bin/squawk")
SMALL, BIG = 1000, 1_000_000
BLOCKS_WRITES = {"ShareLock", "ShareRowExclusiveLock", "ExclusiveLock", "AccessExclusiveLock"}
# Rules that are advice/style or fire on every ALTER, not a claim that this statement is slow.
ADVICE = {"require-lock-timeout", "require-statement-timeout", "require-timeout-settings", "prefer-robust-stmts",
          "prefer-text-field", "prefer-bigint-over-int", "prefer-identity", "require-table-schema"}

def psql(db, sql):
    r = subprocess.run(["psql", "-h", SOCK, "-p", PORT, "-U", "postgres", "-qXAt", "-v", "ON_ERROR_STOP=1", "-d", db],
                       input=sql, text=True, capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr + "\n" + sql)
    return r.stdout + r.stderr

def judge(setup, ddl, n, k):
    db = f"fa_{k}"
    psql("postgres", f"drop database if exists {db}"); psql("postgres", f"create database {db}")
    psql(db, setup.replace("{N}", str(n)).replace("{DB}", db)); psql(db, "vacuum analyze")
    out = psql(db, f"""
create temp table b as select oid, relname, relfilenode from pg_class where relnamespace='public'::regnamespace and relkind='r';
begin;
create temp table clk as select clock_timestamp() t0;
{ddl}
select 'MS|'||round(extract(epoch from clock_timestamp()-t0)*1000,1) from clk;
select 'REWRITE|'||c.relname from pg_class c join b using(oid) where c.relfilenode<>b.relfilenode;
select 'SCAN|'||relname from pg_stat_xact_user_tables where schemaname='public' and seq_tup_read>={n};
select 'LOCK|'||c.relname||'|'||l.mode from pg_locks l join pg_class c on c.oid=l.relation
 where l.pid=pg_backend_pid() and c.relkind='r' and c.relnamespace='public'::regnamespace;
rollback;""")
    psql("postgres", f"drop database {db}")
    rows = [l.split("|") for l in out.splitlines() if "|" in l]
    ms = float(next(r[1] for r in rows if r[0] == "MS"))
    rewrite = {r[1] for r in rows if r[0] == "REWRITE"}; scan = {r[1] for r in rows if r[0] == "SCAN"}
    locks = {}
    for r in rows:
        if r[0] == "LOCK": locks.setdefault(r[1], set()).add(r[2])
    hot = [t for t in rewrite | scan if locks.get(t, set()) & BLOCKS_WRITES]
    return dict(ms=ms, work="rewrite" if rewrite else "scan" if scan else "none", slow=bool(hot),
                lock=sorted(set().union(*[locks.get(t, set()) for t in hot or locks]) & BLOCKS_WRITES))

def squawk(ddl, history=""):
    # Timeouts set as Squawk recommends, so only substantive findings remain.
    head = "set lock_timeout='2s';\nset statement_timeout='60s';\n"
    with tempfile.NamedTemporaryFile("w", suffix=".sql", delete=False) as f: f.write(head + history + ddl + "\n")
    r = subprocess.run([SQUAWK, "--pg-version", "16", "--reporter", "json", f.name], text=True, capture_output=True)
    os.unlink(f.name)
    last = (head + history).count("\n")
    v = [x for x in json.loads(r.stdout or "[]") if x["line"] >= last]
    return sorted({x["rule_name"] for x in v}), {x["rule_name"]: x["message"] for x in v}

def run_case(job):
    k, name, ddl, ctx, setup = job
    rules, msgs = squawk(ddl); warn = [r for r in rules if r not in ADVICE]
    small, big = judge(setup, ddl, SMALL, k), judge(setup, ddl, BIG, k)
    hrules, _ = squawk(ddl, re.sub(r"insert into .*?;|alter database .*?;", "", setup) + "\n")
    v = {(1,1):"correct",(0,0):"correct",(1,0):"MISSED",(0,1):"FALSE ALARM"}[(big["slow"], bool(warn))]
    return dict(pair=name, context=ctx, sql=ddl, ms_1k=small["ms"], ms_1m=big["ms"], work=big["work"], lock=big["lock"],
        slow=big["slow"], squawk=warn, squawk_advice=[r for r in rules if r in ADVICE], messages={r: msgs[r] for r in warn},
        squawk_with_schema=[r for r in hrules if r not in ADVICE], verdict=v)

jobs = [(i, n, d, c, s) for i, (n, d, c, s) in enumerate((n, d, c, s) for n, d, *tw in TWINS for c, s in tw)]
# Verdicts use locks/rewrites/scans, not the clock, so parallel runs cannot change them; ms values are approximate.
with ThreadPoolExecutor(4) as ex: results = list(ex.map(run_case, jobs))
for r in results:
    print(f"{r['pair']:18}{r['context']:27}{r['ms_1k']:>7}{r['ms_1m']:>8} ms  {r['work']:8}{'SLOW' if r['slow'] else 'fast':5}{r['verdict']:12} {','.join(r['squawk']) or '-':37} [+schema: {','.join(r['squawk_with_schema']) or '-'}] advice={r['squawk_advice']}")
json.dump(results, open("results.json", "w"), indent=1)
from collections import Counter; print(Counter(r["verdict"] for r in results))
