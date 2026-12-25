"""scoreboard.json + evidence.json + page.html -> index.html (one self-contained page; host it anywhere)."""
import html, json, os, subprocess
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
order = sorted(danger, key=lambda s: (-bad(s), [T[s][t] for t in TOOLS])); gaps = [s for s in danger if bad(s)]; clean = [s for s in danger if not bad(s)]
tw = D["twin_table"]; told = {t: [v[t] for v in tw.values()] for t in TOOLS if t != "Squawk"}
# The headlines state results, so refuse to build if a new run changes them.
assert [t for t in TOOLS if seen[t] == n] == ["pgfence"] and [t for t in told if "yes" in told[t]] == ["Eugene"] and min(seen, key=seen.get) == "Eugene", "results changed: rewrite the headlines"

def ms(x): return f"{x/1000:.1f} s" if x >= 995 else f"{float(f'{x:.2g}'):g} ms"
top = max(e["ms"] for e in EV.values()); WORD = {"yes": "warned", "no": "missed", "partly": "partly"}
order = sorted(danger, key=lambda s: (-sum({"no": 2, "partly": 1, "yes": 0}[T[s][t]] for t in TOOLS), -EV[s]["ms"]))
WAIT = {"AccessExclusiveLock": "Reads and writes wait.", "ShareLock": "Writes wait, reads carry on.", "ShareRowExclusiveLock": "Writes wait, reads carry on."}
LOCK = {"AccessExclusiveLock": "Access exclusive", "ShareLock": "Share", "ShareRowExclusiveLock": "Share row exclusive"}
TAGS = {"all": lambda s: True, "reads": lambda s: EV[s]["lock"] == "AccessExclusiveLock", "rewrite": lambda s: EV[s]["work"] == "rewrite", "depends": lambda s: s in D["depends"], "caught": lambda s: not bad(s)}
TABNAME = {"all": "All changes", "reads": "Block reads too", "rewrite": "Rewrite the table", "depends": "Depend on your data", "caught": "Caught by all four"}
TABLE = {"t": "the table", "r": "the referenced table", "p_def": "the default partition"}
def lane(t):   # the trap: one tile per dangerous change, dropped out of line where the tool missed it
    return (f'<div class="lane"><h3>{t}</h3><p><b>{seen[t]}</b> of {n}</p><div class="tiles" role="img" aria-label="{t} warned about {seen[t]} of {n} dangerous changes">'
        + "".join(f'<i class="{T[s][t]}" data-c="{i}"></i>' for i, s in enumerate(order)) + "</div></div>")
def cell(v, word): return f'<td class="m {v}"><span>{word}</span></td>'
def quote(s, t):
    warned, said = EV[s]["said"][t]; v = T[s][t]
    text = " ".join(E(x) for x in said)
    if v == "partly": text = (text or "No findings on this one.") + " It does catch some variants of this change."
    elif not warned: text = f"Nothing about blocking. It said: {text}" if text else "No findings."
    return f'<dt{"" if v == "yes" else ' class="x"'}>{t}</dt><dd>{text}</dd>'
def row(i, s):
    e = EV[s]; first = i == 0; when = f'<span>if {E(e["when"])}</span>' if e["when"] else ""
    did = f'Postgres {"rewrote" if e["work"] == "rewrite" else "read every row of"} {TABLE[e["table"]]} under {e["lock"]}. {WAIT[e["lock"]]}'
    did += f' {ms(e["ms"])} on a million rows' + (f', or {ms(e["fast_ms"])} when the condition doesn\'t apply.' if e["fast_ms"] is not None else ".")
    return (f'<tbody data-i="{i}" data-ms="{e["ms"]}" data-tags="{" ".join(k for k, f in TAGS.items() if f(s))}" id="c{i}"{' class="open"' if first else ""}><tr class="row"><th scope="row"><button aria-expanded="{str(first).lower()}"><b>{E(NAMES[s][0])}</b>{when}<span class="ms">{ms(e["ms"])}</span></button></th>'
        f'<td class="lc">{LOCK[e["lock"]]}</td><td class="tc"><div class="t"><span>{ms(e["ms"])}</span><i style="width:{100*e["ms"]/top:.1f}%"></i></div></td>' + "".join(cell(T[s][t], WORD[T[s][t]]) for t in TOOLS)
        + f'</tr><tr class="more"{"" if first else " hidden"}><td colspan="7"><div class="ev"><div><code>{E(e["sql"])}</code><p class="mid">{did}</p></div><dl>{"".join(quote(s, t) for t in TOOLS)}</dl></div></td></tr></tbody>')
