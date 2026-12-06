# Sprawdzarka MiloSMP — pobranie i uruchomienie jedną komendą (Windows, PowerShell):
#
#   irm https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main/uruchom.ps1 | iex
#
# Pobiera program do nowego folderu w %TEMP% i go uruchamia. Niczego nie instaluje.
# Jeśli jest Python 3 — uruchamia sprawdzarka.py, jeśli nie — gotowy plik .exe z GitHuba.
& {
    $ErrorActionPreference = 'Stop'
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    $repo = 'https://raw.githubusercontent.com/milosz7-dev/milosmp-sprawdzarka/main'
    $exeUrl = 'https://github.com/milosz7-dev/milosmp-sprawdzarka/releases/latest/download/SprawdzarkaMiloSMP.exe'
    $dir = Join-Path $env:TEMP ('sprawdzarka-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
    New-Item -ItemType Directory -Path $dir | Out-Null

    Write-Host '== Sprawdzarka MiloSMP ==' -ForegroundColor Cyan
    Write-Host "Pobieram do: $dir"

    $admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
        [Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $admin) {
        Write-Host 'Wskazowka: PowerShell uruchomiony jako administrator pozwala sprawdzic tez Prefetch.' -ForegroundColor Yellow
    }

    # Python (pomijamy atrape ze Sklepu Microsoft w WindowsApps)
    $py = $null
    foreach ($c in @('py', 'python', 'python3')) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -notlike '*WindowsApps*') {
            try {
                $ErrorActionPreference = 'Continue'
                & $cmd.Source -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>$null | Out-Null
                if ($LASTEXITCODE -eq 0) { $py = $cmd.Source }
            } catch { } finally { $ErrorActionPreference = 'Stop' }
            if ($py) { break }
        }
    }

    if ($py) {
        foreach ($f in @('sprawdzarka.py', 'sygnatury.txt', 'logo.png')) {
            Invoke-WebRequest -UseBasicParsing -Uri "$repo/$f" -OutFile (Join-Path $dir $f)
        }
        $suma = (Get-FileHash (Join-Path $dir 'sprawdzarka.py') -Algorithm SHA256).Hash.Substring(0, 16).ToLower()
        Write-Host "Suma programu: $suma (ta sama pojawi sie w raporcie)"
        Push-Location $dir
        try { & $py 'sprawdzarka.py' } finally { Pop-Location }
    } else {
        Write-Host 'Nie znaleziono Pythona - pobieram gotowy program (.exe).'
        Invoke-WebRequest -UseBasicParsing -Uri "$repo/sygnatury.txt" -OutFile (Join-Path $dir 'sygnatury.txt')
        $exe = Join-Path $dir 'SprawdzarkaMiloSMP.exe'
        Invoke-WebRequest -UseBasicParsing -Uri $exeUrl -OutFile $exe
        Write-Host 'Jesli Windows pokaze ostrzezenie SmartScreen: "Wiecej informacji" -> "Uruchom mimo to".'
        Start-Process -FilePath $exe -WorkingDirectory $dir -Wait
    }
}
