"""Check your own migration: loads your tables into a throwaway Postgres, fills them with made-up rows, runs the migration and watches what it blocks.
usage: bash check.sh new.sql --schema schema.sql     check one file against a schema (pg_dump --schema-only --no-owner --no-privileges)
       bash check.sh db/migrations                   check the newest file in a folder, after running all the older ones
       bash check.sh db/migrations --base main       check every file that was added or changed since a git branch
--pg 18       the Postgres version to test on, 15 to 19 (default 16; downloaded if it isn't installed)
--small a,b   tables too small to matter      --no-transaction   your tool doesn't wrap each file in a transaction
Exit code: 0 = nothing blocks, 1 = something would block, 2 = the migration could not be run."""
import argparse, os, re, subprocess, sys, tempfile
from pathlib import Path
import psycopg
from judge import BLOCKS_WRITES
ROWS, FEW = 1000, 50   # a table with fewer rows than FEW can't show whether it was read
USER = "n.nspname !~ '^pg_' and n.nspname <> 'information_schema'"

# ---- reading files ----------------------------------------------------------
TOKEN = re.compile(r"""--[^\n]*|/\*|(?<![\w$])[eE]'(?:\\.|''|[^'\\])*'|'(?:''|[^'])*'|"(?:""|[^"])*"|(?<![\w$])\$(\w*)\$.*?\$\1\$|;""", re.S)
def split(text):
    """-> [(line, statement without comments)], split the way psql does."""
    out, cur, start, i = [], "", None, 0
    def add(s, at):
        nonlocal cur, start
        if start is None and s.strip(): start = text.count("\n", 0, at + len(s) - len(s.lstrip())) + 1
        cur += s
    while m := TOKEN.search(text, i):
        add(text[i:m.start()], i); t, i = m[0], m.end()
        if t == "/*":   # comments can be nested
            depth = 1
            while depth and (n := re.compile(r"/\*|\*/").search(text, i)): depth += 1 if n[0] == "/*" else -1; i = n.end()
            if depth: i = len(text)
            cur += " "
        elif t.startswith("--"): cur += " "
        elif t == ";" and not (re.search(r"\bbegin\s+atomic\b", cur, re.I) and not re.search(r"\bend\s*$", cur, re.I)):
            if cur.strip(): out.append((start, cur.strip()))
            cur, start = "", None
        else: add(t, m.start())
    add(text[i:], i)
    if cur.strip(): out.append((start, cur.strip()))
    return out
def up(path):
    """The text of a migration, without the part that undoes it (dbmate, goose, sql-migrate)."""
    return re.split(r"(?im)^--\s*(?:migrate:down|\+goose\s+down|\+migrate\s+down)", path.read_text())[0]
def folder(p):
    natural = lambda f: [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.findall(r"\d+|\D+", str(f.relative_to(p)))]
    return sorted((f for f in p.rglob("*.sql") if not re.search(r"(\.|_|^)(down|undo|rollback)\.sql$", f.name, re.I)), key=natural)

# ---- made-up rows -----------------------------------------------------------
def value(base, cat, mod):
    """A value for row g. Every table gets the same ones, so foreign keys match."""
    if base == "numeric" and mod >= 4: p, s = (mod - 4) >> 16, (mod - 4) & 0x7ff; return f"g % {10 ** max(1, min(p - s, 12))}"
    if cat == "E": return "enum"
    return {"int2": "g", "bool": "g%2=0", "uuid": "md5(g::text)", "json": "g::text", "jsonb": "g::text", "bytea": "g::text::bytea", "date": "date '2020-01-01'+g",
            "timestamp": "timestamp '2020-01-01'+g*interval '1 min'", "timestamptz": "timestamptz '2020-01-01'+g*interval '1 min'", "time": "time '00:00'+g*interval '1 s'",
            "timetz": "time '00:00'+g*interval '1 s'", "interval": "g*interval '1 s'", "inet": "'10.0.0.0'::inet+g", "cidr": "('10.0.0.0'::inet+g)::cidr", "tsvector": "g::text", "xml": "'<a/>'"
            }.get(base) or {"N": "g", "S": "g::text", "A": "'{}'", "R": "'empty'"}.get(cat)

