"""scoreboard.json + evidence.json + page.html -> index.html (one self-contained page; host it anywhere)."""
import html, json, math, os, subprocess
from linters import BIN, HERE
D = json.load(open("scoreboard.json")); EV = json.load(open("evidence.json"))
TOOLS = ["pgfence", "MigrationPilot", "Squawk", "Eugene"]
pkg = lambda p: json.load(open(f"{HERE}/tools/node_modules/{p}/package.json"))["version"]
ver = lambda t: subprocess.run([BIN[t], "--version"], text=True, capture_output=True).stdout.split()[-1]
VER = {"pgfence": pkg("@flvmnt/pgfence"), "MigrationPilot": pkg("migrationpilot"), "Squawk": ver("Squawk"), "Eugene": ver("Eugene")}
NAMES = {  # shape -> (plain name, example)
 "add check": ("Add a CHECK rule", "ADD CONSTRAINT c CHECK (…)"), "add column +check": ("Add a column with a CHECK rule", "ADD COLUMN x int CHECK (…)"),
 "add column +unique": ("Add a unique column", "ADD COLUMN x int UNIQUE"), "add column default +references": ("Add a linked column with a default", "ADD COLUMN x int DEFAULT 1 REFERENCES r(id)"),
 "add column default volatile": ("Add a column with a changing default", "ADD COLUMN x uuid DEFAULT gen_random_uuid()"), "add column generated stored": ("Add a stored computed column", "ADD COLUMN x bigint GENERATED ALWAYS AS (…) STORED"),
 "add column identity": ("Add an auto-numbered column", "ADD COLUMN x bigint GENERATED ALWAYS AS IDENTITY"), "add column serial": ("Add a serial column", "ADD COLUMN x bigserial"),
 "add exclusion": ("Add an EXCLUDE rule", "ADD CONSTRAINT x EXCLUDE USING btree (…)"), "add foreign key": ("Add a foreign key", "ADD FOREIGN KEY (id) REFERENCES r(id)"),
 "add primary key": ("Add a primary key", "ADD PRIMARY KEY (id)"), "add unique": ("Add a UNIQUE rule", "ADD CONSTRAINT u UNIQUE (id)"), "cluster": ("Reorder a table on disk", "CLUSTER t USING t_idx"), "create index": ("Create an index", "CREATE INDEX i ON t(id)"),
 "add column (domain)": ("Add a column with a custom type", "ADD COLUMN x my_domain"), "add column default f()": ("Add a column that defaults to your own function", "ADD COLUMN x int DEFAULT f()"),
 "add primary key using index": ("Turn an index into a primary key", "ADD PRIMARY KEY USING INDEX t_idx"), "alter column type": ("Change a column's type", "ALTER COLUMN a TYPE varchar(100)"),
 "attach default partition": ("Attach a default partition", "ATTACH PARTITION t DEFAULT"), "attach partition": ("Attach a partition", "ATTACH PARTITION t FOR VALUES …"),
 "create index on partitioned": ("Create an index on a partitioned table", "CREATE INDEX i ON p(id)"), "create partition of": ("Create a new partition", "CREATE TABLE p2 PARTITION OF p …"),
 "domain add check": ("Add a rule to a custom type", "ALTER DOMAIN d ADD CHECK (…)"), "domain set not null": ("Make a custom type required", "ALTER DOMAIN d SET NOT NULL"),
 "reindex table": ("Rebuild a table's indexes", "REINDEX TABLE t"), "set logged": ("Make a table crash-safe", "SET LOGGED"), "set not null": ("Make a column required", "ALTER COLUMN a SET NOT NULL"), "set unlogged": ("Turn off crash safety", "SET UNLOGGED"),
 "add column +references": ("Add an empty linked column", ""), "domain add check not valid": ("Add an unchecked rule to a custom type", ""), "add column default stable": ("Add a column defaulting to now()", ""), "add unique using index": ("Turn an index into a UNIQUE rule", "")}
