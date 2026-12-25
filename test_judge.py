"""The new judge must agree with the independently run trial (results.json, 1M rows, separate code path)."""
import json, sys
from cases import TWINS
from judge import Judge
j = Judge(sys.argv[1], sys.argv[2], "tj"); old = {(r["pair"], r["context"]): r for r in json.load(open("results.json"))}; bad = 0
for name, ddl, *tw in TWINS:
    for ctx, setup in tw:
        tz = "Asia/Kolkata" if "Kolkata" in ctx else "UTC"; setup = setup.split("alter database")[0].replace("{N}", "2000")
        r = j.raw(f"set timezone='{tz}';" + setup, ddl, 2000); o = old[name, ctx]
        same = r["ok"] and (r["slow"], r["work"]) == (o["slow"], o["work"]); bad += not same
        if not same: print("DIFF", name, ctx, r, o["work"])
print(f"judge self-test: {20-bad}/20 agree with the trial"); sys.exit(bool(bad))
