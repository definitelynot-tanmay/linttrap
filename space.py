"""The random space. A context (existing schema) and a migration are drawn independently and share only
object names, so any two contexts under one migration are twins: same SQL, different schema.
Nothing here says which combinations are dangerous."""
import random

TYPES = {  # type -> value expression for row g
 "text": "'x'||g", "varchar(50)": "'x'||g", "varchar(200)": "'x'||g", "varchar": "'x'||g", "char(10)": "'x'||g",
 "int": "g", "smallint": "g%30000", "bigint": "g", "numeric(10,2)": "g", "numeric(10,4)": "g*0.5", "numeric": "g", "float8": "g",
 "timestamp": "timestamp '2020-01-01'+g*interval '1 min'", "timestamp(3)": "timestamp '2020-01-01'+g*interval '1 min'",
 "timestamptz": "timestamptz '2020-01-01'+g*interval '1 min'", "date": "date '2020-01-01'+g",
 "uuid": "md5(g::text)::uuid", "jsonb": "to_jsonb(g)", "json": "to_json(g)", "d": "'x'||g"}

# feature -> possible values; the first is the plain default the shrinker moves towards
FEATURES = {
 "a_type": list(TYPES), "a_null": ["nullable", "not null"], "a_check": ["none", "validated", "not valid"],
 "a_index": ["none", "btree"], "id_type": ["int", "bigint"], "id_null": ["nullable", "not null"],
 "id_index": ["none", "unique", "pk"], "id_check": ["none", "not null", "range"], "c1": ["none", "validated", "not valid"],
 "d_check": ["none", "check", "not null"], "d_used": ["no", "yes"], "f_volatility": ["immutable", "stable", "volatile"],
 "timezone": ["UTC", "Asia/Kolkata"], "default_partition": ["none", "empty", "rows", "rows + check"],
 "other_partition": ["no", "yes"], "child_table": ["no", "yes"], "persistence": ["logged", "unlogged"]}
PLAIN = {k: v[0] for k, v in FEATURES.items()}

def random_context(rng):
    # half the features stay plain, otherwise most contexts are odd in ways that make every migration fail
    return {k: (rng.choice(v) if rng.random() < .5 or k == "a_type" else v[0]) for k, v in FEATURES.items()}

def build(c, n):
    """SQL that creates the context with n rows per table."""
    v = TYPES[c["a_type"]]; cols = "id, a" + (", v" if c["d_used"] == "yes" else ""); vv = ", 'x'" if c["d_used"] == "yes" else ""
    q = [f"set timezone='{c['timezone']}'",
         "create domain d as text" + {"none": "", "check": " check (value <> '')", "not null": " not null"}[c["d_check"]],
         f"create function f() returns int language plpgsql {c['f_volatility']} as 'begin return 1; end'",
         f"create table r(id int primary key)", f"insert into r select generate_series(1,{n})",
         f"create {'unlogged ' if c['persistence']=='unlogged' else ''}table t(id {c['id_type']}{' not null' if c['id_null']=='not null' else ''},"
         f" a {c['a_type']}{' not null' if c['a_null']=='not null' else ''}{', v d' if vv else ''})",
         f"insert into t({cols}) select g, {v}{vv} from generate_series(1,{n}) g"]
    nv = {"validated": "", "not valid": " not valid"}
    if c["a_check"] != "none": q.append("alter table t add constraint a_nn check (a is not null)" + nv[c["a_check"]])
    if c["c1"] != "none": q.append("alter table t add constraint c1 check (id > -1)" + nv[c["c1"]])
    if c["id_check"] == "not null": q.append("alter table t add constraint id_c check (id is not null)")
    if c["id_check"] == "range": q.append("alter table t add constraint id_c check (id is not null and id >= 0 and id < 1000000000)")
    if c["a_index"] == "btree": q.append("create index a_idx on t(a)")
    if c["id_index"] == "unique": q.append("create unique index t_idx on t(id)")
    if c["id_index"] == "pk": q.append("alter table t add constraint t_idx primary key (id)")
    q.append("create table p(like t) partition by range (id)")
    if c["other_partition"] == "yes": q.append("create table p_sib partition of p for values from (1200000000) to (1300000000)")
    if c["default_partition"] != "none":
        q.append("create table p_def partition of p default")
        if c["default_partition"] != "empty": q.append(f"insert into p_def({cols}) select 2000000000+g, {v}{vv} from generate_series(1,{n}) g")
        if c["default_partition"] == "rows + check": q.append("alter table p_def add constraint pd_c check (id is not null and id >= 2000000000)")
    if c["child_table"] == "yes":
        q += ["create table t_child() inherits (t)", f"insert into t_child({cols}) select {n}+g, {v}{vv} from generate_series(1,{n}) g"]
    return ";\n".join(q) + ";"

