param([int]$Seconds = 6)
# Reports which input SAPI binds to, and whether speech actually reaches it.
Add-Type -AssemblyName System.Speech

function Get-DeviceName([string]$role) {
    try {
        $null = [Windows.Media.Devices.MediaDevice, Windows.Media.Devices, ContentType = WindowsRuntime]
        $null = [Windows.Media.Devices.AudioDeviceRole, Windows.Media.Devices, ContentType = WindowsRuntime]
        $id = [Windows.Media.Devices.MediaDevice]::GetDefaultAudioCaptureId(
            [Windows.Media.Devices.AudioDeviceRole]::$role)
        if ($id -match '\{0\.0\.1\.00000000\}\.\{([0-9a-fA-F-]{36})\}') {
            $guid = $Matches[1]
            $props = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\Capture\{$guid}\Properties"
            $p = Get-ItemProperty $props -ErrorAction SilentlyContinue
            if ($p) {
                $n = $p.'{a45c254e-df1c-4efd-8020-67d146a850e0},2'
                if ($n) { return ($n -replace '\s+', ' ') }
            }
            return $guid
        }
    } catch { }
    return 'unknown'
}

# SAPI's SetInputToDefaultAudioDevice uses the console default.
"DEVICE=$(Get-DeviceName 'Default')"
"DEVICE_COMM=$(Get-DeviceName 'Communications')"

$rec = New-Object System.Speech.Recognition.SpeechRecognitionEngine
$gb = New-Object System.Speech.Recognition.GrammarBuilder
$gb.Append('microphone test')
$rec.LoadGrammar((New-Object System.Speech.Recognition.Grammar($gb)))
$rec.SetInputToDefaultAudioDevice()

$start = $rec.RecognizerAudioPosition
$matches = 0
$heard = @()
for ($i = 1; $i -le $Seconds; $i++) {
    $r = $rec.Recognize([TimeSpan]::FromMilliseconds(1000))
    if ($r) {
        $matches++
        if ($heard -notcontains $r.Text) { $heard += $r.Text }
    }
}

"CAPTURED_MS=$([int]($rec.RecognizerAudioPosition - $start).TotalMilliseconds)"
"MATCHES=$matches"
"HEARD=$($heard -join ' | ')"
