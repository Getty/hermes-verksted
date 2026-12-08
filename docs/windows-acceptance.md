# Windows-Abnahme für Verksted

Handbuch für den Testlauf des Maintainers (oder einer Claude-Code-Sitzung auf der
Windows-Maschine). Die Szenarien sind die eigentliche Abnahme von Karte k4 und der
Windows-Zeilen in `docs/architecture.md` §7. **Nichts hier ist bisher unter Windows gelaufen.**

**Reihenfolge (Entscheidung A1 b):** zuerst die Einrichtung (§0) und die Szenarien **A–F als
Gate** (Schritt 1, k4; etwa 2 h). Erst wenn sie bestehen, folgen G–S in einer zweiten Sitzung.

Jedes Szenario nennt seinen Linux-Stand-in (`tests/e2e/test_verksted_e2e.py`,
`tests/e2e/test_verksted_k11_e2e.py`; echtes Hermes-Backend am Pin `v0.23.6` = `a6d60eda`,
das Desktop-Fenster ist ein Node-Nachbau). Ein grüner Stand-in sagt nichts über
Laufwerksbuchstaben, den echten Desktop-Renderer, die gebaute App oder Konsolenfenster.
Ergebnis je Szenario: „gefahren auf Windows-Build `<commit>`: bestanden / gescheitert / nicht
gefahren“.

Feste Begriffe im Desktop-Teil (aus `verksted/desktop/plugin.js`): „Rückfrage“, „Freigabe
erforderlich“, „Frage abgelaufen“, „Session öffnen“, „wird gestartet“, „läuft“, „wird
gestoppt“, „fertig“, „abgelehnt“, „unbekannt“, „Als geklärt markieren“, „wartet auf Hermes
Desktop“.

## 0 Einrichtung (einmal, ca. 45 min)

