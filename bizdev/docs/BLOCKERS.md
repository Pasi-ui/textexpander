# Blocker / offene Punkte (Stand 2026-12-20)

1. **Keine Bestandsautomatisierung im Repo** – kein CRM, keine Kontakte, Versandhistorie, Vorlagen, Signaturen. Bitte Export/Fundort nennen, dann Import-Skript.
2. **Absenderidentitaeten fehlen** – `config/senders.json` (from_email, Signatur je Marke). Zugangsdaten als Umgebungsvariablen `SMTP_<MARKE>` (JSON mit host/port/user/password). Ohne diese blockiert das Gate jeden Versand.
3. **Versandberechtigung** – keine Einwilligungs-/Opt-in-Quelle bekannt. Ohne dokumentierte Berechtigung kein automatisierter Versand (bewusst).
4. **Netzwerk der Sandbox** – nur ausgewaehlte Hosts erreichbar. `seamlesspage.de` nach Freigabe erreichbar (Titel: "Biotech Webdesign, Hosting & KI-Sichtbarkeit | SeamlessPage") = verifiziert. `seamlessrep.com` antwortet mit Weiterleitung auf `seamlessrep.de`; dieser Host ist gesperrt, die tatsaechliche SeamlessRep-Domain ist damit **nicht verifiziert** (`website_verified: false`; Domain in `businesses.json` ggf. auf .de korrigieren). Recherche auf beliebigen Unternehmensseiten ist ebenfalls nicht moeglich.
5. **Recherchequellen** – Web-Recherche-Tool/Apollo/Crunchbase usw.: Apollo-Tools sind sichtbar, wurden nicht genutzt (verbrauchen Credits; Budget/Freigabe fehlt). Mehrere MCP-Server (Crunchbase, Clay, HubSpot …) sind nicht verbunden.
6. **Persistenz** – Die Cloud-Sandbox ist ephemer, `data/crm.sqlite` ist absichtlich nicht versioniert (personenbezogene Daten). Der Dauerbetrieb braucht einen persistenten Host (VM/Server mit cron) oder ein verschluesseltes Volume.
7. **Scheduler** – `config/schedule.json` beschreibt den Zeitplan; es wurde **kein** aktiver Scheduler eingerichtet (ohne persistente DB und freigegebene Recherchetools wuerden geplante Laeufe ins Leere laufen).
8. **SeamlessRep-Mandantenliste** (Konfliktpruefung ausser CelluPro) liegt nicht vor.
9. **Produktdaten SeamlessBio** – bestaetigtes Portfolio soll vom Research-Agenten auf seamlessbio.de gegengeprueft werden (Site erreichbar, bisher nicht ausgewertet).
