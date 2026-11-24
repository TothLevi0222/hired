# A HIRED felulete kulon alkalmazasablakban (cimsor nelkul), mint egy asztali program.
# Elobb a Microsoft Edge, aztan a Chrome "--app" modja; ha egyik sincs, a sima alapertelmezett bongeszo.
# A "hired.localhost" cimet a Chrome es az Edge maguktol a sajat gepre iranyitjak.
param([switch]$WaitForServer)

$url = "http://hired.localhost:8000"

if ($WaitForServer) {
    for ($i = 0; $i -lt 120; $i++) {
        try { Invoke-WebRequest "http://127.0.0.1:8000/api/config" -UseBasicParsing | Out-Null; break }
        catch { Start-Sleep -Milliseconds 500 }
    }
}

$candidates = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe",
    "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"
)
$browser = $candidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1

if ($browser) {
    Start-Process $browser -ArgumentList "--app=$url", "--window-size=1400,900"
} else {
    Start-Process $url
}
