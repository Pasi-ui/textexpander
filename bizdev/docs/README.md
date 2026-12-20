# Multi-Agent Business Development (SeamlessBio · SeamlessRep · SeamlessPage · OnlyBar)

Stand: 2026-12-20. Reine Python-3-Standardbibliothek (SQLite), keine Abhaengigkeiten. Die Tauri-App im Repo-Root (Textexpander) wurde nicht veraendert.

## Befund der Bestandsanalyse
Das Repository `pasi-ui/textexpander` ist eine Tauri/React-Textexpander-App. Es enthielt **keine** Vertriebsautomatisierung, CRM-Datenbank, Kontakte, Versandhistorie, E-Mail-Vorlagen oder Signaturen. Es gab daher nichts zu uebernehmen oder zu migrieren; die Vorlage OnlyBar stammt aus dem Auftrag (`config/templates_onlybar.json`). Falls die Bestandsautomatisierung an anderer Stelle liegt (anderes Repo/Tool), muss sie separat importiert werden (siehe BLOCKERS).

## Aufbau
| Teil | Pfad |
|---|---|
| 8 Subagenten | `.claude/agents/*.md` |
| CRM-Schema (SQLite, getrennte Pipelines je `business`, ein Unternehmen = eine `companies`-Zeile) | `bizdev/store.py` |
| Aufnahme + Validierung (Beleg-Pflicht, keine erfundenen Daten) | `bizdev/leads.py` |
| Dublettenpruefung (Domain, normalisierter Name+Land, Sperrliste) | `bizdev/dedup.py` |
| Scoring (Signalgewichte in `config/businesses.json`) | `bizdev/scoring.py` |
| Versand-Gate (alle Compliance-/Marken-/Preisregeln, Trockenlauf Standard) | `bizdev/gate.py` |
| Antwortklassifikation, Sequenzstopp, Follow-ups | `bizdev/replies.py` |
| Prozesssperren + Queue mit Abhaengigkeiten | `bizdev/locks.py` |
| Wochenreport | `bizdev/report.py` |
| CLI | `python3 -m bizdev <cmd>` (im Ordner `bizdev/`) |
| Zeitplan (Europe/Berlin) | `config/schedule.json` |

Cross-Business-Schutz: `contact_owner` ordnet ein Unternehmen fuer `cross_business_cooldown_days` (90) genau einem Geschaeftsbereich zu; das Gate blockiert andere Bereiche.

## Betrieb
```
cd bizdev
python3 -m bizdev init            # DB data/crm.sqlite (nicht versioniert)
python3 -m bizdev plan-week       # Queue: OnlyBar -> Bio -> Rep -> Page (abhaengig)
python3 -m bizdev ingest leads.json
python3 -m bizdev outreach        # Trockenlauf; --live nur mit BIZDEV_ALLOW_LIVE=1 + Absender-Konfiguration
python3 -m bizdev reply <lead_id> "<Antworttext>"
python3 -m bizdev report --out data/reports/<woche>.md
python3 -m unittest discover -s tests
```

## Tests (tatsaechlich ausgefuehrt)
`python3 -m unittest discover -s tests` → 15 Tests OK: Beleg-Pflicht, verworfene E-Mails ohne Quelle, Dubletten (Domain/Name), Mehrfachchancen je Firma, SeamlessPage-URL-Pflicht, Gate ohne Versandberechtigung, Trockenlauf sendet nichts, Schweizer/Nicht-Schweizer Entitaeten, Markenvermischung, OnlyBar-Preis-/Gesundheitsregeln, Cross-Business-Sperre, Antwortklassifikation + Sperrliste, Auto-Reply stoppt nicht, Prozesssperre + Queue-Abhaengigkeit, parallele Schreiber ohne Doppelleads, Report ohne erfundene Zahlen. Zusaetzlich CLI-Smoke-Test (init, plan-week, worker, ingest, status, outreach, report) mit Testdaten in einer Wegwerf-DB. Es wurde **keine** E-Mail versendet.
Der echte SMTP-Versandpfad (`gate._send_live`) ist **nicht getestet**.

## Wichtige Grenzen
- Die Recherche selbst (Web, Publikationen, Websites) fuehren die Research-Agenten aus; dieses Repo liefert nur Regeln, CRM und Gate. **Es wurden keine echten Leads recherchiert** (siehe BLOCKERS). Die Zielmengen (450) sind nicht erreicht.
- Der Lead-Score wird nur aus belegten Signalen berechnet; ein Lead unter 60 Punkten bleibt `researched`. Gewichte sind Startwerte und sollten mit realen Ergebnissen kalibriert werden.
- Rechtlicher Hinweis: Werbe-E-Mails an Unternehmen brauchen in Deutschland grundsaetzlich vorherige Einwilligung bzw. eine belegbare mutmassliche Einwilligung (§ 7 UWG); das Gate verlangt deshalb ein dokumentiertes `send_permission` + Quelle und ersetzt keine Rechtsberatung.
