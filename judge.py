"""Ground truth from a real Postgres. SLOW = the statement rewrote, or read every row of, a table while
holding a lock on it that blocks writes."""
import psycopg
from space import build
BLOCKS_WRITES = {"ShareLock", "ShareRowExclusiveLock", "ExclusiveLock", "AccessExclusiveLock"}
STATS = "select relname, seq_tup_read+coalesce(idx_tup_fetch,0) from pg_stat_xact_user_tables where schemaname='s'"
FILES = "select oid, relname, relfilenode from pg_class where relnamespace='s'::regnamespace and relkind='r'"

class Judge:
    def __init__(self, sock, port, db, rows=2000):
        base = f"host={sock} port={port} user=postgres client_encoding=utf8"
        with psycopg.connect(base + " dbname=postgres", autocommit=True) as c:
            c.execute(f"drop database if exists {db}"); c.execute(f"create database {db}")
        self.c = psycopg.connect(base + f" dbname={db}", autocommit=True, options="-c search_path=s,public -c client_min_messages=error")
        self.rows, self.n, self.cache = rows, 0, {}

    def __call__(self, ctx, sql):
        key = (tuple(ctx.values()), sql)
        if key not in self.cache: self.cache[key] = self.raw(build(ctx, self.rows), sql, self.rows)
        return self.cache[key]

    def raw(self, setup, sql, rows):
        """-> dict(ok, slow, work, tables, lock, error)"""
        self.n += 1; c = self.c
        try: c.execute("drop schema if exists s cascade; create schema s;"); c.execute(setup)
        except psycopg.Error as e: return dict(ok=False, stage="setup", error=str(e).split("\n")[0])
        try:
            with c.transaction(force_rollback=True):
                # counters can still hold unflushed numbers from the setup, so compare before/after
                before, files = dict(c.execute(STATS).fetchall()), {o: (r, f) for o, r, f in c.execute(FILES)}
                c.execute(sql)
                read = {t for t, k in c.execute(STATS) if k - before.get(t, 0) >= rows}
                now = {o: f for o, _, f in c.execute(FILES)}
                rewrote = {r for o, (r, f) in files.items() if o in now and now[o] != f}
                locks = {}
                for t, m in c.execute("select c.relname, l.mode from pg_locks l join pg_class c on c.oid=l.relation where l.pid=pg_backend_pid() and c.relnamespace='s'::regnamespace"):
                    locks.setdefault(t, set()).add(m)
        except psycopg.Error as e: return dict(ok=False, stage="migration", error=str(e).split("\n")[0])
        hot = sorted(t for t in rewrote | read if locks.get(t, set()) & BLOCKS_WRITES)
        return dict(ok=True, slow=bool(hot), tables=hot, work="rewrite" if rewrote & set(hot) else "scan" if hot else "none",
                    lock=max((m for t in hot for m in locks[t] & BLOCKS_WRITES), key=["ShareLock","ShareRowExclusiveLock","ExclusiveLock","AccessExclusiveLock"].index, default=None))

    def time_ms(self, ctx, sql, rows):
        """Median of 3 wall-clock runs at a given table size (independent of the lock/scan bookkeeping)."""
        return self.time_raw(build(ctx, rows), sql)

    def time_raw(self, setup, sql):
        import statistics, time
        self.c.execute("drop schema if exists s cascade; create schema s;"); self.c.execute(setup); ms = []
        for _ in range(3):
            with self.c.transaction(force_rollback=True):
                t = time.perf_counter(); self.c.execute(sql); ms.append((time.perf_counter() - t) * 1000)
        return round(statistics.median(ms), 1)
