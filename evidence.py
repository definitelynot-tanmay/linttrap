"""One worked example per dangerous kind of change: what Postgres did, how long it held the lock on a million rows, and what each tool said.
Writes evidence.json for the page. Stops if an example disagrees with scoreboard.json.   bash run.sh evidence.py [--keep-times]
--keep-times refreshes what the tools say but keeps the measured times, so they all come from the same machine."""
import json, sys, tempfile
from concurrent.futures import ProcessPoolExecutor
from judge import Judge
from linters import ADAPTERS, BIN, HEAD, bytebase, eugene_rules, load, run, warns
from space import PLAIN
ROWS = 1_000_000
# shape: (statement, schema features that make it slow, features that make it fast or None, when it is slow)
EX = {
 "add check": ("alter table t add constraint c9 check (id is not null);", {}, None, None),
 "add column +check": ("alter table t add column x int check (x is null or x is not null);", {}, None, None),
 "add column +unique": ("alter table t add column x int unique;", {}, None, None),
 "add column default +references": ("alter table t add column x int default 1 references r(id);", {}, None, None),
 "add column default volatile": ("alter table t add column x uuid default gen_random_uuid();", {}, None, None),
 "add column generated stored": ("alter table t add column x bigint generated always as (id*2) stored;", {}, None, None),
 "add column identity": ("alter table t add column x bigint generated always as identity;", {}, None, None),
 "add column serial": ("alter table t add column x bigserial;", {}, None, None),
 "add exclusion": ("alter table t add constraint x9 exclude using btree (id with =);", {}, None, None),
 "add foreign key": ("alter table t add constraint fk9 foreign key (id) references r(id);", {}, None, None),
 "add primary key": ("alter table t add primary key (id);", {}, None, None),
 "add unique": ("alter table t add constraint u9 unique (id);", {}, None, None),
 "cluster": ("cluster t using t_idx;", {"id_index": "unique"}, None, None),
 "create index": ("create index i9 on t(id);", {}, None, None),
 "add column (domain)": ("alter table t add column x d;", {"d_check": "check"}, {}, "the custom type has a CHECK or NOT NULL rule"),
 "add column default f()": ("alter table t add column x int default f();", {"f_volatility": "volatile"}, {}, "the function is VOLATILE, which is the default"),
 "add primary key using index": ("alter table t add constraint t_pk primary key using index t_idx;", {"id_index": "unique"}, {"id_index": "unique", "id_null": "not null"}, "the column still allows NULL"),
 "alter column type": ("alter table t alter column a type varchar(100);", {"a_type": "varchar(200)"}, {"a_type": "varchar(50)"}, "the old type is longer, or stored differently"),
 "attach default partition": ("alter table p attach partition t default;", {"other_partition": "yes"}, {}, "the parent already has another partition"),
 "attach partition": ("alter table p attach partition t for values from (0) to (1000000000);", {}, {"id_check": "range"}, "no CHECK proves the range, or a default partition holds rows"),
 "create index on partitioned": ("create index i9 on p(id);", {"default_partition": "rows"}, {}, "any partition holds rows"),
 "create partition of": ("create table p_new partition of p for values from (1000000000) to (1100000000);", {"default_partition": "rows"}, {}, "the default partition holds rows"),
 "domain add check": ("alter domain d add constraint d9 check (length(value) < 99);", {"d_used": "yes"}, {}, "a table has a column of that type"),
 "domain set not null": ("alter domain d set not null;", {"d_used": "yes"}, {}, "a table has a column of that type"),
 "reindex table": ("reindex table t;", {"id_index": "unique"}, {}, "the table has an index"),
 "set logged": ("alter table t set logged;", {"persistence": "unlogged"}, {}, "the table is unlogged"),
 "set not null": ("alter table t alter column a set not null;", {}, {"a_check": "validated"}, "no valid CHECK proves it already"),
 "set unlogged": ("alter table t set unlogged;", {}, {"persistence": "unlogged"}, "the table is logged")}

def said(sql):
    """-> {tool: (warned, [messages])}: the blocking claims if there are any, otherwise whatever else it printed about the statement."""
    out = {}
    with tempfile.TemporaryDirectory() as d:
        f = d + "/m.sql"; open(f, "w").write(HEAD + sql + "\n")
        def pick(tool, found, extra=()):
            hit = [(r, m) for r, m in found if warns(tool, [r])]
            out[tool] = (bool(hit or extra), list(dict.fromkeys([m for _, m in hit] or list(extra) or [m for _, m in found])))
        pick("Squawk", [(v["rule_name"], v["message"]) for v in load(run(BIN["Squawk"], "--pg-version", "16", "--reporter", "json", f), "Squawk") if v["line"] >= 2])
        pick("Bytebase", bytebase(f)[f])
        e = load(run(BIN["Eugene"], "lint", "-a", "-f", "json", f), "Eugene"); eugene_rules(e, sql)
        pick("Eugene", [(h["id"], h["help"]) for h in e["statements"][-1]["triggered_rules"]])
        pick("pgfence", [(f"{c['ruleId']}/{c['risk']}", c["message"]) for c in load(run(BIN["pgfence"], "analyze", "--min-pg-version", "16", "--output", "json", f), "pgfence")["results"][0]["checks"]])
        m = load(run(BIN["MigrationPilot"], "analyze", f, "--format", "json", "--offline", "--no-config", "--pg-version", "16"), "MigrationPilot")
        pick("MigrationPilot", [(f"{v['ruleId']}/{v['severity']}", v["message"]) for v in m["violations"]], ["No rule fired. Its risk table lists the lock as: " + x["detail"] for x in m["riskFactors"] if "(long-held)" in x["detail"]])
        for t, lint in ADAPTERS.items(): pick(t, lint(f)["messages"])
    return out

OLD = json.load(open("evidence.json")) if "--keep-times" in sys.argv else None
def one(s):
    sql, slow, fast, when = EX[s]; j = Judge(sys.argv[1], int(sys.argv[2]), "ev_" + "".join(c if c.isalnum() else "_" for c in s))
    r = j({**PLAIN, **slow}, sql); assert r["ok"] and r["slow"], (s, r)
    if fast is not None: q = j({**PLAIN, **fast}, sql); assert q["ok"] and not q["slow"], (s, q)
    if OLD: assert OLD[s]["sql"] == sql, s; ms, fast_ms = OLD[s]["ms"], OLD[s]["fast_ms"]
    else: ms, fast_ms = j.time_ms({**PLAIN, **slow}, sql, ROWS), None if fast is None else j.time_ms({**PLAIN, **fast}, sql, ROWS)
    return s, dict(sql=sql, when=when, work=r["work"], table=r["tables"][0], lock=r["lock"], ms=ms, fast_ms=fast_ms, said=said(sql))

if __name__ == "__main__":
    D = json.load(open("scoreboard.json")); assert set(EX) == set(D["always"] + D["depends"]), set(EX) ^ set(D["always"] + D["depends"])
    with ProcessPoolExecutor(3) as ex: out = dict(ex.map(one, EX))   # 3 at a time: leaves a core free, so timings stay steady
    for s, e in out.items():
        for t, (w, _) in e["said"].items():
            if D["table"][s][t] != "partly" and w != (D["table"][s][t] == "yes"): raise SystemExit(f"example disagrees with the scoreboard: {s} {t}")
    json.dump(out, open("evidence.json", "w"), indent=1)
    for s, e in sorted(out.items(), key=lambda x: -x[1]["ms"]): print(f"{s:32}{e['ms']:>9} ms  fast {e['fast_ms']}  {e['work']} {e['lock']}")
