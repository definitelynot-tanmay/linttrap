"""Adapters for the tools under test. Each returns the rules that fired on the migration's own statement.
A tool "warns" when at least one fired rule claims the statement scans, rewrites, or blocks for long (see BLOCKING).
Every rule that can fire must be classified here: an unknown rule stops the run instead of being scored silently."""
import json, os, subprocess, tempfile
from concurrent.futures import ThreadPoolExecutor
HERE = os.path.dirname(os.path.abspath(__file__))
BIN = dict(Squawk=f"{HERE}/.venv/bin/squawk", Eugene=f"{HERE}/tools/cargo/bin/eugene", pgfence=f"{HERE}/tools/node_modules/.bin/pgfence",
           MigrationPilot=f"{HERE}/tools/node_modules/.bin/migrationpilot", Bytebase=f"{HERE}/tools/bytebase/bytebase-lint",
           **{"pg-migration-lint": f"{HERE}/tools/pg-migration-lint/pg-migration-lint", "safe-migrate": f"{HERE}/tools/cargo/bin/safe-migrate",
              "diesel-guard": f"{HERE}/tools/cargo/bin/diesel-guard", "pgsafe": f"{HERE}/tools/cargo/bin/pgsafe"})
# Squawk, diesel-guard and pgsafe can't look at a schema. Bytebase can, but its rules that claim blocking only look at the statement.
NO_DB = {"Squawk", "Bytebase", "diesel-guard", "pgsafe"}
ENV = {**os.environ, "DO_NOT_TRACK": "1", "PGFENCE_TELEMETRY": "0", "PGPASS": "x"}
# Timeouts are set the way the tools recommend, so only findings about the statement itself remain.
HEAD = "set lock_timeout='2s';\nset statement_timeout='60s';\n"

BLOCKING = dict(
 Squawk="changing-column-type adding-not-nullable-field adding-field-with-default constraint-missing-not-valid adding-foreign-key-constraint "
        "disallowed-unique-constraint require-concurrent-index-creation require-concurrent-reindex adding-serial-primary-key-field ban-alter-domain-with-add-constraint",
 Eugene="E1 E2 E5 E6 E7 E8 E10 E11 W14",
 # pgfence rules count at MEDIUM or above; at LOW the message says the statement is quick.
 pgfence="add-column-constrained-domain add-column-identity add-column-inline-check add-column-inline-foreign-key/HIGH add-column-inline-unique "
         "add-column-non-constant-default add-column-stored-generated add-constraint-check-no-not-valid add-constraint-exclude add-constraint-fk-no-not-valid "
         "add-constraint-unique add-pk-using-index add-pk-without-using-index alter-column-set-not-null alter-column-type alter-domain-validate attach-partition "
         "add-constraint-not-null-no-not-valid alter-column-set-expression alter-constraint-enforced ban-alter-domain-add-constraint cluster create-index-not-concurrent create-index-partitioned-parent add-column-unresolved-custom-type create-table-partition-of reindex-non-concurrent set-logged-unlogged",
 MigrationPilot="MP001 MP002 MP003/critical MP005 MP007 MP014 MP015 MP018 MP021 MP027 MP030 MP031 MP032 MP043 MP044 MP047 MP062 MP072 MP094 MP104 long-lock-yes",
 # Benefit of the doubt: the type rule only speaks of "system performance". The default rule is meant for Postgres before 11, but Bytebase's own rule sets turn it on for every version.
 Bytebase="INDEX_CREATE_CONCURRENTLY STATEMENT_ADD_FOREIGN_KEY_NOT_VALID STATEMENT_ADD_CHECK_NOT_VALID STATEMENT_DISALLOW_ADD_NOT_NULL STATEMENT_DISALLOW_ADD_COLUMN_WITH_DEFAULT "
          "COLUMN_DEFAULT_DISALLOW_VOLATILE COLUMN_DISALLOW_CHANGE_TYPE",
 **{# PGM006 at note level is about your own functions: "if this function is volatile (the default), it forces a full table rewrite".
    "pg-migration-lint": "PGM001 PGM005 PGM006 PGM007 PGM013 PGM014 PGM015 PGM016 PGM017 PGM018 PGM019 PGM021 PGM022 PGM024",
    # Only tiers 1 and 2. Tier 3 is what safe-migrate itself labels [SAFE], so it isn't a warning.
    "safe-migrate": "blocking-constraint blocking-index-constraint blocking-partition-mutation require-concurrent-index require-concurrent-reindex size-aware-add-column "
                    "table-rewrite-access-method type-change-rewrite vacuum-full",
    # DropColumnCheck says that dropping a column "typically triggers a table rewrite".
    "diesel-guard": "AddCheckConstraintCheck AddColumnCheck AddDomainCheckConstraintCheck AddExcludeConstraintCheck AddForeignKeyCheck AddIdentityColumnCheck AddIndexCheck AddNotNullCheck "
                    "AddPrimaryKeyCheck AddSerialColumnCheck AddUniqueConstraintCheck AlterColumnTypeCheck DropColumnCheck GeneratedColumnCheck ReindexCheck",
    "pgsafe": "add-check-without-not-valid add-column-generated-stored add-column-identity add-column-serial add-column-volatile-default add-domain-constraint-without-not-valid add-domain-not-null "
              "add-exclusion-constraint add-fk-without-not-valid add-index-non-concurrent add-primary-key-without-index add-unique-constraint alter-column-type attach-partition reindex-non-concurrent "
              "set-logged-unlogged set-not-null vacuum-full-cluster"})
