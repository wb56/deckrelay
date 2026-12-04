# Contributing

Danke fur dein Interesse an DeckRelay.

## Aktueller Projektmodus

DeckRelay 1.0.0 ist stabil veröffentlicht. Die nächste reguläre Entwicklungslinie ist
DeckRelay 2.0. Fehlerberichte, Funktionsvorschläge und externe Code-Beiträge sind
willkommen.

## Was wir aktuell gerne annehmen

- Bug Reports
- Verstandnisfragen und Missverstandnisse in der Bedienung
- Funktionswunsche (Wunsche)

Bitte nutze dafur die Issue-Templates im Reiter "Issues".

## Pull Requests

- Größere Änderungen vorab über ein Issue oder einen konkreten Entwicklungsauftrag
  abstimmen.
- Einen thematisch fokussierten Branch verwenden und zusammengehörende Änderungen
  sinnvoll in einem Pull Request bündeln. Kein eigener PR für jede Kleinigkeit.
- Architektur `UI → Controller → Service → Repository → SQLite` einhalten.
- Datenbankänderungen ausschließlich über vorwärtskompatible Migrationen umsetzen.
- Musik- und andere Mediendateien niemals verändern, verschieben oder mitliefern.
- Blockierende Datei-, Datenbank- und Audioarbeit gehört nicht in den GUI-Thread.
- Neue Audiofunktionen müssen mit einem Fake-Backend testbar sein.
- Code und Bezeichner sind englisch, sichtbare UI-Texte deutsch.
- Codex implementiert und prüft seine Änderungen. Copilot wird nur bei Bedarf für
  schreibgeschützte Analyse oder Review im Ask-Modus genutzt, insbesondere bei komplexen
  oder risikoreichen Änderungen.
- Prüfungen nach Umfang und Risiko für die zusammengehörenden Änderungen auswählen;
  nicht nach jedem Zwischenschritt testen. Vorhandene Tests nutzen und neue Tests nur
  ergänzen, wenn sie konkreten Nutzen bringen, etwa bei fehleranfälliger Logik oder Bugs.
- Reine Prosa benötigt grundsätzlich weder Programmtests noch ein gesondertes Code-Review.
  Ausführbare Konfiguration, Skripte und Infrastruktur entsprechend ihrer Wirkung prüfen.
- Bei Python-Änderungen die betroffenen T1-/T2-Tests und statischen Prüfungen ausführen:
  `.\.venv\Scripts\python.exe -m ruff check src tests`,
  `.\.venv\Scripts\python.exe -m black --check src tests` und
  `.\.venv\Scripts\python.exe -m mypy src\party_player`.
- CI prüft die betroffenen Bereiche automatisch (T3). Erfolgreiche lokale Prüfungen und CI-Läufe
  ohne sachlichen Anlass nicht wiederholen. Keine lokale Vollsuite nur zur CI-Dopplung.
  Nach einem Merge liefert T4 einen schlanken Statusnachweis auf `main` und nutzt die
  PR-Evidenz weiter; dabei laufen keine Programmtests erneut.

## Auswahl der CI-Prüfungen

Der Workflow `Windows quality gates` startet bei jedem PR und schließt immer mit dem
verlangten Sammelcheck `quality` ab. Schutzregeln bleiben unverändert.
Auch `Invoke-DevPr.ps1 gates` verlangt einen erfolgreichen `quality`-Check und akzeptiert
nur dann absichtlich übersprungene Jobs `static`, `tests` und `real-formats`.

| Änderung | Automatische Prüfung im PR |
| --- | --- |
| Markdown, Dokumentationstext und Dokumentationsbilder | Keine Programmtests oder Python-Prüfungen |
| GUI | GUI-Gruppe und vorhandener Test zum geänderten Modul; Python-Prüfungen |
| Audio/Cue | Audio-/Cue-Gruppe und vorhandener Modultest; Python-Prüfungen |
| Datenbank/Migration/Repository/Backup | Datenbank-Gruppe und vorhandener Modultest; Python-Prüfungen |
| Andere Module mit passendem Test | Modultest und Auswahlregression; Python-Prüfungen |
| Einzelne Testdatei | Diese Testdatei; Python-Prüfungen |
| CI/Testwerkzeuge | Gezielte Auswahl-/Runner-Tests, gegebenenfalls PR-Werkzeugtests |
| Gemeinsame Fixtures, Abhängigkeiten oder nicht zuordenbare Änderungen | Breite Suite ohne echte Formate als sichere Rückfallebene |
| FFmpeg-Decoder/Prozessanbindung oder echte Formattests | Zusätzlich echte Formattests mit FFmpeg/FFprobe |

