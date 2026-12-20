import argparse, json, os, sys
from . import config, store, leads, gate, replies, report, locks, dedup

def main(argv=None):
    p = argparse.ArgumentParser(prog="bizdev"); sp = p.add_subparsers(dest="cmd", required=True)
    sp.add_parser("init"); sp.add_parser("plan-week"); sp.add_parser("daily")
    a = sp.add_parser("ingest"); a.add_argument("file", help="JSON-Datei (Liste von Leads) oder -")
    a = sp.add_parser("outreach"); a.add_argument("--business"); a.add_argument("--live", action="store_true")
    a = sp.add_parser("reply"); a.add_argument("lead_id"); a.add_argument("text")
    a = sp.add_parser("report"); a.add_argument("--week"); a.add_argument("--out")
    a = sp.add_parser("suppress"); a.add_argument("kind", choices=["email", "domain"]); a.add_argument("value"); a.add_argument("--reason", default="manual")
    a = sp.add_parser("cost"); a.add_argument("business"); a.add_argument("amount", type=float); a.add_argument("--note", default="")
    a = sp.add_parser("worker")
    a = sp.add_parser("status")
    args = p.parse_args(argv); c = store.connect()
    cfg = config.businesses()
    if args.cmd == "init": print("DB bereit:", config.db_path())
    elif args.cmd == "plan-week":
        with locks.job_lock(c, "plan-week"):
            wk = store.iso_week(); plan = locks.enqueue(c, "plan-week", json.dumps({"week": wk}))
            c.execute("UPDATE queue SET status='done', finished_at=? WHERE id=?", (store.now(), plan))
            prev = plan
            for biz in ["onlybar", "seamlessbio", "seamlessrep", "seamlesspage"]:  # sequentiell: jeder wartet auf den vorherigen
                prev = locks.enqueue(c, f"research:{biz}", json.dumps({"week": wk, "target": cfg["businesses"][biz]["weekly_target"]}), depends_on=prev)
            print(f"Woche {wk} geplant, Queue-Ende: Job {prev}")
    elif args.cmd == "ingest":
        recs = json.load(sys.stdin if args.file == "-" else open(args.file, encoding="utf-8"))
        with locks.job_lock(c, "crm-write"):
            res = leads.ingest_many(c, recs)
        from collections import Counter
        print(dict(Counter(r["status"] for r in res)))
        for r in res:
            if r["status"] in ("rejected", "error"): print(" -", r["status"], r.get("reason"))
    elif args.cmd == "outreach":
        with locks.job_lock(c, "outreach"):
            print(json.dumps(gate.process(c, args.business, live=args.live), ensure_ascii=False, indent=1))
    elif args.cmd == "reply":
        with locks.job_lock(c, "crm-write"): print(replies.apply_reply(c, args.lead_id, args.text))
    elif args.cmd == "daily":
        with locks.job_lock(c, "daily"):
            print("Versand (Trockenlauf, ausser --live in 'outreach'):", json.dumps(gate.process(c)["blocked_reasons"], ensure_ascii=False)[:2000])
            print("Faellige Follow-ups:", replies.due_followups(c))
    elif args.cmd == "report":
        txt = report.render(c, args.week)
        if args.out: open(args.out, "w", encoding="utf-8").write(txt)
        print(txt)
    elif args.cmd == "suppress":
        c.execute("INSERT OR IGNORE INTO suppression(kind,value,reason,created_at) VALUES(?,?,?,?)", (args.kind, args.value.lower(), args.reason, store.now()))
    elif args.cmd == "cost":
        c.execute("INSERT INTO costs(business,week,amount_eur,note,ts) VALUES(?,?,?,?,?)", (args.business, store.iso_week(), args.amount, args.note, store.now()))
    elif args.cmd == "worker":
        j = locks.claim_next(c)
        print(dict(j) if j else "Keine ausfuehrbaren Jobs (Abhaengigkeiten offen oder Queue leer)")
    elif args.cmd == "status":
        for b in cfg["businesses"]:
            print(b, {r['stage']: r['n'] for r in c.execute('SELECT stage, COUNT(*) n FROM leads WHERE business=? GROUP BY stage', (b,))})
    return 0

if __name__ == "__main__": sys.exit(main())