# Style, timeouts, app compatibility, data loss, or a lock the message itself calls brief. Fair advice, never scored.
NOT_BLOCKING = dict(
 Squawk="require-lock-timeout require-statement-timeout prefer-robust-stmts prefer-text-field prefer-bigint-over-int prefer-bigint-over-smallint prefer-identity "
        "prefer-timestamp-tz ban-char-field ban-drop-column ban-drop-constraint ban-drop-default ban-drop-not-null renaming-column",
 Eugene="E3 E4 E9 E15 W12 W13",
 pgfence="add-column-constant-default add-column-inline-foreign-key/MEDIUM add-column-serial add-column-stable-default add-constraint-check-not-valid add-constraint-not-null-not-valid add-constraint-unique-using-index "
         "alter-column-default alter-column-set-not-null/LOW alter-column-type/LOW create-trigger drop-column drop-constraint drop-not-null enable-rls fk-missing-index prefer-bigint-over-int "
         "prefer-identity rename-column replica-identity-full validate-constraint add-column-constrained-domain/LOW add-column-json ban-char-field brief-access-exclusive prefer-text-field prefer-timestamptz",
 MigrationPilot="MP003/warning MP010 MP013 MP016 MP017 MP019 MP023 MP029 MP052 MP057 MP069 MP071 MP074 MP086 MP090 MP100 MP101 MP102 MP103 MP110",
 Bytebase="COLUMN_NO_NULL COLUMN_REQUIRE_DEFAULT NAMING_FULLY_QUALIFIED SCHEMA_BACKWARD_COMPATIBILITY STATEMENT_CREATE_SPECIFY_SCHEMA TABLE_DISALLOW_PARTITION TABLE_NO_FOREIGN_KEY STATEMENT_NON_TRANSACTIONAL",
 **{"pg-migration-lint": "PGM009 PGM101 PGM103 PGM105 PGM106 PGM109 PGM501 PGM505",
    "safe-migrate": "backwards-incompatible-rename irreversible-migration lock-risk missing-idempotency overbroad-grant unbounded-replica-identity-full volatile-default "
                    "blocking-constraint/Tier3 blocking-index-constraint/Tier3 blocking-partition-mutation/Tier3 require-concurrent-index/Tier3 size-aware-add-column/Tier3 type-change-rewrite/Tier3",
    "diesel-guard": "AddJsonColumnCheck CharTypeCheck CreateTableWithoutPkCheck DropNotNullCheck IdempotencyAlterCheck IdempotencyCreateCheck IdempotencyIndexCheck RenameColumnCheck TimestampTypeCheck",
    "pgsafe": "add-trigger drop-column drop-constraint drop-not-null fk-without-covering-index prefer-identity rename"})
BLOCKING, NOT_BLOCKING = ({t: set(v.split()) for t, v in d.items()} for d in (BLOCKING, NOT_BLOCKING))

