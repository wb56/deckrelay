# Contributing

Danke fur dein Interesse an DeckRelay.

## Aktueller Projektmodus

DeckRelay 1.0.0 ist stabil verÃ¶ffentlicht. Die nÃ¤chste regulÃ¤re Entwicklungslinie ist
DeckRelay 2.0. Fehlerberichte, FunktionsvorschlÃ¤ge und externe Code-BeitrÃ¤ge sind
willkommen.

## Was wir aktuell gerne annehmen

- Bug Reports
- Verstandnisfragen und Missverstandnisse in der Bedienung
- Funktionswunsche (Wunsche)

Bitte nutze dafur die Issue-Templates im Reiter "Issues".

## Pull Requests

- GrÃ¶ÃŸere Ã„nderungen vorab Ã¼ber ein Issue oder einen konkreten Entwicklungsauftrag
  abstimmen.
- Einen thematisch fokussierten Branch verwenden und zusammengehÃ¶rende Ã„nderungen
  sinnvoll in einem Pull Request bÃ¼ndeln. Kein eigener PR fÃ¼r jede Kleinigkeit.
- Architektur `UI â†’ Controller â†’ Service â†’ Repository â†’ SQLite` einhalten.
- DatenbankÃ¤nderungen ausschlieÃŸlich Ã¼ber vorwÃ¤rtskompatible Migrationen umsetzen.
- Musik- und andere Mediendateien niemals verÃ¤ndern, verschieben oder mitliefern.
- Blockierende Datei-, Datenbank- und Audioarbeit gehÃ¶rt nicht in den GUI-Thread.
- Neue Audiofunktionen mÃ¼ssen mit einem Fake-Backend testbar sein.
- Code und Bezeichner sind englisch, sichtbare UI-Texte deutsch.
- Codex implementiert und prÃ¼ft seine Ã„nderungen. Copilot wird nur bei Bedarf fÃ¼r
  schreibgeschÃ¼tzte Analyse oder Review im Ask-Modus genutzt, insbesondere bei komplexen
  oder risikoreichen Ã„nderungen.
- PrÃ¼fungen nach Umfang und Risiko fÃ¼r die zusammengehÃ¶renden Ã„nderungen auswÃ¤hlen;
  nicht nach jedem Zwischenschritt testen. Vorhandene Tests nutzen und neue Tests nur
  ergÃ¤nzen, wenn sie konkreten Nutzen bringen, etwa bei fehleranfÃ¤lliger Logik oder Bugs.
- Reine Prosa benÃ¶tigt grundsÃ¤tzlich weder Programmtests noch ein gesondertes Code-Review.
  AusfÃ¼hrbare Konfiguration, Skripte und Infrastruktur entsprechend ihrer Wirkung prÃ¼fen.
- Bei Python-Ã„nderungen die betroffenen T1-/T2-Tests und statischen PrÃ¼fungen ausfÃ¼hren:
  `.\.venv\Scripts\python.exe -m ruff check src tests`,
  `.\.venv\Scripts\python.exe -m black --check src tests` und
  `.\.venv\Scripts\python.exe -m mypy src\party_player`.
- CI prÃ¼ft die betroffenen Bereiche automatisch (T3). Erfolgreiche lokale PrÃ¼fungen und CI-LÃ¤ufe
  ohne sachlichen Anlass nicht wiederholen. Keine lokale Vollsuite nur zur CI-Dopplung.
  Nach einem Merge liefert T4 einen schlanken Statusnachweis auf `main` und nutzt die
  PR-Evidenz weiter; dabei laufen keine Programmtests erneut.

## Auswahl der CI-PrÃ¼fungen

Der Workflow `Windows quality gates` startet bei jedem PR und schlieÃŸt immer mit dem
verlangten Sammelcheck `quality` ab. Schutzregeln bleiben unverÃ¤ndert.