DBT = sorted(told, key=lambda t: (-told[t].count("yes"), -told[t].count("partly")))
yes = {"yes": "yes", "no": "no", "partly": "partly"}
def twin(s): e = EV[s]; return (f'<tbody><tr><th scope="row">{E(NAMES[s][0])}<span>slow if {E(e["when"])}</span></th><td class="q">{ms(e["fast_ms"])}</td><td class="q">{ms(e["ms"])}</td>'
    + "".join(cell({"no": "no", "yes": "yes", "partly": "partly"}[tw[s][t]], yes[tw[s][t]]) for t in DBT) + "</tr></tbody>")
head = lambda t, k: f'<th scope="col"><b>{k}</b><small>{t}</small></th>'
STEP = "add column identity"; se = EV[STEP]; assert se["work"] == "rewrite" and se["lock"] == "AccessExclusiveLock" and any(T[STEP][t] == "no" for t in TOOLS)   # the change followed in "How it works"
fast_sql = EV["alter column type"]; assert fast_sql["sql"].endswith("varchar(100);") and max(EV[s]["fast_ms"] for s in tw) < 1
fa = [(t, D["false_alarms"][t]) for t in TOOLS]
fill = dict(judged=f"{D['judged']:,}", n=n, g=len(gaps), heads="".join(head(t, seen[t]) for t in TOOLS), rows="".join(row(i, s) for i, s in enumerate(order)),
    fast=ms(EV["alter column type"]["fast_ms"]), slow=ms(EV["alter column type"]["ms"]), m=len(tw), et=told["Eugene"].count("yes"), theads="".join(head(t, told[t].count("yes")) for t in DBT),
    twins="".join(twin(s) for s in sorted(tw, key=lambda s: -EV[s]["ms"])), nv=len(D["never"]),
    fa="".join(f"<dt>{t}</dt><dd><b>{len(x)}</b> {listed([low(s) for s in x]) if x else 'none'}</dd>" for t, x in fa), c=len(clean), lanes="".join(lane(t) for t in TOOLS),
    tabs="".join(f'<button data-f="{k}" aria-pressed="{str(k == "all").lower()}">{TABNAME[k]} <span>{sum(map(f, danger))}</span></button>' for k, f in TAGS.items()),
    ssql=E(se["sql"].replace("alter table t ", "alter table t\n  ").replace(" generated always ", "\n  generated always\n  ")), sms=ms(se["ms"]), sreply="".join(f'<li class="{T[STEP][t]}">{t}<b>{WORD[T[STEP][t]]}</b></li>' for t in TOOLS),
    smiss=listed([t for t in TOOLS if T[STEP][t] == "no"]), fw=f"{100*fast_sql['fast_ms']/fast_sql['ms']:.3f}", info=json.dumps([[NAMES[s][0], ms(EV[s]["ms"]), listed([t for t in TOOLS if T[s][t] == "no"]) if any(T[s][t] == "no" for t in TOOLS) else "", listed([t for t in TOOLS if T[s][t] == "partly"]) if any(T[s][t] == "partly" for t in TOOLS) else ""] for s in order]).replace("<", "\\u003c"),
    vers=", ".join(f'<a href="https://github.com/{REPO[t]}">{t}</a> {VER[t]}' for t in TOOLS))
page = open("page.html").read()
for k, v in fill.items(): page = page.replace(f"@@{k}@@", str(v))
assert "@@" not in page; open("index.html", "w").write(page); print("index.html", len(page), seen, {t: v.count("yes") for t, v in told.items()})
