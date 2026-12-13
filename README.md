# DeckRelay

**Music library management and reliable dual-deck playback for Windows**

DeckRelay is a free, open-source Windows application for organizing music collections, preparing playlists and queues, and running continuous automatic playback with two audio decks and smooth crossfades.

It is designed for private parties, small events, clubs, associations, and anyone who wants more control than a simple playlist player provides—without requiring a full professional DJ system.

[Download DeckRelay 1.0.0 for Windows](https://github.com/wb56/deckrelay/releases/download/v1.0.0/DeckRelay-portable-1.0.0.zip) ·[Release notes](https://github.com/wb56/deckrelay/releases/tag/v1.0.0) ·
[SHA-256 checksums](https://github.com/wb56/deckrelay/releases/download/v1.0.0/SHA256SUMS.txt) · [View documentation](#getting-started) · [Report a problem](https://github.com/wb56/deckrelay/issues)

> DeckRelay 1.0.0 is the first stable release. It is available as a portable Windows application and does not require a traditional installation.

## DeckRelay 2.0 beta

DeckRelay `2.0.0-beta.1` was published on September 1, 2026. It is a public prerelease
for evaluation and testing of the new 2.0 development line.

> **Which version should I use?** DeckRelay 1.0.0 remains the stable release. Beta.1 does
> not replace it for unattended production use. Use beta.1 only if you want to test the
> 2.0 line, and keep a backup of your `data` directory. Beta.1 is also not the same as
> the current 2.0 development state described below.

[Download DeckRelay 2.0.0-beta.1 for Windows](https://github.com/wb56/deckrelay/releases/download/v2.0.0-beta.1/DeckRelay-portable-2.0.0-beta.1.zip) ·
[Beta release notes](https://github.com/wb56/deckrelay/releases/tag/v2.0.0-beta.1) ·
[Beta SHA-256 checksums](https://github.com/wb56/deckrelay/releases/download/v2.0.0-beta.1/SHA256SUMS.txt)

The 2.0 development line adds responsive large and compact workspaces, compact Live
and Preparation modes, work-area-aware dialogs, an extended track editor, catalog and
typed metadata maintenance, technical audio information, loudness analysis from the
track editor, and contextual BPM analysis for full-track, cue and playlist scopes.
Uncertain shuffle and changing-tempo material is kept out of automatic planning.
Beta.1 contains only what its release notes list. It does not include explainable,
rule-based automatic queue planning: selection preview, explanations of selected or
skipped tracks and the related planning work are in development after beta.1 and are not
part of that download. Their implementation status in the current source is not a
release or acceptance statement; real listening acceptance of the automatic selection
and planning work is still open.

Recovery: DeckRelay 1.0.0 already recovers from unconfirmed playback starts. Further
emergency-operation and recovery work is still being expanded. Complete session crash
recovery, with a reliable resume dialog and verified idempotent resumption after an
uncontrolled program exit, is not yet finished and has not been accepted on real
hardware. Do not rely on it for unattended events.

The authoritative split between completed work, remaining 2.0 development, deferred
2.1 features and 3.0 topics is maintained in
[the DeckRelay feature list](docs/feature_list.md).

> **Beta upgrade warning:** Before the first start of 2.0.0-beta.1, back up the complete
> `data` directory. The database is migrated automatically from schema 34 to schema 41.
> DeckRelay 1.0.0 cannot open the migrated database; returning to 1.0.0 requires the
> schema-34 backup made before the upgrade.


<img width="1472" height="807" alt="grafik" src="https://github.com/user-attachments/assets/4c4bd92b-d479-46c7-8ad7-71ec432e098f" />



## What DeckRelay offers

* **Music library management**
  Organize and search your local music collection and maintain track information in one central catalog.

* **Dual-deck playback**
  Two independent playback decks provide continuous music and prepare the next track in advance.

* **Automatic transitions**
  DeckRelay handles track changes and smooth crossfades automatically.

* **Playlists and live queue**
  Prepare playlists in advance or adjust the upcoming tracks during playback.

* **Cue points and track-specific settings**
  Store playback positions and other settings for individual tracks without changing the original audio files.

  In the playlist view, choose **Cues …** beside a title to edit that playlist
  occurrence's Cue In, Cue Out and fade duration. Empty fields inherit catalog values.
  Use Play/Pause, Stop and the position slider to audition your unsaved edits; the time
  display and **Position als Cue In/Out** buttons support precise positioning, followed
  by numeric correction in seconds. Audition uses the configured audio output and is
  allowed only while no deck or overlay playback is active. Starting playback ends
  the audition and displays a notice; the preview never controls either deck.
  **Speichern** changes only this playlist occurrence. **Abbrechen**, Escape or closing
  the editor discards edits. Catalog values, other playlists and the live queue stay
  unchanged. Existing queued copies retain their previous cues; load the playlist again
  to use the saved values. A concurrent change requires reopening the editor.

* **Volume and loudness control**
  Track-specific gain, loudness analysis, and clipping protection help produce more consistent playback levels.

* **Local and independent**
  Your music files and catalog remain on your computer. DeckRelay does not require a cloud service or user account.

## Typical uses

DeckRelay is suitable for:

* private parties and celebrations;
* background music at events;
* club and association events;
* unattended or semi-automatic music playback (recommended only with the stable 1.0.0 release, not with the beta);
* managing larger local MP3 and FLAC collections.

DeckRelay is not intended to replace performance-oriented DJ software. Its focus is on preparation, reliable automation, and easy control of continuous music playback.

## Getting started

Before starting DeckRelay, make sure that VLC is installed. FFmpeg and
FFprobe are additionally required if you want DeckRelay to analyze new
audio files.

1. Download `DeckRelay-portable-1.0.0.zip` from the [latest release](https://github.com/wb56/deckrelay/releases/latest).
2. Extract the complete ZIP archive into a folder of your choice.
3. Start `DeckRelay.exe`.
4. Add a folder containing your music files to the catalog.
5. Add tracks to the queue and start playback.

No separate installation is required. Do not start DeckRelay directly from within the ZIP archive.

> **Windows SmartScreen:** Because DeckRelay is currently not digitally signed, Windows may display a security warning when it is started for the first time. The source code is publicly available, and every official release is tested automatically before publication.

## Supported system

* Windows 10 or Windows 11
* 64-bit system
* local MP3 and FLAC files
* sufficient free disk space for the catalog and application data
* VLC media player with libVLC for audio playback
* FFmpeg and FFprobe for cue, loudness, BPM and technical audio analysis

## Stable release

DeckRelay 1.0.0 passed the complete release quality gate:

* 1,119 automated tests passed;
* Ruff, Black, and MyPy checks passed;
* three real FFmpeg format tests passed;
* portable release archive verified;
* release built from the published source commit.

For technical details and downloadable files, see the [DeckRelay 1.0.0 release](https://github.com/wb56/deckrelay/releases/tag/v1.0.0).

## Feedback and contributions

DeckRelay is a new open-source project. Reports from real-world use are especially valuable.

* [Report a bug](https://github.com/wb56/deckrelay/issues/new)
* [Suggest an improvement](https://github.com/wb56/deckrelay/issues/new)
* [View the source code](https://github.com/wb56/deckrelay)

When reporting a playback problem, please include the DeckRelay version, the Windows version, the audio format involved, and—if available—the diagnostic report created by DeckRelay.