| Ã„nderung | Automatische PrÃ¼fung im PR |
| --- | --- |
| Markdown, Dokumentationstext und Dokumentationsbilder | Keine Programmtests oder Python-PrÃ¼fungen |
| GUI | GUI-Gruppe und vorhandener Test zum geÃ¤nderten Modul; Python-PrÃ¼fungen |
| Audio/Cue | Audio-/Cue-Gruppe und vorhandener Modultest; Python-PrÃ¼fungen |
| Datenbank/Migration/Repository/Backup | Datenbank-Gruppe und vorhandener Modultest; Python-PrÃ¼fungen |
| Andere Module mit passendem Test | Modultest und Auswahlregression; Python-PrÃ¼fungen |
| Einzelne Testdatei | Diese Testdatei; Python-PrÃ¼fungen |
| CI/Testwerkzeuge | Gezielte Auswahl-/Runner-Tests, gegebenenfalls PR-Werkzeugtests |
| Gemeinsame Fixtures, AbhÃ¤ngigkeiten oder nicht zuordenbare Ã„nderungen | Breite Suite ohne echte Formate als sichere RÃ¼ckfallebene |
| FFmpeg-Decoder/Prozessanbindung oder echte Formattests | ZusÃ¤tzlich echte Formattests mit FFmpeg/FFprobe |

Die wenigen Gruppen stehen in `scripts/test-groups.psd1`; die einfache Auswahl in
`scripts/Select-CiTests.ps1`. Mehrere Bereiche werden vereinigt und doppelte Testpfade
entfernt. Audio-/Cue- und GUI-Tests installieren fÃ¼r sich kein FFmpeg. Nur der Job
`real-formats` installiert FFmpeg, wenn Decoder-/Formatverarbeitung betroffen ist.
Ein geÃ¤nderter Test ohne sein produktives Modul zieht keine weitere Bereichsgruppe nach.
Bei neuen Modulen und bereichsÃ¼bergreifenden VertrÃ¤gen im PR prÃ¼fen, ob die automatische
Auswahl ausreicht. Die RÃ¼ckfallebene ist fÃ¼r unklare Auswirkungen bewusst breit.

Auf `main` lÃ¤uft nur die Auswahl mit dem abschlieÃŸenden `quality`-Status, ohne erneute
Programmtests oder Toolinstallation. Die erfolgreiche PR-Evidenz wird wiederverwendet;
dieser Main-Status ist keine erneute funktionale Abnahme. FÃ¼r einen notwendigen Volltest
oder vor einem Release den Workflow Ã¼ber **Run workflow** auf dem gewÃ¼nschten Branch
starten: Dann laufen statische PrÃ¼fungen, alle Tests und echte Formate mit FFmpeg.
Keine Vollsuite allein zur BestÃ¤tigung bereits erfolgreicher gleichwertiger PrÃ¼fungen.

FÃ¼r lokale TestlÃ¤ufe ist `scripts\Invoke-DevTests.ps1` der bevorzugte Einstieg:

```powershell
# T1: explizite Datei/Node-ID und optional ein pytest-Ausdruck
.\scripts\Invoke-DevTests.ps1 quick -Tests tests/test_queue_controller.py -Keyword "enqueue"

# Aktuelle Gruppen zuerst aus scripts/test-groups.psd1 lesen
.\scripts\Invoke-DevTests.ps1 regression -Group <gruppe-aus-test-groups.psd1>

# VollstÃ¤ndiger pytest-Lauf
.\scripts\Invoke-DevTests.ps1 full
```

Das Skript verwendet ausschlieÃŸlich die Projekt-Venv, zeigt eine kurze Zusammenfassung und
speichert die vollstÃ¤ndige Ausgabe unter `logs/dev-tests/`. Die Profile ersetzen weder die
fÃ¼r die Ã„nderung relevanten statischen PrÃ¼fungen noch die verbindlichen CI-Gates.

