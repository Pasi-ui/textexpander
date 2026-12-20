import json, os, sqlite3, tempfile, threading, unittest, datetime
from bizdev import store, leads, dedup, gate, replies, locks, report, scoring, config

def mk():
    return store.connect(os.path.join(tempfile.mkdtemp(), "t.sqlite"))

def rec(**kw):
    base = dict(business="seamlessbio", company="Testbiotech GmbH", website="https://www.testbiotech.example", country="DE",
                source_urls=["https://example.org/quelle"], product="Fetal Bovine Serum", problem="Single-Source-Abhaengigkeit",
                buying_signal="Stellenanzeige Zellkultur", sales_approach="Second-Source", signals=["job_posting_cell_culture", "second_source_potential", "publication_matching_product", "sme_short_decision_path"],
                subject="Second Source FBS", body="Hallo\nSIG-BIO", contact_email="a@testbiotech.example", email_source_url="https://testbiotech.example/kontakt",
                send_permission="Einwilligung vom 2026-01-01", send_permission_source="https://example.org/consent")
    base.update(kw); return base

SND = {b: {"configured": True, "from_email": f"{b}@x.example", "signature": {"seamlessbio":"SIG-BIO","seamlessrep":"SIG-REP","seamlesspage":"SIG-PAG","onlybar":"SIG-BAR"}[b], "credentials_env": "X",
           "forbidden_brand_mentions": [x for x in ("SeamlessBio", "SeamlessRep", "SeamlessPage", "OnlyBar") if x.lower() != b]} for b in ("seamlessbio", "seamlessrep", "seamlesspage", "onlybar")}

