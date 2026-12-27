# LintTrap

Migration linters read a schema change and warn you if it could block your app. LintTrap checks whether they're right, by running the same change on a real PostgreSQL server.

It makes up random migrations and random databases, watches what Postgres does, asks nine linters for their opinion, and shrinks every disagreement to the smallest example that still shows it.

It can also [check your own migration](#check-your-own-migration) the same way, on your machine or in a pull request.

![The scoreboard page: a pale screen with a huge headline, "Eight of nine linters miss locks on your tables", and soft glass shapes drifting over it](docs/scoreboard.png)

The full table is in `index.html`, with what each tool actually said.

Made by [Tanmay Rai](https://github.com/definitelynot-tanmay), with help from Claude Code.

MIT licensed. The nine linters are separate projects with their own licences and are not included here.

## Scoreboard
<!-- scores: build_page.py writes this part -->
**22 of the 28 kinds of dangerous change it found get past at least one linter.** Last run: 27 December 2026, PostgreSQL 16.16.

| | pgfence 0.10.0 | pgsafe 0.11.0 | pg-migration-lint 3.0.0 | safe-migrate 0.17.1 | MigrationPilot 1.6.4 | Squawk 2.77.0 | diesel-guard 0.12.0 | Eugene 0.8.5 | Bytebase 3.26.0 |
|---|---|---|---|---|---|---|---|---|---|
| Always-slow kinds of change warned about | 14/14 | 14/14 | 14/14 | 14/14 | 10/14 | 11/14 | 10/14 | 10/14 | 5/14 |
| Schema-dependent kinds warned about | 14/14 | 10/14 | 8/14 | 8/14 | 10/14 | 6/14 | 6/14 | 4/14 | 4/14 |
| Never-slow kinds warned about anyway | 0/19 | 0/19 | 1/19 | 1/19 | 2/19 | 2/19 | 2/19 | 1/19 | 1/19 |
| Twins told apart, when the tool can see the schema | 0/14 (2 partly) | not possible | 2/14 (2 partly) | 8/14 (3 partly) | 0/14 | not possible | not possible | 8/14 | not possible |
<!-- /scores -->

On 27 December 2026, seed 2 gave the same scores as seed 1, except that safe-migrate told 7 of the 14 twins apart instead of 8.

Details: `index.html` (page, built from `page.html` by `build_page.py`; pictures in `img/`, drawn in Blender by `render_art.py`), `scoreboard_out.txt`, `scoreboard.json`. Which rules count as a blocking warning is listed in `linters.py`.
Bytebase is a server, but its review rules are a separate Go library, [omni](https://github.com/bytebase/omni) (MIT). `bytebase/main.go` runs every rule that needs no settings, at the version of the library that the Bytebase release uses. Two choices affect its score:
- `COLUMN_DISALLOW_CHANGE_TYPE` counts as a blocking warning, although Bytebase only says that it "may affect system performance".
- `STATEMENT_DISALLOW_ADD_COLUMN_WITH_DEFAULT` counts too. Bytebase's documentation says it isn't needed from PostgreSQL 11 on, but its ready-made rule sets switch it on for every version.

How the other newer linters are run:
- **pg-migration-lint** comes from its GitHub releases, because the package with that name on PyPI is another project. It can't connect to a database: it learns the schema from earlier migrations. For the twins it gets the database's schema (`pg_dump --schema-only`) as the first migration. Its note about defaults that call your own function counts as a warning, because it says that such a default rewrites the table unless the function is marked otherwise.
- **safe-migrate** runs with `--no-cache` when it only gets the file. For the twins, `safe-migrate sync` reads the schema and the table sizes first. Findings that it labels `[SAFE]` (tier 3) don't count, even when they name a lock.
- **diesel-guard** is told that the database runs PostgreSQL 16. `DropColumnCheck` counts as a blocking warning, because it says that dropping a column "typically triggers a table rewrite".
- **pgsafe** runs with its default rules.

These four share one interface in `linters.py`: a `.sql` file (starting with the two timeout lines in `HEAD`) and an optional connection string go in, and `{warned, rules_triggered, raw_output, ...}` comes out.

Not tested: pgfence's Docker trace mode and MigrationPilot's simulate mode. Two-danger statements are left out of the scoring.

## Other Postgres versions
The scoreboard uses PostgreSQL 16. `versions.sh` runs the same cases on every version that is still supported, and tries the statements that only newer versions have.

<!-- newer: build_page.py writes this part -->
**4,406 random cases ran on PostgreSQL 15.20, 16.16, 17.12, 18.7 and 19.0. Not one gave a different answer.** The versions differ in the statements they add:

| Statement | Since | Blocks? | pgfence | pgsafe | pg-migration-lint | safe-migrate | MigrationPilot | Squawk | diesel-guard | Eugene | Bytebase |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `alter table t add column x int generated always as (id * 2) virtual not null` | 18 | yes | quiet | can't read it | quiet | warns | can't read it | quiet | can't read it | warns | quiet |
| `alter table t add column x int generated always as (id * 2) virtual check (x > 0)` | 18 | yes | warns | can't read it | warns | warns | can't read it | quiet | can't read it | warns | quiet |
| `alter table t add constraint c not null a` | 18 | yes | warns | can't read it | warns | warns | can't read it | warns | can't read it | warns | quiet |
| `alter table t alter constraint f enforced` | 18 | yes | warns | can't read it | quiet | warns | can't read it | quiet | can't read it | quiet | quiet |
| `alter table t alter constraint c enforced` | 19 | yes | warns | can't read it | quiet | warns | can't read it | quiet | can't read it | quiet | quiet |
| `alter table g alter column x set expression as (id * 3)` | 17 | yes | warns | quiet | warns | warns | quiet | quiet | quiet | quiet | quiet |
| `repack t` | 19 | yes | can't read it | can't read it | can't read it | can't read it | can't read it | quiet | quiet | can't read it | can't read it |
| `alter table t add column x int generated always as (id * 2) virtual` | 18 | no | quiet | can't read it | quiet | quiet | can't read it | quiet | can't read it | warns | quiet |
| `alter table t add constraint c not null a not valid` | 18 | no | quiet | can't read it | quiet | quiet | can't read it | quiet | can't read it | quiet | quiet |
| `alter table t add constraint c check (id > 0) not enforced` | 18 | no | quiet | can't read it | quiet | quiet | can't read it | warns | can't read it | quiet | quiet |
| `alter table t add constraint f foreign key (id) references r(id) not enforced` | 18 | no | quiet | can't read it | quiet | quiet | can't read it | warns | can't read it | quiet | quiet |
| `alter table p add constraint f foreign key (id) references r(id) not valid` | 18 | no | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet | quiet |
<!-- /newer -->

"Can't read it" means the tool reported a syntax error, so you'd see it in the output. "Quiet" next to a statement that blocks is a miss. The new statements were picked by hand from the release notes. `REPACK (CONCURRENTLY)` isn't in the table because it can't run in the judge's transaction.

## Check your own migration
`check.sh` tells you whether a migration would block your app. It needs only Python 3.10+, not the five linters.

```bash
bash check.sh new.sql --schema schema.sql     # one file, against pg_dump --schema-only --no-owner --no-privileges
bash check.sh db/migrations                   # the newest file in a folder, after running the older ones
bash check.sh db/migrations --base main       # every file added or changed since a git branch
bash check.sh db/migrations --pg 18           # on the Postgres version you use, 15 to 19 (default 16)
```

Try it with `bash check.sh examples/migrations`:

```
examples/migrations/002_link_orders.sql
  line 1  ok      alter table users add column nickname text
  line 2  BLOCKS  update users set nickname = split_part(email, '@', 1)
                  Reads every row of users. Until it's done, nobody can read or write users. The lock on users comes from an earlier line in this transaction.
                  Instead: move it to a separate migration, so the earlier lock is gone by then.
  line 4  BLOCKS  alter table orders add constraint orders_user foreign key (user_id) references users (id)
                  Reads every row of orders and users. Until it's done, nobody can read or write users, or write to orders. The lock on users comes from an earlier line in this transaction.
                  Instead: add it with NOT VALID, then run VALIDATE CONSTRAINT in a later migration.
  line 5  BLOCKS  create index on orders (user_id)
                  Reads every row of orders. Until it's done, nobody can read or write users, or write to orders. The lock on users comes from an earlier line in this transaction.
                  Instead: use CREATE INDEX CONCURRENTLY, in a file that runs without a transaction.

3 of 4 statements would block your app on a big table.
```

It starts a throwaway Postgres, loads your tables, fills them with 1,000 made-up rows each, runs the migration and watches which tables are read or copied while they are locked. It never connects to your databases, but it does run the SQL you give it, so only use it on files you trust.

- **Transactions:** most migration tools run each file in one transaction, so locks from one line last until the end of the file. `check.sh` does the same, and says when a lock comes from an earlier line. Use `--no-transaction` if your tool doesn't. It also notices `BEGIN`, and the "no transaction" comments of dbmate and goose.
- **Postgres versions:** a version that isn't installed is downloaded from conda-forge into `tools/` (Linux x64, about 150 MB each). Elsewhere, install it yourself and set `PGBIN` to its `bin` folder.
- **Small tables:** a full read of a tiny table doesn't matter. List those with `--small countries,settings`.
- **Undo files:** `*.down.sql` files and the "down" part of dbmate and goose files are skipped.

**On GitHub:** add this to a workflow in the repository that holds your migrations. Findings show up next to the lines in the pull request, and the check fails if something blocks.

```yaml
on: pull_request
jobs:
  migrations:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
      - uses: definitelynot-tanmay/linttrap@main
        with:
          migrations: db/migrations
          postgres: "18"   # the version your database runs
```

While LintTrap is a private repository, only your own repositories can use this, after you allow it under Settings > Actions > General > Access.

**How far to trust it:** `test_check.py` compares it with LintTrap's own judge on random migrations and schemas. On 3,158 cases on PostgreSQL 16, and several hundred on each of the other versions, it gave the same answer every time. It can still be wrong on real projects:
- It doesn't know how big your tables are, so it can't say how long a block lasts.
- A change that is quick can still wait behind a long query and make others queue up behind it. Set a `lock_timeout`.
- Tables it can't fill, such as ones with unusual column types, are reported as "unsure".
- Scripts that aren't plain SQL (Rails, Django, Alembic) have to be turned into SQL first.
- Tested on PostgreSQL 15 to 19. Extensions that don't come with Postgres, such as PostGIS, aren't installed.

## Run it
You need Linux on x86-64, Python 3.10+, Node 20+, Rust 1.99+ and Go. Tested on Ubuntu. The first install takes about 5 minutes, because four of the linters are compiled. PostgreSQL 16 is downloaded if it isn't in `/usr/lib/postgresql/16/bin`. To use your own, set `PGBIN`.

```bash
bash setup.sh                                                   # installs the nine linters into this folder
bash run.sh test_judge.py                                       # checks the judge against 20 known cases
bash run.sh scoreboard.py --seed 1 --contexts 32 --out scoreboard   # about 70 s
bash run.sh evidence.py && .venv/bin/python build_page.py       # times each change on 1M rows, then rebuilds index.html
bash versions.sh --time                                         # the other Postgres versions, about 75 s
bash run.sh fuzz.py --seed 1 --contexts 32                      # looks for new Squawk misses and shrinks them
```

`run.sh` starts a temporary Postgres server and deletes it afterwards, so it never touches your own databases. pgfence sends anonymous usage data by default; these scripts turn that off.

## The weekly run
Every Monday at 04:17 UTC, GitHub runs `weekly.py` (`.github/workflows/weekly.yml`). It installs the newest release of each linter, scores it on the same cases, and saves the result:

- `history.json` gets one entry per run: versions, scores, and every verdict that changed.
- The page and the table above are rebuilt. Trays whose tiles changed are redrawn with `render_art.py`.
- Times are not measured again, because GitHub's machines differ from the one that made them.

If a new release can't be scored, for example because it has a rule that `linters.py` doesn't know, that linter stays on its last good release. The run is then marked as failed, so GitHub sends an email, and its log says what to do. To try it yourself: `python3 weekly.py`, or `python3 weekly.py --use Squawk=2.76.0` for a version of your choice. This changes the files in the folder.

To redraw pictures by hand: `python render_art.py lit.json img --samples 44 tray-squawk`, in a Python 3.11 with `bpy==4.5.18`.

## The generator
1. `space.py` draws a random migration and, independently, random existing schemas. Any two schemas under one migration are "twins": same SQL, different database.
2. `judge.py` runs each on real PostgreSQL 16. SLOW = a table was rewritten or fully read while a lock blocked writes to it.
3. `linters.py` asks the tool under test (`--tool`, Squawk by default).
4. `fuzz.py` compares, shrinks each miss to the one schema difference that causes it, then times it at 100k and 1M rows.

Squawk 2.77.0, seed 1: 4,406 judged cases from 185 distinct migrations, 63,649 twin pairs, 4,843 of which flip between fast and slow.
**12 distinct misses** (`findings.json`, `fuzz_out.txt`).

| Squawk gives no blocking warning for | Slow when |
|---|---|
| `ADD COLUMN ... CHECK (...)` | always |
| `ADD CONSTRAINT ... EXCLUDE` | always |
| `CLUSTER` (warned only with --pg-version 19) | always |
| `SET LOGGED` / `SET UNLOGGED` (2) | the setting really changes |
| `ADD COLUMN x d` | domain `d` has a constraint |
| `ALTER DOMAIN d SET NOT NULL` | a table uses `d` |
| `ADD PRIMARY KEY USING INDEX` | the column is nullable |
| `ATTACH PARTITION` (2) | no matching CHECK, or the default partition has rows |
| `ATTACH PARTITION ... DEFAULT` | the table has other partitions |
| `CREATE TABLE ... PARTITION OF` | the default partition has rows |

Limits: PostgreSQL 16 only; one statement per migration; no CONCURRENTLY or VACUUM (they cannot run in the judge's transaction);
case counts depend on the random mix, so they are not accuracy rates. The inline CHECK gap was already noticed by others
(AiHub-Ecosystem/aihub-be#1517), and partition rules were suggested in sbdchd/squawk#279.

Run: `bash run.sh fuzz.py --seed 1 --contexts 32` (~1 min). Check the judge: `bash run.sh test_judge.py`.

# The first small trial

Does Squawk 2.77.0 agree with what PostgreSQL 16 really does?
10 "twin" pairs (20 cases): identical migration SQL, different existing schema.

**Result: 10 correct, 6 false alarms, 4 missed.** Cases were hand-picked to be tricky, so this is *not* an accuracy rate.

| Missed by Squawk | Insert wait, harmless twin | Insert wait, dangerous twin (4M rows) |
|---|---|---|
| `ADD COLUMN x d`, domain `d` has a CHECK | 5 ms | 2213 ms |
| `ATTACH PARTITION`, no matching CHECK | 5 ms | 214 ms |
| `ADD PRIMARY KEY USING INDEX`, nullable column | 6 ms | 154 ms |
| `CREATE TABLE ... PARTITION OF`, rows in default partition | 6 ms | 152 ms |

## How it is judged
- SLOW = Postgres rewrote or fully scanned a table (relfilenode / seq_tup_read) while holding a lock that blocks writes (pg_locks).
- Squawk "warned" = any rule except style/timeout advice (`ADVICE` in trial.py). Timeouts are set in the file, as Squawk recommends.
- Squawk was also run with the schema in the same file; its verdicts did not change.

## Caveats
- Squawk only reads SQL, so it cannot see the existing schema; its false alarms are deliberate caution.
- Squawk does warn when a domain with a CHECK is first created, just not when a column later uses it.
- Timings are from one small machine with tiny rows, fsync off. Insert waits are single runs.

## Run
`bash run.sh trial.py` (verdicts, ~10 s) and `PATH=$PATH:/usr/lib/postgresql/16/bin bash run.sh confirm.py` (live-insert check, ~45 s).
