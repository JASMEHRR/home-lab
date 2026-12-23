# Tells the program that plays music or video to pause, play, or go to the next or previous one.
# Prints "ok" or "nothing" (no program has anything to play). Windows itself knows who plays, also a browser tab.
param([ValidateSet('pause', 'play', 'toggle', 'next', 'previous', 'stop', 'title')][string]$Do = 'toggle')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Wait-For($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    if (-not $task.Wait(4000)) { throw 'no answer' }
    $task.Result
}
$type = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$manager = Wait-For ($type::RequestAsync()) $type
$sessions = @($manager.GetSessions())
$playing = @($sessions | Where-Object { "$($_.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing' })
$one = if ($playing) { $playing[0] } else { $manager.GetCurrentSession() }
if ($Do -eq 'title') {                                   # what plays right now; empty when nothing does
    if ($playing) {
        $kind = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
        $what = Wait-For ($playing[0].TryGetMediaPropertiesAsync()) $kind
        "$($playing[0].SourceAppUserModelId) $($what.Title)"
    }
    exit
}
if ($null -eq $one -or ($Do -in 'pause', 'stop' -and -not $playing)) { 'nothing'; exit }
$targets = if ($Do -in 'pause', 'stop') { $playing } else { @($one) }
$done = $false
foreach ($s in $targets) {
    $operation = switch ($Do) {
        'pause' { $s.TryPauseAsync() } 'play' { $s.TryPlayAsync() } 'toggle' { $s.TryTogglePlayPauseAsync() }
        'next' { $s.TrySkipNextAsync() } 'previous' { $s.TrySkipPreviousAsync() } 'stop' { $s.TryStopAsync() } }
    if (Wait-For $operation ([bool])) { $done = $true }
}
if ($done) { 'ok' } else { 'nothing' }