def warns(tool, fired):
    """fired: iterable of 'rule/level' -> the blocking claims among them."""
    out = set()
    for f in fired:
        rule = f.split("/")[0]; b, n = BLOCKING[tool], NOT_BLOCKING[tool]
        if f in n: continue
        if f in b: out.add(f); continue
        if rule in b:
            if not (tool == "pgfence" and f.endswith(("/LOW", "/SAFE"))): out.add(f)
        elif rule not in n: raise SystemExit(f"unclassified rule: {tool} {f}")
    return out

def check(fired):
    """Stop with every rule that still has to be sorted into BLOCKING or NOT_BLOCKING, instead of only the first."""
    new = sorted({f"{t} {f}" for t, by in fired.items() for fs in by.values() for f in fs if not {f, f.split("/")[0]} & (BLOCKING[t] | NOT_BLOCKING[t])})
    if new: raise SystemExit("unclassified rule: " + ", ".join(new))

def run(*a, cwd=None, env=ENV): return subprocess.run(a, text=True, capture_output=True, env=env, cwd=cwd or tempfile.gettempdir())
def load(r, tool):
    try: return json.JSONDecoder().raw_decode(r.stdout.lstrip())[0]
    except ValueError: raise SystemExit(f"{tool} gave no JSON: {(r.stderr or r.stdout)[:400]}")
def eugene_rules(d, sql):
    want = sql.strip().rstrip(";").lower(); st = [s for s in d["statements"] if s["sql"].strip().rstrip(";").lower() == want]
    if not st: raise SystemExit(f"eugene did not report on: {sql}")
    return {h["id"] for s in st for h in s["triggered_rules"]}

def mp_rules(d):
    # Its report also has a "Long lock? YES" column, sometimes next to "No violations found. Migration is safe". It gets credit for the column.
    return {f"{v['ruleId']}/{v['severity']}" for v in d["violations"]} | ({"long-lock-yes"} if any("(long-held)" in f["detail"] for f in d["riskFactors"]) else set())

def bytebase(*files):
    """-> {file: [(rule, message)] about the migration's own statement, or None if it can't read the file}"""
    d = load(run(BIN["Bytebase"], *files), "Bytebase")
    return {f: None if isinstance(x, dict) else [(v["rule"], v["message"]) for v in x if v["line"] >= 3] for f, x in d.items()}

def result(tool, raw, found):
    """What every adapter below returns. found: [(rule/level, message)], or None if the tool says it can't read the file."""
    rules = sorted({r for r, _ in found or []})
    return dict(warned=bool(warns(tool, rules)), rules_triggered=rules, raw_output=raw, messages=found or [], unread=found is None)

# One adapter per tool: a .sql file that starts with HEAD, and optionally the connection string of the database it will run on.
def pgsafe(file, db=None, pg=16):
    r = run(BIN["pgsafe"], "--no-config", "--format", "json", file); f = load(r, "pgsafe")["files"][0]
    return result("pgsafe", r.stdout, None if "error" in f else [(f"{x['rule_id']}/{x['severity']}", x["message"]) for x in f["findings"] if x["location"]["line"] >= 3])

def diesel_guard(file, db=None, pg=16):
    with tempfile.TemporaryDirectory() as d:   # it reads its settings from the folder it runs in
        open(d + "/diesel-guard.toml", "w").write(f'framework = "sqlx"\npostgres_version = {pg}\n'); r = run(BIN["diesel-guard"], "check", file, "--format", "json", cwd=d)
    if "Failed to parse SQL" in r.stderr: return result("diesel-guard", r.stderr, None)
    return result("diesel-guard", r.stdout, [(v["check_name"], v["problem"]) for f in load(r, "diesel-guard") for v in f["violations"] if v["line"] >= 3])

