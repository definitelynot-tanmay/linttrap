"""scoreboard.json + evidence.json + newer.json + history.json + page.html -> index.html, which needs only the img/ folder next to it.
Also fills in the scores in README.md, and lit.json, which says what the pictures must show. Prints the pictures that have to be redrawn."""
import datetime, html, json, os, re
D, EV, VER, HIST, NW = (json.load(open(f + ".json")) for f in ("scoreboard", "evidence", "versions", "history", "newer"))
TOOLS = sorted(VER, key=lambda t: (-sum(D["table"][s][t] == "yes" for s in D["always"] + D["depends"]), t.lower()))   # best first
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
 "add column +references": ("Add an empty linked column", ""), "domain add check not valid": ("Add an unchecked rule to a custom type", ""), "add column default stable": ("Add a column with a constant default or now()", ""), "add unique using index": ("Turn an index into a UNIQUE rule", "")}
E = html.escape; T = D["table"]; danger = D["always"] + D["depends"]; n = len(danger); seen = {t: sum(T[s][t] == "yes" for s in danger) for t in TOOLS}
REPO = {"pgfence": "flvmnt/pgfence", "MigrationPilot": "mickelsamuel/migrationpilot", "Squawk": "sbdchd/squawk", "Eugene": "kaaveland/eugene", "Bytebase": "bytebase/bytebase",
        "pg-migration-lint": "robert-sjoblom/pg-migration-lint", "safe-migrate": "dsecurity49/safe-migrate", "diesel-guard": "ayarotsky/diesel-guard", "pgsafe": "fixed-width/pgsafe"}
