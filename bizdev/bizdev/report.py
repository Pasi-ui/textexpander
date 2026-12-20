import json
from . import config, store

def business_stats(c, biz, week=None, since=None):
    """Zahlen kommen ausschliesslich aus der DB. Nicht erfasste Werte werden als None ausgewiesen, nie geschaetzt."""
    week = week or store.iso_week()
    q = lambda sql, *a: c.execute(sql, a).fetchone()[0]
    wk = lambda col: f"substr({col},1,10)"
    new = q("SELECT COUNT(*) FROM leads WHERE business=? AND strftime('%G-W%V',research_date)=?", biz, week)
    qual = q("SELECT COUNT(*) FROM leads WHERE business=? AND strftime('%G-W%V',research_date)=? AND stage<>'researched'", biz, week)
    s = {
     "neue_leads": new, "qualifizierte_leads": qual,
     "mit_belegter_email": q("SELECT COUNT(*) FROM leads WHERE business=? AND strftime('%G-W%V',research_date)=? AND contact_email IS NOT NULL", biz, week),
     "ausgeschlossene_dubletten": q("SELECT COUNT(*) FROM duplicates_log WHERE business=? AND week=?", biz, week),
     "versandbereite_entwuerfe": q("SELECT COUNT(*) FROM leads WHERE business=? AND stage='draft_ready'", biz),
     "versendet_live": q("SELECT COUNT(*) FROM messages m JOIN leads l USING(lead_id) WHERE l.business=? AND m.direction='out' AND m.mode='live'", biz),
     "antworten": q("SELECT COUNT(*) FROM messages m JOIN leads l USING(lead_id) WHERE l.business=? AND m.direction='in' AND m.classification<>'auto_reply'", biz),
     "positiv": q("SELECT COUNT(*) FROM leads WHERE business=? AND reply_status IN ('positive','meeting','quote_request','order')", biz),
     "termine": q("SELECT COUNT(*) FROM leads WHERE business=? AND reply_status='meeting'", biz),
     "angebotsanfragen": q("SELECT COUNT(*) FROM leads WHERE business=? AND reply_status='quote_request'", biz),
     "bestellungen": q("SELECT COUNT(*) FROM leads WHERE business=? AND reply_status='order'", biz),
     "gewonnene_kunden": q("SELECT COUNT(*) FROM leads WHERE business=? AND stage='won'", biz),
     "offene_chancen": q("SELECT COUNT(*) FROM leads WHERE business=? AND stage IN ('qualified','draft_ready','approved','sent','replied')", biz),
     "recherchekosten_eur": q("SELECT COALESCE(SUM(amount_eur),0) FROM costs WHERE business=? AND week=?", biz, week),
     "umsatz_eur": None,  # kein Umsatzerfassungs-Feed vorhanden -> nicht erfunden
    }
    s["antwortquote"] = round(s["antworten"] / s["versendet_live"], 3) if s["versendet_live"] else None
    s["kosten_pro_qualifiziertem_lead_eur"] = round(s["recherchekosten_eur"] / qual, 2) if qual else None
    s["ziel_woche"] = config.businesses()["businesses"][biz]["weekly_target"]
    cap = config.businesses()["weekly_cost_cap_eur"][biz]
    s["kostenlimit_eur"] = cap; s["kostenlimit_ueberschritten"] = s["recherchekosten_eur"] > cap
    return s

def render(c, week=None):
    week = week or store.iso_week(); cfg = config.businesses()["businesses"]
    out = [f"# Wochenreport {week}\n"]; tot = {}
    for biz in cfg:
        s = business_stats(c, biz, week)
        out.append(f"## {cfg[biz]['label']}\n")
        out += [f"- {k}: {'n/a' if v is None else v}" for k, v in s.items()]
        gap = s["ziel_woche"] - s["qualifizierte_leads"]
        out.append(f"- Empfehlung: " + (f"Ziel verfehlt um {gap} qualifizierte Leads - Recherchequellen/Signalgewichte pruefen." if gap > 0 else "Wochenziel erreicht."))
        if s["kostenlimit_ueberschritten"]: out.append("- WARNUNG: Kostenlimit ueberschritten")
        out.append("")
        for k, v in s.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool) and k not in ("antwortquote", "kosten_pro_qualifiziertem_lead_eur", "kostenlimit_eur", "ziel_woche"): tot[k] = tot.get(k, 0) + v
    out.append("## Konsolidiert\n"); out += [f"- {k}: {v}" for k, v in tot.items()]
    multi = c.execute("SELECT COUNT(*) FROM (SELECT company_id FROM leads GROUP BY company_id HAVING COUNT(DISTINCT business)>1)").fetchone()[0]
    out.append(f"- Unternehmen mit mehreren Vertriebschancen: {multi}")
    errs = c.execute("SELECT COUNT(*) FROM errors").fetchone()[0]
    out.append(f"- Protokollierte Fehler gesamt: {errs}")
    out.append("- Umsatz: n/a (keine Umsatzdatenquelle angebunden)")
    return "\n".join(out) + "\n"
