# Return a small CI plan; mixed changes use the union of their test selections.
[CmdletBinding()]
param(
    [string[]]$Paths = @(),
    [switch]$Full,
    [switch]$MainPush
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Groups = Import-PowerShellDataFile (Join-Path $PSScriptRoot "test-groups.psd1")
$Selected = [System.Collections.Generic.HashSet[string]]::new()
$Static = $false
$Formats = [bool]$Full
$Broad = [bool]$Full

if (-not $MainPush) {
    if (-not $Full -and $Paths.Count -eq 0) { throw "Changed-file list is empty." }
    foreach ($Path in $Paths) {
        # Only known prose/assets are exempt; executable configuration is not prose.
        if ($Path -match '\.md$' -or
            $Path -match '^docs/.*\.(rst|txt|svg|png|jpe?g|gif|webp)$' -or
            $Path -in @('LICENSE', 'NOTICE')) { continue }
        if ($Path -match '\.py$|^pyproject\.toml$') { $Static = $true }
        if ($Path -match '^src/party_player/(analysis/(ffmpeg_backend|ebur128_backend|loudness_backend)|metadata_tempo_backend|external_process)\.py$' -or
            $Path -match '^tests/(test_ffmpeg_format_integration|ffmpeg_test_tools|test_metadata_analysis_prototype)\.py$') {
            $Formats = $true
        }
        if ($Path -match '^tests/test_.*\.py$' -and (Test-Path (Join-Path $Root $Path))) {
            if ($Path -ne 'tests/test_ffmpeg_format_integration.py') { [void]$Selected.Add($Path) }
            continue
        }
        if ($Path -match '^src/party_player/') {
            $MatchingTest = 'tests/test_' + [IO.Path]::GetFileNameWithoutExtension($Path) + '.py'
            if (Test-Path (Join-Path $Root $MatchingTest)) { [void]$Selected.Add($MatchingTest) }
            $Group = if ($Path -match '/ui/|/(gui_|window_geometry|presentation)') { 'gui' }
                elseif ($Path -match '/(audio/|analysis/|cue_|deck_|crossfader|transition_|loudness|metadata_(analysis|tempo)|windows_audio)') { 'audio_playback' }
                elseif ($Path -match '/(database/|repositories/|repository\.py|database_|backup_|restore_|metadata_persistence)') { 'database_and_backup' }
                elseif (Test-Path (Join-Path $Root $MatchingTest)) { 'automatic_selection' }
                else { $null }
            if ($Group) {
                foreach ($Test in $Groups[$Group]) { [void]$Selected.Add($Test) }
            }
            else { $Broad = $true }
        }
        elseif ($Path -match '^scripts/|^\.github/workflows/') {
            [void]$Selected.Add('tests/test_ci_selection.py')
            [void]$Selected.Add('tests/test_dev_test_script.py')
            if ($Path -match 'DevPr') { [void]$Selected.Add('tests/test_dev_pr_script.py') }
        }
        else {
            # Shared fixtures, dependencies and unknown infrastructure affect all areas.
            $Broad = $true
        }
    }
    if ($Broad) { $Static = $true; $Selected.Clear(); [void]$Selected.Add('tests') }
}
@{
    static = $Static.ToString().ToLowerInvariant()
    run_tests = ($Selected.Count -gt 0).ToString().ToLowerInvariant()
    formats = $Formats.ToString().ToLowerInvariant()
    tests = @($Selected | Sort-Object)
} | ConvertTo-Json -Compress
