# Übergabe: Verksted unter Windows weiterführen

Hier beginnt der Maintainer (oder eine Claude-Code-Sitzung auf seiner Windows-Maschine). Das
Paket wurde auf Linux gebaut und getestet, gepinnt auf Hermes **`v0.23.6`** (`a6d60eda`) – den
Stand, der seit dem 2026-12-07 nativ auf der Windows-Maschine läuft. **Nichts davon ist unter
Windows oder im echten Hermes Desktop gelaufen.** Aufgabe hier: das Paket im echten Desktop
und seinem Backend fahren, festhalten, was passiert, und das Ergebnis in Karten gießen.

Die Schritt-für-Schritt-Anleitung für den Testlauf steht in
[`windows-acceptance.md`](windows-acceptance.md). Dieses Dokument sagt, wo alles steht, welche
Regeln unter Windows beißen und in welcher Reihenfolge gearbeitet wird.

## 1 Stand

- **Paket:** `verksted/` (Agent-Teil, Plugin-API, Desktop-Teil, mitgelieferter Hermes-Skill),
  Version `0.1.0`, unveröffentlicht. `Changes` hat einen ungestempelten Abschnitt `{{$NEXT}}`.
- **Repository:** https://github.com/Getty/hermes-verksted (öffentlich), Branch `main`; das
  karr-Board liegt ebenfalls dort (`refs/karr/*`).
- **Auf Linux geprüft** (Wegwerf-Homes unter `.dev/`, Hermes `v0.23.6` = `a6d60eda`):
  - `make test`: 290 pytest (inkl. Vertragstest gegen das gepinnte Hermes) und 95 node-Tests,
    0 übersprungen.
  - `make test-e2e`: 48 passed, 0 übersprungen (10–14 min je nach Last). Echtes Hermes-Backend am Pin, Node-Stand-in für den
    Desktop-Renderer, geskriptetes Modell.
  - `make doctor` OK.
- **Board** (`karr list --compact`):
  - k1 – Desktop- und Backend-Build unter Windows festhalten; wartet auf den Install-Stempel
    und die Konsolenprüfungen (§3 unten).
  - k4 – Abnahme von Schritt 1; **blockiert, bis der Maintainer A–F unter Windows gefahren hat**.
  - k2, k3, k5–k17 sind auf Linux erledigt (Toolset-Prüfung, Prototyp, Konfiguration und
    Profile, Windows-Pfadregeln, Skill, Stopp/Nachsenden/verlorene Bestätigungen,
    Ergebnisausgaben, Paket, e2e, Neu-Pin auf v0.23.6 (k12), e2e an v0.23.6 (k13),
    Rückfrage-Zeitgrenze (k14), Claude-Code-Toolset (k15), Toolset-Prüfung neu (k16),
    `unknown`-Sperre und Freigabe-Chip (k17), `unknown`-Läufe bleiben auf der Verksted-Seite
    (k18)).
  - k19 – gelegentlich `database is locked` im Store unter Last (einmal in e2e gesehen); offen.

Was die Linux-Tests sind und was nicht: Das Backend ist das echte gepinnte Hermes-Gateway; der
Desktop-Renderer ist ein Node-Nachbau des kanonischen Desktop-Clients (`tests/e2e/shim/`); das
Modell ist geskriptet. Laufwerksbuchstaben, Junctions, die gebaute Electron-App,
Konsolenfenster und das Entladen eines Fensters deckt Linux nicht ab.

## 2 Die Maschine, wie sie ist (k1-Notizen, 2026-12-07)

- **Backend:** Hermes `v0.23.6` (`a6d60eda`), **nativ unter Windows**, Installationsart `git`
  (ein Hermes-Checkout), Python 3.14. Die WSL-Distros sind gestoppt und nicht als Gateway
  registriert.