Direkte Pytest-Aufrufe sind nur fÃ¼r FÃ¤lle vorgesehen, die der Runner nicht passend
abbildet, und verwenden immer `--tb=short -x --no-header --no-summary` sowie die kleinste
sinnvolle Testauswahl. FÃ¼r gezielte Fehlerdiagnostik dient die vollstÃ¤ndige Ausgabe im
Testlog; erfolgreiche LÃ¤ufe, Vollsuite und CI werden nicht ohne technischen Anlass
wiederholt.

Der Pull Request soll Zweck, zugehÃ¶riges Issue, Risiken und den Testnachweis nennen.

## Deterministische PR-Automatisierung

`scripts/Invoke-DevPr.ps1` ist der bevorzugte Einstieg fÃ¼r die unterstÃ¼tzten Git- und
GitHub-Schritte `status`, `validate`, `commit`, `publish`, `gates`, `preflight`, `merge`
und `cleanup`.
Es fÃ¼hrt sie einzeln und fail-closed aus. Jeder Aufruf schreibt ein kompaktes
Sicherheitsprotokoll nach `logs/dev-pr/`; dieses enthÃ¤lt nur Aktions-/Operationsnamen und
Exit-Codes, keine vollstÃ¤ndige Prozessausgabe. Die Konsole zeigt nur Status, Ergebnis und
Logpfad. Das Skript setzt `safe.directory` ausschlieÃŸlich fÃ¼r den jeweiligen Git-Aufruf
und Ã¤ndert keine globale Git-Konfiguration.

```powershell
# Ãœbersicht und lokale Vorbedingungen
.\scripts\Invoke-DevPr.ps1 -Action status
.\scripts\Invoke-DevPr.ps1 -Action validate

# Nur die genannten Dateien committen und den Branch verÃ¶ffentlichen
.\scripts\Invoke-DevPr.ps1 -Action commit -Files scripts/Invoke-DevPr.ps1,tests/test_dev_pr_script.py -Message "Add deterministic PR automation"
.\scripts\Invoke-DevPr.ps1 -Action publish -Repository wb56/deckrelay -PrTitle "Kurzer Zweck" -PrBody "Zweck, Issue, Risiken und Testnachweis"

# Gates immer an den vollstÃ¤ndigen, erwarteten Head-SHA binden
.\scripts\Invoke-DevPr.ps1 -Action gates -Repository wb56/deckrelay -PrNumber 54 -ExpectedHeadSha <40-stelliger-sha>

# Technische MergevorprÃ¼fung ohne Merge-Freigabe oder GitHub-Schreibzugriff
.\scripts\Invoke-DevPr.ps1 -Action preflight -Repository wb56/deckrelay -PrNumber 54 -ExpectedHeadSha <40-stelliger-sha>
```

`preflight` prÃ¼ft technische MergefÃ¤higkeit und meldet bei Erfolg `PREFLIGHT: READY`.
Es fÃ¼hrt keinen Merge oder GitHub-Schreibzugriff aus und ist keine Merge-Freigabe.

Der EigentÃ¼mer entscheidet Ã¼ber den Merge. Eine Freigabe kann bereits im konkreten
Entwicklungsauftrag enthalten sein; ohne Freigabe bleibt es beim PR. ZusÃ¤tzliche
Attestierungen, Labels oder standardisierte Freigabekommentare sind nicht erforderlich.
PrÃ¼fergebnisse und tatsÃ¤chliche Merge-Autorisierung werden getrennt bewertet; Reviews
und Freigaben dÃ¼rfen niemals erfunden oder vorgetÃ¤uscht werden.

Ein autorisierter Merge verwendet `-Action merge -ConfirmMerge` mit PR-Nummer und
vollstÃ¤ndigem `-ExpectedHeadSha`. Unmittelbar davor prÃ¼ft das Skript Push-Berechtigung,
offenen PR, Head-SHA, Gates, wirksame Schutzregeln und eindeutige MergefÃ¤higkeit. Der
Merge ist mit `--match-head-commit` an diesen SHA gebunden. GitHubs tatsÃ¤chlich verlangte
Reviews und Checks bleiben verbindlich; das Skript nutzt keinen Admin-Bypass.