def safe_migrate(file, db=None, pg=16):
    """With a database it first saves a snapshot of the schema and the table sizes (safe-migrate sync)."""
    with tempfile.TemporaryDirectory() as d:
        seen = ["--no-cache"]
        if db:
            r = run(BIN["safe-migrate"], "sync", "--out", d + "/cache", cwd=d, env={**ENV, "DATABASE_URL": db}); seen = ["--cache", d + "/cache"]
            if not os.path.exists(d + "/cache"): raise SystemExit("safe-migrate sync failed: " + (r.stderr or r.stdout)[-300:].replace("\n", " "))
        r = run(BIN["safe-migrate"], "lint", *seen, "--json", "--assume-pg-version", f"{min(int(pg), 18)}0000", "--file", file, cwd=d)   # it knows versions up to 18
    j = load(r, "safe-migrate")
    if any(e["code"] == "unsupported_statement" for e in j["evidence"]): return result("safe-migrate", r.stdout, None)
    found = [(f"{v['rule_id']}/{v['tier']}", v["reason"]) for v in j["violations"] if v["location"]["line"] >= 3]
    return result("safe-migrate", r.stdout, found)

def pg_migration_lint(file, db=None, pg=16):
    """It can't connect to a database. It learns the schema from earlier migrations, so it gets the database's schema as the first one."""
    with tempfile.TemporaryDirectory() as d:
        os.mkdir(d + "/migrations"); open(d + "/migrations/2.sql", "w").write(open(file).read())
        open(d + "/lint.toml", "w").write('[migrations]\npaths = ["migrations"]\n[output]\nformats = ["sarif"]\ndir = "out"\n')
        if db:
            s = run(os.environ.get("PGBIN", "/usr/lib/postgresql/16/bin") + "/pg_dump", "--schema-only", "--no-owner", db)
            if s.returncode: raise SystemExit("pg_dump for pg-migration-lint failed: " + s.stderr[-300:].replace("\n", " "))
            open(d + "/migrations/1.sql", "w").write("".join(l for l in s.stdout.splitlines(True) if not l.startswith("\\")))   # without psql's own commands
        r = run(BIN["pg-migration-lint"], "--config", "lint.toml", "--changed-files", "migrations/2.sql", "--fail-on", "none", cwd=d)
        if not os.path.exists(d + "/out/findings.sarif"): raise SystemExit("pg-migration-lint gave no report: " + (r.stderr or r.stdout)[-300:].replace("\n", " "))
        raw = open(d + "/out/findings.sarif").read()
    found = [(f"{x['ruleId']}/{x['level']}", x["message"]["text"].split(" The linter has not seen ")[0]) for x in json.loads(raw)["runs"][0]["results"] if x["locations"][0]["physicalLocation"]["region"]["startLine"] >= 3]
    return result("pg-migration-lint", raw, None if any(r.startswith("PGM902") for r, _ in found) else found)

ADAPTERS = {"pg-migration-lint": pg_migration_lint, "safe-migrate": safe_migrate, "diesel-guard": diesel_guard, "pgsafe": pgsafe}

def lint_all(sqls):
    """Cached on disk for the versions in versions.json."""
    path = f"{HERE}/.lint_cache.json"; now = json.load(open(f"{HERE}/versions.json")); c = json.load(open(path)) if os.path.exists(path) else {}
    c = c["rules"] if c.get("versions") == now else {}
    new = [s for s in sqls if s not in c]
    if new:
        r = lint_fresh(new)
        for s in new: c[s] = {t: sorted(r[t][s]) for t in r}
        json.dump(dict(versions=now, rules=c), open(path, "w"))
    return {t: {s: set(c[s][t]) for s in sqls} for t in BIN}