- **Desktop:** lokal gebaut aus demselben Checkout, kein MSIX:
  `<Hermes-Checkout>\apps\desktop\release\win-unpacked\Hermes.exe`. Install-Stempel:
  `…\win-unpacked\resources\install-stamp.json` (für k1 noch zu lesen).
- **Echtes Home:** `HERMES_HOME` ist **benutzerweit** auf `<echtes HERMES_HOME>` gesetzt
  (nicht `%LOCALAPPDATA%\hermes`). Der Hermes-Checkout (`<Hermes-Checkout>`) liegt darin als
  `hermes-agent\`. Desktop-Benutzerdaten: `%APPDATA%\Hermes`. Die konkreten Pfade dieser
  Maschine stehen auf Karte k1, nicht im Repository.
- **Wegwerf-Ort für den Test:** `D:\verksted-k4\` mit `home\` (Wegwerf-Home), `desktop\`
  (Desktop-Benutzerdaten), `install-state\` (für `HERMES_INSTALL_STATE_DIR`), `src\` (Klon
  dieses Repositorys: Quelle des Pakets und des Test-Plugins `e2eprobe`) und `pkg\`. Ein dort
  liegendes `pkg\verksted-0.1.0.zip` stammt von vor `05ebd01` und **darf nicht benutzt werden**
  (falscher `requires_hermes`, alter Interrupt-Import) – das Paket wird neu gebaut
  (`windows-acceptance.md` §0).
- **Sicherung** des echten Homes vom Update am 2026-12-07: Ort auf Karte k1.

## 3 Regeln, die unter Windows beißen

- **Das echte Home und das echte Desktop-Profil bleiben unberührt**, außer der Maintainer gibt
  es ausdrücklich frei. Jeder Lauf nutzt `HERMES_HOME=D:\verksted-k4\home` und
  `HERMES_DESKTOP_USER_DATA_DIR=D:\verksted-k4\desktop`.
- **Der Desktop erbt die Variablen nur, wenn er aus derselben PowerShell gestartet wird**, in
  der sie gesetzt wurden. Ein Start über Startmenü, Taskleiste, Explorer oder Tray nimmt das
  echte Home. Vor dem Test den echten Desktop ganz beenden, auch im Tray.
- **`$env:HERMES_HOME = ''` isoliert nicht**: ein leerer Wert fällt auf die benutzerweite
  Variable, also das echte Home, zurück. Immer den Wegwerf-Pfad setzen.
- **Der Desktop findet im Wegwerf-Home kein Backend von selbst.** Er sucht unter
  `HERMES_HOME\hermes-agent` und `HERMES_HOME\bin`, zeigt sonst die Einrichtungskarte („Hermes
  Desktop einrichten“) statt des Onboardings, und „Hermes lokal installieren“ legte ein zweites
  Hermes ins Wegwerf-Home. Deshalb setzt `windows-acceptance.md` §0.3 drei Variablen:
  `HERMES_DESKTOP_HERMES_ROOT` (Checkout), `HERMES_DESKTOP_PYTHON` (Python der fertigen
  Abhängigkeitsumgebung der echten Installation) und `HERMES_INSTALL_STATE_DIR` (sonst baut
  Hermes für das Wegwerf-Home eine eigene Umgebung, auf Linux etwa 500 MB und 70 s). Erscheint
  die Einrichtungskarte trotzdem: nichts anklicken, Desktop beenden. Weicht die Backend-Version
  unter Settings → About von `v0.23.6` ab: stoppen.
- In diesem Desktop nie Aktualisieren, Reparieren oder Installieren klicken; während des Tests
  kein `hermes update` und kein `hermes pm repair` an der echten Installation – ihre Umgebung
  trägt den Test.
- In der Test-Shell ist `hermes` die Funktion aus §0.3. `<echtes HERMES_HOME>\bin\hermes.exe`
  scheitert dort, solange `HERMES_INSTALL_STATE_DIR` gesetzt ist; in einer anderen Shell trifft
  ein nacktes `hermes …` das echte Home.
- Nie `hermes plugins enable` oder `hermes plugins install` gegen das Wegwerf-Home: das löst
  die ganze Abhängigkeitsumgebung neu auf. `plugins.enabled` in `config.yaml` setzen.
- Das Paket kopieren bzw. entpacken, nie verlinken: Hermes lehnt Symlinks und Junctions in
  Plugin-Ordnern ab.
- Beim Aktualisieren `<HERMES_HOME>\desktop-plugins\verksted\` vor dem Rescan löschen: der
  Desktop erneuert seine Kopie nur, wenn die Quelle neuer aussieht.
- **Versionsrisiko der git-Installation:** Ohne Install-Stempel liest das Backend seine
  Version live aus git, mit 3 s Zeitgrenze (`hermes_cli/version_info.py:75`). Ist git zu
  langsam, meldet Hermes eine ältere Version und überspringt Verksted wegen
  `requires_hermes: ">=0.23.6"`; einzige Spur ist eine WARNING
  `Plugin 'verksted' skipped: requires hermes …` in `<HERMES_HOME>\logs\errors.log`
  (`hermes-interfaces.md` §8). Abhilfe, die in den echten Checkout schreibt und deshalb nur
  der Maintainer selbst macht: `git commit-graph write --reachable` im Hermes-Checkout.
- **WSL ist in v1 nicht unterstützt** (C3, Entwurf §6): nur ein natives Backend. Szenario K
  wird als „nicht unterstützt, nicht gefahren“ geführt.
- Kein Push, Tag, Release, kein öffentliches Issue und kein PR ohne Freigabe. Das karr-Board
  ist davon ausgenommen.

## 4 Reihenfolge

Nach Entscheidung A1 (b): zuerst A–F als Gate, G–S in einer zweiten Sitzung.

1. **Repository holen bzw. aktualisieren und Paket bauen** – `windows-acceptance.md` §0.1.
2. **Wegwerf-Instanz einrichten** – §0.2 bis §0.8: Variablen (darunter die drei
   Backend-Variablen) und ihre Vorprüfung, Entpacken, `config.yaml`, Desktop aus derselben
   Shell, Zugangsdaten per Desktop-Onboarding (A3 a), Prüfung unter Settings → About,
   Desktop-Teil einschalten, Testordner. Stoppt eine Prüfung, wird nicht weitergetestet.
3. **Build festhalten (k1, kurz)** – Install-Stempel und `hermes --version` (§0.9). Die
   Konsolenprüfungen aus `hermes-interfaces.md` „Windows check“ §4–§5 sind nur nötig, wenn
   schon Szenario A scheitert: sie zeigen dann, welcher Aufruf fehlt.
4. **Gate: Szenarien A, B, C, D, F** (E nur, wenn reproduzierbar). Bestehen sie, geht k4 an den
   Release-Manager.
5. **Zweite Sitzung: G–S** (Pfade, Stopp, Nachsenden, Backend-Abbruch, Rückfragen ohne Viewer,
   Ergebnisausgaben, schlankes Profil, Update). K entfällt (WSL nicht unterstützt).
6. **Je Szenario berichten:** „gefahren auf Windows-Build `<commit>`: bestanden / gescheitert /
   nicht gefahren“ – im Ergebnisteil von `windows-acceptance.md` und als Notiz auf der Karte.
   Ein Fehlschlag wird eine neue Karte mit den genauen Schritten, der DevTools-Konsole und dem
   `status` des Laufs.

Für eine Claude-Code-Sitzung auf der Windows-Maschine: `skilletor` und `karr` installieren,
im Checkout `karr sync --pull` (ein normaler Clone holt `refs/karr/*` nicht) und
`skilletor sync` (installiert die Hausregeln `.claude/rules/.local.*.md` und die Skills
`hermes-plugin-engineering`, `hermes-agent-docs`, die git- und die karr-Skills; sie sind
git-ignoriert). Bis die Regeln geladen sind, nichts veröffentlichen. Nur `verksted-*`-Agenten
starten; schlägt ein Start fehl, weil ein Skill fehlt, lief `skilletor sync` nicht – das
beheben, keinen eingebauten Agenten nehmen.

## 5 Arbeitsentscheidungen, die auf den Maintainer warten

Die orchestrierenden Agenten haben diese getroffen, damit das Board ohne Rückfragen
abgearbeitet werden konnte. Es sind Arbeitsentscheidungen, festgehalten auf den Karten und in
den Docs, keine Entscheidungen des Maintainers; jede ist umkehrbar. Die vom 2026-12-08 hat die
Hub-Sitzung aus den Empfehlungen des Befunds übernommen, damit der Windows-Test morgen läuft.

| Wo | Entscheidung | Beleg |
|---|---|---|
| Toolsets | D1 (a): unter einer Obergrenze ist eine explizite Liste Pflicht; ohne Liste und Obergrenze werden keine `toolsets` gesendet, die effektive Auswahl wird beim Start festgehalten | `toolset-check.md` §10, k2, k5 |
| Toolsets | M2: das eigene Toolset `verksted` wird in einem Kind toleriert; aus einem Verksted-Kind startet kein Lauf (Tiefe 1) | `toolset-check.md` §10 |
| Toolsets | M3: jede nicht leere Liste bekommt `no_mcp`; MCP nur im Default-Fall oder über ein schlankes Profil | `toolset-check.md` §10 |
| Toolsets (8. Dez.) | B4 (b): Prüfung bei v0.23.6 neu gemessen; Listen sind strikt, die Prüfung bleibt als Schutz (Hermes ergänzt noch `context_engine`, `x_search`); `[]` geht als `[]` hinaus | `toolset-check.md`, Entwurf §3, k16 |
| Toolsets (8. Dez.) | D1 (a, hccs): `claude_code_sessions` erhält ein Kind nur, wenn `.verksted.yaml` es nennt; ohne Liste wird ein solcher Start abgelehnt | Entwurf §3, k15; hccs-Board k22 (Toolset-Name) |
| Gateway | C2: Läufe nur über eine kanonische Route, deren `runtime.describe` `durable-admission-v1` nennt | `toolset-check.md` §10, `hermes-interfaces.md` |
| Gateway (8. Dez.) | C5 (a): `gui` ist fester Teil des Entwurfs als Quelle der Kinder (nur `gui` hält Rückfragen und Freigaben interaktiv); Kinder werden an der Session-ID erkannt, nicht an `source` | Entwurf §4 |
| Backend (8. Dez.) | C3 (a): v1 nur natives Windows-Backend, WSL nicht unterstützt (Szenario K entfällt) | Entwurf §6, README |
| Paket | die Paketwurzel ist der Unterordner `verksted/`, nicht die Repo-Wurzel | k3 |
| Sessions | nie einen Session-Titel senden (ein Titel löst vor `request_id` auf eine vorhandene Session auf) | k3, `toolset-check.md` §11 |
| Start | P1: eine verlorene Submit-Antwort in einer nicht frischen Session ohne Offenes wiederholt den identischen Submit | k8 |
| Zustände | P2: neuer Endzustand `cancelled` für Läufe, die Hermes nie gesehen hat; sonst „gestoppt“ nur mit Hermes' Bestätigung | k8 |
| Zustände (8. Dez.) | C2 (a): ein `unknown`-Lauf hält die Ordnersperre, bis der Nutzer ihn auf der Verksted-Seite „Als geklärt markieren“ klickt; Store-Schema 3 | Entwurf §4/§5, k17 |
| Store | P3/k14/k17: Schema 3 mit Zug-Zähler, Zug-Archiv, `send_waiting`, beobachteten Prompts und `resolved_at`; `send` nur auf einem fertigen Lauf | k8, k14, k17 |
| Rückfragen (8. Dez.) | B1 (c)+(b): Hooks `on_session_prompt`/`_settled` beobachten Rückfragen und Freigaben; `wait` kehrt sofort zurück, der Hauptagent meldet sofort; abgelaufen = „Frage abgelaufen“, Antwort per Nachricht in die Kindsession; `agent.clarify_timeout` bleibt unberührt | Entwurf §5, Skill, k14 |
| Rückfragen | P5: ohne angehängtes Desktop-Fenster stellt Hermes eine Rückfrage nicht (sie endet `unanswered`); eine Freigabe ohne Antwort wird nach `approvals.timeout` abgelehnt (`blocked`) | k8 |
| Freigaben (8. Dez.) | C4 (a): Freigaben der Arten `access`/`network` zeigen Pfad bzw. Host statt eines leeren Befehls | Entwurf §5, k17 |
| Ergebnis | P4 Option B: das Ergebnis hält die gekürzte Schlussantwort, eine begrenzte Zusammenfassung und geprüfte Ausgabeverweise | k10, Vorschlag für Entwurf §4 |
| Ergebnis | P6–P9: Ausgaben werden gegen die Arbeitsbereichswurzel geprüft (Plugin-API bei `finished`); Verksted hängt die Bitte um einen Ergebnisblock an den Auftrag; die Prüfung belegt Existenz und Lage, nicht Urheberschaft | k10 |
| Release | `requires_hermes: ">=0.23.6"` (k12; B2 a), ohne Obergrenze | k9, k12 |
| Desktop | die letzte Desktop-Abfrage steht in der `meta`-Tabelle; `status` meldet `desktop_last_poll_s`, bis 60 s gilt sie als aktuell; deswegen startet nichts | k9 |
| Desktop | ohne `profileRoutes`, `requestProfile`, `retainProfile` oder `openSession` startet der Desktop-Teil nichts und zeigt „Hermes Desktop zu alt für Verksted“; ein 404 der Plugin-API zeigt „Agent-Teil nicht aktiviert“ | k9 |
| Skill | die Skill-Beschreibung ist auf Hermes' 60-Zeichen-Zeile gekürzt | k9 |
| Build | `make package` baut nur aus einem sauberen, committeten `verksted/`; `make install` schreibt außerhalb `.dev/` nur mit `I_MEAN_IT=1` | k9 |
| Abnahme (8. Dez.) | A1 (b): A–F als Gate, G–S danach; A3 (a): Zugangsdaten per Desktop-Onboarding im Wegwerf-Home; A4 (a): k4 blockiert bis zum Windows-Lauf | `windows-acceptance.md`, Board |

## 6 Offene Punkte, die nur Windows beantwortet

- Ehrt der lokal gebaute Desktop `HERMES_HOME` / `HERMES_DESKTOP_USER_DATA_DIR`, wenn er aus
  der Shell gestartet wird? (Settings → About zeigt das Home.)
- Startet er mit den drei Backend-Variablen aus §0.3 das Backend der echten Installation ohne
  eigene Abhängigkeitsumgebung im Wegwerf-Home? (Auf Linux nachgestellt, nicht mit der
  gebauten App.)
- Nimmt der Installationsdialog `file:///D:/…#verksted` an? (nur im Quelltext gelesen)
- Erreicht `host.requestProfile` den kanonischen Eigentümer und liefert `enabled_toolsets`,
  `lazy` und `desktop_protocol` (`toolset-check.md`)?
- Führt das Schließen eines Desktop-Fensters das `dispose` des Plugins aus (Claims sofort
  zurück), oder wartet eine Übernahme die 180-s-Lease ab?
- Pfade: Groß/Klein des Laufwerksbuchstabens, Leerzeichen und Umlaute, Junctions, `\\?\`,
  lange Pfade (G–J).
- Öffnet irgendein Schritt ein Konsolenfenster?
- Reicht die Zeit, um eine Rückfrage innerhalb der 90 s von Hermes zu beantworten, wenn der
  Elternagent sie sofort meldet (Szenario B)?