class Checker:
    def __init__(self, dsn, db, small=()):
        self.dsn, self.db, self.small, self.rows = f"{dsn} dbname=", db, set(small), {}; self.c = psycopg.connect(self.dsn + db, autocommit=True)
    def q(self, sql, *a): return self.c.execute(sql, a or None).fetchall()

    def prepare(self):
        """Fill every table and remember which ones existed before the migration."""
        self.kind = {o: k for o, k in self.q(f"select c.oid, relkind::text from pg_class c join pg_namespace n on n.oid=relnamespace where relkind in ('r','p','m') and {USER}")}
        self.name = {o: x for o, x in self.q(f"select c.oid, case when nspname='public' then quote_ident(relname) else format('%I.%I', nspname, relname) end from pg_class c join pg_namespace n on n.oid=relnamespace where relkind in ('r','p','m') and {USER}")}
        for o, k in self.kind.items():
            if k == "r": self.fill(o)
        for o, k in self.kind.items():
            if k == "m": self.c.execute(f"refresh materialized view {self.full(o)}"); self.count(o)
        self.c.execute("analyze")
    def full(self, o): return self.q("select format('%%I.%%I', nspname, relname) from pg_class c join pg_namespace n on n.oid=relnamespace where c.oid=%s", o)[0][0]
    def count(self, o): self.rows[o] = self.q(f"select count(*) from only {self.full(o)}")[0][0]
    def bounds(self, o):
        """For a partition: {key column: a literal that belongs in it}"""
        out = {}
        while up_ := self.q("""select i.inhparent, pg_get_expr(c.relpartbound, c.oid), array(select attname::text from unnest(p.partattrs::int2[]) with ordinality k(n, i) join pg_attribute a on a.attrelid=p.partrelid and a.attnum=k.n order by i)
                              from pg_class c join pg_inherits i on i.inhrelid=c.oid join pg_partitioned_table p on p.partrelid=i.inhparent where c.oid=%s and c.relispartition""", o):
            o, b, keys = up_[0]
            if m := re.match(r"FOR VALUES (?:FROM|IN) \((.*?)\)(?: TO |$)", b or ""):
                for k, v in zip(keys, re.findall(r"'(?:''|[^'])*'|[^,\s]+", m[1])):
                    if v not in ("MINVALUE", "MAXVALUE", "NULL"): out.setdefault(k, v)
        return out
    def fill(self, o):
        t = self.full(o); cols = self.q("""with recursive b(att, typ, mod) as (select attnum, atttypid, atttypmod from pg_attribute where attrelid=%s and attnum>0 and not attisdropped and attgenerated=''
              union all select att, typbasetype, typtypmod from b join pg_type y on y.oid=typ where typtype='d')
            select a.attname, format_type(a.atttypid, a.atttypmod), y.typname::text, y.typcategory::text, b.mod, a.attnotnull, y.typtype::text, format_type(y.oid, null) from b join pg_type y on y.oid=typ and typtype<>'d' join pg_attribute a on a.attrelid=%s and a.attnum=att order by att""", o, o)
        lit = self.bounds(o); fits = self.q("select pg_get_partition_constraintdef(%s)", o)[0][0] or "true"; tries = [{}] + ([lit] if lit else []) + ([{k: f"{v}::bigint+g" for k, v in lit.items() if re.fullmatch(r"'?-?\d+'?", v)}] if lit else [])
        ident = lambda s: '"' + s.replace('"', '""') + '"'
        self.c.execute("savepoint fill" if self.open else "begin")
        self.c.execute("set local session_replication_role=replica"); checks = self.q("select relchecks from pg_class where oid=%s", o)[0][0]
        if checks: self.c.execute("update pg_class set relchecks=0 where oid=%s", (o,))   # the rows need not make sense, they only have to be there
        for swap in tries:
            sel, names = [], []
            for col, typ, base, cat, mod, need, tt, btyp in cols:
                v = swap.get(col) or value(base, cat, mod)
                if v == "enum": v = f"(enum_range(null::{btyp}))[1]"
                if v is None and not need: continue
                sel.append(f"({v or 'g::text'})::{typ} as {ident(col)}"); names.append(ident(col))
            if not names: break
            for conflict in ("on conflict do nothing", ""):
                self.c.execute("savepoint f2")
                try:
                    self.c.execute(f"insert into {t}({', '.join(names)}) overriding system value select {', '.join(names)} from (select {', '.join(sel)} from generate_series(1,{ROWS}) g) x where {fits if set(re.findall(r'[a-z_]+', fits)) and len(names) else 'true'} {conflict}"); self.c.execute("release savepoint f2"); break
                except psycopg.Error as e: self.c.execute("rollback to savepoint f2"); self.why = str(e).split("\n")[0]
        if checks: self.c.execute("update pg_class set relchecks=%s where oid=%s", (checks, o))
        self.c.execute("set local session_replication_role=origin"); self.count(o); self.c.execute("release savepoint fill" if self.open else "commit")
    open = False
    def twin(self):
        """A second checker on a copy of the database."""
        zone = self.q("show timezone")[0][0]; self.c.close(); k = object.__new__(Checker); k.__dict__ = {**self.__dict__, "db": self.db + "_copy", "rows": dict(self.rows)}
        with psycopg.connect(self.dsn + "template1", autocommit=True) as a: a.execute(f"drop database if exists {k.db} with (force)"); a.execute(f"create database {k.db} template {self.db}")
        for x in (self, k): x.c = psycopg.connect(x.dsn + x.db, autocommit=True); x.c.execute("select set_config('timezone', %s, false)", (zone,))
        return k

    # ---- one statement ------------------------------------------------------
    def stats(self): return {o: (r, s) for o, r, s in self.q("select relid, seq_tup_read+coalesce(idx_tup_fetch,0), seq_scan from pg_stat_xact_all_tables") if o in self.kind}
    def files(self): return dict(self.q("select oid, relfilenode from pg_class where relkind in ('r','m')"))
    def locks(self):
        out = {}
        for o, m in self.q("select relation, mode from pg_locks where pid=pg_backend_pid() and locktype='relation' and granted"):
            if o in self.kind and m in BLOCKS_WRITES: out[o] = "all" if m == "AccessExclusiveLock" or out.get(o) == "all" else "writes"
        return out
    def measure(self, sql):
        """Run it inside a savepoint. -> dict, or the psycopg error"""
        self.c.execute("savepoint s"); before, old = self.stats(), self.files()
        try: self.c.execute(sql)
        except psycopg.Error as e: self.c.execute("rollback to savepoint s"); return e
        after, new = self.stats(), self.files(); diff = {o: (r - before.get(o, (0, 0))[0], s - before.get(o, (0, 0))[1]) for o, (r, s) in after.items()}
        read = {o for o, (r, _) in diff.items() if self.rows.get(o, 0) >= FEW and r >= self.rows[o] * .9}; unsure = {o for o, (_, s) in diff.items() if s > 0 and 0 <= self.rows.get(o, ROWS) < FEW}
        copied = set() if re.match(r"truncate\b", sql, re.I) else {o for o, f in old.items() if o in self.kind and new.get(o, f) != f}
        now = self.locks(); self.c.execute("release savepoint s")
        return dict(read=read - copied, copied=copied, unsure=unsure - copied, locks=now)
    def judge(self, line, sql):
        """-> dict(line, sql, verdict = BLOCKS / unsure / unfit / ok / failed, ...). Must be called inside a transaction."""
        r = self.measure(sql); dml = re.match(r"(insert|update|delete|merge|with|select|copy|do|call|values)\b", sql, re.I)
        if isinstance(r, psycopg.Error) and r.sqlstate and r.sqlstate[:2] in ("22", "23") and not dml:
            # The made-up rows broke a rule while Postgres was going through them, which shows that it reads the table. Try again without rows.
            t = r.diag.table_name; hit = {o for o in self.kind if t and self.full(o) == f"{self.q('select quote_ident(%s)', r.diag.schema_name)[0][0]}.{self.q('select quote_ident(%s)', t)[0][0]}"} or {o for o in self.kind if self.rows.get(o)}
            self.c.execute("savepoint e"); self.c.execute("set local session_replication_role=replica")
            for o in hit:
                if self.kind[o] != "m": self.c.execute(f"delete from {self.full(o)}")
            self.c.execute("set local session_replication_role=origin"); first, r = r, self.measure(sql)
            if isinstance(r, psycopg.Error): self.c.execute("rollback to savepoint e"); r = first
            else: r["read"] |= {o for o in (hit if t else r["locks"]) if o in r["locks"] or t} - r["copied"]; self.refill(hit)
        elif isinstance(r, psycopg.Error) and r.sqlstate in ("23514", "23503"):   # it changes made-up rows that never followed the rules: switch the rules off
            self.c.execute("savepoint e"); self.c.execute("set local session_replication_role=replica"); off = self.q("select oid, relchecks from pg_class where relchecks > 0 and relkind in ('r','p')")
            self.c.execute("update pg_class set relchecks=0 where relchecks > 0 and relkind in ('r','p')"); first, r = r, self.measure(sql)
            if isinstance(r, psycopg.Error): self.c.execute("rollback to savepoint e"); r = first
            else:
                for o, n in off: self.c.execute("update pg_class set relchecks=%s where oid=%s", (n, o))
                self.c.execute("set local session_replication_role=origin")
        if isinstance(r, psycopg.Error): return dict(line=line, sql=sql, verdict="unfit" if r.sqlstate and r.sqlstate[:2] in ("22", "23") else "failed", error=r)
        return self.verdict(line, sql, r)
    def refill(self, tables):
        for o in tables:
            if self.kind[o] == "r" and self.q("select 1 from pg_class where oid=%s", o): self.fill(o)
    def verdict(self, line, sql, r):
        big = lambda s: {o for o in s if self.name[o] not in self.small}
        copied, read, unsure = big(r["copied"]), big(r["read"]), big(r["unsure"]); blocked = {o: m for o, m in r["locks"].items() if o in big(r["locks"])}
        v = "BLOCKS" if (copied or read) and blocked else "unsure" if unsure & set(blocked) else "ok"
        return dict(line=line, sql=sql, verdict=v, copied=copied, read=read, unsure=unsure, blocked=blocked, earlier=set())
    def outside(self, line, sql):
        """Statements that refuse to run in a transaction, so their locks can't be read afterwards. Only the CONCURRENTLY kinds and plain VACUUM let others write."""
        old = self.files()
        try: self.c.execute(sql)
        except psycopg.Error as e: return dict(line=line, sql=sql, verdict="failed", error=e)
        if re.match(r"repack\s*\([^)]*\bconcurrently\b(?!\s+(false|off|0)\b)", sql, re.I): return self.verdict(line, sql, dict(read=set(), copied=set(), unsure=set(), locks={}))
        new = self.files(); copied = {o for o in self.kind if new.get(o) != old.get(o) and o in new}; whole = re.match(r"reindex\b", sql, re.I) and not re.search(r"\bconcurrently\b", sql, re.I)
        read = {o for o, k in self.kind.items() if k == "r"} if whole else set()
        return self.verdict(line, sql, dict(read=read, copied=copied, unsure=set(), locks={o: "all" for o in copied} | {o: "writes" for o in read}))

    def run(self, text, wrap=True):
        """Check one migration file. -> (results, note)"""
        todo, out, note = split(text), [], None; alone = []; first = lambda s: re.match(r"\w*", s)[0].lower()
        if any(re.match(r"(begin|start\s+transaction)\b", s, re.I) for _, s in todo) or re.search(r"(?im)^--.*(transaction:\s*false|\bno\s+transaction|\bnotransaction)", text): wrap = False
        def start(): self.c.execute("begin"); self.open = True
        def stop(how="commit"):
            if self.open: self.c.execute(how)
            self.open = False
        if wrap and len(todo) > 1: k = self.twin(); alone, _ = k.run(text, False); k.c.close()   # to see which locks each line takes by itself
        if wrap: start()
        for line, sql in todo:
            if not wrap and re.match(r"(begin|start\s+transaction)\b", sql, re.I): stop(); start(); continue
            if not wrap and first(sql) in ("commit", "end", "rollback", "abort") and not re.search(r"\bto\b", sql, re.I): stop("rollback" if first(sql) in ("rollback", "abort") else "commit"); continue
            own = not self.open
            if own: start()
            r = self.judge(line, sql)
            if r["verdict"] == "failed" and r["error"].sqlstate == "25001":
                if wrap: stop("rollback"); again, _ = self.run(text, False); return again, f"line {line} can't run inside a transaction, so every statement was judged on its own"
                if own: stop("rollback"); r = self.outside(line, sql)
            if own: stop("rollback" if "error" in r else "commit")
            out.append(r)
            if r["verdict"] == "failed": stop("rollback"); break
        stop()
        for r, own in zip(out, alone):
            if "blocked" in r and "blocked" in own: r["earlier"] = {o for o, m in r["blocked"].items() if own["blocked"].get(o) != m}; r["alone"] = own["verdict"]
        return out, note

