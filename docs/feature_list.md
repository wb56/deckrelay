# DeckRelay – verbindlicher Funktionsumfang

Stand: 8. Dezember 2026, Abgleich mit `DeckRelay/main` auf `d6d4e5d`

Dieses Dokument ist die verbindliche Abgrenzung des Funktionsumfangs für DeckRelay
2.0, 2.1 und 3.0. Historische Phasen-, Beta- und Abnahmedokumente bleiben als
Zeitaufnahmen erhalten; bei Aussagen zum heutigen Planungsstand hat diese Liste
Vorrang.

**Statusbegriffe:** *Implementiert* bedeutet, dass die Funktion vorhanden ist;
*automatisiert getestet* bezeichnet ausschließlich die durch Tests abgedeckten
Fälle. *Manuell geprüft* und *real abgenommen* gelten nur für den jeweils ausdrücklich
dokumentierten Umfang und ersetzen keine weitergehende Freigabe. *Noch offen* bezeichnet
eine ausstehende reale Prüfung oder noch fehlende Funktion, wie jeweils angegeben.
Die unten genannten Tests wurden für diesen Dokumentationsabgleich gelesen, nicht
erneut ausgeführt. Historische Testergebnisse sind Nachweise ihres damaligen Stands.

Zuverlässige Wiedergabe ist keine aufschiebbare Komfortfunktion. Fehler wie ein nicht
mehr ladendes Deck, eine nicht reaktivierbare Automatik, Audioaussetzer oder unklare
Betriebszustände müssen vor einer stabilen Freigabe behoben sein. Der inzwischen in der
2.0-Entwicklung entstandene Notfall- und Recovery-Unterbau wird deshalb als notwendige
Stabilitätsbasis behandelt und nicht als Grund, bekannte Wiedergabefehler auf eine
spätere Version zu verschieben.

## Verbindliche Versionsgrenze

| Version | Verbindlicher Umfang |
| --- | --- |
| 2.0 | Vorhandenen Wiedergabe-, Notfall-, Cue-, Lautheits- und GUI-Unterbau real abnehmen; verständliche regelbasierte Musik- und Queue-Planung vervollständigen; Session-Historie und belastbare Wiederaufnahme nach Absturz vervollständigen; anschließend Release- und Langzeitfreigabe. |
| 2.1 oder später | Betriebsprofile, Veranstaltungscheck und Konfigurationssicherheit sowie die vollständige erweiterte Wunsch- und Queue-Bedienung. Vorhandene technische Grundlagen dafür dürfen früher bestehen, machen den Produktbereich aber noch nicht fertig. |
| 3.0 | Beatmatching, Beatgrid und tonhöhenerhaltendes Time-Stretching. Ferner nur nach eigener Produktentscheidung: mehr als zwei Decks, Netzwerk-/Web-Fernsteuerung, Aufnahme, Streaming, DMX, Online-Musikdienste, KI-Empfehlungen und eine allgemeine Plugin-Schnittstelle. |

## Die fünf Schwerpunkte von DeckRelay 2.0

### 1. Notfallbetrieb und Wiederherstellung

Vorhanden:

- Deck- und System-Gesundheitszustände, Stall- und Fehlererkennung;
- lokale, vorab validierte Notfallplaylist sowie sichere Übergabe;
- isolierte Reparatur eines Deck-Backends ohne Stopp des gesunden Decks;
- Recovery-Strategien für Fortsetzen, Neustart, Überspringen und Notfalltitel;
- Ein-Deck-Betrieb, begrenzte automatische Ersatzwahl und manueller Rückfall;
- getrennte Sicherheits-Mutes, einschließlich Emergency und Panic;
- verständliche Recovery-Zustände, Fehlercodes, Audit- und Diagnoseinformationen;
- bedienergeführte globale Geräte-/Backend-Recovery als letzte Eskalationsstufe.

Automatisierte Abdeckung besteht unter anderem in `tests/test_audio_recovery.py`,
`tests/test_recovery_escalation.py` und `tests/test_main_controller.py` für isolierte
Recovery, sichere Ersatzsuche, manuellen Rückfall und Rückkehr zur Automatik.
Die [reale VLC-/Geräteabnahme](development/automatic-playback-emergency-recovery.md)
vom 1./2. September 2026 bestätigt mit LibVLC 3.0.23 unter anderem Lade-/Dekodierfehler,
begrenzte Fehlversuche, fehlenden Ersatz, manuellen Eingriff und Shutdown; das gesunde
Deck spielte hörbar weiter. Laufzeitfehler und gleichzeitiger Ausfall beider Decks
wurden nur eingeschränkt real geprüft. Das ist keine allgemeine Gerätefreigabe.

