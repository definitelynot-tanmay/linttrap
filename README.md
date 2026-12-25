# LintTrap

Migration linters read a schema change and warn you if it could block your app. LintTrap checks whether they're right, by running the same change on a real PostgreSQL server.

It makes up random migrations and random databases, watches what Postgres does, asks four linters for their opinion, and shrinks every disagreement to the smallest example that still shows it.

![The scoreboard page: a pale screen with a huge headline, "Three of four linters miss locks on your tables", and soft glass shapes drifting over it](docs/scoreboard.png)

The full table is in `index.html`, with what each tool actually said.

Made by [Tanmay Rai](https://github.com/TanmayRai001), with help from Claude Code.

MIT licensed. The four linters are separate projects with their own licences and are not included here.

## Scoreboard
<!-- scores: build_page.py writes this part -->
**18 of the 28 kinds of dangerous change it found get past at least one linter.** Last run: 25 December 2026, PostgreSQL 16.16.

| | pgfence 0.10.0 | MigrationPilot 1.6.4 | Squawk 2.77.0 | Eugene 0.8.5 |
|---|---|---|---|---|
| Always-slow kinds of change warned about | 14/14 | 10/14 | 11/14 | 10/14 |
| Schema-dependent kinds warned about | 14/14 | 10/14 | 6/14 | 4/14 |
| Never-slow kinds warned about anyway | 0/19 | 2/19 | 2/19 | 1/19 |
| Twins told apart, with database access | 0/14 (2 partly) | 0/14 | no such mode | 8/14 |
<!-- /scores -->

On 25 December 2026, seed 2 gave the same scores as seed 1.

Details: `index.html` (page, built from `page.html` by `build_page.py`; pictures in `img/`, drawn in Blender by `render_art.py`), `scoreboard_out.txt`, `scoreboard.json`. Which rules count as a blocking warning is listed in `linters.py`.
Not tested: pgfence's Docker trace mode and MigrationPilot's simulate mode. Two-danger statements are left out of the scoring.

## Run it
You need PostgreSQL 16, Python 3.10+, Node 20+ and Rust. Tested on Ubuntu. If Postgres isn't in `/usr/lib/postgresql/16/bin`, set `PGBIN`.

```bash
bash setup.sh                                                   # installs the four linters into this folder
bash run.sh test_judge.py                                       # checks the judge against 20 known cases
bash run.sh scoreboard.py --seed 1 --contexts 32 --out scoreboard   # about 90 s
bash run.sh evidence.py && .venv/bin/python build_page.py       # times each change on 1M rows, then rebuilds index.html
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
