# Asztali "HIRED" ikon (parancsikon) a start_hired.bat-ra, a HIRED sajat ikonjaval.
# A start_hired.bat minden inditaskor csendben meghivja (-Quiet): ha meg nincs ikon, vagy a
# meglevo mar nem letezo helyre mutat (pl. athelyezett mappa), letrehozza / kijavitja.
# Egy mas helyen levo, mukodo HIRED-masolatra mutato ikont csendes modban nem ir felul.
# Kezzel futtatva (-Quiet nelkul) mindig erre a mappara allitja az ikont.
param([switch]$Quiet)

$ErrorActionPreference = "Stop"
try {
    $root = $PSScriptRoot
    $target = Join-Path $root "start_hired.bat"
    # A "Desktop" mappa lehet OneDrive alatt is; ezt a Windows tudja megmondani.
    $desktop = [Environment]::GetFolderPath("Desktop")
    $link = Join-Path $desktop "HIRED.lnk"
    $shell = New-Object -ComObject WScript.Shell

    if (Test-Path $link) {
        $current = $shell.CreateShortcut($link).TargetPath
        if ($current -eq $target) { exit 0 }
        if ($Quiet -and $current -and (Test-Path $current)) { exit 0 }
    }

    $shortcut = $shell.CreateShortcut($link)
    $shortcut.TargetPath = $target
    $shortcut.WorkingDirectory = $root
    $shortcut.IconLocation = (Join-Path $root "web\assets\hired.ico") + ",0"
    $shortcut.Description = "HIRED - jelentkezes-asszisztens inditasa"
    $shortcut.WindowStyle = 1
    $shortcut.Save()
    Write-Host "Asztali ikon kesz: $link"
} catch {
    # Az ikon csak kenyelmi funkcio: a hibaja ne allitsa meg a HIRED inditasat.
    if (-not $Quiet) { Write-Host "Az asztali ikont nem sikerult letrehozni: $($_.Exception.Message)" }
    exit 0
}
