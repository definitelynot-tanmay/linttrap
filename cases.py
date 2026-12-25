"""10 twin pairs: identical migration SQL, different existing schema. {N} = row count.
No expected answers live here on purpose: Postgres decides them (see trial.py).
f() is plpgsql because Postgres inlines trivial SQL functions into constants, which hides volatility."""
ROWS = "insert into t select {cols} from generate_series(1,{N}) g;"
def rows(cols): return ROWS.replace("{cols}", cols)

TWINS = [
 ("varchar-resize", "alter table t alter column n type varchar(100);",
  ("was varchar(50)",  "create table t(id int, n varchar(50));"  + rows("g,'x'")),
  ("was varchar(200)", "create table t(id int, n varchar(200));" + rows("g,'x'"))),
 ("numeric-resize", "alter table t alter column n type numeric(12,2);",
  ("was numeric(10,2)", "create table t(id int, n numeric(10,2));" + rows("g,1.5")),
  ("was numeric(10,4)", "create table t(id int, n numeric(10,4));" + rows("g,1.5"))),
 ("timestamptz", "alter table t alter column ts type timestamptz;",
  ("session UTC", "create table t(id int, ts timestamp);" + rows("g,now()") + "alter database {DB} set timezone='UTC';"),
  ("session Asia/Kolkata", "create table t(id int, ts timestamp);" + rows("g,now()") + "alter database {DB} set timezone='Asia/Kolkata';")),
 ("set-not-null", "alter table t alter column email set not null;",
  ("validated CHECK exists", "create table t(id int, email text, constraint c check (email is not null));" + rows("g,'x'")),
  ("no CHECK", "create table t(id int, email text);" + rows("g,'x'"))),
 ("add-domain-column", "alter table t add column x d;",
  ("plain domain", "create domain d as text; create table t(id int);" + rows("g")),
  ("domain has CHECK", "create domain d as text check (value <> ''); create table t(id int);" + rows("g"))),
 ("default-function", "alter table t add column c int default f();",
  ("f() is STABLE", "create function f() returns int language plpgsql stable as 'begin return 1; end'; create table t(id int);" + rows("g")),
  ("f() is VOLATILE", "create function f() returns int language plpgsql volatile as 'begin return 1; end'; create table t(id int);" + rows("g"))),
 ("pk-using-index", "alter table t add constraint t_pk primary key using index t_idx;",
  ("id already NOT NULL", "create table t(id int not null);" + rows("g") + "create unique index t_idx on t(id);"),
  ("id nullable", "create table t(id int);" + rows("g") + "create unique index t_idx on t(id);")),
 ("attach-partition", "alter table p attach partition t for values from (0) to (100000000);",
  ("matching CHECK exists", "create table p(id int) partition by range(id); create table t(id int not null, check (id>=0 and id<100000000));" + rows("g")),
  ("no CHECK", "create table p(id int) partition by range(id); create table t(id int not null);" + rows("g"))),
 ("new-partition", "create table p_new partition of p for values from (200000000) to (300000000);",
  ("no default partition", "create table p(id int) partition by range(id); create table t partition of p for values from (0) to (100000000);" + rows("g")),
  ("rows in default partition", "create table p(id int) partition by range(id); create table t partition of p default;" + rows("g"))),
 ("domain-add-check", "alter domain d add constraint dc check (value <> '');",
  ("domain unused", "create domain d as text; create table t(id int, v text);" + rows("g,'x'")),
  ("domain used by big table", "create domain d as text; create table t(id int, v d);" + rows("g,'x'"))),
]
