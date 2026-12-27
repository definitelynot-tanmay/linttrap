"""check.py must give the same answers as the judge.   bash run.sh test_check.py [cases]
1. Random migrations on random schemas: check.py sees only the empty tables and has to fill them itself.
2. The splitter, rows for awkward tables, locks kept by a transaction, and every "Instead" tip."""
import random, re, sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import psycopg
from check import Checker, split, tell
from judge import Judge
from space import PLAIN, TYPES, build, random_context, random_migration
SOCK, PORT = sys.argv[1:3]; N = int(sys.argv[3]) if len(sys.argv) > 3 else 1200
CONN = f"host={SOCK} port={PORT} user=postgres"; DSN = CONN + " dbname="

def fresh(db, schema, small=()):
    with psycopg.connect(DSN + "postgres", autocommit=True) as c: c.execute(f"drop database if exists {db} with (force)"); c.execute(f"create database {db}")
    with psycopg.connect(DSN + db, autocommit=True) as c:
        c.execute(schema); tz = re.search(r"set timezone='(.*?)'", schema)
        if tz: c.execute(f"alter database {db} set timezone='{tz[1]}'")
    k = Checker(CONN, db, small); k.prepare(); return k
def batch(seed):
    rng = random.Random(seed); j = Judge(SOCK, int(PORT), f"tc{seed}j"); out = []
    for i in range(N // 40):
        ctx = random_context(rng); (kind, sql) = random_migration(rng)
        if ctx["default_partition"] == "empty": ctx["default_partition"] = "rows"   # check.py puts rows in every table, so the judge has to as well
        setup = build(ctx, 2000)
        if ctx["other_partition"] == "yes": setup += f"insert into p_sib(id, a{', v' if ctx['d_used'] == 'yes' else ''}) select 1200000000+g, {TYPES[ctx['a_type']]}{chr(44) + chr(39) + 'x' + chr(39) if ctx['d_used'] == 'yes' else ''} from generate_series(1,2000) g;"
        want = j.raw(setup, sql, 2000)
        if not want["ok"]: continue
        k = fresh(f"tc{seed}", build(ctx, 0)); (got,), _ = k.run(sql); k.c.close()
        out.append((kind, sql, ctx, want, got["verdict"], sorted(k.name[o] for o in got.get("copied", set()) | got.get("read", set())), str(got.get("error", ""))[:150]))
    return out

def hand():
    bad = 0
    def same(what, got, want):
        nonlocal bad
        if got != want: bad += 1; print("DIFF", what, "\n  got ", got, "\n  want", want)
    same("split", split("-- a;\nselect 'x;''y', E'\\';', \"a;b\"; /* ; /* ; */ ; */\n\ncreate function f() returns int as $b$ begin; end $b$ language sql;\ncreate function g() returns int begin atomic select 1; select 2; end;\nselect $1$;"),
         [(2, "select 'x;''y', E'\\';', \"a;b\""), (4, "create function f() returns int as $b$ begin; end $b$ language sql"), (5, "create function g() returns int begin atomic select 1; select 2; end"), (6, "select $1$")])
    odd = """create type mood as enum ('ok','bad'); create domain pos as int check (value > 0); create schema "My App";
      create table users(id bigserial primary key, email varchar(200) unique not null, mood mood not null, age int check (age between 18 and 20), tags text[], n numeric(5,2) not null, during tstzrange, ip inet);
      create table "My App"."Order Items"(id uuid primary key, user_id bigint references users, status text not null check (status in ('new','paid')), meta jsonb not null, p pos not null, total int generated always as (3) stored);
      create table ev(id bigint generated always as identity, at date not null, primary key (id, at)) partition by range (at);
      create table ev_25 partition of ev for values from ('2025-01-01') to ('2026-01-01'); create table ev_rest partition of ev default;
      create table h(id int, k text) partition by list (k); create table h_a partition of h for values in ('a','b'); create table h_1 partition of h for values in ('c') partition by hash (id); create table h_1_0 partition of h_1 for values with (modulus 2, remainder 0);
      create table self(id int primary key, parent int not null references self, constraint x exclude using btree (id with =)); create materialized view mv as select id from users;"""
    k = fresh("tc_odd", odd); same("every table filled", {k.name[o]: n for o, n in k.rows.items() if n < 50}, {})
    v = lambda k, sql, wrap=True: [r["verdict"] for r in k.run(sql, wrap)[0]]
    one = lambda schema, sql, wrap=True, small=(): v(fresh("tc_one", schema, small), sql, wrap)
    same("odd names", v(k, 'alter table "My App"."Order Items" add constraint c check (status is not null);'), ["BLOCKS"]); k.c.close()
    T = "create table t(id int, a text); create table r(id int primary key); create table u(id int);"
    same("own transaction each", one(T, "alter table t add column x int; create table z as select * from u;", False), ["ok", "ok"])
    same("lock kept by the transaction", one(T, "alter table t add column x int; create table z as select * from u;"), ["ok", "BLOCKS"])
    same("begin and commit in the file", one(T, "begin; alter table t add column x int; commit; create table z as select * from u;"), ["ok", "ok"])
    same("rules broken by made-up rows", one("create table t(id int, s text check (s in ('a')), n int check (n > 5000));", "update t set id = 1; alter table t add constraint c check (id > 9000); alter table t add constraint d check (id > 0);"), ["ok", "BLOCKS", "BLOCKS"])
    same("small table", one(T, "create index on t(a);", True, ["t"]), ["ok"]); same("new table", one(T, "create table n(id int); insert into n select 1; create index on n(id);"), ["ok"] * 3)
    same("vacuum full", one(T, "vacuum t; vacuum full t; reindex database tc_one;", False), ["ok", "BLOCKS", "BLOCKS"]); same("truncate", one(T, "truncate t;"), ["ok"]); same("real error", one(T, "alter table nope add x int;"), ["failed"])
    k = fresh("tc_own", T); res, _ = k.run("alter table t add column x int; create index on t(a); create table z as select * from u; alter table u alter column id set not null;")
    same("whose lock is it", [(r["verdict"], sorted(k.name[o] for o in r["earlier"]), "separate migration" in str(tell(k, r)[1])) for r in res], [("ok", [], False), ("BLOCKS", ["t"], False), ("BLOCKS", ["t"], True), ("BLOCKS", ["t"], False)]); k.c.close()
    # every tip: the original blocks, and doing what the tip says does not
    pg = psycopg.connect(DSN + "postgres").info.server_version // 10000
    new = [(18, "alter table t add column x int generated always as (id) virtual;", "ok"), (18, "alter table t add column x int generated always as (id) virtual not null;", "BLOCKS"), (18, "alter table t add constraint c check (id > 0) not enforced;", "ok"),
           (19, "alter table t add constraint c check (id > 0) not enforced; alter table t alter constraint c enforced;", "BLOCKS"), (18, "alter table t add constraint f foreign key (id) references r(id) not enforced; alter table t alter constraint f enforced;", "BLOCKS"),
           (19, "repack r;", "BLOCKS"), (19, "repack (concurrently, verbose) r;", "ok"), (19, "repack (concurrently off) r;", "BLOCKS"), (19, "repack;", "BLOCKS"), (17, "alter table g alter column x set expression as (id * 3);", "BLOCKS")]
    for since, sql, want in new:
        if pg >= since: same(sql, one(T + "create table g(id int, x int generated always as (id * 2) stored);", sql, False)[-1], want)
    later = [("alter table t add constraint n not null a;", "alter table t add constraint n not null a not valid; alter table t validate constraint n;")] * (pg >= 18) + [(s, "repack (concurrently) r;") for s in ("repack r;", "vacuum full r;", "vacuum (verbose, full) r;", "cluster r using r_pkey;")] * (pg >= 19)
    for sql, tip in later + [("create index i on t(a);", "create index concurrently i on t(a);"), ("create unique index i on t(a);", "create unique index concurrently i on t(a);"), ("reindex table r;", "reindex table concurrently r;"),
                     ("alter table t add constraint f foreign key (id) references r(id);", "alter table t add constraint f foreign key (id) references r(id) not valid; alter table t validate constraint f;"),
                     ("alter table t add check (id > 0);", "alter table t add constraint c check (id > 0) not valid; alter table t validate constraint c;"),
                     ("alter table t alter column a set not null;", "alter table t add constraint c check (a is not null) not valid; alter table t validate constraint c; alter table t alter column a set not null;"),
                     ("alter table t add constraint q unique (a);", "create unique index concurrently q on t(a); alter table t add constraint q unique using index q;"),
                     ("alter table t add column x uuid default gen_random_uuid();", "alter table t add column x uuid; alter table t alter column x set default gen_random_uuid(); update t set x = gen_random_uuid() where id < 100;")]:
        k = fresh("tc_tip", T); (r,), _ = k.run(sql, not sql.startswith("vacuum")); same("has a tip: " + sql, (r["verdict"], bool(tell(k, r)[1])), ("BLOCKS", True)); k.c.close()
        same("tip: " + tip, set(one(T, tip, False)), {"ok"})
    print("hand-made cases:", "all as expected" if not bad else f"{bad} differ"); return bad

if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex: h = ex.submit(hand); runs = [x for b in ex.map(batch, range(40)) for x in b]; bad = h.result()
    n = Counter()
    for kind, sql, ctx, want, got, tables, err in runs:
        ok = got == ("BLOCKS" if want["slow"] else "ok"); n[want["slow"], ok] += 1
        if not ok and (bad := bad + 1) < 25: print("DIFF", sql, "| judge:", want["work"], want["tables"], "| check:", got, tables, err, "|", {f: x for f, x in ctx.items() if x != PLAIN[f]})
    print(f"random cases: {n[True, True]}/{n[True, True] + n[True, False]} blocking and {n[False, True]}/{n[False, True] + n[False, False]} harmless ones match the judge"); sys.exit(bool(bad))