E = html.escape; T = D["table"]; danger = D["always"] + D["depends"]; n = len(danger); seen = {t: sum(T[s][t] == "yes" for s in danger) for t in TOOLS}
REPO = {"pgfence": "flvmnt/pgfence", "MigrationPilot": "mickelsamuel/migrationpilot", "Squawk": "sbdchd/squawk", "Eugene": "kaaveland/eugene"}
bad = lambda s: sum(T[s][t] != "yes" for t in TOOLS)
low = lambda s: E(NAMES[s][0][0].lower() + NAMES[s][0][1:])
def listed(x): return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " and " + x[-1]
gaps = [s for s in danger if bad(s)]; clean = [s for s in danger if not bad(s)]
tw = D["twin_table"]; told = {t: [v[t] for v in tw.values()] for t in TOOLS if t != "Squawk"}
# The headlines state results, so refuse to build if a new run changes them.
assert [t for t in TOOLS if seen[t] == n] == ["pgfence"] and [t for t in told if "yes" in told[t]] == ["Eugene"] and min(seen, key=seen.get) == "Eugene", "results changed: rewrite the headlines"

def ms(x): return f"{x/1000:.1f} s" if x >= 995 else f"{float(f'{x:.2g}'):g} ms"
WORD = {"yes": "spotted", "no": "missed", "partly": "spotted sometimes"}
order = sorted(danger, key=lambda s: (-sum({"no": 2, "partly": 1, "yes": 0}[T[s][t]] for t in TOOLS), -EV[s]["ms"]))   # most missed first
WAIT = {"AccessExclusiveLock": "Reads and writes wait.", "ShareLock": "Writes wait, reads carry on.", "ShareRowExclusiveLock": "Writes wait, reads carry on."}
TABLE = {"t": "the table", "r": "the referenced table", "p_def": "the default partition"}
TAGS = {"all": lambda s: True, "reads": lambda s: EV[s]["lock"] == "AccessExclusiveLock", "rewrite": lambda s: EV[s]["work"] == "rewrite", "depends": lambda s: s in D["depends"], "caught": lambda s: not bad(s)}
TABNAME = {"all": "All", "reads": "Block reads too", "rewrite": "Rewrite the table", "depends": "Depend on your data", "caught": "Spotted by all four"}

# An elephant is a dangerous change. Its size is how long Postgres held the lock (log scale); its colour says whether a tool spotted it.
size = lambda s: .5 + .5 * math.log(EV[s]["ms"] / 34) / math.log(max(e["ms"] for e in EV.values()) / 34)
ELE = '<svg viewBox="50 48 296 230" aria-hidden="true"><ellipse cx="196" cy="270" rx="128" ry="7" fill="#431833"/><use href="#leg" class="f a"/><use href="#leg" class="f b"/><use href="#body"/><use href="#leg" class="n c"/><use href="#leg" class="n d"/><use href="#ear"/></svg>'
FIRST = "Eugene"; groups = [[] for _ in range(4)]   # four groups of seven with nearly equal total size, so every row fills the width at the same scale
for s in sorted(danger, key=lambda s: -size(s)): min((g for g in groups if len(g) < n / 4), key=lambda g: sum(map(size, g))).append(s)
walk = lambda g, k: [g[(i * 3 + k) % len(g)] for i in range(len(g))]   # mixes big and small along the row
def elephant(s):
    i = order.index(s); return (f'<button class="e {T[s][FIRST]}" data-c="{i}" style="--s:{size(s):.3f}" aria-label="{E(NAMES[s][0])}, blocked for {ms(EV[s]["ms"])}">{ELE}</button>')
def quote(s, t):
    warned, said = EV[s]["said"][t]; v = T[s][t]; text = " ".join(E(x) for x in said)
    if v == "partly": text = (text or "No findings on this one.") + " It does catch some variants of this change."
    elif not warned: text = f"Nothing about blocking. It said: {text}" if text else "No findings."
    return f'<dt class="{v}">{t}<span>{WORD[v]}</span></dt><dd>{text}</dd>'
def panel(s):
    e = EV[s]; when = f'<p>Only if {E(e["when"])}.</p>' if e["when"] else ""
    did = f'Postgres {"rewrote" if e["work"] == "rewrite" else "read every row of"} {TABLE[e["table"]]} under {e["lock"]}. {WAIT[e["lock"]]}' + (f' When the condition doesn\'t apply, it takes {ms(e["fast_ms"])}.' if e["fast_ms"] is not None else "")
    return (f'<div class="pic cream" style="--s:{size(s):.3f}"><p><b>{ms(e["ms"])}</b>blocked, on a million rows</p>{ELE}</div><div class="txt"><h3>{E(NAMES[s][0])}</h3>{when}<code>{E(e["sql"])}</code><p>{did}</p><dl>{"".join(quote(s, t) for t in TOOLS)}</dl></div>')