Für 2.0 noch erforderlich:

- reale Langzeit- und Veranstaltungsabnahme der automatischen Fehlererkennung,
  isolierten Recovery, Notfallübergabe und Rückkehr zur Automatik;
- reale Abnahme von USB-/Audiogeräteverlust und der ausdrücklich bedienergeführten
  globalen Recovery;
- Freigabe darf keine bekannte reproduzierbare Wiedergabeunterbrechung offenlassen.

### 2. Lautheitsanalyse und Cue-Punkte

Vorhanden:

- ReplayGain-Auswertung, eigene Lautheitsanalyse, Datenbankpersistenz, Zielpegel,
  Headroom, vorab berechnete Peak-/True-Peak-Begrenzung und manuelle Korrektur;
- Hintergrund- und Stapelanalyse sowie Anzeige von Analysequelle und -zustand;
- automatische Signal-/Stillegrenzen, manuelle und persistente Cue In/Cue Out,
  titel- und queuebezogene Fade-Dauer sowie wirksame Cue-Snapshots;
- Cue- und Übergangsvorschau ohne Eingriff in Queue, History oder On-Air-Decks;
- sichere Behandlung kurzer Titel und Warnungen bei ungeeigneten Grenzen;
- kontextbezogene Tempoanalyse als Planungsmetadatum, ausdrücklich ohne
  Beat-Synchronisierung.

Automatisierte Abdeckung besteht unter anderem in `tests/test_loudness.py`,
`tests/test_loudness_playback.py`, `tests/test_cue_points.py`,
`tests/test_cue_analysis_service.py` und `tests/test_transition_controller.py`.
Die Verträge beschreiben [Lautheitsnormalisierung](loudness_normalization.md) und
[automatische Cue-Analyse](automatic_cue_analysis.md); daraus folgt keine Hörabnahme.
Ein samplegenauer Laufzeit-Limiter ist im VLC-Backend nicht verfügbar; die
Gain-Begrenzung darf nicht als solche Fähigkeit ausgelegt werden.

Für 2.0 noch erforderlich:

- reale Hörabnahme von Lautheit, Clip-Schutz, Cue-Grenzen und Crossfades mit
  repräsentativem MP3-/FLAC-Material;
- Langzeitabnahme der Hintergrundanalyse und der unabhängigen Normalisierung beider
  Decks;
- individuelle Fade-Kurven sowie eine ausdrücklich unterschiedliche Lautheitsbehandlung
  von Musik, Jingles und Sprache sind nicht als vollständige Funktionen belegt und für
  2.0 noch zu entwickeln.

### 3. Regelbasierte Musikauswahl und Queue-Planung

Vorhanden:

- deterministische, GUI-unabhängige Auswahlregeln und strukturierte Ablehnungsgründe;
- Titel-/Interpretensperren, Titel- und Interpreten-Wiederholungsschutz;
- Prüfung von Dateiverfügbarkeit, Metadaten, Eignung und Kurztiteln;
- unterschiedliche Queue-Quellen einschließlich manuell, Gastwunsch, automatisch,
  Playlist und Notfall; Verzeichnisimporte werden derzeit als Playlistquelle
  normalisiert;
- Prioritäten, sichere Regelentspannung, Abbruch bei fehlendem Kandidaten sowie
  Berücksichtigung bisheriger Spielhäufigkeit;
- gespeicherte BPM-, Genre-, Stimmungs-, Energie- und Bewertungsmetadaten als Grundlage;
- Queue-Zustände, Skip-/Fehlergründe, Audit-Ereignisse und gespeicherte Queues.

Inzwischen ebenfalls implementiert und automatisiert abgedeckt:

- persistentes typisiertes Regelregister bis Schema 45 und Einstellungsdialog für
  Abspielhäufigkeit, redaktionelle Bewertung sowie optionale Genre-, BPM-, Energie-
  und Stimmungsregeln; die vier letztgenannten sind standardmäßig deaktiviert;
- gemeinsames Speichern, Abbrechen ohne Persistenz, Standardwerte und sichere
  Rückfälle bei ungültiger Konfiguration; Hard Rules bleiben geschützt;
- zustandsneutrale Vorschau von bis zu zehn Titeln mit Auswahl einzelner Schritte,
  Übernahme in die Queue oder Aktivierung eines persistierten Automatikplans;
