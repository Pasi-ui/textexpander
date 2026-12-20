import re, urllib.parse, unicodedata
from . import store

LEGAL = r"\b(gmbh|ag|kg|ohg|ug|se|mbh|co|inc|ltd|llc|bv|nv|sa|sas|srl|spa|ab|as|oy|aps|plc|corp|limited|e\.?\s?k\.?|\&)\b"

def norm_domain(url_or_domain):
    if not url_or_domain: return ""
    s = url_or_domain.strip().lower()
    if "://" not in s: s = "http://" + s
    host = urllib.parse.urlparse(s).hostname or ""
    return re.sub(r"^www\d?\.", "", host)

def norm_name(name):
    s = unicodedata.normalize("NFKD", (name or "").lower())
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).replace("ß", "ss")
    s = re.sub(LEGAL, " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())

def norm_email(e):
    return (e or "").strip().lower()

def find_company(c, name, website=None, country=None):
    """Gibt (company_id, grund) zurueck oder (None, None). Domain hat Vorrang vor Name+Land."""
    d = norm_domain(website)
    if d:
        r = c.execute("SELECT company_id FROM companies WHERE domain=?", (d,)).fetchone()
        if r: return r["company_id"], "domain"
    n = norm_name(name)
    if n:
        q = "SELECT company_id, domain FROM companies WHERE name_norm=?"
        args = [n]
        if country: q += " AND (country=? OR country IS NULL)"; args.append(country)
        for r in c.execute(q, args):
            if not d or not r["domain"]:   # abweichende Domains = verschiedene Firmen gleichen Namens
                return r["company_id"], "name+country"
    return None, None

def upsert_company(c, name, website=None, industry=None, employees=None, location=None, country=None):
    cid, why = find_company(c, name, website, country)
    if cid: return cid, False, why
    cur = c.execute("INSERT INTO companies(name,name_norm,domain,website,industry,employees,location,country,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (name, norm_name(name), norm_domain(website) or None, website, industry, employees, location, country, store.now()))
    return cur.lastrowid, True, None

def lead_exists(c, business, company_id):
    r = c.execute("SELECT lead_id FROM leads WHERE business=? AND company_id=?", (business, company_id)).fetchone()
    return r["lead_id"] if r else None

def is_suppressed(c, email):
    e = norm_email(email)
    if not e: return None
    if c.execute("SELECT 1 FROM suppression WHERE kind='email' AND value=?", (e,)).fetchone(): return "email"
    dom = e.split("@")[-1]
    if c.execute("SELECT 1 FROM suppression WHERE kind='domain' AND value=?", (dom,)).fetchone(): return "domain"
    return None
