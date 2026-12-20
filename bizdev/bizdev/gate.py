"""Versand-Gate: ALLE Pruefungen muessen bestehen, sonst wird nicht gesendet. Standard ist Trockenlauf."""
import datetime, json, os, re, smtplib
from email.message import EmailMessage
from . import config, dedup, store

PLACEHOLDER = re.compile(r"\{\{|\}\}|\[[A-ZÄÖÜ_ ]{3,}\]|\bTODO\b|\bXXX\b|lorem ipsum", re.I)
HEALTH = re.compile(r"abnehm|heilt|therapeut|immunsystem|krankheit vorbeug|fettverbrenn|gesundheitsfördernd|klinisch bewiesen", re.I)
EURO = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:€|eur)", re.I)

def check_lead(c, lead_id):
    """Gibt Liste der Verstoesse zurueck (leer = versandbereit)."""
    cfg = config.businesses(); snd = config.senders()
    L = c.execute("SELECT l.*, co.country, co.name AS company FROM leads l JOIN companies co USING(company_id) WHERE lead_id=?", (lead_id,)).fetchone()
    if not L: return ["Lead nicht gefunden"]
    v = []; biz = L["business"]; bcfg = cfg["businesses"][biz]; body = L["body"] or ""; subj = L["subject"] or ""
    if L["stage"] not in ("qualified", "draft_ready", "approved"): v.append(f"Stage '{L['stage']}' nicht versandfaehig")
    if L["lead_score"] < cfg["min_score_for_qualified"]: v.append("Lead-Score unter Schwelle")
    if not json.loads(L["source_urls"] or "[]"): v.append("keine Quellen")
    if not L["product"]: v.append("kein Produkt")
    if not subj or not body: v.append("Betreff/Anschreiben fehlt")
    if PLACEHOLDER.search(subj + body): v.append("Platzhalter im Text")
    if not L["contact_email"]: v.append("keine belegte E-Mail-Adresse")
    elif not L["email_source_url"]: v.append("E-Mail ohne Quellen-URL")
    if not L["send_permission"] or not L["send_permission_source"]: v.append("keine dokumentierte Versandberechtigung (§ 7 UWG/DSGVO)")
    if dedup.is_suppressed(c, L["contact_email"]): v.append("Sperrliste")
    if L["reply_status"] not in ("none",) or L["stage"] in ("replied", "won", "lost", "stopped"): v.append("Sequenz gestoppt (Antwort/Ablehnung/Abmeldung)")
    if L["contact_status"] in ("bounced", "unsubscribed", "rejected"): v.append(f"Kontaktstatus {L['contact_status']}")
    own = c.execute("SELECT business, locked_until FROM contact_owner WHERE company_id=?", (L["company_id"],)).fetchone()
    if own and own["business"] != biz and own["locked_until"] > store.now(): v.append(f"Unternehmen wird von '{own['business']}' kontaktiert (bis {own['locked_until'][:10]})")
    s = snd.get(biz, {})
    if not (s.get("configured") and s.get("from_email") and s.get("signature")): v.append("Absenderidentitaet/Signatur fuer diesen Geschaeftsbereich nicht konfiguriert")
    else:
        if s["signature"].strip() not in body: v.append("Signatur des Geschaeftsbereichs fehlt im Text")
    for brand in s.get("forbidden_brand_mentions", []):
        if brand.lower() in (subj + body).lower(): v.append(f"Markenvermischung: '{brand}' im Text")
    for t in bcfg.get("forbidden_offer_terms", []):
        if t.lower() in body.lower(): v.append(f"unzulaessiger Angebotsbegriff: '{t}'")
    if biz == "seamlessbio":
        ents = bcfg["country_entities"]
        swiss = (L["country"] or "").upper() in ("CH", "SCHWEIZ", "SWITZERLAND")
        if swiss and "Seamless Bio GmbH" not in body: v.append("Schweizer Kunde: Seamless Bio GmbH (CH) muss vorgestellt werden")
        if not swiss and "Seamless Bio GmbH" in body: v.append("Nicht-CH-Kunde: Schweizer Gesellschaft darf nicht erwaehnt werden")
    if biz == "onlybar":
        prices = {p.replace(",", ".") for p in EURO.findall(body)}
        if any(float(p) != 1.35 for p in prices): v.append("OnlyBar: nur der Firmenpreis 1,35 EUR ist belegt; andere Preise nicht erlaubt")
        if HEALTH.search(body): v.append("OnlyBar: unbelegtes Gesundheitsversprechen")
    return v