def lint_fresh(sqls):
    """SQL text only. -> {tool: {sql: set(fired)}}"""
    out = {t: {s: set() for s in sqls} for t in BIN}
    with tempfile.TemporaryDirectory() as d:
        path = {}
        for i, s in enumerate(sqls):
            path[s] = f"{d}/{i}.sql"; open(path[s], "w").write(HEAD + s + "\n")
        back = {p: s for s, p in path.items()}; files = list(back)
        for v in load(run(BIN["Squawk"], "--pg-version", "16", "--reporter", "json", *files), "Squawk"):
            if v["line"] >= 2: out["Squawk"][back[v["file"]]].add(v["rule_name"])
        for f, x in bytebase(*files).items():
            if x is None: raise SystemExit(f"Bytebase can't read: {back[f]}")
            out["Bytebase"][back[f]] = {r for r, _ in x}
        def one(s):  # pgfence too: it carries schema knowledge across files given in one call, which would leak between cases
            p = load(run(BIN["pgfence"], "analyze", "--min-pg-version", "16", "--output", "json", path[s]), "pgfence")["results"][0]["checks"]
            e = eugene_rules(load(run(BIN["Eugene"], "lint", "-a", "-f", "json", path[s]), "Eugene"), s)
            m = load(run(BIN["MigrationPilot"], "analyze", path[s], "--format", "json", "--offline", "--no-config", "--pg-version", "16"), "MigrationPilot")
            a = {t: f(path[s]) for t, f in ADAPTERS.items()}
            if no := [t for t, r in a.items() if r["unread"]]: raise SystemExit(f"{no[0]} can't read: {s}")
            return s, {"Eugene": e, "MigrationPilot": mp_rules(m), "pgfence": {f"{c['ruleId']}/{c['risk']}" for c in p}, **{t: set(r["rules_triggered"]) for t, r in a.items()}}
        with ThreadPoolExecutor(4) as ex:
            for s, by in ex.map(one, sqls):
                for t, fired in by.items(): out[t][s] = fired
    return out

def lint_one(sql, pg):
    """One statement, for one Postgres version. -> {tool: set(fired), or None if the tool says it can't read the statement}"""
    with tempfile.TemporaryDirectory() as d:
        f = f"{d}/m.sql"; open(f, "w").write(HEAD + sql + "\n")
        sq = {v["rule_name"] for v in load(run(BIN["Squawk"], "--pg-version", pg, "--reporter", "json", f), "Squawk") if v["line"] >= 2}
        p = load(run(BIN["pgfence"], "analyze", "--min-pg-version", pg, "--output", "json", f), "pgfence")
        b = bytebase(f)[f]; e = run(BIN["Eugene"], "lint", "-a", "-f", "json", f); m = run(BIN["MigrationPilot"], "analyze", f, "--format", "json", "--offline", "--no-config", "--pg-version", pg)
        new = {t: g(f, pg=pg) for t, g in ADAPTERS.items()}
    refused = lambda r: "syntax error" in r.stderr + r.stdout and not r.stdout.lstrip().startswith("{")
    return {"pgfence": None if "syntax error" in json.dumps(p) else {f"{c['ruleId']}/{c['risk']}" for c in p["results"][0]["checks"]}, "MigrationPilot": None if refused(m) else mp_rules(load(m, "MigrationPilot")),
            "Squawk": None if "syntax-error" in sq else sq, "Eugene": None if refused(e) else eugene_rules(load(e, "Eugene"), sql),
            "Bytebase": None if b is None else {r for r, _ in b}, **{t: None if r["unread"] else set(r["rules_triggered"]) for t, r in new.items()}}

def lint_with_db(sql, port, db):
    """The same tools, allowed to look at the database the migration will run on (all but NO_DB)."""
    url = f"postgresql://postgres@127.0.0.1:{port}/{db}"; out = {}
    with tempfile.TemporaryDirectory() as d:
        f, snap = f"{d}/m.sql", f"{d}/snap.json"; open(f, "w").write(HEAD + sql + "\n")
        out["Eugene"] = eugene_rules(load(run(BIN["Eugene"], "trace", "-a", "-f", "json", "--disable-temporary", "-H", "127.0.0.1", "-p", str(port), "-d", db, f), "Eugene trace"), sql)
        r = run(BIN["pgfence"], "snapshot", "--db-url", url, "--output", snap)
        if not os.path.exists(snap): raise SystemExit("pgfence snapshot failed: " + r.stderr[:300])
        rs = load(run(BIN["pgfence"], "analyze", "--min-pg-version", "16", "--output", "json", "--db-url", url, "--snapshot", snap, f), "pgfence")["results"]
        out["pgfence"] = {f"{c['ruleId']}/{c['risk']}" for c in rs[0]["checks"]}
        m = load(run(BIN["MigrationPilot"], "analyze", f, "--format", "json", "--no-config", "--pg-version", "16", "--database-url", url), "MigrationPilot")
        out["MigrationPilot"] = mp_rules(m)
        for t in ADAPTERS:
            if t not in NO_DB: out[t] = set(ADAPTERS[t](f, url)["rules_triggered"])
    return out
