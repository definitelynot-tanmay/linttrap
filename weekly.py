"""The weekly run: install the newest release of each linter, score it on the same cases, then update history.json, the page and the README.
usage: python3 weekly.py [--use Tool=version ...]
If a new release can't be scored (say it has a rule linters.py doesn't know), that linter stays on its last good release and needs_you.txt says why."""
import datetime, json, os, re, subprocess, sys, urllib.request
os.chdir(os.path.dirname(os.path.abspath(__file__)))
read = lambda f: json.load(open(f))
def write(f, d): open(f, "w").write(json.dumps(d, indent=1) + "\n")
def get(url): return urllib.request.urlopen(url, timeout=60).read().decode()

def newest():
    npm = lambda p: json.loads(get(f"https://registry.npmjs.org/{p}/latest"))["version"]
    last = lambda vs: max(vs, key=lambda v: [int(x) for x in v.split(".")])
    crate = lambda c: last(v["vers"] for v in map(json.loads, get(f"https://index.crates.io/{c[:2]}/{c[2:4]}/{c}").splitlines()) if not v["yanked"] and "-" not in v["vers"])
    tags = lambda repo, v: last(re.findall(rf"refs/tags/{v}(\d+\.\d+\.\d+)$", subprocess.run(["git", "ls-remote", "--tags", "https://github.com/" + repo], text=True, capture_output=True, check=True).stdout, re.M))
    return {"pgfence": npm("@flvmnt%2fpgfence"), "MigrationPilot": npm("migrationpilot"), "Squawk": json.loads(get("https://pypi.org/pypi/squawk-cli/json"))["info"]["version"],
            "Eugene": crate("eugene"), "Bytebase": tags("bytebase/bytebase", ""), "pg-migration-lint": tags("robert-sjoblom/pg-migration-lint", "v"), **{c: crate(c) for c in ("safe-migrate", "diesel-guard", "pgsafe")}}

def step(*cmd, out=None):
    """-> None if it worked, otherwise the last lines it printed"""
    print("$", *cmd, flush=True); r = subprocess.run(cmd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    print(r.stdout + r.stderr, flush=True)
    if r.returncode: return (r.stderr.strip() or r.stdout.strip() or f"{cmd} failed")[-1500:]
    if out: open(out, "w").write(r.stdout)

def wrong(versions):
    """Ask the installed tools themselves, so a score can't end up under the wrong version."""
    ask = lambda *cmd: subprocess.run(cmd, text=True, capture_output=True).stdout.split()[-1:]; pkg = lambda p: [read(f"tools/node_modules/{p}/package.json")["version"]]
    have = {"pgfence": pkg("@flvmnt/pgfence"), "MigrationPilot": pkg("migrationpilot"), "Squawk": ask(".venv/bin/squawk", "--version"), "Eugene": ask("tools/cargo/bin/eugene", "--version"), "Bytebase": ask("tools/bytebase/bytebase-lint", "--version"),
            "pg-migration-lint": ask("tools/pg-migration-lint/pg-migration-lint", "--version"), **{c: ask("tools/cargo/bin/" + c, "--version") for c in ("safe-migrate", "diesel-guard", "pgsafe")}}
    bad = [f"{t} is {have[t]}, not {v}" for t, v in versions.items() if have[t] != [v]]
    return "wrong version installed: " + ", ".join(bad) if bad else None

def score(versions):
    write("versions.json", versions)
    return (step("bash", "setup.sh") or wrong(versions) or step("bash", "run.sh", "scoreboard.py", "--seed", "1", "--contexts", "32", "--out", "scoreboard", out="scoreboard_out.txt")
            or step("bash", "run.sh", "evidence.py", "--keep-times") or step("bash", "versions.sh"))

def summary(D):
    danger = D["always"] + D["depends"]
    return {t: dict(spotted=sum(D["table"][s][t] == "yes" for s in danger), partly=sum(D["table"][s][t] == "partly" for s in danger), false_alarms=len(D["false_alarms"][t]), twins=D["score"][t]["twins"]) for t in read("versions.json")}

def compare(a, b):
    """Every verdict that differs between two scoreboards."""
    out = [dict(tool=t, change=s, was=a["table"][s][t], now=v) for s in b["table"] if s in a["table"] for t, v in b["table"][s].items() if a["table"][s].get(t, v) != v]   # a linter that is new has nothing to compare with
    for t in a["false_alarms"]:
        x, y = set(a["false_alarms"][t]), set(b["false_alarms"][t]); out += [dict(tool=t, change=s, false_alarm=s in y) for s in sorted(x ^ y)]
    return out

if __name__ == "__main__":
    good, before, history, needs = read("versions.json"), read("scoreboard.json"), read("history.json"), []
    want = dict(a.split("=") for a in sys.argv[2:]) if sys.argv[1:2] == ["--use"] else newest(); want = {t: want.get(t, v) for t, v in good.items()}
    use, held = dict(want), {}
    print("last good", good, "\nnewest   ", want)
    while error := score(use):
        new = [t for t in use if use[t] != good[t]]
        if not new: raise SystemExit("The run failed with the last good versions too:\n" + error)
        for t in [t for t in new if t.lower() in error.splitlines()[-1].lower()] or new:   # the last line names the tool; if not, drop every new release
            held[t] = use[t]; use[t] = good[t]; needs.append(f"{t} {held[t]} could not be scored, so {good[t]} was used again.\n{error.splitlines()[-1]}")
    after = read("scoreboard.json"); changes = compare(before, after)
    pg = subprocess.run([os.environ.get("PGBIN", "/usr/lib/postgresql/16/bin") + "/postgres", "--version"], text=True, capture_output=True).stdout.split()[2]
    now = dict(date=datetime.datetime.now(datetime.timezone.utc).date().isoformat(), postgres=pg, versions=use, score=summary(after), changes=changes, held=held); last = history[-1]
    if changes and use == last["versions"] and pg == last["postgres"]: needs.append("Scores changed although no version did. Check before trusting this run.")
    if changes or now != {**last, "changes": []}: history.append(now)
    write("history.json", history)
    if error := step(sys.executable, "build_page.py"): raise SystemExit("The page could not be built:\n" + error)
    if os.path.exists("needs_you.txt"): os.remove("needs_you.txt")
    if needs: open("needs_you.txt", "w").write("\n\n".join(needs) + "\n")
    print("\n".join(needs) or "Nothing needs you.", "\n", len(changes), "changed verdicts", changes)