def _send_live(sender, to, subject, body):
    cred = os.environ.get(sender["credentials_env"])
    if not cred: raise RuntimeError(f"Umgebungsvariable {sender['credentials_env']} fehlt")
    cr = json.loads(cred)
    m = EmailMessage(); m["From"] = f'{sender["from_name"]} <{sender["from_email"]}>'; m["To"] = to; m["Subject"] = subject; m.set_content(body)
    with smtplib.SMTP_SSL(cr["host"], int(cr.get("port", 465))) as s:
        s.login(cr["user"], cr["password"]); s.send_message(m)

def process(c, business=None, live=False, limit=50, outbox=None):
    """Verarbeitet versandbereite Leads. live=True nur mit BIZDEV_ALLOW_LIVE=1. Gibt Zusammenfassung zurueck."""
    live = live and os.environ.get("BIZDEV_ALLOW_LIVE") == "1"
    outbox = outbox or os.path.join(config.ROOT, "data", "outbox"); os.makedirs(outbox, exist_ok=True)
    q = "SELECT lead_id FROM leads WHERE stage IN ('qualified','draft_ready','approved')" + (" AND business=?" if business else "") + " ORDER BY lead_score DESC LIMIT ?"
    ids = [r["lead_id"] for r in c.execute(q, ([business] if business else []) + [limit])]
    res = {"checked": len(ids), "ready": 0, "blocked": 0, "sent": 0, "dry_run_written": 0, "blocked_reasons": {}}
    snd = config.senders(); cooldown = config.businesses()["cross_business_cooldown_days"]
    for lid in ids:
        v = check_lead(c, lid)
        if v:
            res["blocked"] += 1; res["blocked_reasons"][lid] = v; continue
        res["ready"] += 1
        L = c.execute("SELECT * FROM leads WHERE lead_id=?", (lid,)).fetchone()
        ts = store.now()
        if not live:
            with open(os.path.join(outbox, f"{lid}.txt"), "w", encoding="utf-8") as f:
                f.write(f"DRY-RUN (nicht versendet)\nFrom: {snd[L['business']]['from_email']}\nTo: {L['contact_email']}\nSubject: {L['subject']}\n\n{L['body']}\n")
            c.execute("UPDATE leads SET stage='draft_ready', updated_at=? WHERE lead_id=?", (ts, lid)); res["dry_run_written"] += 1
            c.execute("INSERT INTO messages(lead_id,direction,mode,subject,body,ts) VALUES(?,?,?,?,?,?)", (lid, "out", "dry_run", L["subject"], L["body"], ts))
            continue
        # live: Firma exklusiv fuer diesen Geschaeftsbereich beanspruchen (atomar)
        until = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=cooldown)).isoformat(timespec="seconds")
        c.execute("BEGIN IMMEDIATE")
        own = c.execute("SELECT business, locked_until FROM contact_owner WHERE company_id=?", (L["company_id"],)).fetchone()
        if own and own["business"] != L["business"] and own["locked_until"] > ts:
            c.execute("ROLLBACK"); res["blocked"] += 1; res["blocked_reasons"][lid] = ["Race: anderer Geschaeftsbereich war schneller"]; continue
        c.execute("INSERT INTO contact_owner(company_id,business,claimed_at,locked_until) VALUES(?,?,?,?) ON CONFLICT(company_id) DO UPDATE SET business=excluded.business, claimed_at=excluded.claimed_at, locked_until=excluded.locked_until",
                  (L["company_id"], L["business"], ts, until))
        c.execute("COMMIT")
        try:
            _send_live(snd[L["business"]], L["contact_email"], L["subject"], L["body"])
        except Exception as e:
            store.log_error(c, "send", str(e), {"lead": lid}); res["blocked"] += 1; res["blocked_reasons"][lid] = [f"Sendefehler: {e}"]; continue
        fu = (datetime.date.today() + datetime.timedelta(days=7)).isoformat()
        c.execute("UPDATE leads SET stage='sent', contact_status='sent', last_contact=?, next_followup=?, updated_at=? WHERE lead_id=?", (ts, fu, ts, lid))
        c.execute("INSERT INTO messages(lead_id,direction,mode,subject,body,ts) VALUES(?,?,?,?,?,?)", (lid, "out", "live", L["subject"], L["body"], ts))
        res["sent"] += 1
    return res