Wiederholte Leseaktionen sind sicher; `commit` meldet ohne Ã„nderungen `NOOP`, `publish`
erkennt einen vorhandenen offenen PR und `cleanup` meldet bei fehlendem Branch `NOOP`.
Die frÃ¼heren Parameter `-Mode OWNER-APPROVED` beziehungsweise `REVIEW-REQUIRED` entfallen.

Klassische Branch-Protection wird mit einem separaten HTTP-Status-Probe geprÃ¼ft. Nur ein
eindeutiger HTTP-404 bei fehlgeschlagenem API-Aufruf bedeutet â€žnicht vorhandenâ€œ; 401, 403,
5xx, Netzwerkfehler und widersprÃ¼chliche ZustÃ¤nde fÃ¼hren zu `BLOCKED`. Ruleset-Muster
werden nicht lokal nachgebildet. Stattdessen fragt das Skript Ã¼ber GitHubs
branch-spezifischen Endpoint `rules/branches/<basisbranch>` ausschlieÃŸlich die von GitHub
selbst als wirksam ermittelten Regeln ab. Ist diese Ermittlung nicht mÃ¶glich, folgt
ebenfalls `BLOCKED`.

Lokale Logs enthalten ausschlieÃŸlich Aktionsname, freigegebene Werkzeug-/Operationsnamen
und Exit-Codes. Befehlsargumente, API-Antworten sowie Standardausgabe und Fehlerausgabe
externer Werkzeuge werden nicht protokolliert, da sie sensible Daten enthalten kÃ¶nnen.

`BLOCKED` beendet die Aktion bei schmutzigem Arbeitsbaum, falschem Branch, fehlenden oder
unbekannten Berechtigungen, abweichendem SHA, fehlender Merge-BestÃ¤tigung, laufenden Gates,
unklarem Protection-Zustand, Mergekonflikt oder nicht sicher zuordenbarer Bereinigung.
Fehlgeschlagene Gates ergeben `FAIL`. Es gibt weder Force-Push noch `git add .`, direkte
Main-Commits, SchutzregelÃ¤nderungen oder eine automatische Freigabe. `cleanup` lÃ¶scht nur
einen lokalen `feature/*`-Branch, der bereits in `main` enthalten und an keinen Worktree
gebunden ist. Es entfernt weder Worktrees noch Remote-Branches. Diese Schritte erfolgen
bei Bedarf bewusst und manuell, ausschlieÃŸlich nach erfolgreichem Main-Gate fÃ¼r den
Merge-Commit oder ausdrÃ¼cklich dokumentiertem `n/a`, sauberer Zuordnung und ohne Force.

## Lizenz der BeitrÃ¤ge

Mit dem Einreichen eines Beitrags erklÃ¤rst du, dass du ihn unter derselben Lizenz
wie DeckRelay bereitstellst: GNU General Public License v3.0 oder spÃ¤ter
(`GPL-3.0-or-later`). Reiche ausschlieÃŸlich Code und Ressourcen ein, fÃ¼r die du die
erforderlichen Rechte besitzt und deren Lizenz mit dem Projekt vereinbar ist.

## Hinweise fur gute Meldungen

- Beschreibe das beobachtete Verhalten klar und kurz.
- Notiere die verwendete Version (Tag/Release) und dein Betriebssystem.
- Fur Fehler: Schritte zur Reproduktion, erwartetes Verhalten, tatsachliches Verhalten.
- Wenn vorhanden, relevante Auszuge aus Diagnoseberichten aus `diagnostics/`.

## Sicherheit

Keine sensiblen Daten (z. B. private Dateipfade, Zugangsdaten, personenbezogene Daten) in Issues posten.
