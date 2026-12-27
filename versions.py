"""Do the answers change between Postgres versions?   bash versions.sh [--time]
1. The scoreboard's random cases, judged on every supported Postgres. Any case whose answer differs is listed.
2. The statements that only newer versions have: are they slow, and what do the linters say about them?
Writes newer.json. Times are only measured with --time, otherwise the old ones are kept."""
import json, os, sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
ALL = [15, 16, 17, 18, 19]
G = "create table g(id int, x int generated always as (id * 2) {kind}); insert into g(id) select generate_series(1, {n}); "
T = "create table t(id int, a text); insert into t select g, 'x' || g from generate_series(1, {n}) g; "
R = "create table r(id int primary key); insert into r select generate_series(1, {n}); "
P = "create table p(id int) partition by range (id); create table p_1 partition of p default; insert into p select generate_series(1, {n}); "
NEW = [  # (name, first version that has it, dangerous?, tables, statement); versions.sh fails if the third one is wrong
 ("Add a virtual column that is required", 18, True, T, "alter table t add column x int generated always as (id * 2) virtual not null;"),
 ("Add a virtual column with a CHECK rule", 18, True, T, "alter table t add column x int generated always as (id * 2) virtual check (x > 0);"),
 ("Add a named NOT NULL rule", 18, True, T, "alter table t add constraint c not null a;"),
 ("Start enforcing a foreign key", 18, True, T + R + "alter table t add constraint f foreign key (id) references r(id) not enforced;", "alter table t alter constraint f enforced;"),
 ("Start enforcing a CHECK rule", 19, True, T + "alter table t add constraint c check (id > 0) not enforced;", "alter table t alter constraint c enforced;"),
 ("Change the formula of a stored column", 17, True, G.replace("{kind}", "stored"), "alter table g alter column x set expression as (id * 3);"),
 ("Repack a table", 19, True, T, "repack t;"),
 ("Add a virtual column", 18, False, T, "alter table t add column x int generated always as (id * 2) virtual;"),
 ("Add a NOT NULL rule without checking old rows", 18, False, T, "alter table t add constraint c not null a not valid;"),
 ("Add a CHECK rule that isn't enforced", 18, False, T, "alter table t add constraint c check (id > 0) not enforced;"),
 ("Add a foreign key that isn't enforced", 18, False, T + R, "alter table t add constraint f foreign key (id) references r(id) not enforced;"),
 ("Link a partitioned table without checking old rows", 18, False, P + R, "alter table p add constraint f foreign key (id) references r(id) not valid;")]

def one_version(time):
    import fuzz; from judge import Judge
    j = Judge(fuzz.A.sock, fuzz.A.port, "versions"); full = j.c.info.parameter_status("server_version").split()[0]; new = {}
    for name, since, slow, tables, sql in NEW:
        r = j.raw(tables.replace("{n}", "2000"), sql, 2000)
        if since > j.c.info.server_version // 10000:
            if r["ok"]: raise SystemExit(f"{full} already has: {sql}")
            continue
        if not r["ok"] or r["slow"] != slow: raise SystemExit(f"unexpected on {full}: {sql} {r}")
        new[name] = {**r, "ms": j.time_raw(tables.replace("{n}", "1000000"), sql) if time else None}
    with ProcessPoolExecutor(2, initializer=fuzz.start) as ex: runs = list(ex.map(fuzz.explore, fuzz.plan().values(), chunksize=4))
    old = [[sql, c, f"{r['work']} {r['tables']} {r['lock']}" if r["ok"] and r["slow"] else "quick" if r["ok"] else "refused"] for _, sql, res in runs for c, r in res]
    json.dump(dict(version=full, new=new, old=old), open(fuzz.A.out, "w"))

def merge(folder):
    from linters import check, lint_one, warns
    V = {v: json.load(open(f"{folder}/{v}.json")) for v in ALL}; before = json.load(open("newer.json")) if os.path.exists("newer.json") else dict(new=[]); ms = {x["name"]: x["ms"] for x in before["new"]}
    rows = list(zip(*(V[v]["old"] for v in ALL))); assert len({len(V[v]["old"]) for v in ALL}) == 1 and all(x[:2] == r[0][:2] for r in rows for x in r)
    differ = [dict(sql=r[0][0], context=r[0][1], answers=dict(zip(map(str, ALL), (x[2] for x in r)))) for r in rows if len({x[2] for x in r}) > 1]; ran = sum(all(x[2] != "refused" for x in r) for r in rows)
    ask = [(n, v) for n in NEW for v in ALL if v >= n[1]]
    with ThreadPoolExecutor(4) as ex: said = dict(zip([(n[0], v) for n, v in ask], ex.map(lambda x: lint_one(x[0][4], str(x[1])), ask)))
    tools = list(next(iter(said.values()))); check({t: {k: f[t] or set() for k, f in said.items()} for t in tools}); out = []
    for name, since, slow, _, sql in NEW:
        got = {t: {"unread" if f[t] is None else "yes" if warns(t, f[t]) else "no" for (n, v), f in said.items() if n == name} for t in tools}
        r = V[ALL[-1]]["new"][name]; out.append(dict(name=name, since=since, slow=slow, sql=sql, work=r["work"], lock=r["lock"], ms=r["ms"] if r["ms"] is not None else ms.get(name), said={t: g.pop() if len(g) == 1 else "partly" for t, g in got.items()}))
    json.dump(dict(versions=[V[v]["version"] for v in ALL], cases=ran, differ=differ, new=out), open("newer.json", "w"), indent=1)
    print(f"{ran} cases ran on all of {[V[v]['version'] for v in ALL]}, {len(differ)} with a different answer"); [print(" ", d) for d in differ[:20]]
    for x in out: print(f"{'SLOW ' if x['slow'] else 'quick'} {x['since']}+ {str(x['ms']):>7} ms  {x['sql']:<85} " + "  ".join(f"{t}: {s}" for t, s in x["said"].items()))

if __name__ == "__main__":
    if sys.argv[1] == "--merge": merge(sys.argv[2])
    else: time = "--time" in sys.argv; sys.argv = [a for a in sys.argv if a != "--time"]; one_version(time)