def row(i, s):
    e = EV[s]; when = f'<small>if {E(e["when"])}</small>' if e["when"] else ""
    marks = "".join(f'<span class="k {T[s][t]}"><span class="vh">{t} {WORD[T[s][t]]}. </span><svg viewBox="50 48 296 230" aria-hidden="true"><use href="#mini"/></svg></span>' for t in TOOLS)
    return f'<li data-i="{i}" data-ms="{e["ms"]}" data-tags="{" ".join(k for k, f in TAGS.items() if f(s))}"><button aria-expanded="false"><span class="nm" data-ms="{ms(e["ms"])}">{E(NAMES[s][0])}{when}</span><span class="ms">{ms(e["ms"])}</span>{marks}</button></li>'
def twin(s):
    e = EV[s]; y = [t for t in told if tw[s][t] == "yes"]; p = [t for t in told if tw[s][t] == "partly"]
    who = " and ".join(y) or "no tool"; also = f"<i>{listed(p)} sometimes</i>" if p else ""
    return f'<li class="{"got" if y else ""}"><div>{E(NAMES[s][0])}<small>slow if {E(e["when"])}</small></div><span>{ms(e["ms"])}</span><div><b>{who}</b>{also}</div></li>'
fa = [(t, D["false_alarms"][t]) for t in TOOLS]; fast_sql = EV["alter column type"]
STEP = "add column identity"; se = EV[STEP]; assert se["work"] == "rewrite" and se["lock"] == "AccessExclusiveLock"   # the change followed in "How it works"
assert fast_sql["sql"].endswith("varchar(100);") and max(EV[s]["fast_ms"] for s in tw) < 1 and told["pgfence"].count("partly") == 2
fill = dict(judged=f"{D['judged']:,}", n=n, g=len(gaps), m=len(tw), et=told["Eugene"].count("yes"), nv=len(D["never"]), ele=ELE,
    looks="".join(f'<button data-t="{k}" aria-pressed="{str(t == FIRST).lower()}">{t}<b>{seen[t]}</b></button>' for k, t in enumerate(TOOLS)), herd="".join(f"<div>{''.join(map(elephant, walk(g, k)))}</div>" for k, g in enumerate(groups)), say=f"{FIRST} spotted {seen[FIRST]} of {n}.",
    tabs="".join(f'<button data-f="{k}" aria-pressed="{str(k == "all").lower()}">{TABNAME[k]} <span>{sum(map(f, danger))}</span></button>' for k, f in TAGS.items()), names="".join(f"<span><i>{t}</i></span>" for t in TOOLS),
    rows="".join(row(i, s) for i, s in enumerate(order)), fast=ms(fast_sql["fast_ms"]), slow=ms(fast_sql["ms"]), twins="".join(twin(s) for s in sorted(tw, key=lambda s: ("yes" not in tw[s].values(), -EV[s]["ms"]))),
    ssql=E(se["sql"].replace("alter table t ", "alter table t\n  ").replace(" generated always ", "\n  generated always\n  ")), sms=ms(se["ms"]), sreply="".join(f'<li class="{T[STEP][t]}">{t}<b>{WORD[T[STEP][t]]}</b></li>' for t in TOOLS), smiss=listed([t for t in TOOLS if T[STEP][t] == "no"]),
    fa="".join(f"<dt>{t}</dt><dd><b>{len(x)}</b> {listed([low(s) for s in x]) if x else 'none'}</dd>" for t, x in fa), vers=", ".join(f'<a href="https://github.com/{REPO[t]}">{t}</a> {VER[t]}' for t in TOOLS),
    data=json.dumps(dict(tools=TOOLS, seen=[seen[t] for t in TOOLS], c=[dict(n=NAMES[s][0], ms=ms(EV[s]["ms"]), v=[T[s][t] for t in TOOLS], p=panel(s)) for s in order])).replace("<", "\\u003c"))
page = open("page.html").read()
for k, v in fill.items(): page = page.replace(f"@@{k}@@", str(v))
assert "@@" not in page; open("index.html", "w").write(page); print("index.html", len(page), seen, {t: v.count("yes") for t, v in told.items()})
