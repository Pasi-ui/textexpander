import re, datetime
from . import store

RULES = [  # Reihenfolge = Prioritaet
 ("bounce",      r"mailer-daemon|undeliverable|unzustellbar|delivery status notification|address not found|user unknown|550 5\.\d"),
 ("unsubscribe", r"abmeld|melden sie (uns|mich) ab|austragen|keine (weiteren )?(e-?mails?|werbung|nachrichten)|nicht mehr kontaktieren|unsubscribe|remove me|stop (emailing|contacting)|opt.?out|dsgvo.*l(ö|oe)sch"),
 ("auto_reply",  r"automatische antwort|auto.?reply|out of office|abwesenheit|nicht im b(ü|ue)ro|bin (derzeit )?(im urlaub|abwesend)"),
 ("rejection",   r"kein (bedarf|interesse)|nicht interessiert|no interest|not interested|bedarf besteht nicht|haben bereits einen lieferanten|passt (leider )?nicht"),
 ("order",       r"bestell(en|ung)|wir nehmen|order|bitte liefern|\d+\s*(st(ü|ue)ck|riegel)"),
 ("quote_request", r"angebot|preisliste|preis(e|anfrage)|quote|pricing|muster|sample|datenblatt|zertifikat"),
 ("meeting",     r"termin|telefonat|call|gespr(ä|ae)ch|meeting|teams|zoom|r(ü|ue)ckruf"),
 ("positive",    r"interessant|interessiert|gerne|klingt gut|sehr gern|schicken sie|sprechen wir"),
]
STOP = {"bounce", "unsubscribe", "rejection"}

def classify(text):
    t = (text or "").lower()
    for label, rx in RULES:
        if re.search(rx, t): return label
    return "neutral"

def apply_reply(c, lead_id, text, ts=None):
    """Klassifiziert, speichert, stoppt Sequenzen, pflegt Sperrliste. Gibt Klassifikation zurueck."""
    ts = ts or store.now()
    L = c.execute("SELECT * FROM leads WHERE lead_id=?", (lead_id,)).fetchone()
    if not L: raise KeyError(lead_id)
    cls = classify(text)
    c.execute("INSERT INTO messages(lead_id,direction,mode,body,ts,classification) VALUES(?,?,?,?,?,?)", (lead_id, "in", "reply", text, ts, cls))
    upd = {"updated_at": ts}
    if cls == "auto_reply":
        pass  # Sequenz laeuft weiter, keine Statusaenderung
    else:
        upd.update(reply_status=cls, next_followup=None)
        if cls == "bounce": upd.update(contact_status="bounced", stage="stopped")
        elif cls == "unsubscribe": upd.update(contact_status="unsubscribed", stage="stopped")
        elif cls == "rejection": upd.update(contact_status="rejected", stage="lost")
        elif cls == "order": upd.update(stage="won")
        else: upd.update(stage="replied")
    if cls in ("unsubscribe", "bounce") and L["contact_email"]:
        c.execute("INSERT OR IGNORE INTO suppression(kind,value,reason,created_at) VALUES('email',?,?,?)", (L["contact_email"].lower(), cls, ts))
    c.execute(f"UPDATE leads SET {', '.join(k+'=?' for k in upd)} WHERE lead_id=?", [*upd.values(), lead_id])
    return cls

def due_followups(c, today=None, max_outbound=3):
    today = (today or datetime.date.today()).isoformat()
    return [dict(r) for r in c.execute("""SELECT l.lead_id,l.business,l.contact_email,l.next_followup FROM leads l
        WHERE l.stage='sent' AND l.reply_status='none' AND l.next_followup IS NOT NULL AND l.next_followup<=?
        AND (SELECT COUNT(*) FROM messages m WHERE m.lead_id=l.lead_id AND m.direction='out' AND m.mode='live')<?""", (today, max_outbound))]
