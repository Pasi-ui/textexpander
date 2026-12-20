import json, re
from . import config, dedup, scoring, store

PREFIX = {"seamlessbio": "BIO", "seamlessrep": "REP", "seamlesspage": "PAG", "onlybar": "BAR"}
URL = re.compile(r"^https?://[^\s]+\.[^\s]+$")
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", re.I)

class Rejected(Exception): pass

def ingest(c, rec, week=None):
    """Nimmt EINEN recherchierten Lead auf. Gibt dict(status=..., lead_id=..., ...) zurueck.
    status: created | duplicate_same_pipeline | rejected. Erfindet nichts: fehlende Pflichtbelege => rejected."""
    cfg = config.businesses()
    biz = (rec.get("business") or "").lower()
    week = week or store.iso_week()
    if biz not in cfg["businesses"]:
        return {"status": "rejected", "reason": f"unbekannter Geschaeftsbereich {biz!r}"}
    name = (rec.get("company") or "").strip()
    if not name: return {"status": "rejected", "reason": "Firmenname fehlt"}
    srcs = [u for u in rec.get("source_urls", []) if URL.match(u or "")]
    if not srcs: return {"status": "rejected", "reason": "keine Quellen-URL (Beleg erforderlich)"}
    if not rec.get("product"): return {"status": "rejected", "reason": "kein passendes Produkt/keine Dienstleistung"}
    if not (rec.get("problem") or rec.get("buying_signal")): return {"status": "rejected", "reason": "weder Problem noch Kaufsignal belegt"}
    if not rec.get("sales_approach"): return {"status": "rejected", "reason": "kein konkreter Vertriebsansatz"}
    bcfg = cfg["businesses"][biz]
    if bcfg.get("requires_verified_problem_urls") and not rec.get("problem_urls"):
        return {"status": "rejected", "reason": "SeamlessPage: Problem ohne gepruefte URL-Belege"}

    cid, created, why = dedup.upsert_company(c, name, rec.get("website"), rec.get("industry"), rec.get("employees"), rec.get("location"), rec.get("country"))
    existing = dedup.lead_exists(c, biz, cid)
    if existing:
        c.execute("INSERT INTO duplicates_log(business,week,candidate,reason,matched_lead,ts) VALUES(?,?,?,?,?,?)", (biz, week, name, why or "same company", existing, store.now()))
        return {"status": "duplicate_same_pipeline", "lead_id": existing, "reason": why}

    email = dedup.norm_email(rec.get("contact_email"))
    note = rec.get("notes") or ""
    if email and (not EMAIL.match(email) or not URL.match(rec.get("email_source_url") or "")):
        note = (note + " | E-Mail verworfen: ungueltig oder ohne Quellen-URL").strip(" |")
        email = ""
    signals = rec.get("signals", [])
    sc, unknown = scoring.score(biz, signals)
    if unknown: note = (note + f" | unbekannte Signale ignoriert: {unknown}").strip(" |")
    lead_id = f"{PREFIX[biz]}-{cid:06d}"
    now = store.now()
    c.execute("""INSERT INTO leads(lead_id,business,company_id,contact_name,contact_position,contact_email,email_source_url,phone,source_urls,problem,buying_signal,signals,
        product,sales_approach,lead_score,priority,subject,body,stage,send_permission,send_permission_source,research_date,revenue_potential_eur,notes,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (lead_id, biz, cid, rec.get("contact_name"), rec.get("contact_position"), email or None, rec.get("email_source_url") if email else None, rec.get("phone"),
         json.dumps(srcs), rec.get("problem"), rec.get("buying_signal"), json.dumps(signals), rec["product"], rec["sales_approach"], sc, scoring.priority(sc),
         rec.get("subject"), rec.get("body"), "researched", rec.get("send_permission"), rec.get("send_permission_source"),
         rec.get("research_date") or store.now()[:10], rec.get("revenue_potential_eur"), note or None, now, now))
    stage = qualify(c, lead_id)
    other = c.execute("SELECT COUNT(*) n FROM leads WHERE company_id=? AND business<>?", (cid, biz)).fetchone()["n"]
    return {"status": "created", "lead_id": lead_id, "stage": stage, "score": sc, "multi_business_company": bool(other)}

def qualify(c, lead_id):
    """researched -> qualified (Score >= Schwelle, Betreff+Text vorhanden). Nur Recherchequalitaet, noch KEINE Versandfreigabe."""
    r = c.execute("SELECT * FROM leads WHERE lead_id=?", (lead_id,)).fetchone()
    min_score = config.businesses()["min_score_for_qualified"]
    if r["stage"] == "researched" and r["lead_score"] >= min_score and r["subject"] and r["body"]:
        c.execute("UPDATE leads SET stage='qualified', updated_at=? WHERE lead_id=?", (store.now(), lead_id))
        return "qualified"
    return r["stage"]

def ingest_many(c, records, week=None):
    out = []
    for rec in records:
        try: out.append(ingest(c, rec, week))
        except Exception as e:
            store.log_error(c, "ingest", str(e), {"company": rec.get("company")}); out.append({"status": "error", "reason": str(e)})
    return out