Die wenigen Gruppen stehen in `scripts/test-groups.psd1`; die einfache Auswahl in
`scripts/Select-CiTests.ps1`. Mehrere Bereiche werden vereinigt und doppelte Testpfade
entfernt. Audio-/Cue- und GUI-Tests installieren für sich kein FFmpeg. Nur der Job
`real-formats` installiert FFmpeg, wenn Decoder-/Formatverarbeitung betroffen ist.
Ein geänderter Test ohne sein produktives Modul zieht keine weitere Bereichsgruppe nach.
Bei neuen Modulen und bereichsübergreifenden Verträgen im PR prüfen, ob die automatische
Auswahl ausreicht. Die Rückfallebene ist für unklare Auswirkungen bewusst breit.

Auf `main` läuft nur die Auswahl mit dem abschließenden `quality`-Status, ohne erneute
Programmtests oder Toolinstallation. Die erfolgreiche PR-Evidenz wird wiederverwendet;
dieser Main-Status ist keine erneute funktionale Abnahme. Für einen notwendigen Volltest
oder vor einem Release den Workflow über **Run workflow** auf dem gewünschten Branch
starten: Dann laufen statische Prüfungen, alle Tests und echte Formate mit FFmpeg.
Keine Vollsuite allein zur Bestätigung bereits erfolgreicher gleichwertiger Prüfungen.

Für lokale Testläufe ist `scripts\Invoke-DevTests.ps1` der bevorzugte Einstieg:

```powershell
# T1: explizite Datei/Node-ID und optional ein pytest-Ausdruck
.\scripts\Invoke-DevTests.ps1 quick -Tests tests/test_queue_controller.py -Keyword "enqueue"

# Aktuelle Gruppen zuerst aus scripts/test-groups.psd1 lesen
.\scripts\Invoke-DevTests.ps1 regression -Group <gruppe-aus-test-groups.psd1>

# Vollständiger pytest-Lauf
.\scripts\Invoke-DevTests.ps1 full
```

Das Skript verwendet ausschließlich die Projekt-Venv, zeigt eine kurze Zusammenfassung und
speichert die vollständige Ausgabe unter `logs/dev-tests/`. Die Profile ersetzen weder die
für die Änderung relevanten statischen Prüfungen noch die verbindlichen CI-Gates.

Direkte Pytest-Aufrufe sind nur für Fälle vorgesehen, die der Runner nicht passend
abbildet, und verwenden immer `--tb=short -x --no-header --no-summary` sowie die kleinste
sinnvolle Testauswahl. Für gezielte Fehlerdiagnostik dient die vollständige Ausgabe im
Testlog; erfolgreiche Läufe, Vollsuite und CI werden nicht ohne technischen Anlass
wiederholt.

Der Pull Request soll Zweck, zugehöriges Issue, Risiken und den Testnachweis nennen.

## Deterministische PR-Automatisierung

`scripts/Invoke-DevPr.ps1` ist der bevorzugte Einstieg für die unterstützten Git- und
GitHub-Schritte `status`, `validate`, `commit`, `publish`, `gates`, `preflight`, `merge`
und `cleanup`.
Es führt sie einzeln und fail-closed aus. Jeder Aufruf schreibt ein kompaktes
Sicherheitsprotokoll nach `logs/dev-pr/`; dieses enthält nur Aktions-/Operationsnamen und
Exit-Codes, keine vollständige Prozessausgabe. Die Konsole zeigt nur Status, Ergebnis und
Logpfad. Das Skript setzt `safe.directory` ausschließlich für den jeweiligen Git-Aufruf
und ändert keine globale Git-Konfiguration.

```powershell
# Übersicht und lokale Vorbedingungen
.\scripts\Invoke-DevPr.ps1 -Action status
.\scripts\Invoke-DevPr.ps1 -Action validate

# Nur die genannten Dateien committen und den Branch veröffentlichen
.\scripts\Invoke-DevPr.ps1 -Action commit -Files scripts/Invoke-DevPr.ps1,tests/test_dev_pr_script.py -Message "Add deterministic PR automation"
.\scripts\Invoke-DevPr.ps1 -Action publish -Repository wb56/deckrelay -PrTitle "Kurzer Zweck" -PrBody "Zweck, Issue, Risiken und Testnachweis"

# Gates immer an den vollständigen, erwarteten Head-SHA binden
.\scripts\Invoke-DevPr.ps1 -Action gates -Repository wb56/deckrelay -PrNumber 54 -ExpectedHeadSha <40-stelliger-sha>

# Technische Mergevorprüfung ohne Merge-Freigabe oder GitHub-Schreibzugriff
.\scripts\Invoke-DevPr.ps1 -Action preflight -Repository wb56/deckrelay -PrNumber 54 -ExpectedHeadSha <40-stelliger-sha>
```