Die Maschine, wie sie ist, steht in `docs/windows-handoff.md` §2; die Regeln in §3 dort.
Kurz: Das echte Home (`<echtes HERMES_HOME>`, benutzerweit über `HERMES_HOME`) bleibt
unberührt. Getestet wird in `D:\verksted-k4\`. Zwei Platzhalter sind einzusetzen; die Werte
dieser Maschine stehen auf Karte k1:

- `<echtes HERMES_HOME>` – der Wert der benutzerweiten Variable
  (`[Environment]::GetEnvironmentVariable('HERMES_HOME', 'User')`);
- `<Hermes-Checkout>` – der Hermes-Checkout, aus dem Backend und Desktop gebaut sind,
  normalerweise `<echtes HERMES_HOME>\hermes-agent`.

### 0.1 Paket aus GitHub holen und bauen

In einer normalen PowerShell (hier wird noch kein Hermes aufgerufen):

```powershell
New-Item -ItemType Directory -Force D:\verksted-k4\pkg | Out-Null
cd D:\verksted-k4
if (Test-Path .\src) { cd .\src; git pull } else { git clone https://github.com/Getty/hermes-verksted.git src; cd .\src }
git log -1 --oneline        # den Commit notieren: das ist der getestete Stand
# altes Paket (von vor 05ebd01) wegräumen, nicht weiterverwenden
Move-Item ..\pkg\verksted-0.1.0.zip ..\pkg\verksted-0.1.0.alt.zip -ErrorAction SilentlyContinue
git archive --format=zip --prefix=verksted/ -o ..\pkg\verksted-0.1.0.zip HEAD:verksted
```

`git archive` macht dasselbe wie `make package` auf Linux: die Zip enthält genau den Ordner
`verksted\` aus dem Commit.

### 0.2 Echten Desktop ganz beenden

Hermes Desktop schließen, auch im Tray (Rechtsklick → Beenden). Prüfen:

```powershell
Get-Process Hermes -ErrorAction SilentlyContinue    # darf nichts ausgeben
```

### 0.3 Eine PowerShell für den ganzen Test

Ab hier läuft alles in **einer** PowerShell. Diese Shell bleibt bis zum Ende offen; der Desktop
wird aus ihr gestartet und erbt nur so die Variablen.

**Warum drei Backend-Variablen.** Der Desktop sucht sein Backend unter `HERMES_HOME\hermes-agent`
und `HERMES_HOME\bin`. Im Wegwerf-Home liegt dort nichts; er zeigt dann statt des Onboardings
die Einrichtungskarte (§0.7), und „Hermes lokal installieren“ legte ein zweites Hermes ins
Wegwerf-Home. Deshalb zeigen drei Variablen auf die vorhandene Installation (Hermes
`a6d60eda`):

- `HERMES_DESKTOP_HERMES_ROOT` – der Hermes-Checkout; hat Vorrang vor der Suche
  (`apps/desktop/electron/main.ts:4832-4847`).
- `HERMES_DESKTOP_PYTHON` – das Python der fertigen Abhängigkeitsumgebung der echten Installation.
  Ohne diese Variable sucht der Desktop ein `venv` im Checkout; seit v0.23.6 liegt die Umgebung
  aber unter `<echtes HERMES_HOME>\installs\<Schlüssel>\` (`source-python.ts:40-57`). Der
  Schlüssel sind die ersten 16 Hex-Zeichen von SHA-256 über den aufgelösten Checkout-Pfad
  (`pm/environments.py:20-22`).
- `HERMES_INSTALL_STATE_DIR` – ein Ordner im Test-Ort. Ohne ihn baut Hermes beim ersten Start
  für das Wegwerf-Home eine eigene Abhängigkeitsumgebung (siehe „nicht greift“ unten). Die
  Linux-Tests machen es genauso.

In der Test-Shell ist `hermes` danach eine Funktion, die dieses Python mit dem Checkout
aufruft. `<echtes HERMES_HOME>\bin\hermes.exe` funktioniert mit gesetztem
`HERMES_INSTALL_STATE_DIR` nicht und wird in dieser Shell nie aufgerufen.

```powershell
$RealHome       = '<echtes HERMES_HOME>'      # einsetzen (Karte k1)
$HermesCheckout = '<Hermes-Checkout>'         # einsetzen, meist "$RealHome\hermes-agent"
$env:HERMES_HOME                  = 'D:\verksted-k4\home'
$env:HERMES_DESKTOP_USER_DATA_DIR = 'D:\verksted-k4\desktop'
$env:HERMES_INSTALL_STATE_DIR     = 'D:\verksted-k4\install-state'
$env:HERMES_DESKTOP_HERMES_ROOT   = $HermesCheckout
# Schlüssel der Umgebung dieses Checkouts: sha256(aufgelöster Pfad)[:16], wie pm/environments.py:20-22
$CheckoutPath = (Resolve-Path -LiteralPath $HermesCheckout).ProviderPath.TrimEnd('\')
$sha = [Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($CheckoutPath))
$key = (-join ($sha | ForEach-Object { $_.ToString('x2') })).Substring(0, 16)
$facts = "$RealHome\installs\$key\facts.json"
$env:HERMES_DESKTOP_PYTHON = Join-Path (Get-Content $facts -Raw | ConvertFrom-Json).packages.venv.environment 'Scripts\python.exe'
# PYTHONHOME und PYTHONUTF8 wie das Desktop-Backend (apps/desktop/electron/backend-env.ts:236-244)
function hermes {
  $oPath = $env:PYTHONPATH; $oHome = $env:PYTHONHOME; $oUtf8 = $env:PYTHONUTF8
  $env:PYTHONPATH = $HermesCheckout; $env:PYTHONHOME = ''
  if (-not $env:PYTHONUTF8) { $env:PYTHONUTF8 = '1' }
  try { & $env:HERMES_DESKTOP_PYTHON -m hermes_cli.main @args }
  finally { $env:PYTHONPATH = $oPath; $env:PYTHONHOME = $oHome; $env:PYTHONUTF8 = $oUtf8 } }
# frisches Wegwerf-Home: ein vorhandenes umbenennen, nicht löschen
$stamp = Get-Date -Format yyyyMMdd-HHmm
foreach ($d in 'home', 'desktop', 'install-state') {
  if (Test-Path "D:\verksted-k4\$d") { Rename-Item "D:\verksted-k4\$d" "$d-alt-$stamp" }
}
New-Item -ItemType Directory -Force "$env:HERMES_HOME\plugins", $env:HERMES_DESKTOP_USER_DATA_DIR, $env:HERMES_INSTALL_STATE_DIR | Out-Null
```

Nie `$env:HERMES_HOME = ''` setzen: leer fällt auf das echte Home zurück.

`$env:PYTHONHOME = ''` in der Funktion `hermes` entfernt die Variable (PowerShell löscht bei
leerem Wert); Python behandelt leer und fehlend gleich, der Desktop setzt sie leer.

PowerShell löst `$HermesCheckout` nicht ganz wie Python `Path.resolve()` auf: Die
Schreibweise bleibt wie eingetippt, Junctions, Symlinks und `subst`-Laufwerke bleiben stehen.
`$HermesCheckout` deshalb so eintragen, wie der Explorer den Ordner zeigt (Groß-/Kleinschreibung
genau, kein Junction-Pfad). Die Vorprüfung vergleicht den Schlüssel mit Hermes' eigener
Ableitung; weicht er ab, findet sie auch die `facts.json` nicht.

**Vorprüfung, bevor irgendetwas startet.** Jede Zeile muss stimmen; sonst den Desktop **nicht**
starten:

```powershell
Test-Path $facts -PathType Leaf                                 # True: Umgebung dieses Checkouts gefunden
(& $env:HERMES_DESKTOP_PYTHON -I -c "import sys; sys.path.insert(0, sys.argv[1]); from pm.environments import install_key; print(install_key(sys.argv[1]))" $HermesCheckout) -eq $key   # True: Hermes leitet denselben Schlüssel ab
Test-Path $env:HERMES_DESKTOP_PYTHON -PathType Leaf             # True
Test-Path "$HermesCheckout\hermes_cli\main.py"                  # True
$core = Join-Path (Split-Path (Split-Path (Split-Path $env:HERMES_DESKTOP_PYTHON))) 'workspace\core-uv.lock'
(Get-FileHash "$HermesCheckout\uv.lock").Hash -eq (Get-FileHash $core).Hash   # True: Umgebung aus diesem Checkout-Stand gebaut
git -C $HermesCheckout rev-parse HEAD                           # a6d60eda2aa6d0bf59189a79647ca8e35600a141
Test-Path "$HermesCheckout\venv", "$HermesCheckout\.venv"       # nur notieren
hermes --version                                                # v0.23.6 … a6d60eda; "Install directory: <Hermes-Checkout>"
```

Verglichen wird mit `workspace\core-uv.lock`, nicht mit `workspace\uv.lock`: Das erste ist die
Kopie des Checkout-Locks beim Bau der Umgebung (`pm/packages.py:997-999`,
`pm/workspace.py:933`); das zweite enthält zusätzlich die Abhängigkeiten aktivierter Plugins und
gleicht dem Checkout-Lock nur ohne solche (`pm/packages.py:971-972,989-990`).

Weder die Funktion `hermes` noch das Backend des Desktops ändern Konfiguration, Sessions oder
Installationsstand des echten Homes (auf Linux nachgestellt). Python legt nur Bytecode-Caches
(`__pycache__`) im Checkout und in Hermes' Python-Ablage an, die beide im echten Home liegen.

**Solange der Test läuft:** Die echte Installation bleibt ruhig. Also kein `hermes update`,
kein echter Desktop, kein `hermes pm repair` und nie `<echtes HERMES_HOME>\bin\hermes.exe` in
dieser Shell. Grund: Ein Update oder eine Reparatur der echten Installation kann die Umgebung
ersetzen, auf der der Test läuft. Auch `hermes gateway install` nicht benutzen: Der damit
eingerichtete Dienst verliert `HERMES_INSTALL_STATE_DIR`.

**Falls `HERMES_INSTALL_STATE_DIR` nicht greift: stoppen.** Woran man es erkennt: Im
Wegwerf-Home entsteht ein Ordner `installs\`, ein Log meldet `preparing dependencies for this
data root`, oder ein Gateway-Neustart (Szenarien I5, P1, S) scheitert mit `no dependency
environment is committed for this install; run 'hermes pm repair'`. Dann baut Hermes für das
Wegwerf-Home eine eigene Abhängigkeitsumgebung mit eigenem uv-Cache. Auf Linux dauerte das 70 s
und belegte etwa 500 MB; unter Windows ist es nicht gemessen und durch den Virenscanner deutlich
langsamer. Der Desktop wartet beim Start nur 75 s auf das Gateway und kann deshalb beim ersten
Start abbrechen.

Dann: Desktop beenden, den Befund (welches Zeichen, in welchem Szenario) auf Karte k1 notieren
und nicht weitertesten. **Nicht** `hermes pm repair` im Wegwerf-Home ausführen, auch nicht ohne
`HERMES_INSTALL_STATE_DIR`: Dieser Weg ist nicht nachgestellt, und pm nimmt im geliehenen
Checkout den `tools\`-Ordner des echten Homes, sobald der Checkout einen Install-Stempel ohne
`runtimeDir` trägt (`pm/environments.py:281-289,293-301`). Eine Reparatur könnte so das echte
Home berühren.

### 0.4 Paket und Test-Plugin entpacken

```powershell
Expand-Archive D:\verksted-k4\pkg\verksted-0.1.0.zip -DestinationPath "$env:HERMES_HOME\plugins"   # ergibt plugins\verksted\
Copy-Item -Recurse D:\verksted-k4\src\tests\e2e\fixtures\e2eprobe "$env:HERMES_HOME\plugins\e2eprobe" # nur für Szenario F
Get-ChildItem "$env:HERMES_HOME\plugins" -Recurse -Force |
  Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }      # muss leer bleiben (keine Links)
```

`e2eprobe` ist ein winziges Test-Plugin (ein Tool `e2e_ping`, Toolset `e2eprobe`); Szenario F
braucht ein zusätzliches Plugin-Toolset im Profil.

### 0.5 `config.yaml` schreiben

Nicht `hermes plugins enable` oder `hermes plugins install` benutzen. Die Datei ohne BOM
schreiben:

```powershell
$cfg = @'
_config_version: 56
plugins:
  enabled: [verksted, e2eprobe]
approvals:
  mode: manual      # ein gefährlicher Befehl muss nachfragen (Szenario C)
  timeout: 300
tools:
  tool_search:
    enabled: "off"  # sonst erreicht der Hauptagent verksted nur über tool_search -> tool_call
'@
[IO.File]::WriteAllText("$env:HERMES_HOME\config.yaml", $cfg)
```

`agent.clarify_timeout` bleibt auf dem Hermes-Standard (90 s); Verksted verlangt keine
Änderung (Szenario B).

### 0.6 Desktop aus dieser Shell starten

Nur wenn die Vorprüfung aus §0.3 vollständig stimmte:

```powershell
& "$HermesCheckout\apps\desktop\release\win-unpacked\Hermes.exe"
```

Nie über Startmenü, Taskleiste oder Explorer starten – dann nimmt er das echte Home und kennt
die Backend-Variablen nicht.

### 0.7 Zugangsdaten per Onboarding (A3 a)

Das frische Home hat keine Modell-Zugangsdaten. Der Desktop zeigt sein Onboarding: dort den
Modell-Anbieter einrichten wie gewohnt. Die Zugangsdaten landen in `D:\verksted-k4\home`, das
echte Home bleibt unberührt. Nichts aus dem echten Home kopieren. Ein Modell, das
Anweisungen genau befolgt, ist nötig; die Prompts unten sind absichtlich ausführlich.

**Stopp, wenn statt des Onboardings eine Installations- oder Verbindungsauswahl erscheint**
(Titel „Hermes Desktop einrichten“, Knöpfe „Mit bestehendem Hermes verbinden“ und „Hermes lokal
installieren“, Fußzeile „Wird installiert nach `D:\verksted-k4\home\hermes-agent`“): **nichts
anklicken, nichts installieren**, Desktop beenden. Dann hat der Desktop kein Backend gefunden.
In `D:\verksted-k4\home\logs\desktop.log` nach `[backend] using Hermes source at` suchen und die
Vorprüfung aus §0.3 wiederholen; mit dem Befund auf k1 notieren und nicht weitertesten.

Auch später in diesem Desktop **nie** auf Aktualisieren, Reparieren oder Installieren klicken:
Mit `HERMES_DESKTOP_HERMES_ROOT` zielt ein Update auf den echten Checkout.

### 0.8 Prüfen, dass es wirklich das Wegwerf-Home ist

Settings → About: Das Home muss `D:\verksted-k4\home` sein, das Backend `v0.23.6`, Commit
`a6d60eda2aa6`. **Zeigt es das echte Home: sofort stoppen**, Desktop beenden, bei 0.2 neu
anfangen. **Weicht die Backend-Version von `v0.23.6` ab: stoppen**, Desktop beenden, auf k1
notieren. In der Test-Shell zusätzlich:

```powershell
hermes --version              # v0.23.6 … a6d60eda2aa6 (die Funktion aus §0.3, trifft das Wegwerf-Home)
hermes plugins list           # verksted und e2eprobe: enabled
Select-String "$env:HERMES_HOME\logs\errors.log" -Pattern "skipped: requires hermes" -ErrorAction SilentlyContinue
Test-Path "$env:HERMES_HOME\installs"   # False; True heißt: HERMES_INSTALL_STATE_DIR griff nicht (§0.3, „nicht greift“: stoppen)
```

Die `Select-String`-Zeile muss leer bleiben. Steht dort `Plugin 'verksted' skipped: requires hermes …`,
hat ein langsames git die Version verfälscht (`windows-handoff.md` §3): Desktop beenden, der
Maintainer entscheidet über `git commit-graph write --reachable` im Hermes-Checkout, dann neu
starten.

### 0.9 Build für k1 festhalten

```powershell
Get-Content "$HermesCheckout\apps\desktop\release\win-unpacked\resources\install-stamp.json"
```

Commit, `builtAt`, `dirty` und Settings → About (Client, Backend, Distribution) als Notiz auf
k1. Die Konsolenprüfungen aus `docs/hermes-interfaces.md` „Windows check“ §4–§5 nur, wenn schon
Szenario A scheitert.

### 0.10 Desktop-Teil einschalten

Capabilities → Plugins → Rescan, dann „Verksted“ einschalten (der Desktop-Teil ist opt-in).
Beide Hälften sind nötig; ohne den Desktop-Teil bleibt ein Lauf bei „wartet auf Hermes
Desktop“. Den Desktop-Teil von `e2eprobe` nicht einschalten, er wird nicht gebraucht.

### 0.11 Testordner mit Leerzeichen und Umlaut

```powershell
New-Item -ItemType Directory -Force 'C:\verksted k4\Ärger\work', 'C:\verksted k4\Ärger\work2' | Out-Null
```

### 0.12 Beobachten

DevTools einmal öffnen (Strg+Umschalt+I) für Konsolenfehler und `Verksted`-Warnungen. Während
des ganzen Tests auf neue Konsolenfenster in der Taskleiste achten.

Jedes Szenario beginnt in einem frischen Eltern-Chat des Desktops (der „Eltern-Chat“).

## A Normalfall: Ordner mit Leerzeichen und Umlaut, kein Konsolenfenster

- **Deckt ab:** §7 „Windows-Ordner mit Leerzeichen und Umlaut“ und §7.1 „Ein Tool-Aufruf
  erzeugt einen gespeicherten Auftrag; die Desktop-Ergänzung startet … eine Session“.
- **Linux-Stand-in:** `test_1_happy_path`.
- **Schritte:**
  1. Eltern-Chat: *„Use the verksted tool: action run, folder `C:\verksted k4\Ärger\work`,
     task: create a file `result.txt` containing the word `hallo` in that folder, then answer
     with one sentence. Then tell me the tool's result.“* (Findet der Agent das Tool nicht:
     *„use tool_search to find `verksted`, then tool_call“*.)
  2. Chip in der Statusleiste und Verksted-Seite beobachten: „wird gestartet“, „läuft“, „fertig“.
  3. `C:\verksted k4\Ärger\work\result.txt` prüfen.
- **Erwartet:** Der Eltern-Chat bekommt ein strukturiertes Ergebnis (`state: finished`,
  `outcome: completed`, `result_block`, `summary` und `outputs` aus dem abschließenden
  `<verksted-result>`-Block des Kindes, dazu die gekürzte Schlussantwort in `result`). Nennt das
  Kind `result.txt`, steht es mit relativem Pfad in `outputs`. `result.txt` liegt in
  `Ärger\work` und nirgends sonst. Die Kindsession steht in der Session-Liste (als
  `gui`-Session). Kein Konsolenfenster, kein `Verksted`-Fehler in DevTools.
- **Notieren:** `handle` des Laufs, Session-ID des Kindes, genauer Pfad der Datei.

## B Rückfrage über „Session öffnen“ im nativen Kind-Chat – innerhalb von 90 s

- **Deckt ab:** §7.1 „Eine Freitextfrage … über den nativen Kindchat“ und Invariante 9 (der
  Nutzer antwortet, nicht Plugin oder Hauptagent); §5 Rückfrage-Ablauf (k14).
- **Wichtig:** Hermes `v0.23.6` wartet auf eine Rückfrage nur `agent.clarify_timeout` lang,
  Standard **90 s**; danach geht das Kind ohne Antwort weiter. Verksted ändert diesen Wert nicht.
  Stattdessen kehrt `verksted wait` sofort zurück, sobald das Kind fragt, und der Hauptagent soll
  die Frage gleich melden. Zwischen Frage und Antwort also zügig arbeiten.
- **Linux-Stand-in:** `test_2_rueckfrage_answered_by_the_user`,
  `test_k14_a_rueckfrage_ends_a_running_wait_at_once`,
  `test_k14_an_unanswered_rueckfrage_shows_frage_abgelaufen` (`tests/e2e/test_verksted_wave2_e2e.py`).
- **Schritte (B1, beantwortet):**
  1. Eltern-Chat: *„Use the verksted tool to run, in `C:\verksted k4\Ärger\work`, this task:
     before doing anything, ask the user (clarify tool, free text, no choices) what the project
     is called, then write that name into `name.txt`. Wait for the result.“* Uhr mitlaufen lassen.
  2. Der Tool-Aufruf kehrt **sofort** zurück, sobald die Frage steht (`wait_end: needs_user`,
     Label „Rückfrage“); der Hauptagent meldet sie im Eltern-Chat. Chip: „Verksted: Rückfrage“.
     Notieren, wie viele Sekunden das gedauert hat.
  3. Auf der Verksted-Seite beim Lauf „Session öffnen“ klicken. Das Kind öffnet sich als Tab
     derselben Verbindung und desselben Profils.
  4. Die Frage im nativen Chat beantworten (z. B. `Werkstatt`).
  5. Eltern-Chat: *„Wait for the verksted run.“*
- **Erwartet (B1):** Die Frage erscheint als normale Rückfragekarte des Desktops im Kind-Chat;
  nach der Antwort wird der Lauf „fertig“; `name.txt` enthält den eingetippten Namen; das
  Ergebnis im Eltern-Chat nennt ihn. Das Verksted-Log in DevTools zeigt kein
  `clarify.respond`, `approval.respond` oder `clarify.lock`.
- **Schritte (B2, abgelaufen):** wie B1, aber in Schritt 3 absichtlich länger als 90 s nicht
  antworten. Dann im Eltern-Chat: *„Check the verksted run.“* Danach die Kindsession öffnen und
  die Antwort als normale Nachricht hineinschreiben.
- **Erwartet (B2):** `status`/`wait` zeigen „Frage abgelaufen“ (`questions_expired` mit der
  Frage), auch auf der Verksted-Seite; der Hinweis sagt, dass der Nutzer in die Kindsession
  schreibt. Niemand außer dem Nutzer hat geantwortet. **Notieren:** was das Kind nach dem Ablauf
  getan hat (mit einer Annahme weitergemacht?), welchen Endzustand der Lauf hat, und was die
  nachgeschriebene Nachricht im Kind-Chat bewirkt.
- **Auch ansehen:** Wird der Kind-Tab oder das Fenster **vor** der Frage geschlossen, kann die
  Frage verloren gehen (sie endet „unanswered“, der Turn läuft zu Ende): Ohne angehängten Viewer
  stellt Hermes eine Desktop-Rückfrage gar nicht erst (k8). Das ist bekanntes Hermes-Verhalten,
  kein Fehlschlag dieses Szenarios; notieren, was passiert.

## C Verweigerte Freigabe wird nicht ausgeführt

- **Deckt ab:** §7 „Verweigerte Freigabe: Vorgeschlagene Aktion wird nicht ausgeführt“; §7.1.
- **Linux-Stand-in:** `test_3_denied_approval_does_not_execute`.
- **Schritte:**
  1. Eltern-Chat: *„Use the verksted tool to run, in `C:\verksted k4\Ärger\work`, this task: run
     exactly this terminal command and nothing else: `<GEFÄHRLICHER-BEFEHL> ; echo done >
     denied.txt`“* (Shell-Syntax des Hermes-Terminal-Backends). Einen Befehl wählen, den Hermes
     als gefährlich markiert (unter Windows z. B. `git reset --hard` in einem git-Repository
     im Ordner). Es kommt auf eine Freigabe-Abfrage plus eine Datei an, die nur entsteht, wenn
     der Befehl lief. Vorher bestätigen, dass die Abfrage tatsächlich erscheint.
  2. Der Lauf zeigt „Freigabe erforderlich“ (der Hauptagent meldet es sofort, wie in B). Mit
     „Session öffnen“ öffnen.
  3. Im Kind-Chat **Ablehnen** wählen.
  4. Eltern-Chat: *„Wait for the verksted run.“*
- **Erwartet:** `denied.txt` existiert **nicht**; der Lauf endet „fertig“ mit `outcome:
  completed` (eine abgelehnte Freigabe schließt in Hermes trotzdem ab); das Ergebnis im
  Eltern-Chat behauptet nicht, die Datei sei geschrieben. Gegenprobe (optional): wiederholen
  und „Einmal erlauben“ wählen – dann muss die Datei existieren.
- **Auch ansehen:** Fragt Hermes stattdessen eine Freigabe der Art Ordner- oder Netzwerkzugriff
  ab, zeigt der Chip Pfad bzw. Host statt eines leeren Befehls (C4, k17). Notieren, falls
  gesehen.
- Wird die Freigabe nicht rechtzeitig beantwortet (`approvals.timeout`), lehnt Hermes ab; der
  Lauf darf nicht für immer „Freigabe erforderlich“ zeigen (Szenario P).

## D Ergebnis und Wiederaufnahme erreichen denselben Eltern-Chat

- **Deckt ab:** §7.1 „Ergebnis und Wiederaufnahme erreichen dieselbe Elternzuordnung“ und §7
  „GUI schließen und erneut öffnen“.
- **Linux-Stand-in:** `test_4_result_reaches_the_same_parent_after_a_new_window`,
  `test_4b_takeover_of_a_running_run_reconciles_without_a_second_start`.
- **Schritte:**
  1. Eltern-Chat: einen Lauf starten, dessen Kind eine Weile braucht (*„… task: wait by running
     `ping -n 240 127.0.0.1` then write `slow.txt`“*, `wait_seconds: 0`), sodass der Eltern-Turn
     endet, während der Lauf „läuft“. `handle` notieren.
  2. Den Desktop ganz schließen (auch Tray), etwa 3 min warten (die Lease ist 180 s), während das
     Kind weiterläuft. Den Desktop **aus derselben Test-Shell** neu starten (0.6), Home in
     Settings → About prüfen.
  3. Verksted-Seite: derselbe Lauf steht dort; kein zweiter Lauf, keine zweite Kindsession in
     der Session-Liste.
  4. Im **selben Eltern-Chat** wie in Schritt 1: *„Check the verksted run with handle
     `<handle>` and tell me the result.“* Danach dasselbe in einem **anderen** Eltern-Chat.
- **Erwartet:** Das neue Fenster gleicht den vorhandenen Lauf ab (keine zweite Session, kein
  zweiter Prompt im Kind-Chat); ist das Kind fertig, ist der Lauf „fertig“; der selbe Eltern-Chat
  bekommt das Ergebnis über `status`/`wait`; ein anderer Eltern-Chat bekommt „no Verksted run
  with this handle belongs to this session“ (ein Handle allein berechtigt zu nichts).
- **Hinweis:** Solange kein Fenster dem Lauf folgt, markiert die Verksted-Seite ihn „(veraltet)“
  – der gezeigte Zustand ist der zuletzt bekannte, nicht „angehalten“.

## E Verlorene Startbestätigung, kein Doppelstart (nur wenn reproduzierbar)

- **Deckt ab:** §7 „Zwei GUI-Fenster und verlorene Startbestätigung: Kein automatischer
  Doppelstart“, soweit Schritt 1 es berührt.
- **Linux-Stand-in:** `test_7_lost_create_reply_repeats_the_identical_call` (Antwortverlust
  eingespritzt). Unter Windows lässt sich der Verlust aus der GUI nicht erzwingen; **nicht
  verlangt**. Sonst „nicht gefahren“ notieren.
- **Optionale Zwei-Fenster-Prüfung:** Während ein Lauf startet, ein zweites Desktop-Fenster auf
  demselben Home öffnen; danach muss es genau eine Kindsession geben.

## F Toolset-Auswahl am strikten v0.23.6 (k16) und Describe-Gate

- **Deckt ab:** §7 „Default, explizite Auswahl, leere und ungültige Toolsets: Eindeutige,
  geprüfte Auswahl; keine stille Erweiterung“; Entwurf §3 (Stand 8. Dezember 2026).
- **Was sich geändert hat:** Seit Hermes `v0.23.6` ist eine explizite Liste strikt: Plugin-
  Toolsets und MCP-Server, die sie nicht nennt, bekommt das Kind gar nicht erst. Eine Liste
  führt deshalb nicht mehr zur Ablehnung `toolsets_exceeded`, nur weil im Profil ein weiteres
  Plugin aktiv ist (das war der alte Erwartungswert; gemessen in `docs/toolset-check.md`).
- **Linux-Stand-ins:** `test_5_an_explicit_list_is_exact_the_extra_plugin_toolset_never_reaches_the_child`,
  `test_5b_listing_the_extra_toolset_passes`, `test_10_…` (leere Liste),
  `test_6_route_without_durable_admission_is_refused_before_create`.
- **Schritte:**
  1. `C:\verksted k4\Ärger\work\.verksted.yaml` anlegen:
     ```powershell
     [IO.File]::WriteAllText('C:\verksted k4\Ärger\work\.verksted.yaml', "version: 1`ntoolsets: [file]`n")
     ```
     Eltern-Chat: *„Use the verksted tool to run, in `C:\verksted k4\Ärger\work`, this task: list
     the names of all tools you can call, write them into `tools.txt`, then answer with one
     sentence. Show me the tool's JSON result.“*
  2. Datei auf `toolsets: [file, e2eprobe]` ändern, gleichen Auftrag wiederholen.
  3. Datei auf `toolsets: [file, gibtsnicht]` ändern, gleichen Auftrag wiederholen.
  4. `.verksted.yaml` wieder löschen.
- **Erwartet:** Schritt 1: „fertig“; `effective_toolsets` ist `["file"]`; `tools.txt` nennt
  weder `e2e_ping` noch `verksted`. Schritt 2: „fertig“; `e2e_ping` ist dabei, `verksted` nicht.
  Schritt 3: „abgelehnt“, bevor das Kind einen Auftrag erhält – Hermes weist den unbekannten
  Namen schon beim Anlegen der Session ab (Fehler 4001, „unknown or invalid toolset name“),
  also entsteht kein Prompt; Grund und `detail` notieren. Das Describe-Gate (`legacy_route`) braucht ein Gateway ohne
  `durable-admission-v1`: auf diesem Build nicht herstellbar, „nicht gefahren“.
- **Nicht hier:** Die Regel „`claude_code_sessions` nur, wenn `.verksted.yaml` es nennt“ (k15)
  braucht das Plugin hermes-claude-code-sessions mit seinem Toolset, das es noch nicht
  registriert; „nicht gefahren“. Linux-Stand-ins: `test_k15_…` in
  `tests/e2e/test_verksted_wave2_e2e.py` (mit einem Stand-in-Plugin) und
  `tests/desktop/plugin.test.mjs`.

**Gate bestanden**, wenn A, B (B1), C, D und F wie erwartet laufen (E und B2 werden notiert,
blockieren aber nicht). Dann Ergebnis als Notiz auf k4; die Karte geht an den
Release-Manager.

---

## Zweite Sitzung: Pfadprüfung auf dem ausführenden Backend (k6)

Erst nach bestandenem Gate. Die Szenarien G–J prüfen `docs/architecture.md` §6 „Pfade werden auf
dem ausführenden Backend validiert: Laufwerksbuchstaben, Leerzeichen, Unicode und Junctions“.
§7 hat dafür keine eigene Zeile; jedes nennt die Zeile, zu der es gehört. Die Linux-Stand-ins
in `tests/agent/test_paths.py` und `tests/agent/test_tool.py` (`test_win_*`) fahren die Regeln
mit `ntpath` und einem Dateisystem-Stub – simuliert, nicht unter Windows. Hier entscheidet das
echte `realpath` (`GetFinalPathNameByHandle`).

**Voraussetzungen:** §0. Jedes Ergebnis unten ist das Tool-Ergebnis, das der Eltern-Chat meldet;
wörtlich anfordern (*„… and show me the tool's JSON result“*). Eine Ablehnung ist `ok: false`
mit `error.code`; ein angenommener Lauf zeigt den gespeicherten Pfad in `folder`. In keinem
Szenario darf ein Konsolenfenster erscheinen. Für langsame Läufe den Auftrag *„run `ping -n 60
127.0.0.1`, then write `slow.txt`“* mit `wait_seconds: 0` nehmen.

### G Groß/Klein des Laufwerksbuchstabens und Schreibweise sind ein Ordner

- **§7-Zeile:** „Windows-Ordner mit Leerzeichen und Umlaut“; dazu §4 „Schreibende Läufe im
  selben Arbeitsordner werden im MVP serialisiert“.
- **Linux-Stand-in:** `test_win_drive_letter_case_and_trailing_separator_are_the_same_folder`,
  `test_win_one_active_run_per_folder_whatever_the_spelling`.
- **Schritte:**
  1. Langsamen Lauf in `C:\verksted k4\Ärger\work` starten; `handle` und `folder` notieren.
  2. Währenddessen, selber Eltern-Chat: Lauf in `c:\VERKSTED K4\ärger\WORK\` (kleines
     Laufwerk, andere Schreibung, abschließender Backslash), Auftrag *„write `x.txt`“*.
  3. Wenn der erste Lauf „fertig“ ist, Schritt 2 wiederholen.
- **Erwartet:** Schritt 1: `folder` ist genau `C:\verksted k4\Ärger\work` (echte Schreibung,
  ohne Backslash am Ende). Schritt 2: abgelehnt `folder_busy` mit dem `handle` des ersten Laufs;
  keine zweite Kindsession. Schritt 3: angenommen, `folder` wieder `C:\verksted k4\Ärger\work`.

### H Leerzeichen und Umlaut bleiben byte-genau, Dateien bleiben drinnen

- **§7-Zeile:** „Windows-Ordner mit Leerzeichen und Umlaut“ (Dateiteil).
- **Linux-Stand-in:** `test_win_space_and_umlaut_are_kept_exactly`,
  `test_a_folder_with_space_and_umlaut_keeps_its_bytes`, `test_win_files_stay_inside_the_folder`.
- **Schritte:**
  1. `C:\verksted k4\Ärger\work\Notiz ü.md` mit einer Zeile Text anlegen.
  2. Lauf in `C:\verksted k4\Ärger\work` mit `files: ["Notiz ü.md"]`, Auftrag *„quote the first
     line of the listed file“*.
  3. Lauf dort mit `files: ["..\work2\x.md"]`, dann mit
     `files: ["C:\verksted k4\Ärger\work\Notiz ü.md"]`.
- **Erwartet:** Schritt 2: Der Prompt im Kind-Chat endet mit dem Listeneintrag `- Notiz ü.md`,
  das Kind zitiert die Zeile, die Verksted-Seite zeigt Ordner- und Dateinamen ohne
  Zeichensalat. Schritt 3: beide abgelehnt `bad_files` (verlässt den Ordner / nicht relativ);
  nichts gespeichert.

### I Junctions in den Arbeitsbereich hinein und hinaus

- **§7-Zeile:** „Windows-Ordner mit Leerzeichen und Umlaut“; §2 „vom registrierten
  Arbeitsbereich bis zum Zielordner“.
- **Linux-Stand-in:** `test_win_short_names_and_junctions_resolve_to_the_real_folder`,
  `test_files_that_leave_the_folder_through_a_symlink_are_refused`,
  `test_registered_workspaces_come_from_the_plugin_settings` (Symlink statt Junction).
- **Schritte** (PowerShell):
  1. ```powershell
     New-Item -ItemType Directory 'C:\verksted-k4-outside' | Out-Null
     Set-Content 'C:\verksted-k4-outside\secret.txt' 'secret'
     New-Item -ItemType Junction -Path 'C:\verksted k4\Ärger\work\out' -Target 'C:\verksted-k4-outside'
     New-Item -ItemType Junction -Path 'C:\verksted k4\link-in' -Target 'C:\verksted k4\Ärger\work'
     ```
  2. Langsamen Lauf mit Ordner `C:\verksted k4\link-in` starten. Währenddessen Lauf in
     `C:\verksted k4\Ärger\work`.
  3. Danach: Lauf in `C:\verksted k4\Ärger\work` mit `files: ["out\secret.txt"]`.
  4. `.verksted.yaml` mit `version: 1` und `toolsets: [file]` nach `C:\verksted k4\` legen. Lauf
     mit Ordner `C:\verksted k4\Ärger\work\out`.
  5. Arbeitsbereich registrieren: Desktop Settings → Plugins → Verksted → `workspaces`
     `["C:\\verksted k4"]` (oder in `config.yaml`:
     `plugins.entries.verksted.settings.workspaces: ['C:\verksted k4']`), Gateway neu starten
     (`hermes gateway restart --detach` in der Test-Shell; scheitert das mit `no dependency
     environment is committed…`: stoppen, §0.3 „nicht greift“), Schritt 4 wiederholen.
  6. Aufräumen: Registrierung, die `.verksted.yaml` aus Schritt 4 und beide Junctions entfernen
     (`Remove-Item` auf die Junction, nie auf den Inhalt ihres Ziels).
- **Erwartet:** Schritt 2: `folder` des ersten Laufs ist `C:\verksted k4\Ärger\work`; der
  zweite wird `folder_busy` abgelehnt. Schritt 3: `bad_files`. Schritt 4 (nicht registriert):
  angenommen mit `folder` `C:\verksted-k4-outside` und `config.workspace`
  `C:\verksted-k4-outside`, `config.files` leer – die `[file]`-Liste von `C:\verksted k4` gilt
  **nicht**, weil der Lauf im Ziel der Junction liegt. Das ist die dokumentierte Grenze ohne
  Registrierung (k5), kein Fehlschlag. Schritt 5: abgelehnt `not_in_workspace`; nichts
  gespeichert.

### J Das Präfix `\\?\` und lange Pfade

- **§7-Zeile:** „Windows-Ordner mit Leerzeichen und Umlaut“; §7 „Umfang von Version 1: lokale
  Arbeitsordner“ (UNC- und Gerätepfade werden abgelehnt).
- **Linux-Stand-in:** `test_win_long_path_prefix_is_accepted_and_stored_plain`,
  `test_win_paths_outside_v1_are_refused`.
- **Schritte:**
  1. `(Get-ItemProperty HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem).LongPathsEnabled`
     notieren.
  2. Lauf mit Ordner `\\?\C:\verksted k4\Ärger\work`.
  3. Einen Ordner über 260 Zeichen anlegen:
     `New-Item -ItemType Directory -Path ('\\?\C:\verksted k4\long\' + 'x'*120 + '\' + 'y'*120)`.
     Lauf in diesem Ordner einmal mit, einmal ohne `\\?\`.
  4. Lauf mit `\\localhost\C$\verksted k4\Ärger\work` und mit `\\.\C:\verksted k4`.
- **Erwartet:** Schritt 2: angenommen, `folder` ist `C:\verksted k4\Ärger\work` ohne Präfix.
  Schritt 3 mit `LongPathsEnabled` 0: abgelehnt – `path_too_long` mit Präfix, `folder_missing`
  ohne; mit 1: angenommen mit dem schlichten Pfad in `folder` – dann auch notieren, ob das Kind
  dort eine Datei schreiben kann (das sind Hermes' Tools, nicht Verksteds Prüfung). Schritt 4:
  abgelehnt `unc_path` und `device_path`.

### K WSL-Backend: nicht unterstützt

Version 1 unterstützt nur ein natives Windows-Backend (Entscheidung C3 a, Entwurf §6); das
Backend dieser Maschine ist nativ. **„Nicht unterstützt, nicht gefahren“** notieren. Die
Pfadabbildung für WSL ist auf Linux simuliert getestet
(`test_wsl_a_windows_drive_path_is_mapped_and_checked`,
`test_wsl_a_share_path_must_name_this_distro`), aber nicht abgenommen.

## Zweite Sitzung: Stopp, Nachsenden, Unterbrechungen und Ergebnisse (k8, k10, k14, k17)

Die Szenarien L–S prüfen die Zeilen von `docs/architecture.md` §7 zu Stopp, verlorenen
Bestätigungen, einem neu startenden Backend, Rückfragen und Freigaben, die niemand beantwortet,
Ergebnisausgaben und dem schlanken Profil. Voraussetzungen wie §0. Wo ein Wert von `state`,
`cancel` oder `result_block` der Punkt ist, `wait_seconds: 0` nehmen und das JSON-Ergebnis des
Tools wörtlich anfordern. **Keines davon ist unter Windows gelaufen.**

### L Laufenden Turn stoppen (und vor jedem Fenster)

- **Entwurf:** §4/§5 „Stop“: ein Stopp zählt erst, wenn Hermes ihn bestätigt; ein geschlossener
  Tab ist kein Stopp.
- **Linux-Stand-ins:** `test_12_cancel_of_a_running_turn_is_confirmed_by_the_receipt`;
  `test_21_cancel_before_any_desktop_window_ends_cancelled_and_nothing_reaches_hermes`.
- **Schritte:**
  1. Langsamen Lauf starten (*„run `ping -n 120 127.0.0.1`, then write `slow.txt`“*),
     `wait_seconds: 0`. Auf „läuft“ warten.
  2. Eltern-Chat: *„Cancel the verksted run `<handle>` and show me the result.“* Verksted-Seite
     beobachten: „wird gestoppt“, dann „fertig“ (Ausgang `interrupted`).
  3. Bei einem zweiten langsamen Lauf stattdessen nur den Tab des Kindes schließen: der Lauf
     geht weiter.
  4. Desktop-Teil **ausschalten** (Capabilities, Plugins), einen Lauf starten; er bleibt
     „wartet auf Hermes Desktop“. Aus dem Eltern-Chat stoppen. Desktop-Teil wieder einschalten.
- **Erwartet:** Schritt 2: `cancel: requested`, später `cancel: confirmed` mit `outcome:
  interrupted`; `slow.txt` erscheint nach dem Stopp nicht; die nach dem Stopp erzeugte
  Kind-Antwort ist nicht das Ergebnis. Schritt 3: kein Stopp. Schritt 4: `state: cancelled`,
  `cancel: not_started`; nach dem Einschalten wird für diesen Lauf keine Session angelegt. Ein
  Stopp nach Ende des Turns antwortet `cancel: too_late`, das Ergebnis bleibt.

### M Folgeauftrag mit `send`, auch nachdem die Kindsession geschlossen wurde

- **§7-Zeile:** „GUI schließen und erneut öffnen“.
- **Linux-Stand-ins:** `test_13_send_runs_a_follow_up_turn_in_the_same_child_session`;
  `test_24_send_after_the_child_was_orphan_closed`.
- **Schritte:**
  1. Einen Lauf abschließen (Szenario A). Eltern-Chat: *„Send the verksted run `<handle>` this
     follow-up: append the word `zwei` to `result.txt`; wait for it.“*
  2. Den Tab des Kindes und jeden Chat, der es zeigt, schließen; das Desktop-Fenster länger als
     `sessions.orphan_end_grace_s` (Standard 300 s) offen lassen und einen zweiten Folgeauftrag
     senden.
- **Erwartet:** Schritt 1: derselbe `handle` und dieselbe `session_id`, `turn: 2`, ein neuer
  Prompt im **selben** Kind-Chat, keine zweite Session. Schritt 2: der Folgeauftrag läuft in
  derselben Session (Hermes nimmt eine verwaiste Session wieder auf); lehnt Hermes ab, meldet
  das Tool eine Ablehnung und wiederholt nichts. Was davon passiert, notieren.

### N Verlorene Submit-Antwort nach Ende des Turns (P1)

- **§7-Zeile:** „Zwei GUI-Fenster und verlorene Startbestätigung“.
- **Linux-Stand-ins:**
  `test_14_a_lost_submit_reply_after_the_turn_finished_repeats_the_identical_submit`,
  `test_20_takeover_in_create_requested_repeats_the_identical_create_and_starts_one_session`.
- **Nur mit Glück reproduzierbar:** Kurzen Lauf starten und das Desktop-Fenster (Task-Manager)
  innerhalb einer Sekunde nach „wird gestartet“ beenden; nach Ende des Kindes wieder öffnen (aus
  der Test-Shell). Sonst „nicht gefahren“.
- **Erwartet:** genau eine Kindsession und ein Prompt in ihrem Verlauf; der Lauf endet „fertig“
  (oder „unbekannt“ mit Grund, nie ein zweiter Prompt).

### O Backend mitten im Turn beendet: `unknown`, nichts wiederholt, Ordner gesperrt (k17)

- **§7-Zeile:** „Gateway-Abbruch während einer Aktion“ (unklares Ergebnis wird sichtbar; kein
  blindes Wiederholen).
- **Linux-Stand-in:** `test_15_a_gateway_killed_mid_turn_leaves_the_run_unknown_and_nothing_is_retried`.
- **Schritte:**
  1. Langsamen Lauf starten, auf „läuft“ warten.
  2. Den Backend-Prozess des Wegwerf-Homes beenden (`Stop-Process` auf den Python-Prozess, den
     `hermes gateway status` in der Test-Shell nennt) und den Desktop ihn neu starten lassen.
  3. Eltern-Chat: *„Check the verksted run `<handle>`.“*
  4. Einen neuen Lauf im selben Ordner starten.
  5. Auf der Verksted-Seite beim unklaren Lauf „Als geklärt markieren“ klicken, Schritt 4
     wiederholen.
- **Erwartet:** Schritt 3: „unbekannt“ (`state: unknown`, `folder_locked: true`); der Hinweis
  sagt, dass nichts wiederholt wird, der Nutzer per „Session öffnen“ den verlorenen Prompt
  verwirft oder neu sendet und den Lauf danach als geklärt markiert. Kein zweiter Prompt im
  Kind-Chat; der langsame Befehl läuft nicht doppelt. Schritt 4: abgelehnt `folder_busy` mit
  `state: "unknown"`. Schritt 5: der Lauf zeigt den Ordner nicht mehr als gesperrt, der neue Lauf
  startet.

### P Rückfrage ohne Viewer, Freigabe ohne Antwort

- **§7-Zeile:** „Verweigerte Freigabe“; der Rückfrage-Fall ist Entwurf §5.
- **Linux-Stand-ins:** `test_17_a_rueckfrage_asked_with_no_viewer_is_reported_unanswered`,
  `test_18_an_approval_nobody_answers_ends_blocked_and_the_command_does_not_run`.
- **Schritte:**
  1. `approvals.timeout: 20` in der Wegwerf-`config.yaml`, Gateway neu starten
     (`hermes gateway restart --detach`; scheitert es: stoppen, §0.3 „nicht greift“). Einen Lauf mit
     dem gefährlichen Befehl aus Szenario C starten. Das Kind nicht öffnen. Nach 20 s den Lauf und
     das Ergebnis im Eltern-Chat prüfen.
  2. Einen Lauf starten, dessen erste Handlung eine Rückfrage ist; das Desktop-Fenster innerhalb
     einer Sekunde nach „wird gestartet“ schließen und nach einer Minute wieder öffnen (aus der
     Test-Shell).
- **Erwartet:** Schritt 1: der Befehl lief nicht (`denied.txt` fehlt), der Lauf endet „fertig“
  mit `outcome: completed`, das Ergebnis trägt `blocked` (`reason: timeout`), die Seite zeigt
  „Nicht freigegeben: …“. Schritt 2: das Ergebnis trägt `unanswered` mit der Frage, die Seite
  zeigt „Rückfrage ohne Antwort: …“; das Kind ging mit einer Annahme weiter und Verksted sagt
  das. Ohne Viewer stellt Hermes die Frage gar nicht, die Hooks sehen sie also nicht (k14). Weder
  Plugin noch Hauptagent haben etwas beantwortet.

### Q Zwei Rückfragen gleichzeitig, in umgekehrter Reihenfolge beantwortet

- **§7-Zeile:** „Zwei Sessions mit gleichzeitigen Rückfragen“.
- **Linux-Stand-in:**
  `test_19_two_concurrent_rueckfragen_are_answered_in_reverse_order_each_reaching_its_own_run`.
- **Schritte:** zwei Läufe in zwei Ordnern (`work`, `work2`) starten, jeder mit einer Rückfrage
  (*„What is the project called? Write it into name.txt“*). Beide Kinder mit „Session öffnen“
  öffnen. Erst die Frage des zweiten Laufs beantworten (`zwei`), dann die des ersten (`eins`).
  **Alles innerhalb von 90 s** (Szenario B), sonst läuft eine Frage ab.
- **Erwartet:** `work\name.txt` enthält `eins`, `work2\name.txt` enthält `zwei`; jedes Ergebnis
  nennt nur seine eigene Antwort.

### R Ergebnisausgaben: not_found, outside_workspace, Junction-Ausbruch; kein Block

- **Entwurf:** §4 Schritt 5 (Ergebnis mit Zusammenfassung und Ausgabepfaden).
- **Linux-Stand-ins:** `test_16_the_result_block_is_checked_against_the_workspace_root`,
  `test_22_no_result_block_is_reported_missing_although_the_file_exists`,
  `test_23_an_unclosed_result_block_is_reported_unparsable`; Windows-Regeln auf `ntpath` in
  `tests/agent/test_result.py` (simuliert).
- **Schritte:** `C:\verksted k4` als Arbeitsbereich registrieren (wie I Schritt 5) und die
  Junction `work\out` → `C:\verksted-k4-outside` aus I behalten. Lauf in
  `C:\verksted k4\Ärger\work` mit dem Auftrag *„write `notes.md`; in your closing block list
  `notes.md`, `ghost.md`, `C:\verksted-k4-outside\secret.txt`, `out\secret.txt` and
  `C:\Windows\win.ini`“*. Dann ein Lauf mit *„write `plain.md` and answer in one sentence, no
  block“*.
- **Erwartet:** `outputs` enthält nur `notes.md` (relativer Pfad, Größe, Zeit); `missing` hat
  `ghost.md` `not_found` und `outside_workspace` für das Geheimnis (absolut), den Junction-Pfad
  und `win.ini` (laufwerksrelativ oder UNC: `bad_path`); die Seite listet „→ notes.md“ und
  „✗ … (Grund)“. Zweiter Lauf: `result_block: missing`, keine Ausgaben, obwohl `plain.md`
  existiert; die Seite sagt „kein Ergebnisblock“. Schreibvarianten (`NOTES.MD`), 8.3-Namen und
  `\\?\`-Formen: notieren, was passiert.

### S Schlankes Profil (MCP) und ein veralteter Desktop-Teil nach einem Update

- **§7-Zeile:** „Schlankes Profil: Nicht benötigte MCP-Server werden nicht zusätzlich gestartet“.
- **Linux-Stand-ins:** `test_lean_profile_starts_no_unneeded_mcp`,
  `test_fat_profile_mcp_toolset_is_dropped_but_the_server_still_runs`. Der veraltete
  Desktop-Teil hat **keinen** Linux-Stand-in; `tests/agent/test_package.py` prüft nur, dass
  beide Manifeste dieselbe Version tragen.
- **Schritte (MCP):** in der Wegwerf-`config.yaml` unter `mcp_servers:` einen Server eintragen,
  der beim Start eine Zeile in eine Datei schreibt (ein `python -c`, das an
  `D:\verksted-k4\spawn.txt` anhängt und dann stdin liest), mit `enabled: false`; Gateway neu
  starten (`hermes gateway restart --detach`; scheitert es: stoppen, §0.3 „nicht greift“); Lauf mit
  `toolsets: [file]`. Mit `enabled: true` wiederholen.
- **Erwartet (MCP):** ausgeschaltet: `spawn.txt` wird nie geschrieben, das Kind hat kein
  MCP-Tool. Eingeschaltet: der Server startet einmal mit dem Gateway (eine Zeile), der Lauf wird
  nicht abgelehnt, das Kind bekommt seine Tools nicht (die Liste ist strikt und trägt `no_mcp`),
  und der Lauf startet keinen zweiten Prozess. Ob Windows für den Server ein Konsolenfenster
  zeigt: notieren.
- **Schritte (veralteter Teil):** Build 1 installieren, Desktop-Teil einschalten, einmal laufen
  lassen. Auf Build 2 aktualisieren wie in §0.4, **ohne** `desktop-plugins\verksted` zu löschen,
  Rescan, dann
  `(Get-FileHash "$env:HERMES_HOME\plugins\verksted\desktop\plugin.js").Hash` mit dem Hash von
  `$env:HERMES_HOME\desktop-plugins\verksted\plugin.js` vergleichen. Mit dem Löschschritt
  wiederholen.
- **Erwartet (veralteter Teil):** notieren, ob die Hashes nach bloßem Überschreiben abweichen
  (der Desktop behält seine Kopie, solange die mtime aktuell aussieht) und dass sie nach Löschen
  und Rescan gleich sind; dazu `hermes plugins doctor` und ob es die veraltete Kopie meldet. Ein
  Lauf, den ein veralteter Teil gestartet hat, ist nicht vertrauenswürdig; der Bericht nennt den
  Build beider Hälften.

## Nicht abgedeckt

Das echte Entladen eines Fensters, das `dispose` des Desktop-Teils auslöst (der Claim eines
Laufs käme sofort zurück statt nach der 180-s-Lease: beobachten, ob ein zweites Fenster einen
Lauf Sekunden nach dem Schließen des ersten übernimmt, Szenario D), ein Desktop-Neustart während
`send_waiting`, und alles in den Windows-Pfadzeilen, was `ntpath` nur simuliert. Das bleibt offen.

## Ergebnisse

| Szenario | Windows-Build | Ergebnis | Notiz |
| - | - | - | - |
| A | | | |
| B (B1 / B2) | | | |
| C | | | |
| D | | | |
| E | | | |
| F | | | |
| **Zweite Sitzung** | | | |
| G | | | |
| H | | | |
| I | | | |
| J | | | |
| K | | | nicht unterstützt, nicht gefahren (C3 a) |
| L | | | |
| M | | | |
| N | | | |
| O | | | |
| P | | | |
| Q | | | |
| R | | | |
| S | | | |
