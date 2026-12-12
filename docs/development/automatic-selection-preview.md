# Zustandsneutrale Automatikauswahl-Vorschau

`AutomaticSelectionService.preview()` berechnet bis zu zehn zukünftige
Automatiktitel als unveränderliche Momentaufnahme. Jeder Schritt verwendet die
bestehenden harten Regeln, Relaxationsstufen, Soft-Scores, Quellenauflösung und
`SelectionRationale`. Es existiert kein zweites Entscheidungs- oder
Begründungsmodell.

Die optionale `playlist_id_provider`-Quelle ist in den bestehenden Einstellungen als
`automatic_selection_source` gespeichert (`catalog` oder `playlist:<id>`). Ohne
Einstellung bleibt der Katalog der Standard. Ungültige gespeicherte Werte werden als
gesperrter Vorrat (`-1`) behandelt, niemals als Katalog. Die stabile Playlist-ID wird
weder aus der geöffneten Playlist noch aus Widgettexten oder Queue-Herkünften abgeleitet.
Da SQLite gelöschte IDs erneut vergeben kann, sperrt `SavedQueueRepository.save()`
beim Neuanlegen innerhalb derselben Transaktion einen noch auf diese ID verweisenden
Automatikvorrat. Eine neue Playlist muss ausdrücklich als Quelle gewählt werden.
Die Oberfläche lädt die Quellen und speichert die Wahl beim Berechnen über einen Worker.

`TrackRepository.automatic_selection_snapshot(playlist_id=...)` begrenzt den sichtbaren
Bestand vor der Titel-/Interpret-Deduplizierung auf die Playlist-Mitgliedschaft; die
Playlist-Reihenfolge und Cue-Snapshots werden nicht übernommen. Vorschau, Planung und
produktive Auswahl verwenden diesen gemeinsamen Ladepfad. Eine fehlende oder leere
Playlist liefert keine Kandidaten, ohne Katalog- oder automatischen Notfall-Fallback.
`select_emergency()` als ausdrücklicher Notfallpfad bleibt unabhängig davon.

Die Playlist-ID geht in den Plan-Konfigurationsdigest ein. Der bisherige Digest für
Katalogauswahl bleibt kompatibel. Entfernte Playlist-Mitglieder machen eine angezeigte
Vorschau für die Planübernahme ungültig; noch nicht eingereihte Planschritte werden vor
Materialisierung erneut auf Mitgliedschaft geprüft. Bei Abweichung wird der Plan mit
`AUTOMATIC_SUPPLY_CHANGED` pausiert. Bereits materialisierte Queue-Einträge bleiben
unverändert. Die bestehende Neustart-Recovery arbeitet mit derselben gespeicherten Quelle.

### Prüfstand Playlist-Vorrat

Die fachlichen Tests verwenden temporäre SQLite-Datenbanken und Testmedien. Native
Dialog-Grenzprüfungen liefen zusätzlich mit simulierten Windows-Arbeitsflächen:

| Zielauflösung / Skalierung | Simulierte Arbeitsfläche | Rahmen links/oben/rechts/unten | Ergebnis |
| --- | --- | --- | --- |
| 1366 × 768 / 125 % | 1366 × 720 | 8 / 31 / 8 / 8 | Quellenwahl und Hauptaktionen innerhalb des Dialogs |
| 1920 × 1080 / 100 % | 1920 × 1040 | 8 / 31 / 8 / 8 | Quellenwahl und Hauptaktionen innerhalb des Dialogs |
| 1920 × 1080 / 125 % | 1920 × 1032 | 8 / 31 / 8 / 8 | Quellenwahl und Hauptaktionen innerhalb des Dialogs |

Dies ist keine reale Monitor-/DPI-Abnahme. Screenshot-Zugriff auf den Python-Testdialog
wurde von der automatischen Computer-Use-Freigabeprüfung abgelehnt. Sichtprüfung,
Tastaturbedienung und realer Monitorwechsel bleiben offen.

Die Vorschau lädt den sichtbaren Kandidatenbestand einmal und den für
Abspielzahlen sowie Recent-Track-Schutz benötigten Verlauf mit einer weiteren
Abfrage. Danach simuliert sie Abspielzahl, Recent-Track-Liste sowie Titel- und
Interpretenabstand ausschließlich in kopiertem Speicher. Die Laufzeit ist bei
`n` Kandidaten und Vorschautiefe `d <= 10` grundsätzlich `O(n * d)`.

Regeln mit eigenen Repositories behalten derzeit ihre vorhandenen Lesezugriffe.
Diese Zugriffe werden nicht durch die Vorschau versteckt oder vervielfacht:
Eine Regel wird je Kandidat und Relaxationsstufe höchstens so oft ausgeführt wie
bei einer entsprechenden produktiven Auswahl. Über mehrere Vorschauschritte
kann sie folglich erneut lesen. Die harte Tiefengrenze zehn begrenzt diesen
Aufwand; ein späterer gemeinsamer Policy-Snapshot kann diese verbleibenden
Lesezugriffe bündeln, ohne den Vorschauvertrag zu ändern.