`preflight` prüft technische Mergefähigkeit und meldet bei Erfolg `PREFLIGHT: READY`.
Es führt keinen Merge oder GitHub-Schreibzugriff aus und ist keine Merge-Freigabe.

Der Eigentümer entscheidet über den Merge. Eine Freigabe kann bereits im konkreten
Entwicklungsauftrag enthalten sein; ohne Freigabe bleibt es beim PR. Zusätzliche
Attestierungen, Labels oder standardisierte Freigabekommentare sind nicht erforderlich.
Prüfergebnisse und tatsächliche Merge-Autorisierung werden getrennt bewertet; Reviews
und Freigaben dürfen niemals erfunden oder vorgetäuscht werden.

Ein autorisierter Merge verwendet `-Action merge -ConfirmMerge` mit PR-Nummer und
vollständigem `-ExpectedHeadSha`. Unmittelbar davor prüft das Skript Push-Berechtigung,
offenen PR, Head-SHA, Gates, wirksame Schutzregeln und eindeutige Mergefähigkeit. Der
Merge ist mit `--match-head-commit` an diesen SHA gebunden. GitHubs tatsächlich verlangte
Reviews und Checks bleiben verbindlich; das Skript nutzt keinen Admin-Bypass.

Wiederholte Leseaktionen sind sicher; `commit` meldet ohne Änderungen `NOOP`, `publish`
erkennt einen vorhandenen offenen PR und `cleanup` meldet bei fehlendem Branch `NOOP`.
Die früheren Parameter `-Mode OWNER-APPROVED` beziehungsweise `REVIEW-REQUIRED` entfallen.

Klassische Branch-Protection wird mit einem separaten HTTP-Status-Probe geprüft. Nur ein
eindeutiger HTTP-404 bei fehlgeschlagenem API-Aufruf bedeutet „nicht vorhanden“; 401, 403,
5xx, Netzwerkfehler und widersprüchliche Zustände führen zu `BLOCKED`. Ruleset-Muster
werden nicht lokal nachgebildet. Stattdessen fragt das Skript über GitHubs
branch-spezifischen Endpoint `rules/branches/<basisbranch>` ausschließlich die von GitHub
selbst als wirksam ermittelten Regeln ab. Ist diese Ermittlung nicht möglich, folgt
ebenfalls `BLOCKED`.

Lokale Logs enthalten ausschließlich Aktionsname, freigegebene Werkzeug-/Operationsnamen
und Exit-Codes. Befehlsargumente, API-Antworten sowie Standardausgabe und Fehlerausgabe
externer Werkzeuge werden nicht protokolliert, da sie sensible Daten enthalten können.

`BLOCKED` beendet die Aktion bei schmutzigem Arbeitsbaum, falschem Branch, fehlenden oder
unbekannten Berechtigungen, abweichendem SHA, fehlender Merge-Bestätigung, laufenden Gates,
unklarem Protection-Zustand, Mergekonflikt oder nicht sicher zuordenbarer Bereinigung.
Fehlgeschlagene Gates ergeben `FAIL`. Es gibt weder Force-Push noch `git add .`, direkte
Main-Commits, Schutzregeländerungen oder eine automatische Freigabe. `cleanup` löscht nur
einen lokalen `feature/*`-Branch, der bereits in `main` enthalten und an keinen Worktree
gebunden ist. Es entfernt weder Worktrees noch Remote-Branches. Diese Schritte erfolgen
bei Bedarf bewusst und manuell, ausschließlich nach erfolgreichem Main-Gate für den
Merge-Commit oder ausdrücklich dokumentiertem `n/a`, sauberer Zuordnung und ohne Force.

## Lizenz der Beiträge

Mit dem Einreichen eines Beitrags erklärst du, dass du ihn unter derselben Lizenz
wie DeckRelay bereitstellst: GNU General Public License v3.0 oder später
(`GPL-3.0-or-later`). Reiche ausschließlich Code und Ressourcen ein, für die du die
erforderlichen Rechte besitzt und deren Lizenz mit dem Projekt vereinbar ist.

## Hinweise fur gute Meldungen

- Beschreibe das beobachtete Verhalten klar und kurz.
- Notiere die verwendete Version (Tag/Release) und dein Betriebssystem.
- Fur Fehler: Schritte zur Reproduktion, erwartetes Verhalten, tatsachliches Verhalten.
- Wenn vorhanden, relevante Auszuge aus Diagnoseberichten aus `diagnostics/`.

## Sicherheit

Keine sensiblen Daten (z. B. private Dateipfade, Zugangsdaten, personenbezogene Daten) in Issues posten.