bad = lambda s: sum(T[s][t] != "yes" for t in TOOLS)
name = lambda s: NAMES[s][0] if s in NAMES else s[0].upper() + s[1:]
low = lambda s: E(name(s)[0].lower() + name(s)[1:])
def listed(x): return x[0] if len(x) == 1 else ", ".join(x[:-1]) + " and " + x[-1]
gaps = [s for s in danger if bad(s)]; clean = [s for s in danger if not bad(s)]
tw = D["twin_table"]; told = {t: [v[t] for v in tw.values()] for t in TOOLS if t in next(iter(tw.values()))}   # only the tools that can look at the database
behind = sum(seen[t] < n for t in TOOLS); assert behind, "no linter misses anything any more: write a new headline"
NUM = lambda k: ["none", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"][k] if k < 10 else str(k)
nt = NUM(len(TOOLS)); HEAD = (f"All {nt}" if behind == len(TOOLS) else f"{NUM(behind).capitalize()} of {nt}", "linters misses" if behind == 1 else "linters miss")

def ms(x): return f"{x/1000:.1f} s" if x >= 995 else f"{float(f'{x:.2g}'):g} ms"
WORD = {"yes": "spotted", "no": "missed", "partly": "spotted sometimes"}
order = sorted(danger, key=lambda s: (-sum({"no": 2, "partly": 1, "yes": 0}[T[s][t]] for t in TOOLS), -EV[s]["ms"]))   # most missed first
WAIT = {"AccessExclusiveLock": "Reads and writes wait.", "ShareLock": "Writes wait, reads carry on.", "ShareRowExclusiveLock": "Writes wait, reads carry on."}
TABLE = {"t": "the table", "r": "the referenced table", "p_def": "the default partition"}
TAGS = {"all": lambda s: True, "reads": lambda s: EV[s]["lock"] == "AccessExclusiveLock", "rewrite": lambda s: EV[s]["work"] == "rewrite", "depends": lambda s: s in D["depends"], "caught": lambda s: not bad(s)}
TABNAME = {"all": "All", "reads": "Block reads too", "rewrite": "Rewrite the table", "depends": "Depend on your data", "caught": f"Spotted by all {nt}"}

def quote(s, t):
    warned, said = EV[s]["said"][t]; v = T[s][t]; text = " ".join(E(x) for x in said)
    if v == "partly": text = (text or "No findings on this one.") + " It does catch some variants of this change."
    elif not warned: text = f"Nothing about blocking. It said: {text}" if text else "No findings."
    return f'<dt class="{v}">{t}<span>{WORD[v]}</span></dt><dd>{text}</dd>'
def panel(s):
    e = EV[s]; when = f'<p>Only if {E(e["when"])}.</p>' if e["when"] else ""
    did = f'Postgres {"rewrote" if e["work"] == "rewrite" else "read every row of"} {TABLE[e["table"]]} under {e["lock"]}. {WAIT[e["lock"]]}' + (f' When the condition doesn\'t apply, it takes {ms(e["fast_ms"])}.' if e["fast_ms"] is not None else "")
    return (f'<div class="pic {"re" if e["work"] == "rewrite" else "sc"}"><p><b>{ms(e["ms"])}</b>blocked, on a million rows</p></div><div class="txt"><h3>{E(NAMES[s][0])}</h3>{when}<code>{E(e["sql"])}</code><p>{did}</p><dl>{"".join(quote(s, t) for t in TOOLS)}</dl></div>')
def row(i, s):
    e = EV[s]; when = f'<small>if {E(e["when"])}</small>' if e["when"] else ""
    marks = "".join(f'<span class="k {T[s][t]}" title="{t}: {WORD[T[s][t]]}"><span class="vh">{t} {WORD[T[s][t]]}. </span></span>' for t in TOOLS)
    tags = [k for k, f in TAGS.items() if f(s)] + [f"no{k}" for k, t in enumerate(TOOLS) if T[s][t] != "yes"]
    return f'<li data-i="{i}" data-ms="{e["ms"]}" data-tags="{" ".join(tags)}"><button aria-expanded="false"><span class="nm" data-ms="{ms(e["ms"])}">{E(NAMES[s][0])}{when}</span><span class="ms">{ms(e["ms"])}</span>{marks}</button></li>'
def twin(s):
    e = EV[s]; y = [t for t in told if tw[s][t] == "yes"]; p = [t for t in told if tw[s][t] == "partly"]
    return f'<li><div>{E(NAMES[s][0])}<small>slow if {E(e["when"])}</small></div><span>{ms(e["ms"])}</span><b class="{"got" if y else ""}">{" and ".join(y) or "no tool"}{f"<small>{listed(p)} sometimes</small>" if p else ""}</b></li>'
fa = [(t, D["false_alarms"][t]) for t in TOOLS]; fast_sql = EV["alter column type"]
def linter(k, t):   # one tall card per tool; its picture is a tray with a lit tile for every change it spotted
    part = sum(T[s][t] == "partly" for s in danger); no = n - seen[t] - part; f = len(D["false_alarms"][t])
    text = (f"It missed {no}" + (f" and spotted {part} only sometimes" if part else "") + "." if no else "It missed none.") + (f" It also warned about {f} harmless change{'s' * (f > 1)}." if f else " It never warned about a harmless change.")
    go = f"See what {t} missed" if no else "See all the changes"
    return (f'<li><button data-go="{f"no{k}" if no else "all"}"><span class="shot"><img src="img/tray-{t.lower()}.webp" width="760" height="940" loading="lazy" alt="A tray of {n} tiles, {seen[t]} of them lit"></span><span class="nmr"><span>{t}</span><span>{seen[t]} of {n}</span></span><span class="tx">{text}</span><span class="go">{go}</span></button></li>')
STEP = "add column identity"; se = EV[STEP]; assert se["work"] == "rewrite" and se["lock"] == "AccessExclusiveLock"   # the change followed in "How it works"
assert fast_sql["sql"].endswith("varchar(100);") and max(EV[s]["fast_ms"] for s in tw) < 1
hit, miss = [t for t in TOOLS if se["said"][t][0]], [t for t in TOOLS if not se["said"][t][0]]
asked = (f"{listed(miss)} didn't warn about this one. The other {NUM(len(hit))} did." if len(miss) < len(hit) else f"{listed(hit)} warned about it. The other {NUM(len(miss))} didn't.") if hit and miss else f"All {nt} warned about it." if hit else "None of them warned about it."
askalt = f"{nt.capitalize()} spheres facing one glowing row; " + (f"{listed([['the first', 'the second', 'the third', 'the fourth', 'the fifth', 'the sixth', 'the seventh', 'the eighth', 'the ninth'][TOOLS.index(t)] for t in hit])} {'is' if len(hit) == 1 else 'are'} lit" if hit else "none are lit")
def managed(t):
    y, p = told[t].count("yes"), told[t].count("partly"); return " and ".join(([f"for {NUM(y)}"] if y else []) + ([f"sometimes for {NUM(p)}"] if p else [])) or "for none"
ranked = sorted(told, key=lambda t: (-told[t].count("yes"), -told[t].count("partly"))); top = [t for t in ranked if told[t].count("yes") == told[ranked[0]].count("yes")]; rest = [t for t in ranked if t not in top]
twintext = f"Of {len(tw)} changes like this, {listed(top)} {'each ' if len(top) > 1 else ''}warned about the slow case and stayed quiet about the quick one for {NUM(told[top[0]].count('yes'))}. " + (f"{listed([t + ' managed it ' * (t == rest[0]) + ' ' * (t != rest[0]) + managed(t) for t in rest])}." if rest else "")
tabled = sum(any(x.startswith("No rule fired. Its risk table") for x in EV[s]["said"]["MigrationPilot"][1]) for s in danger)
mpnote = f' For {NUM(tabled)} change{"s" * (tabled > 1)}, MigrationPilot marks a long lock in its table although none of its rules fire. It gets credit for the table.' if tabled else ""

def day(iso, year=True): d = datetime.date.fromisoformat(iso); return f"{d.day} {d:%B}" + (f" {d.year}" if year else "")
SAYS = {"yes": "now spots", "no": "now misses", "partly": "now only sometimes spots"}
def news(h, p):   # what changed in run h compared with run p, in words
    out = [f"PostgreSQL went from {p['postgres']} to {h['postgres']}."] if h["postgres"] != p["postgres"] else []
    for t in TOOLS:
        for k, w in SAYS.items():
            if x := [low(c["change"]) for c in h["changes"] if c["tool"] == t and c.get("now") == k]: out.append(f"{t} {w}: {listed(x)}.")
        for k, w in ((True, "now also warns about the harmless"), (False, "no longer warns about the harmless")):
            if x := [low(c["change"]) for c in h["changes"] if c["tool"] == t and c.get("false_alarm") == k]: out.append(f"{t} {w}: {listed(x)}.")
        if t not in h["versions"]: continue
        if t in p["versions"] and h["versions"][t] != p["versions"][t] and not any(c["tool"] == t for c in h["changes"]): out.append(f"{t} {E(h['versions'][t])} came out and scored the same.")
    if x := [f"{t} {E(h['versions'][t])}" for t in TOOLS if t in h["versions"] and t not in p["versions"]]: out.append(f"{listed(x)} joined the scoreboard.")
    return out
def runs():   # one card per run that brought something new, newest first; quiet runs are only counted
    cards = []
    for i, h in enumerate(HIST):
        p = HIST[i - 1] if i else h; x = news(h, p) if i else ["The first run."]
        if x: cards.append([h, p, x, 0])
        else: cards[-1][3] += 1
    out = ""
    for h, p, x, quiet in cards[:-13:-1]:
        cells = "".join(f'<div{" class=new" if (h["versions"][t], h["score"][t]) != (p["versions"].get(t), p["score"].get(t)) else ""}><b>{h["score"][t]["spotted"]}</b>{t}<small>{E(h["versions"][t])}</small></div>' for t in TOOLS if t in h["versions"])
        same = f'<small>Same result in {quiet} later run{"s" * (quiet > 1)}.</small>' if quiet else ""
        out += f'<li><div class="when" style="--r:{-(-len(h["versions"]) // 5)}"><h3>{day(h["date"])}</h3>{same}</div>{cells}<p>{"".join(f"<span>{y}</span>" for y in x)}</p></li>'
    return out
fresh = [x for x in NW["new"] if x["slow"]]; pgs = listed([v.split(".")[0] for v in NW["versions"]]); past = sum(any(v in ("no", "partly") for v in x["said"].values()) for x in fresh); same = len(NW["differ"])
newtext = (f"All {NW['cases']:,} test cases gave the same answer on PostgreSQL {pgs}." if not same else f"{same:,} of {NW['cases']:,} test cases gave different answers on PostgreSQL {pgs}.") + f" But the newer versions also brought new statements, and {NUM(len(fresh))} of those tested can block your app. " + (f"{'Every one' if past == len(fresh) else NUM(past).capitalize()} of them {'is' if past in (1, len(fresh)) else 'are'} missed by at least one linter." if past else "No linter misses any of them.")
NWORD = {**WORD, "unread": "can't read this statement"}
def newrow(x):
    return f'<li><div class="r"><span class="nm" data-ms="{ms(x["ms"])}">{E(x["name"])}<small>PostgreSQL {x["since"]}{" and later" if x["since"] < 19 else ""}</small></span><span class="ms">{ms(x["ms"])}</span>' + "".join(f'<span class="k {x["said"][t]}" title="{t}: {NWORD[x["said"][t]]}"><span class="vh">{t} {NWORD[x["said"][t]]}. </span></span>' for t in TOOLS) + '</div></li>'
newfa = [(t, [x["name"] for x in NW["new"] if not x["slow"] and x["said"][t] == "yes"]) for t in TOOLS]; quiet = len(NW["new"]) - len(fresh)
newalarm = f"{NUM(quiet).capitalize()} other new statements are quick. " + (" ".join(f"{t} still warned about {listed([E(re.sub("^Add", "adding", re.sub("^Link", "linking", s))) for s in x])}." for t, x in newfa if x) or "No linter warned about them.")
H = HIST[-1]; calm = len(HIST) > 1 and not news(H, HIST[-2])
last = f'The last run was on {day(H["date"])}' + (", and nothing had changed." if calm else ".") + "".join(f" {t} {E(v)} is out, but it isn't scored yet." for t, v in H["held"].items())
rw = sum(EV[s]["work"] == "rewrite" for s in danger)
fill = dict(judged=f"{D['judged']:,}", n=n, g=len(gaps), m=len(tw), twintext=twintext, nv=len(D["never"]), rw=rw, sc=n - rw, reads=sum(map(TAGS["reads"], danger)), top=ms(max(EV[s]["ms"] for s in danger)),
    linters="".join(linter(k, t) for k, t in enumerate(TOOLS)),
    tabs="".join(f'<button data-f="{k}" aria-pressed="{str(k == "all").lower()}">{TABNAME[k]} <span>{sum(map(f, danger))}</span></button>' for k, f in TAGS.items()), names="".join(f"<span><i>{t}</i></span>" for t in TOOLS),
    rows="".join(row(i, s) for i, s in enumerate(order)), fast=ms(fast_sql["fast_ms"]), slow=ms(fast_sql["ms"]), twins="".join(twin(s) for s in sorted(tw, key=lambda s: ("yes" not in tw[s].values(), -EV[s]["ms"]))),
    ssql=E(se["sql"]), sms=ms(se["ms"]), asked=asked, askalt=askalt, mpnote=mpnote, nt=nt, nc=len(TOOLS), names9=", ".join(TOOLS), cansee=NUM(len(told)).capitalize(), newtext=newtext, newrows="".join(map(newrow, fresh)), newalarm=newalarm, head1=HEAD[0], head2=HEAD[1], runs=runs(), last=last,
    fa="".join(f"<dt>{t}</dt><dd><b>{len(x)}</b> {listed([low(s) for s in x]) if x else 'none'}</dd>" for t, x in fa), vers=", ".join(f'<a href="https://github.com/{REPO[t]}">{t}</a> {VER[t]}' for t in TOOLS),
    data=json.dumps(dict(tools=TOOLS, p=[panel(s) for s in order])).replace("<", "\\u003c"))
lit = {**{t: [T[s][t] for s in order] for t in TOOLS}, "ask": [t in hit for t in TOOLS]}; old = json.load(open("lit.json")) if os.path.exists("lit.json") else {}
redraw = ["ask" if k == "ask" else f"tray-{k.lower()}" for k in lit if lit[k] != old.get(k)]
json.dump(lit, open("lit.json", "w")); open("redraw.txt", "w").write(" ".join(redraw))   # redraw.txt is not kept in git
page = open("page.html").read()
for k, v in fill.items(): page = page.replace(f"@@{k}@@", str(v))
assert "@@" not in page; open("index.html", "w").write(page); print("index.html", len(page), seen, {t: v.count("yes") for t, v in told.items()}, "redraw:", redraw or "nothing")
sc = D["score"]; a, d, nv = len(D["always"]), len(D["depends"]), len(D["never"])
def twins_cell(t): return "not possible" if t not in told else f"{told[t].count('yes')}/{len(tw)}" + (f" ({p} partly)" if (p := told[t].count("partly")) else "")
rows = [("Always-slow kinds of change warned about", lambda t: f"{sc[t]['always']}/{a}"), ("Schema-dependent kinds warned about", lambda t: f"{sc[t]['depends']}/{d}"), ("Never-slow kinds warned about anyway", lambda t: f"{sc[t]['false']}/{nv}"), ("Twins told apart, when the tool can see the schema", twins_cell)]
table = "\n".join(["| | " + " | ".join(f"{t} {VER[t]}" for t in TOOLS) + " |", "|---" * (len(TOOLS) + 1) + "|"] + [f"| {k} | " + " | ".join(f(t) for t in TOOLS) + " |" for k, f in rows])
block = f"**{len(gaps)} of the {n} kinds of dangerous change it found get past at least one linter.** Last run: {day(H['date'])}, PostgreSQL {H['postgres']}.\n\n{table}"
nw = f"**{NW['cases']:,} random cases ran on PostgreSQL {listed(NW['versions'])}. {'Not one' if not same else f'{same:,} of them'} gave a different answer.** The versions differ in the statements they add:\n\n| Statement | Since | Blocks? | " + " | ".join(TOOLS) + " |\n" + "|---" * (len(TOOLS) + 3) + "|\n" + "\n".join(f"| `{x['sql'].rstrip(';')}` | {x['since']} | {'yes' if x['slow'] else 'no'} | " + " | ".join({"yes": "warns", "no": "quiet", "partly": "warns sometimes", "unread": "can't read it"}[x["said"][t]] for t in TOOLS) + " |" for x in NW["new"])
text, k = re.subn(r"(<!-- newer: build_page.py writes this part -->\n).*?(\n<!-- /newer -->)", lambda m: m[1] + nw + m[2], open("README.md").read(), flags=re.S); assert k == 1; open("README.md", "w").write(text)
readme, k = re.subn(r"(<!-- scores: build_page.py writes this part -->\n).*?(\n<!-- /scores -->)", lambda m: m[1] + block + m[2], open("README.md").read(), flags=re.S); assert k == 1; open("README.md", "w").write(readme)