Die produktive Zufallsquelle wird nicht fortgeschaltet. Die Vorschau kopiert
ihren Zustand, kopiert die Regelkette und verändert weder Queue noch Historie,
Session/Audit, Sperren, Operatorausnahmen, Decks, Automatikzustand oder
`last_rationale`/`last_relaxation_stage`. Datei-Revalidierung und sonstiges
Datei-I/O sind nicht Bestandteil des Vorschaupfads.

Das Ergebnis ist vorläufig: Queue-Eingriffe, neue Wünsche, Metadatenänderungen,
Dateifehler und zwischenzeitlich gespielte Titel können die spätere reale Folge
verändern. Titel- und Interpretname sind sichere Anzeigedaten; Dateipfade und
personenbezogene Wunschdaten werden nicht übernommen.


## Playlist-Vorrat und Cue-Snapshots

Für den Playlist-Automatikvorrat übernimmt die Vorschau die gespeicherten
Cue-In-/Cue-Out-Werte und die Überblenddauer je Titel. Die Detailanzeige nennt
die übernommenen Werte. Bei mehrfachen Einträgen desselben Titels gilt der erste
Eintrag nach Playlistposition und ID; die Playlist bleibt ein Auswahlvorrat,
keine feste Abspielreihenfolge.

Die bestehende `SavedQueueService.validate_snapshot`-Prüfung wird wiederverwendet.
Fehlende Felder erben wie bisher die Katalog-/Dateiwerte. Ein ungültiger Snapshot
wird vollständig verworfen; keine seiner Angaben gelangt als Queue-Override in
die Wiedergabe. Stattdessen gilt die vorhandene sichere Cue-Auflösung mit ihren
Dauerprüfungen. Dieser Rückfall steht in der Vorschau und beim Nachfüllen im
Projektlog. Gespeicherte Playlist- und Katalogwerte werden dabei nicht verändert.

Die direkte Queue-Übernahme kopiert den angezeigten Snapshot. Änderungen an Quelle,
Mitgliedschaft oder Snapshot machen die Vorschau vor der Übernahme ungültig.
Bei fortlaufenden Plänen werden die aktuellen Cue-Snapshots vor dem Materialisieren
eines noch nicht eingereihten Schritts erneut gelesen und validiert. Bereits
eingereihte Titel behalten ihre Queue-Werte. Der Katalogmodus bleibt unverändert.

Die Auswahlgründe kennzeichnen einen Playlist-Vorrat mit seiner ID, unabhängig
von der Queue-Herkunft `AUTOMATIC`. Bei vorzeitigem Ende zeigt die Vorschau
bekannte Regelausschlüsse sowie die Anzahl der bereits vor der Bewertung
ausgefilterten Queue-/Sitzungsvormerkungen (`unavailable_candidate_count`).
Automatisch vorgemerkte Titel bleiben innerhalb derselben Sitzung auch nach
Entfernen aus der Queue ausgeschlossen. Jeder Titel erscheint höchstens einmal
in einer Vorschau. Eine kurze Vorschau bedeutet daher nicht, dass die Playlist
leer oder gelöscht ist. Quelle und Katalogfilter können den Vorrat zusätzlich
begrenzen; für diese Fälle wird keine unbelegte Einzelursache behauptet.

## Übernommene E8-Korrekturen aus PR #41

Beim Anhängen bleiben Vorschläge als `AUTOMATIC` mit Priorität 100 gekennzeichnet;
manuelle Titel, Gastwünsche und Playlists behalten ihren Vorrang. Nach explizitem
„Neu berechnen“ wird nur mit aktivem Plan und erfolgreich bereitgestelltem
Automatikpuffer wieder gestartet. Blockiert die Wiederaufnahme, meldet der Dialog
einen Fehler statt eines erfolgreichen Abschlusses. Vor dem automatischen Start
werden Crossfader-Schieber und Prozentanzeige auf das startende Deck gesetzt.
Lange Queue-Titel werden zugunsten der Aktionsknöpfe gekürzt; der Tooltip zeigt
den vollständigen Text.

Die historischen E8-Ergebnisse aus PR #41 sind keine aktuelle Abnahme dieser
Korrekturen. Offen bleiben reales Hören von Start, Wiederaufnahme und Übergängen
mit VLC sowie die Sichtprüfung von Crossfader, Quellenfolge, langen Queue-Titeln,
Tooltip und erreichbaren Knöpfen. Die Sichtprüfung umfasst normale Fenster bei
1366 × 768 / 125 %, 1920 × 1080 / 100 % und 1920 × 1080 / 125 % sowie einen
Monitorwechsel mit anderer Arbeitsfläche/DPI; nutzbare Arbeitsflächen sind dabei
zu protokollieren. Ein separates E8-Datenbank-Setup ist dafür nicht erforderlich.
