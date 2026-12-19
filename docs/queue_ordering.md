# Deterministische Queue-Reihenfolge

DeckRelay sortiert Queue-Einträge nach vier stabilen Schlüsseln:

1. Priorität absteigend;
2. manuelle Position aufsteigend;
3. Einfügezeit aufsteigend;
4. Queue-ID aufsteigend.

Eine höhere Priorität wird damit zuerst berücksichtigt. Innerhalb derselben
Prioritätsstufe bleibt die manuell festgelegte Position maßgeblich. Einfügezeit
und ID lösen Gleichstände deterministisch auf, auch nach einem Neustart.

Beim Kopieren einer offenen Queue in eine neue Session wird genau dieselbe
Reihenfolge verwendet und in zusammenhängende neue Positionen überführt.

„+ Queue“ in der Playlistansicht liest die gespeicherten Cues des konkreten
Playlist-Eintrags zum Zeitpunkt des Hinzufügens. Die Werte werden nur in den neuen
Queue-Eintrag kopiert; vorhandene Queue-Einträge, andere Playlists und Katalogwerte
bleiben unverändert. Spätere Änderungen an Playlist-Cues wirken erst beim erneuten
Hinzufügen. Die bestehende Duplikatregel bleibt gültig.

Beim manuellen Laden ins Deck werden die Cues des konkreten Queue-Eintrags bereits
vor dessen Deck-Zuordnung aufgelöst. Die Deck-Anzeige und die Seek-Position beim
Start verwenden damit dieselben Queue-Werte; die Katalogwerte bleiben unverändert.

Der Queue-Cue-Editor bietet Play/Pause, Stop, einen Positionsregler und eine laufende
Zeitanzeige. „Position als Cue In/Out“ übernimmt die Vorhörposition mit
Millisekundenauflösung in das jeweilige Eingabefeld. Vorhören verwendet die noch
ungespeicherten Werte und bei leeren Feldern die Katalogvorgaben. Es läuft über
denselben unabhängigen Vorhörplayer wie im Playlist-Cue-Editor, ohne ein Deck zu
laden, zu starten oder zu verschieben. Bei laufender Deck-, Overlay- oder
Titelvorhörwiedergabe ist es gesperrt; startet eine solche Wiedergabe während des
Vorhörens, beendet der Vorhörworker seine eigene Ausgabe.

Speichern ändert ausschließlich den ausgewählten Queue-Eintrag. Abbrechen,
Fensterschließen und Escape stoppen das Vorhören und verwerfen ungespeicherte
Eingaben. Katalogwerte und gespeicherte Playlists bleiben unverändert. Die
bestehenden direkten Aktionen „Titelwerte übernehmen“ und „Queue-Werte
zurücksetzen“ sowie die Bestätigung bei geladenen oder laufenden Queue-Einträgen
bleiben erhalten; „Sichere Standardwerte“ füllt weiterhin nur das Formular.
Speichern und Abbrechen bleiben außerhalb des vertikal scrollbar gehaltenen Inhalts.

Der Playlist-Cue-Dialog gehört zur geöffneten Playlistansicht. Während Konstruktion
und Bearbeitung bleibt nur ein Cue-Dialog offen; Speichern und Abbrechen stehen
außerhalb des scrollbar gehaltenen Formulars. Halbautomatik lädt Queue-Titel, startet sie
aber nicht selbstständig. Automatisches Starten erfordert eine laufende Automatik;
„+ Queue“ setzt eine manuell pausierte oder gestoppte Automatik nicht zurück.

Unter Windows bleibt der Cue-Dialog während der Konstruktion im normalen
CustomTkinter-Fensterzustand und wird nach dem Formularaufbau direkt präsentiert.
Ein zusätzliches `withdraw()` mit verzögertem Anzeigen würde mit der durch
`resizable()` geplanten Titelleistenaktualisierung kollidieren: Diese kann den
gespeicherten Zustand `withdrawn` nach dem Anzeigen wiederherstellen. Der native
Windows-Regressionstest öffnet über den unveränderten Playlistknopf, wartet die
verzögerten Callbacks ab und prüft Sichtbarkeit, Stapelreihenfolge, Schließen und
erneutes Öffnen. Geometrie und Fensteranzeige werden dabei nicht ersetzt.
