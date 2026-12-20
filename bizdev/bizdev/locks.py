import datetime, os, contextlib
from . import store

class LockBusy(Exception): pass

def _ts(dt): return dt.isoformat(timespec="seconds")

@contextlib.contextmanager
def job_lock(c, name, ttl_s=3600, holder=None):
    """Prozesssperre pro Job-Name (atomar via INSERT; abgelaufene Sperren werden uebernommen)."""
    holder = holder or f"pid{os.getpid()}"
    now = datetime.datetime.now(datetime.timezone.utc)
    c.execute("BEGIN IMMEDIATE")
    try:
        c.execute("DELETE FROM job_locks WHERE name=? AND expires_at<?", (name, _ts(now)))
        try:
            c.execute("INSERT INTO job_locks(name,holder,expires_at) VALUES(?,?,?)", (name, holder, _ts(now + datetime.timedelta(seconds=ttl_s))))
        except Exception:
            raise LockBusy(name)
        c.execute("COMMIT")
    except LockBusy:
        c.execute("ROLLBACK"); raise
    except Exception:
        c.execute("ROLLBACK"); raise
    try:
        yield
    finally:
        c.execute("DELETE FROM job_locks WHERE name=? AND holder=?", (name, holder))

# --- Queue mit Abhaengigkeiten ---
def enqueue(c, job, payload="{}", depends_on=None):
    return c.execute("INSERT INTO queue(job,payload,status,depends_on,created_at) VALUES(?,?,?,?,?)", (job, payload, "pending", depends_on, store.now())).lastrowid

def claim_next(c):
    """Naechster Job, dessen Abhaengigkeit 'done' ist. Atomar, damit zwei Worker nicht denselben Job nehmen."""
    c.execute("BEGIN IMMEDIATE")
    r = c.execute("""SELECT q.* FROM queue q LEFT JOIN queue d ON d.id=q.depends_on
                     WHERE q.status='pending' AND (q.depends_on IS NULL OR d.status='done') ORDER BY q.id LIMIT 1""").fetchone()
    if r: c.execute("UPDATE queue SET status='running', started_at=? WHERE id=?", (store.now(), r["id"]))
    c.execute("COMMIT")
    return r

def finish(c, job_id, ok=True, result=""):
    c.execute("UPDATE queue SET status=?, finished_at=?, result=? WHERE id=?", ("done" if ok else "failed", store.now(), str(result), job_id))
    if not ok:  # abhaengige Jobs nicht ausfuehren
        c.execute("UPDATE queue SET status='blocked' WHERE depends_on=? AND status='pending'", (job_id,))
