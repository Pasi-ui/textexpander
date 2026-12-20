import sqlite3, datetime, json
from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS companies(
  company_id INTEGER PRIMARY KEY, name TEXT NOT NULL, name_norm TEXT NOT NULL,
  domain TEXT, website TEXT, industry TEXT, employees INTEGER, location TEXT, country TEXT,
  created_at TEXT NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS ux_company_domain ON companies(domain) WHERE domain IS NOT NULL AND domain<>'';
CREATE INDEX IF NOT EXISTS ix_company_name ON companies(name_norm, country);

CREATE TABLE IF NOT EXISTS leads(
  lead_id TEXT PRIMARY KEY, business TEXT NOT NULL, company_id INTEGER NOT NULL REFERENCES companies(company_id),
  contact_name TEXT, contact_position TEXT, contact_email TEXT, email_source_url TEXT, phone TEXT,
  source_urls TEXT NOT NULL DEFAULT '[]', problem TEXT, buying_signal TEXT, signals TEXT NOT NULL DEFAULT '[]',
  product TEXT, sales_approach TEXT, lead_score INTEGER NOT NULL DEFAULT 0, priority TEXT,
  subject TEXT, body TEXT,
  stage TEXT NOT NULL DEFAULT 'researched',      -- researched|qualified|draft_ready|approved|sent|replied|won|lost|stopped
  contact_status TEXT NOT NULL DEFAULT 'not_contacted',
  send_permission TEXT, send_permission_source TEXT, -- dokumentierte Versandberechtigung
  research_date TEXT NOT NULL, last_contact TEXT, next_followup TEXT,
  reply_status TEXT NOT NULL DEFAULT 'none', revenue_potential_eur REAL, notes TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(business, company_id));
CREATE INDEX IF NOT EXISTS ix_lead_stage ON leads(business, stage);

CREATE TABLE IF NOT EXISTS suppression(
  id INTEGER PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN('email','domain')), value TEXT NOT NULL,
  reason TEXT, created_at TEXT NOT NULL, UNIQUE(kind,value));

-- Genau ein Geschaeftsbereich 'besitzt' die Kontaktaufnahme eines Unternehmens (Cooldown).
CREATE TABLE IF NOT EXISTS contact_owner(
  company_id INTEGER PRIMARY KEY REFERENCES companies(company_id), business TEXT NOT NULL,
  claimed_at TEXT NOT NULL, locked_until TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, lead_id TEXT NOT NULL, direction TEXT NOT NULL, mode TEXT, subject TEXT, body TEXT,
  ts TEXT NOT NULL, classification TEXT, meta TEXT);

CREATE TABLE IF NOT EXISTS job_locks(name TEXT PRIMARY KEY, holder TEXT NOT NULL, expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS queue(
  id INTEGER PRIMARY KEY, job TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending',
  depends_on INTEGER REFERENCES queue(id), created_at TEXT NOT NULL, started_at TEXT, finished_at TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS costs(id INTEGER PRIMARY KEY, business TEXT NOT NULL, week TEXT NOT NULL, amount_eur REAL NOT NULL, note TEXT, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS duplicates_log(id INTEGER PRIMARY KEY, business TEXT, week TEXT, candidate TEXT, reason TEXT, matched_lead TEXT, ts TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS errors(id INTEGER PRIMARY KEY, component TEXT, message TEXT, detail TEXT, ts TEXT NOT NULL);
"""

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

def iso_week(d=None):
    d = d or datetime.date.today()
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"

def connect(path=None):
    c = sqlite3.connect(path or config.db_path(), timeout=30, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA busy_timeout=30000")
    c.executescript(SCHEMA)
    return c

def log_error(c, component, message, detail=None):
    c.execute("INSERT INTO errors(component,message,detail,ts) VALUES(?,?,?,?)", (component, message, json.dumps(detail) if detail else None, now()))