# ---- telling people ---------------------------------------------------------
INSTEAD = [  # (statement, what to do instead); test_check.py runs each of these to make sure it doesn't block
 (r"create\s+(unique\s+)?index\b", "use CREATE INDEX CONCURRENTLY, in a file that runs without a transaction."),
 (r"reindex\b", "use REINDEX ... CONCURRENTLY, in a file that runs without a transaction."),
 (r"alter\s+table\b.*\badd\s+(constraint\s+\S+\s+)?(foreign\s+key|check|not\s+null)\b", "add it with NOT VALID, then run VALIDATE CONSTRAINT in a later migration."),
 (r"alter\s+table\b.*\bset\s+not\s+null\b", "add CHECK (column IS NOT NULL) NOT VALID, run VALIDATE CONSTRAINT in a later migration, then SET NOT NULL is instant."),
 (r"alter\s+table\b.*\badd\s+(constraint\s+\S+\s+)?unique\b", "build the index with CREATE UNIQUE INDEX CONCURRENTLY, then add the constraint with USING INDEX."),
 (r"alter\s+table\b.*\badd\s+(column\s+)?\S+\s+[^,]*\bdefault\b", "add the column without the default, set the default separately, then fill old rows in small batches."),
 (r"(repack|cluster|vacuum\s*(\([^)]*)?\bfull)\b", "use REPACK (CONCURRENTLY), in a file that runs without a transaction. The table needs a primary key.", 19)]