- sichtbare Gründe, Scorebeiträge, Regelentspannungen und begrenzte
  Ausschlusszusammenfassungen im Vorschaudialog; zulässige, aber nicht gewählte Titel
  werden von ausgeschlossenen Kandidaten unterschieden;
- Quellenauflösung: Notfall 999, manuell 700, Gastwunsch 600/650/690,
  Playlist/Verzeichnis 300, Automatik 100; wartende verwendbare Queue-Einträge gehen
  der Empty-Queue-Strategie vor. Verzeichnisherkunft wird gesondert erklärt;
- Korrekturen aus [PR #77](https://github.com/wb56/deckrelay/pull/77): angehängte
  Vorschläge bleiben `AUTOMATIC` mit Priorität 100; „Neu berechnen“ prüft aktiven Plan
  und Puffer und meldet blockierte Wiederaufnahme als Fehler; Crossfaderanzeige wird
  vor dem Start synchronisiert; lange Queue-Titel lassen Platz für Aktionsknöpfe und
  sind vollständig im Tooltip lesbar.

Belege: [Regelkonfiguration](development/selection-rule-settings.md),
[Quellenauflösung](development/selection-source-resolution.md),
[Vorschau](development/automatic-selection-preview.md) sowie
`tests/test_selection_rule_settings.py`, `tests/test_selection_rule_settings_dialog.py`,
`tests/test_selection_continuity.py`, `tests/test_selection_source.py`,
`tests/test_automatic_selection_preview.py`,
`tests/test_automatic_selection_preview_dialog.py` und die Plan-/Controller-Tests.
Die früheren Grenzen in [Scoring](development/selection-scoring.md) und
[Auswahlbegründung](development/selection-rationale.md) beschreiben einzelne
Entwicklungsschritte; GUI und Persistenz fehlen heute nicht mehr pauschal.
Aktuelle Implementierungsstellen sind `selection_rule_settings.py`,
`selection_continuity.py`, `automatic_selection.py`, `automatic_selection_planning.py`
und `ui/automatic_selection_preview_dialog.py` unter `src/party_player/`.

Für 2.0 verbleibende Lücken und Prüfungen:

- numerisch bedienbar einstellbarer Interpretabstand; der persistente Schalter
  „Interpretenschutz“ ist vorhanden, ersetzt aber keine Abstandskonfiguration;
- Bedeutung und Anzeige von Pflicht-, Wunsch- und Automatiktiteln praktisch gegen
  die vorhandene Quellenlogik prüfen; eine zusätzliche eigenständige Pflichtkategorie
  ist nicht eindeutig belegt. Erweiterte Wunschverwaltung bleibt bei 2.1 oder später;
- praktische Verständlichkeits-, Fokus- und Bedienprüfung der Regel-, Vorschau- und
  Begründungsoberflächen; vorhandene Dialogtests ersetzen keine reale Sichtprüfung;
- reale VLC-Hörprüfung von Start, Wiederaufnahme und Übergängen sowie Sichtprüfung
  der PR-#77-Korrekturen in der Windows-Matrix einschließlich Monitor-/DPI-Wechsel.
  Historische E8-Ergebnisse aus PR #41 sind dafür keine aktuelle Abnahme;
- Gewichtung nach Abspielhäufigkeit und redaktioneller Bewertung ist vorhanden;
  eine darüber hinausgehende Bedeutung von „Beliebtheit“ ist ungeklärt;
- Regeln müssen optional, deterministisch und erklärbar bleiben; ein
  undurchschaubares KI-System ist ausdrücklich nicht Teil von 2.0.

### 4. Zustandsabhängige Oberfläche

Vorhanden:

- große und kompakte Darstellung sowie getrennte Arbeitsbereiche für Livebetrieb und
  Vorbereitung;
- sichtbare Deck-, On-Air-, Queue-, Automatik-, Recovery- und Notfallzustände;
- responsive, arbeitsbereichsabhängige Fenster- und Dialoggeometrie;
- Hauptquelle, Queue-Herkunft, nächster Titel, Warnungen und Bedienhinweise;
- GUI-Dispatcher, Heartbeat, begrenzte Zeilen-/Workerpfade und inkrementelle
  Aktualisierungen.

Die [historische responsive GUI-Abnahme](development/responsive-gui-phase-2a.md)
belegt die dort genannten Arbeitsbereiche und migrierten Dialoge in den drei
Zielumgebungen, einschließlich Zustandsbewahrung beim Arbeitsbereichswechsel.
[Fenstergeometrie](development/window-geometry-acceptance.md) und
`tests/test_window_geometry.py` ergänzen diesen begrenzten Nachweis. Daraus folgt
keine aktuelle Abnahme aller später ergänzten Auswahl-/Recovery-Dialoge oder der
PR-#77-Korrekturen.

Für 2.0 noch erforderlich:

- abschließende reale Prüfung, dass Queue, Playlist, Verzeichnis, automatische Auswahl
  und Notfallbetrieb jederzeit eindeutig und widerspruchsfrei als aktive Quelle
  erscheinen;
- reale Prüfung zustandsabhängiger Bedienbarkeit, Tastaturfokus und konkreter
  Handlungsempfehlungen in Normal-, Ein-Deck-, Recovery- und Fehlerzuständen;
- Freigabematrix für die drei vorgesehenen Windows-Auflösungs-/Skalierungsumgebungen
  einschließlich Wechsel zwischen Monitoren und Arbeitsbereichen.

### 5. Session-Historie und Wiederaufnahme nach Absturz

Vorhanden:

- persistente Veranstaltungssessions mit Status und ausgewählter Playlist;
- Wiederherstellung einer unvollendeten Session beziehungsweise Übernahme ihrer noch
  offenen Queue in eine neue Session;
- persistierte Queue-Zustände und Kennzeichnung wiederhergestellter Einträge;
- Wiedergabeverlauf mit Start, Ende, Laufzeit, Deck und Abschlussstatus;
- persistente Unterscheidung gespielt, teilweise gespielt, übersprungen, fehlgeschlagen
  und abgebrochen; Stopp und Fehler werden auf diese stabilen Abschlussklassen
  abgebildet;
- Audit-Ereignisse für zahlreiche manuelle, automatische und Recovery-Eingriffe.

Der integrierte [Recovery-Schritt](development/session-crash-recovery.md) geht weiter:

- beim Absturz laufende Queue-Titel werden einmalig als abgebrochen historisiert
  und mit `RECOVERY_INTERRUPTED_PLAYBACK` übersprungen; sie werden nicht automatisch
  erneut eingeplant;
- Vorbereitungen und automatische Vorladungen werden wartend; manuell geladene
  Queue-Titel bleiben seit Schema 46 ihrem Deck vorgemerkt und werden stumm geladen;
  Quelle, Reihenfolge, Sperren und Cue-Snapshots bleiben erhalten;
- Recovery startet unabhängig von der gespeicherten Moduspräferenz manuell, ohne
  Wiedergabe oder automatisches Vorladen; die GUI erklärt übernommene, zurückgesetzte
  und unterbrochene Einträge;
- ein eigener Automatikplan-Recovery-Dialog bietet explizit Fortsetzen,
  Neuberechnen oder Verwerfen; veränderte beziehungsweise unterbrochene Kontexte
  werden vor einer Fortsetzung geprüft.

Automatisierte Abdeckung: `tests/test_deck_origin_recovery.py`,
`tests/test_queue_and_session.py`, `tests/test_playback_history_service.py`,
`tests/test_automatic_selection_plan_recovery.py` und `tests/test_main_controller.py`.
Sie umfasst insbesondere Idempotenz, fehlende Medien, erhaltene Vormerkungen und
manuellen Start. Direkt aus Katalog/Datei geladene Titel ohne Queue-Eintrag werden
nicht vorgemerkt; ein laufender Crossfade oder eine alte VLC-Instanz wird nicht
fortgesetzt.

Für 2.0 verbleibende Lücken und Prüfungen:

- zusammenhängende, bedienbare Session-Historie mit vollständiger zeitlicher Sicht auf
  Wiedergaben, Übergänge und relevante manuelle Eingriffe;
- den allgemeinen Session-Wiederaufnahmeablauf über die vorhandene Statusmeldung
  und den separaten Automatikplan-Dialog hinaus vervollständigen und praktisch
  abnehmen; nicht erneut die bereits implementierte Queue-Recovery entwickeln;
- sichere Queue-Recovery und explizite Planentscheidung praktisch im Zusammenspiel
  prüfen; eine nahtlose Fortsetzung des früheren Audio-/Übergangszustands ist damit
  nicht zugesagt;
- CSV-Export der Session-Historie; Excel-Unterstützung nur ohne neue problematische
  Abhängigkeit oder als späterer Zusatz;
- sessionbezogene Auswertung von Titeln, Interpreten, Skips und Abbrüchen;
- reale Absturz-/Neustartabnahme mit dokumentiertem Ergebnis.

Der dokumentierte Versuch vom 26. September auf `9237ff5` lieferte keine beobachtbare
GUI und keinen gehörten physischen Ausgang. Sichtbare Recovery-Meldung, ausbleibender
Selbststart und hörbare Stille bis zur Bedienaktion bleiben offen. Die dortige
Draft-Aussage zu PR #42 ist historisch; die Integration auf `main` erfolgte über
PR #71 und ersetzt diese praktische Abnahme nicht.

## 1. Implementiert und abgeschlossen

Diese Bereiche benötigen keine weitere Funktionsentwicklung für 2.0. Normale
Regressionstests und die abschließenden Release-Gates gelten weiterhin.

- Musikbibliothek, Katalogsuche, MP3-/FLAC-Metadaten, technische Audiodaten,
  Katalogpflege und Stapeländerungen;
- unabhängige Decks A/B, Mixer, manuelle und automatische Crossfades;
- Queue-/Playlist-Grundfunktionen, gespeicherte Queues, Cue-Snapshots und stabile
  Queue-Zustände;
- Jingle-/Overlaykanal, Favoriten, Fades und Musik-Ducking;
- Equalizerauflösung und Presetverwaltung;
- Titeleditor für Cue, Lautheit und typisierte Metadaten;
- Datenbankmigration Schema 34 auf 41 sowie reale Upgrade-, Backup- und Restore-Probe;
- asynchrone, serialisierte Persistenz im zeitkritischen Übergangsabschluss;
- **1000-ms-Datenbankverzögerungsabnahme bestanden**: typischer
  Übergangsabschluss unter 15 ms in hochauflösender Gegenmessung, Maximum unter 50 ms,
  Persistenz mindestens ungefähr 1000 ms, keine kritischen Heartbeats und keine
  technische Unterbrechung von Incoming-Deck, Automatik oder Crossfade. Der
  reproduzierbare Nachweis steht in
  [database_delay_test.md](database_delay_test.md).

Die [reale Upgradeprobe](development/release-2.0.0-beta.1-upgrade-acceptance.md)
gilt ausschließlich für Schema 34 auf 41, nicht für das heutige Schema 46.
Die Datenbankverzögerungsabnahme nutzte ein Fake-Audiobackend und belegt technische
Reaktionszeiten, keine akustische Unterbrechungsfreiheit.

## 2. Implementiert, aber noch real abzunehmen

Dies sind technische Freigabeprüfungen vorhandener Funktionen, keine fehlenden
Produktfeatures:

- Notfallbetrieb, isolierte Deck-Recovery, globale bedienergeführte Recovery und
  Panic-/Notfallübergabe: über den dokumentierten September-Umfang hinaus insbesondere
  USB-/Geräteverlust, gemeinsame Ausfälle und Langzeit-/Veranstaltungsbetrieb;
- Lautheit, Cue-Erkennung, Clip-Schutz, EQ und Übergänge als Hör- und Langzeitabnahme;
- Titeleditor und Analyseabläufe mit realem Tk/VLC-Betrieb, einschließlich
  wiederholtem Öffnen, Vorhören und Schließen während laufender Wiedergabe ohne
  Audiostörung oder Ressourcenwachstum;
- NAS-Wiedergabe, Quellenverlust und Wiederkehr unter realistischer Last, auch bei
  verzögerten oder instabilen Netzwerkpfaden mit Auswertung der vorhandenen
  Diagnosemesswerte;
- Zustands- und Quellenanzeige sowie responsive Bedienbarkeit in der Windows-Matrix;
- Regelkonfiguration, Planungsvorschau, Auswahlbegründungen und PR-#77-Korrekturen
  mit echtem Tk/VLC; Session-Recovery einschließlich stummer manueller Vormerkungen;
- responsiven Equalizer-Editor in den Zielgrößen praktisch prüfen; Layoutänderungen
  nur bei reproduzierbarem Clipping vornehmen;
- Speicherstabilität und mehrstündiger Veranstaltungsbetrieb;
- Release-Build, Portable-Artefakt, Abhängigkeits-/Lizenzinventar und abschließender
  Release-Candidate-Test einschließlich Upgrade-/Backup-/Restore-Nachweis bis zum
  dann aktuellen Schema; der vorhandene reale Nachweis endet bei Schema 41.

## 3. Verbleibende Arbeiten für Version 2.0

In empfohlener Reihenfolge:

1. Vorhandene Auswahl-/Planungsbedienung und PR-#77-Korrekturen praktisch prüfen;
   Quellenanzeige und Pflicht-/Wunsch-/Automatikverständnis klären. Nur belegte
   Funktionslücken schließen, insbesondere die Interpretabstandskonfiguration.
2. Sichere Session-Recovery sichtbar und hörbar abnehmen; verbleibende allgemeine
   Wiederaufnahmebedienung, zusammenhängende Historie, CSV-Export und Auswertung
   vervollständigen. Keine automatische Wiederherstellung laufender Audioströme
   aus der vorhandenen Queue-Recovery ableiten.
3. Titelbezogene Übergangsvorbereitung um individuelle Fade-Kurven und die noch
   fehlende medientypbezogene Lautheitsbehandlung ergänzen und hörend abnehmen.
4. Verbleibende Quellen-, Automatik- und Recoveryzustände sowie neue Dialoge in der
   Windows-Matrix prüfen; nur dabei gefundene echte Funktionslücken entwickeln.
5. Die unter „implementiert, aber noch real abzunehmen“ genannten Freigabeprüfungen
   abschließen und anschließend den Release Candidate abnehmen.

## 4. Bewusst auf Version 2.1 oder später verschoben

### Betriebsprofile

Profile für Party, Hintergrundmusik, Tanz-/Vereinsveranstaltung, Empfang und manuellen
DJ-Betrieb. Ein Profil soll Quelle, Auswahlregeln, Übergänge, Lautheit,
Wiederholungsschutz, Interpretabstand, Notfallplaylist, Audioausgänge und GUI-Ansicht
gemeinsam verwalten. Persistente Einzeleinstellungen sind vorhanden; ein geschlossenes
Profilprodukt ist nicht belegt.

### Veranstaltungscheck und Konfigurationssicherheit

- Vorabprüfung von Audioausgängen, Musikquelle, Notfalltiteln und Speicherplatz;
- exportierbare Profile, automatische Konfigurationssicherung und gezielte
  Wiederherstellung einer funktionierenden Konfiguration;
- sperrbarer Veranstaltungsmodus und reduzierte Bestätigungen bei unkritischen Aktionen;
- weiterführender Soundkartenassistent, Testsignal je Ausgang, getrennte Haupt-/Preview-
  Ausgänge, Mono/Stereo und gerätebezogene Ausgangspegel.

Der vorhandene Ersteinrichtungs-, Diagnose-, Backup-/Restore- und Geräte-Recovery-Unterbau
ist eine Grundlage, erfüllt diesen Produktbereich aber noch nicht vollständig.

### Erweiterte Wunsch- und Queue-Bedienung

- eigene Bedienoberfläche für Wunschgeber, Wunschpriorität und Rücknahme;
- Drag-and-drop, Mehrfachauswahl/-verschiebung und allgemeines Queue-Undo;
- geschätzte Wartezeit und geplante Spielzeit;
- kontrollierter Abbruch einer laufenden Titelvorbereitung;
- zeitgesteuerte Jingles, Pausenmodus, geplantes Veranstaltungsende und
  Abschlussjingle/-playlist.

Service- und Datenbankgrundlagen für Gastwünsche, Duplikatschutz, Wunschgeber,
Prioritätsgrenzen, Fairness und gespeicherte Queues sind bereits vorhanden. Ohne
vollständige GUI und End-to-End-Abnahme gilt die erweiterte Wunschverwaltung dennoch
nicht als fertige 2.0-Funktion.

## 5. Für Version 3 vorgesehen

- Beatmatching;
- Beatgrid-Ermittlung und -Bearbeitung;
- tonhöhenerhaltendes Time-Stretching;
- darauf aufbauende takt-/phasenbezogene Übergangsplanung.

Kontextbezogene BPM-Analyse in 2.0 ist nur ein Planungsmerkmal und darf nicht als
Beatmatching, Beatgrid oder Time-Stretching bezeichnet werden.

Weitere mögliche Zukunftsthemen wie Web-/Smartphone-Fernsteuerung, mehrere
Bedienplätze, Aufnahme, Streaming, DMX, Online-Musikdienste, KI-Empfehlungen, mehr als
zwei Decks und eine allgemeine Plugin-Schnittstelle sind nicht Teil des verbindlichen
2.x-Umfangs und benötigen jeweils eine eigene Produkt- und Architekturentscheidung.