DEFAULTS = {"int": ["1", "f()", "(random()*9)::int"], "bigint": ["0", "f()"], "text": ["'x'", "md5(random()::text)", "current_user"],
            "timestamptz": ["now()", "clock_timestamp()", "'2020-01-01'"], "uuid": ["gen_random_uuid()"], "jsonb": ["'{}'"],
            "numeric(10,2)": ["0", "f()"], "boolean": ["false"], "d": ["'x'"], "date": ["current_date"]}
SIMPLE = [
 ("set not null", "alter table t alter column {c} set not null"), ("drop not null", "alter table t alter column {c} drop not null"),
 ("set default", "alter table t alter column a set default null"), ("drop default", "alter table t alter column a drop default"),
 ("drop column", "alter table t drop column a"), ("rename column", "alter table t rename column a to a2"),
 ("set statistics", "alter table t alter column a set statistics 500"), ("set fillfactor", "alter table t set (fillfactor=70)"),
 ("add check", "alter table t add constraint c9 check ({c} is not null)"),
 ("add check not valid", "alter table t add constraint c9 check ({c} is not null) not valid"),
 ("validate constraint", "alter table t validate constraint c1"), ("drop constraint", "alter table t drop constraint c1"),
 ("add foreign key", "alter table t add constraint fk9 foreign key (id) references r(id)"),
 ("add foreign key not valid", "alter table t add constraint fk9 foreign key (id) references r(id) not valid"),
 ("add primary key", "alter table t add primary key (id)"), ("add primary key using index", "alter table t add constraint t_pk primary key using index t_idx"),
 ("add unique", "alter table t add constraint u9 unique ({c})"), ("add unique using index", "alter table t add constraint t_u unique using index t_idx"),
 ("add exclusion", "alter table t add constraint x9 exclude using btree (id with =)"),
 ("attach partition", "alter table p attach partition t for values from (0) to (1000000000)"),
 ("attach default partition", "alter table p attach partition t default"),
 ("create partition of", "create table p_new partition of p for values from (1000000000) to (1100000000)"),
 ("create index", "create index i9 on t({c})"), ("create index on partitioned", "create index i9 on p(id)"),
 ("reindex table", "reindex table t"), ("cluster", "cluster t using t_idx"),
 ("domain add check", "alter domain d add constraint d9 check (length(value) < 99)"),
 ("domain add check not valid", "alter domain d add constraint d9 check (length(value) < 99) not valid"),
 ("domain set not null", "alter domain d set not null"), ("set logged", "alter table t set logged"), ("set unlogged", "alter table t set unlogged"),
 ("create trigger", "create trigger tr9 before insert on t for each row execute function suppress_redundant_updates_trigger()"),
 ("enable rls", "alter table t enable row level security"), ("replica identity full", "alter table t replica identity full")]

def random_migration(rng):
    """-> (kind, sql). kind names the statement shape and groups findings."""
    x = rng.random()
    if x < .25:
        ty = rng.choice(list(TYPES)); us = rng.random() < .3
        return "alter column type", f"alter table t alter column a type {ty}{' using a::'+ty if us else ''};"
    if x < .55:
        ty = rng.choice(list(DEFAULTS)); kind, s = "add column", f"alter table t add column x {ty}"
        if ty == "d": kind += " (domain)"
        if rng.random() < .6:
            e = rng.choice(DEFAULTS[ty]); s += f" default {e}"; kind += " default " + ("f()" if e == "f()" else "volatile" if "random" in e or "clock" in e else "stable")
            if rng.random() < .3: s += " not null"
        extra = rng.choice([""]*6 + [" unique", " check (x is null or x is not null)", " references r(id)" if ty == "int" else ""])
        return kind + (" +" + extra.split()[0] if extra else ""), s + extra + ";"
    if x < .62:
        return rng.choice([("add column generated stored", "alter table t add column x bigint generated always as (id*2) stored;"),
                           ("add column identity", "alter table t add column x bigint generated always as identity;"),
                           ("add column serial", "alter table t add column x bigserial;")])
    kind, s = rng.choice(SIMPLE); return kind, s.replace("{c}", rng.choice(["id", "a"])) + ";"
