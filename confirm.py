"""Try to disprove the misses. 1) Does migration time grow with rows (median of 3)?
2) With non-stop INSERTs running, what is the longest any INSERT waited while the migration ran?"""
import glob, os, statistics, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from cases import TWINS
SOCK, PORT = sys.argv[1:3]; ONLY = os.environ.get("ONLY"); CONN = ["-h", SOCK, "-p", PORT, "-U", "postgres"]
def psql(db, sql):
    r = subprocess.run(["psql", *CONN, "-qXAt", "-v", "ON_ERROR_STOP=1", "-d", db], input=sql, text=True, capture_output=True)
    if r.returncode: raise RuntimeError(r.stderr)
    return r.stdout
INSERT = {"add-domain-column": "insert into t(id) values(:i);", "pk-using-index": "insert into t(id) values(500000000 + txid_current()::int);",
          "attach-partition": "insert into t(id) values(:j);", "new-partition": "insert into t(id) values(:j);"}
def load(db, setup, n):
    psql("postgres", f"drop database if exists {db}"); psql("postgres", f"create database {db}")
    psql(db, setup.replace("{N}", str(n)).replace("{DB}", db)); psql(db, "vacuum analyze")
def one(job):
    db, name, ddl, ctx, setup = job; med = []
    for n in (1_000_000, 4_000_000):
        load(db, setup, n)
        med.append(statistics.median(float(psql(db, f"begin; create temp table k as select clock_timestamp() t; {ddl} select extract(epoch from clock_timestamp()-t)*1000 from k; rollback;").split()[-1]) for _ in range(3)))
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "i.sql"); open(f, "w").write("\\set i random(500000000,2000000000)\n\\set j random(5000000,90000000)\n" + INSERT[name])
        b = subprocess.Popen(["pgbench", *CONN, "-n", "-c", "1", "-T", "5", "-l", "--log-prefix", os.path.join(d, "log"), "-f", f, db], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(1.5); psql(db, ddl); out = b.communicate()[0]
        lat = [int(l.split()[2]) / 1000 for p in glob.glob(os.path.join(d, "log*")) for l in open(p)]
    bad = "" if "failed transactions: 0" in out and b.returncode == 0 else "  !! " + out[-300:]
    return f"{name:18}{ctx:27}1M={med[0]:7.1f}ms  4M={med[1]:7.1f}ms  longest insert wait={max(lat):7.1f}ms  (typical {statistics.median(lat):.2f}ms, {len(lat)} inserts){bad}"
jobs = [(f"c{i}", n, d, c, s) for i, (n, d, c, s) in enumerate((n, d, c, s) for n, d, *tw in TWINS if n in INSERT and ONLY in (None, n) for c, s in tw)]
with ThreadPoolExecutor(2) as ex:
    for line in ex.map(one, jobs): print(line, flush=True)