SHOW = {"unsure": "unsure", "unfit": "unsure"}
def tell(k, r):
    """-> (what happens, what to do instead or None)"""
    N = lambda s: (lambda x: x[0] if len(x) == 1 else ", ".join(x[:-1]) + " and " + x[-1])(sorted(k.name[o] for o in s)) if len(s) < 4 else f"{len(s)} tables"
    if r["verdict"] == "unfit": return "Can't tell: it doesn't work with the made-up rows. Postgres said: " + str(r["error"]).strip().split("\n")[0], None
    if r["verdict"] == "failed": return "Postgres refused it: " + str(r["error"]).strip().split("\n")[0], None
    work = " and ".join(x for x in (f"copies every row of {N(r['copied'])}" if r["copied"] else "", f"reads every row of {N(r['read'])}" if r["read"] else "") if x)
    if r["verdict"] == "ok":
        if not work: return "", None
        return work[0].upper() + work[1:] + (", but nobody else has to wait." if not re.match(r"(update|delete|merge)\b", r["sql"], re.I) else ". Only the rows it changes are locked, until the transaction ends."), None
    if r["verdict"] == "unsure": return f"Might read all of {N(r['unsure'] & set(r['blocked']))} while locking it. The table couldn't be filled with rows, so this can't be told for sure.", None
    full, part = {o for o, m in r["blocked"].items() if m == "all"}, {o for o, m in r["blocked"].items() if m != "all"}
    s = work[0].upper() + work[1:] + ". Until it's done, nobody can " + ", or ".join(x for x in (f"read or write {N(full)}" if full else "", f"write to {N(part)}" if part else "") if x) + "."
    if r["earlier"]: s += f" The lock on {N(r['earlier'])} comes from an earlier line in this transaction."
    if r.get("alone") == "ok": return s, "move it to a separate migration, so the earlier lock is gone by then."
    hint = next((h for p, h, *since in INSTEAD if re.match(p, r["sql"], re.I | re.S) and k.c.info.server_version >= 10000 * sum(since)), None)
    return s, None if any(k.kind[o] == "p" for o in r["blocked"]) else hint