class T(unittest.TestCase):
    def setUp(self):
        self.c = mk(); self._s = config.senders; config.senders = lambda: SND
    def tearDown(self): config.senders = self._s

    def test_no_invention_requires_sources(self):
        self.assertEqual(leads.ingest(self.c, rec(source_urls=[]))["status"], "rejected")
        self.assertEqual(leads.ingest(self.c, rec(product=None))["status"], "rejected")
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM leads").fetchone()[0], 0)

    def test_email_without_source_dropped(self):
        r = leads.ingest(self.c, rec(email_source_url=None)); self.assertEqual(r["status"], "created")
        self.assertIsNone(self.c.execute("SELECT contact_email FROM leads").fetchone()[0])

    def test_dedup_same_pipeline_and_variants(self):
        self.assertEqual(leads.ingest(self.c, rec())["status"], "created")
        self.assertEqual(leads.ingest(self.c, rec(company="TESTBIOTECH", website="http://testbiotech.example/x"))["status"], "duplicate_same_pipeline")
        self.assertEqual(leads.ingest(self.c, rec(company="Testbiotech AG", website=None))["status"], "duplicate_same_pipeline")  # Name+Land
        self.assertEqual(report.business_stats(self.c, "seamlessbio")["ausgeschlossene_dubletten"], 2)

    def test_multi_business_one_company(self):
        leads.ingest(self.c, rec())
        r = leads.ingest(self.c, rec(business="seamlesspage", product="SEO/GEO", signals=["verified_weak_mobile"], problem_urls=["https://testbiotech.example/"]))
        self.assertTrue(r["multi_business_company"])
        self.assertEqual(self.c.execute("SELECT COUNT(*) FROM companies").fetchone()[0], 1)

    def test_seamlesspage_needs_verified_urls(self):
        self.assertEqual(leads.ingest(self.c, rec(business="seamlesspage", signals=["verified_weak_mobile"]))["status"], "rejected")

    def test_gate_blocks_without_permission(self):
        r = leads.ingest(self.c, rec(send_permission=None)); self.assertEqual(r["stage"], "qualified")
        v = gate.check_lead(self.c, r["lead_id"]); self.assertTrue(any("Versandberechtigung" in x for x in v))

    def test_gate_passes_and_dry_run_sends_nothing(self):
        r = leads.ingest(self.c, rec(country="DE")); self.assertEqual(gate.check_lead(self.c, r["lead_id"]), [])
        out = tempfile.mkdtemp(); res = gate.process(self.c, outbox=out, live=True)  # live ohne BIZDEV_ALLOW_LIVE => Trockenlauf
        self.assertEqual((res["sent"], res["dry_run_written"]), (0, 1)); self.assertEqual(self.c.execute("SELECT COUNT(*) FROM messages WHERE mode='live'").fetchone()[0], 0)

    def test_swiss_entities(self):
        r = leads.ingest(self.c, rec(country="CH")); self.assertTrue(any("Schweizer" in x for x in gate.check_lead(self.c, r["lead_id"])))
        r2 = leads.ingest(self.c, rec(company="Andere AG", website="https://andere.example", country="CH", body="Hi Seamless Bio GmbH\nSIG-BIO", contact_email="b@andere.example"))
        self.assertEqual(gate.check_lead(self.c, r2["lead_id"]), [])
        r3 = leads.ingest(self.c, rec(company="Dritte AG", website="https://dritte.example", country="DE", body="Hi Seamless Bio GmbH\nSIG-BIO", contact_email="c@dritte.example"))
        self.assertTrue(any("Nicht-CH" in x for x in gate.check_lead(self.c, r3["lead_id"])))

    def test_brand_mixing_and_onlybar_rules(self):
        r = leads.ingest(self.c, rec(body="Hallo SeamlessRep\nSIG-BIO")); self.assertTrue(any("Markenvermischung" in x for x in gate.check_lead(self.c, r["lead_id"])))
        ob = dict(business="onlybar", company="Meier Logistik", website="https://meier.example", country="DE", product="Proteinriegel", problem="BGM-Programm", sales_approach="Pausenraum",
                  signals=["employees_50_500", "employee_benefits_page", "bgm_program", "region_passau_niederbayern"], contact_email="hr@meier.example", email_source_url="https://meier.example/kontakt",
                  send_permission="x", send_permission_source="https://meier.example/consent", subject="s")
        a = leads.ingest(self.c, dict(source_urls=["https://meier.example/karriere"], body="Riegel 1,35 € \nSIG-BAR", **ob)); self.assertEqual(gate.check_lead(self.c, a["lead_id"]), [])
        ob.update(company="Huber Bau", website="https://huber.example", contact_email="x@huber.example")
        b = leads.ingest(self.c, dict(source_urls=["https://huber.example/a"], body="Jerky nur 4,99 € \nSIG-BAR", **ob)); self.assertTrue(any("Preise" in x for x in gate.check_lead(self.c, b["lead_id"])))
        ob.update(company="Gruber Bau", website="https://gruber.example", contact_email="x@gruber.example")
        d = leads.ingest(self.c, dict(source_urls=["https://gruber.example/a"], body="Hilft beim Abnehmen \nSIG-BAR", **ob)); self.assertTrue(any("Gesundheits" in x for x in gate.check_lead(self.c, d["lead_id"])))

    def test_cross_business_contact_lock(self):
        a = leads.ingest(self.c, rec())["lead_id"]
        b = leads.ingest(self.c, rec(business="seamlessrep", product="Bioreaktor-Vertrieb", signals=["no_dach_sales_org", "seeking_distributors", "intl_sales_job_posting", "international_expansion"], body="Hi\nSIG-REP"))["lead_id"]
        cid = self.c.execute("SELECT company_id FROM leads WHERE lead_id=?", (a,)).fetchone()[0]
        until = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=30)).isoformat(timespec="seconds")
        self.c.execute("INSERT INTO contact_owner VALUES(?,?,?,?)", (cid, "seamlessbio", store.now(), until))
        self.assertTrue(any("kontaktiert" in x for x in gate.check_lead(self.c, b)))
        self.assertEqual(gate.check_lead(self.c, a), [])

    def test_replies_stop_sequences_and_suppress(self):
        for txt, cls in [("Bitte melden Sie uns ab", "unsubscribe"), ("Kein Interesse, danke", "rejection"), ("Mailer-Daemon: Undeliverable", "bounce"),
                         ("Automatische Antwort: Abwesenheit", "auto_reply"), ("Können Sie uns ein Angebot schicken?", "quote_request"), ("Wir würden gern einen Termin vereinbaren", "meeting"),
                         ("Wir bestellen 200 Riegel", "order"), ("Das klingt gut", "positive"), ("Wer sind Sie?", "neutral")]:
            self.assertEqual(replies.classify(txt), cls, txt)
        lid = leads.ingest(self.c, rec())["lead_id"]
        self.assertEqual(replies.apply_reply(self.c, lid, "Bitte aus Verteiler austragen, keine E-Mails mehr"), "unsubscribe")
        self.assertEqual(dedup.is_suppressed(self.c, "a@testbiotech.example"), "email")
        self.assertTrue(gate.check_lead(self.c, lid))

    def test_auto_reply_does_not_stop(self):
        lid = leads.ingest(self.c, rec())["lead_id"]; replies.apply_reply(self.c, lid, "Out of office until Monday")
        self.assertEqual(self.c.execute("SELECT reply_status FROM leads").fetchone()[0], "none")

    def test_job_lock_and_queue_dependencies(self):
        with locks.job_lock(self.c, "x"):
            c2 = store.connect(config.db_path.__call__() if False else self.c.execute("PRAGMA database_list").fetchone()[2])
            with self.assertRaises(locks.LockBusy):
                with locks.job_lock(c2, "x"): pass
        with locks.job_lock(self.c, "x"): pass  # wieder frei
        a = locks.enqueue(self.c, "a"); b = locks.enqueue(self.c, "b", depends_on=a)
        j = locks.claim_next(self.c); self.assertEqual(j["id"], a); self.assertIsNone(locks.claim_next(self.c))  # b wartet auf a
        locks.finish(self.c, a); self.assertEqual(locks.claim_next(self.c)["id"], b)

    def test_concurrent_ingest_no_duplicates(self):
        path = self.c.execute("PRAGMA database_list").fetchone()[2]; errs = []
        def w():
            try:
                c = store.connect(path)
                for _ in range(5):
                    try:
                        with locks.job_lock(c, "crm-write", ttl_s=30): leads.ingest(c, rec())
                    except locks.LockBusy: pass
            except Exception as e: errs.append(e)
        ts = [threading.Thread(target=w) for _ in range(4)]; [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errs, []); self.assertEqual(self.c.execute("SELECT COUNT(*) FROM leads").fetchone()[0], 1)

    def test_score_and_report_no_invented_numbers(self):
        s, unk = scoring.score("seamlessbio", ["job_posting_cell_culture", "bogus"]); self.assertEqual((s, unk), (15, ["bogus"]))
        leads.ingest(self.c, rec()); txt = report.render(self.c)
        self.assertIn("Umsatz: n/a", txt); self.assertIn("antwortquote: n/a", txt)

if __name__ == "__main__": unittest.main()