def main():
    ap = argparse.ArgumentParser(prog="check.sh", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument("sock", help=argparse.SUPPRESS); ap.add_argument("port", help=argparse.SUPPRESS)
    ap.add_argument("files", nargs="+"); ap.add_argument("--schema", action="append", default=[]); ap.add_argument("--base"); ap.add_argument("--small", default=""); ap.add_argument("--no-transaction", action="store_true"); a = ap.parse_args()
    os.chdir(os.environ.get("CALLER", ".")); new, old = [], []
    def die(m): print("check.sh:", m); sys.exit(2)
    for f in map(Path, a.schema): old += folder(f) if f.is_dir() else [f]
    for f in map(Path, a.files):
        if not f.is_dir(): new.append(f); continue
        every = folder(f)
        if a.base:
            g = subprocess.run(["git", "diff", "--name-only", "--no-renames", "--relative", "--diff-filter=AM", "-z", a.base, "--", str(f)], text=True, capture_output=True)
            if g.returncode: die("git diff failed: " + g.stderr.strip())
            changed = {Path(x).resolve() for x in g.stdout.split("\0") if x} | {Path(x).resolve() for x in subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "-z", "--", str(f)], text=True, capture_output=True).stdout.split("\0") if x}
            pick = [x for x in every if x.resolve() in changed]
        else: pick = every[-1:]
        new += pick; old += [x for x in every if x not in pick]
    for f in new + old:
        if not f.is_file(): die(f"no such file: {f}")
    if not new: print("No new migrations to check."); return
    conn = f"host={a.sock} port={a.port} user=postgres"; psql = os.path.join(os.environ["PGBIN"], "psql"); trouble = []
    with psycopg.connect(conn + " dbname=postgres", autocommit=True) as c: c.execute("create database app")
    with tempfile.TemporaryDirectory() as d:
        for i, f in enumerate(old):
            p = Path(d, f"{i}.sql"); p.write_text(up(f)); r = subprocess.run([psql, "-X", "-q", "-h", a.sock, "-p", a.port, "-U", "postgres", "-d", "app", "-f", str(p)], text=True, capture_output=True, env={**os.environ, "PGOPTIONS": "-c client_min_messages=error"})
            trouble += [f"{f}:{m[1]}: {m[2]}" for m in re.finditer(r"^psql:.*?\.sql:(\d+): ERROR:\s+(.*)", r.stderr, re.M) if not re.match(r'role ".*" does not exist', m[2])]
    if trouble: print(f"Your schema didn't load completely, so the result may be wrong ({len(trouble)} error{'s' * (len(trouble) > 1)}):", *["  " + t for t in trouble[:8]], "", sep="\n")
    k = Checker(conn, "app", [x.strip() for x in a.small.split(",") if x.strip()]); k.prepare()
    if empty := sorted(k.name[o] for o, t in k.kind.items() if t == "r" and k.rows[o] < FEW): print("Could not fill with rows:", ", ".join(empty), "\n")
    gh = os.environ.get("GITHUB_ACTIONS") == "true"; esc = lambda s: s.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A"); md, n, bad, shaky, failed = [], 0, 0, 0, False
    for f in new:
        res, note = k.run(up(f), not a.no_transaction); print(f); md.append(f"\n**{f}**\n"); width = max([len(str(r["line"])) for r in res] or [1])
        if note: print(f"  Note: {note}.")
        for r in res:
            what, hint = tell(k, r); short = " ".join(r["sql"].split()); short = short if len(short) < 90 else short[:87] + "..."; pad = " " * (width + 17); n += 1; bad += r["verdict"] == "BLOCKS"; shaky += r["verdict"] in SHOW; failed |= r["verdict"] == "failed"
            print(f"  line {r['line']:>{width}}  {SHOW.get(r['verdict'], r['verdict']):<7} {short}"); [print(pad + x) for x in ([what] if what else []) + ([f"Instead: {hint}"] if hint else [])]
            if r["verdict"] != "ok":
                md.append(f"- **{SHOW.get(r['verdict'], r['verdict'])}**, line {r['line']}: `{short.replace('`', chr(39))}`  \n  {what}" + (f"  \n  Instead: {hint}" if hint else ""))
                if gh: print(f"::{'warning' if r['verdict'] in SHOW else 'error'} file={esc(str(f)).replace(',', '%2C').replace(':', '%3A')},line={r['line']},title=LintTrap::{esc(what + (' Instead: ' + hint if hint else ''))}")
        if failed: print("Stopped here."); break
    end = "The migration could not be run to the end." if failed else f"{bad} of {n} statement{'s' * (n > 1)} would block your app on a big table." if bad else f"Nothing blocks for certain, but {shaky} of {n} couldn't be judged." if shaky else f"None of the {n} statements block your app." if n != 1 else "It doesn't block your app."
    print("\n" + end)
    if gh and os.environ.get("GITHUB_STEP_SUMMARY"): open(os.environ["GITHUB_STEP_SUMMARY"], "a").write("### LintTrap\n" + end + "\n" + "\n".join(md if bad or shaky or failed else []) + "\n")
    sys.exit(2 if failed else 1 if bad else 0)
if __name__ == "__main__": main()
