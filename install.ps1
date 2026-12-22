<#
  Global Visa Autopilot - one-click installer for Windows 10/11 (PowerShell 5.1 and 7+)

  Install or update (paste into PowerShell):
    irm https://raw.githubusercontent.com/samie3/visa-autopilot/main/install.ps1 | iex

  Or, from an already downloaded / unzipped project folder:
    powershell -ExecutionPolicy Bypass -File .\install.ps1

  Installs to %USERPROFILE%\VisaAutopilot. An existing data\ folder (encrypted client
  records) is always kept. Safe to run again: it updates the app in place.
#>

# ---- GitHub location of the project (fill in once the repository exists) ----
$RepoOwner = 'samie3'
$RepoName  = 'visa-autopilot'
$Branch    = 'main'
# -----------------------------------------------------------------------------

& {
    $ErrorActionPreference = 'Stop'
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }

    $InstallDir = Join-Path $env:USERPROFILE 'VisaAutopilot'
    $TessDir    = Join-Path $env:ProgramFiles 'Tesseract-OCR'
    $State      = @{ Step = 0 }

    function Write-Step([string]$Text) { $State.Step++; Write-Host ''; Write-Host ("[{0}] {1}" -f $State.Step, $Text) -ForegroundColor Cyan }
    function Write-Ok([string]$Text)   { Write-Host ("    OK  {0}" -f $Text) -ForegroundColor Green }
    function Write-Warn2([string]$Text) { Write-Host ("    !   {0}" -f $Text) -ForegroundColor Yellow }
    function Fail([string]$Text) { throw $Text }

    function Update-SessionPath {
        # Re-read PATH from the registry so newly installed programs work without reopening PowerShell
        $m = [Environment]::GetEnvironmentVariable('Path', 'Machine')
        $u = [Environment]::GetEnvironmentVariable('Path', 'User')
        $env:Path = (@($m, $u, $env:Path) | Where-Object { $_ }) -join ';'
        if ((Test-Path (Join-Path $TessDir 'tesseract.exe')) -and ($env:Path -notlike "*$TessDir*")) { $env:Path += ";$TessDir" }
    }

    function Invoke-Native([string]$Exe, [string[]]$Arguments) {
        # Runs a program and returns its exit code without turning stderr output into an error
        $old = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try { & $Exe @Arguments 2>&1 | ForEach-Object { Write-Host ("    {0}" -f $_) }; return $LASTEXITCODE }
        finally { $ErrorActionPreference = $old }
    }

    function Find-Python {
        $candidates = @()
        foreach ($c in @(@('py', '-3'), @('python'))) { $candidates += , $c }
        foreach ($root in @((Join-Path $env:LOCALAPPDATA 'Programs\Python'), $env:ProgramFiles)) {
            if ($root -and (Test-Path $root)) {
                Get-ChildItem -Path $root -Directory -Filter 'Python3*' -ErrorAction SilentlyContinue |
                    Sort-Object Name -Descending | ForEach-Object {
                        $exe = Join-Path $_.FullName 'python.exe'
                        if (Test-Path $exe) { $candidates += , @($exe) }
                    }
            }
        }
        foreach ($c in $candidates) {
            $exe = $c[0]
            if (-not (Get-Command $exe -ErrorAction SilentlyContinue) -and -not (Test-Path $exe)) { continue }
            $pre = @(); if ($c.Count -gt 1) { $pre = @($c[1..($c.Count - 1)]) }
            $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
            try { $v = (& $exe @pre -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null | Select-Object -Last 1) } catch { $v = $null }
            finally { $ErrorActionPreference = $old }
            if ($v -and ($v -match '^\s*(\d+)\.(\d+)\s*$')) {
                $ver = [version]("{0}.{1}" -f $Matches[1], $Matches[2])
                if ($ver -ge [version]'3.10') { return @{ Exe = $exe; Pre = $pre; Version = $ver } }
            }
        }
        return $null
    }

    function Install-WithWinget([string]$Id, [string]$Name) {
        if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
            Write-Warn2 "winget is not available, so $Name could not be installed automatically."
            return $false
        }
        Write-Host "    Installing $Name with winget (this can take a few minutes)..."
        $null = Invoke-Native 'winget' @('install', '-e', '--id', $Id, '--accept-package-agreements', '--accept-source-agreements', '--disable-interactivity')
        Update-SessionPath
        return $true
    }

    $TempRoot = Join-Path ([IO.Path]::GetTempPath()) ("VisaAutopilot-setup-" + [guid]::NewGuid().ToString('N'))
    $DataBackup = $null
    try {
        Write-Host ''
        Write-Host '  ================================================' -ForegroundColor Cyan
        Write-Host '   Global Visa Autopilot - installer' -ForegroundColor Cyan
        Write-Host '  ================================================' -ForegroundColor Cyan
        Write-Host ("  Install folder: {0}" -f $InstallDir)
        New-Item -ItemType Directory -Path $TempRoot -Force | Out-Null
        Update-SessionPath

        # Stop a running copy so files are not locked during an update
        $venvRoot = Join-Path $InstallDir '.venv'
        Get-Process -Name python, pythonw -ErrorAction SilentlyContinue |
            Where-Object { try { $_.Path -and $_.Path.StartsWith($venvRoot, [StringComparison]::OrdinalIgnoreCase) } catch { $false } } |
            ForEach-Object { Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue }

        # ---------- 1. Python ----------
        Write-Step 'Checking Python 3.10 or newer...'
        $py = Find-Python
        if (-not $py) {
            $null = Install-WithWinget 'Python.Python.3.12' 'Python 3.12'
            $py = Find-Python
        }
        if (-not $py) { Fail 'Python 3.10+ was not found and could not be installed. Install it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"), then run this installer again.' }
        Write-Ok ("Python {0} found" -f $py.Version)

        # ---------- 2. Tesseract OCR (passport reading) ----------
        Write-Step 'Checking Tesseract OCR (reads passport images)...'
        $tessOk = (Get-Command tesseract -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $TessDir 'tesseract.exe'))
        if (-not $tessOk) {
            $null = Install-WithWinget 'UB-Mannheim.TesseractOCR' 'Tesseract OCR'
            $tessOk = (Get-Command tesseract -ErrorAction SilentlyContinue) -or (Test-Path (Join-Path $TessDir 'tesseract.exe'))
        }
        if ($tessOk) { Write-Ok 'Tesseract OCR found' }
        else { Write-Warn2 'Tesseract OCR is not installed. The app still works: type the two passport MRZ lines by hand. To add it later: winget install -e --id UB-Mannheim.TesseractOCR' }

        # ---------- 3. Get the app files ----------
        Write-Step 'Getting the app files...'
        $SourceDir = $null
        $here = $PSScriptRoot
        if ($here -and (Test-Path (Join-Path $here 'cli.py')) -and (Test-Path (Join-Path $here 'autopilot'))) {
            $SourceDir = $here
            Write-Ok ("Using the files in {0}" -f $here)
        } else {
            if ($RepoOwner -like '__*' -or $RepoName -like '__*') {
                Fail 'The GitHub repository is not set yet. Edit install.ps1 and set $RepoOwner and $RepoName, or run install.ps1 from the downloaded project folder.'
            }
            $zipUrl = "https://github.com/$RepoOwner/$RepoName/archive/refs/heads/$Branch.zip"
            $zipFile = Join-Path $TempRoot 'app.zip'
            Write-Host ("    Downloading {0}" -f $zipUrl)
            $oldProgress = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'
            try { Invoke-WebRequest -Uri $zipUrl -OutFile $zipFile -UseBasicParsing }
            catch { Fail ("Download failed: {0}. Check the internet connection and that the repository name is correct." -f $_.Exception.Message) }
            finally { $ProgressPreference = $oldProgress }
            $extractDir = Join-Path $TempRoot 'extract'
            Expand-Archive -Path $zipFile -DestinationPath $extractDir -Force
            $found = Get-ChildItem -Path $extractDir -Recurse -Filter 'cli.py' -File | Select-Object -First 1
            if (-not $found) { Fail 'The downloaded archive does not look like Visa Autopilot (cli.py missing).' }
            $SourceDir = $found.Directory.FullName
            Write-Ok 'Downloaded and extracted'
        }

        # ---------- 4. Install / update, keeping data\ ----------
        Write-Step ("Installing to {0} ..." -f $InstallDir)
        $sameFolder = $false
        if (Test-Path $InstallDir) {
            $sameFolder = ((Resolve-Path $SourceDir).Path.TrimEnd('\') -ieq (Resolve-Path $InstallDir).Path.TrimEnd('\'))
        }
        if (-not $sameFolder) {
            New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
            $dataDir = Join-Path $InstallDir 'data'
            if (Test-Path $dataDir) {
                $DataBackup = Join-Path ([IO.Path]::GetTempPath()) ("VisaAutopilot-data-backup-" + (Get-Date -Format 'yyyyMMdd-HHmmss'))
                Copy-Item -Path $dataDir -Destination $DataBackup -Recurse -Force
                Write-Ok ("Existing client data backed up to {0}" -f $DataBackup)
            }
            # Remove old program files only; never touch data\ or .venv\
            Get-ChildItem -Path $InstallDir -Force | Where-Object { $_.Name -notin @('data', '.venv') } |
                Remove-Item -Recurse -Force
            Get-ChildItem -Path $SourceDir -Force | Where-Object { $_.Name -notin @('data', '.venv', '.git') } |
                ForEach-Object { Copy-Item -Path $_.FullName -Destination $InstallDir -Recurse -Force }
            if ((Test-Path $dataDir) -eq $false -and $DataBackup) { Copy-Item -Path $DataBackup -Destination $dataDir -Recurse -Force }
        } else {
            Write-Ok 'Running inside the install folder - keeping files as they are'
        }
        if (-not (Test-Path (Join-Path $InstallDir 'requirements.txt'))) { Fail 'requirements.txt is missing after copying the files.' }
        Write-Ok 'App files in place (client data preserved)'

        # ---------- 5. Python environment ----------
        Write-Step 'Setting up the private Python environment and packages...'
        Push-Location $InstallDir
        try {
            $venvPy = Join-Path $InstallDir '.venv\Scripts\python.exe'
            if (Test-Path $venvPy) {
                $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
                try { & $venvPy -c "import sys" 2>$null | Out-Null; $venvBroken = ($LASTEXITCODE -ne 0) } catch { $venvBroken = $true }
                finally { $ErrorActionPreference = $old }
                if ($venvBroken) { Remove-Item (Join-Path $InstallDir '.venv') -Recurse -Force }
            }
            if (-not (Test-Path $venvPy)) {
                $rc = Invoke-Native $py.Exe (@($py.Pre) + @('-m', 'venv', '.venv'))
                if ($rc -ne 0 -or -not (Test-Path $venvPy)) { Fail 'Could not create the Python environment (.venv).' }
            }
            $null = Invoke-Native $venvPy @('-m', 'pip', 'install', '--upgrade', 'pip', '--disable-pip-version-check', '-q')
            $rc = Invoke-Native $venvPy @('-m', 'pip', 'install', '-r', 'requirements.txt', '--disable-pip-version-check', '-q')
            if ($rc -ne 0) { Fail 'Installing Python packages failed. Check the internet connection and run the installer again.' }
            Write-Ok 'Packages installed'

            Write-Step 'Installing the Chromium browser used for the visa portals...'
            $rc = Invoke-Native $venvPy @('-m', 'playwright', 'install', 'chromium')
            if ($rc -ne 0) { Fail 'Downloading Chromium for Playwright failed. Check the internet connection and run the installer again.' }
            Write-Ok 'Chromium ready'

            Write-Step 'Checking that the app loads...'
            $rc = Invoke-Native $venvPy @('-c', "import dashboard.app, autopilot.recheck, cli; print('imports ok')")
            if ($rc -ne 0) { Fail 'The app did not load correctly after installation.' }
            Write-Ok 'App loads correctly'
        } finally { Pop-Location }

        # ---------- 6. Shortcuts + weekly portal check ----------
        Write-Step 'Creating shortcuts...'
        $runBat = Join-Path $InstallDir 'run.bat'
        $shell = New-Object -ComObject WScript.Shell
        $desktop = [Environment]::GetFolderPath('Desktop')
        $links = @((Join-Path $desktop 'Visa Autopilot.lnk'))
        $startMenu = Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs'
        if (Test-Path $startMenu) { $links += (Join-Path $startMenu 'Visa Autopilot.lnk') }
        foreach ($lnkPath in $links) {
            $lnk = $shell.CreateShortcut($lnkPath)
            $lnk.TargetPath = $runBat
            $lnk.WorkingDirectory = $InstallDir
            $lnk.Description = 'Global Visa Autopilot dashboard'
            $lnk.WindowStyle = 1
            $lnk.Save()
        }
        Write-Ok 'Desktop shortcut "Visa Autopilot" created'

        try {
            $taskCmd = '"{0}" "{1}" recheck' -f $venvPy, (Join-Path $InstallDir 'cli.py')
            $rc = Invoke-Native 'schtasks' @('/Create', '/F', '/SC', 'WEEKLY', '/D', 'MON', '/ST', '09:00', '/TN', 'GlobalVisaAutopilot-Recheck', '/TR', $taskCmd)
            if ($rc -eq 0) { Write-Ok 'Weekly portal re-check scheduled (Mondays 09:00, read-only)' }
            else { Write-Warn2 'Could not schedule the weekly portal re-check (optional).' }
        } catch { Write-Warn2 'Could not schedule the weekly portal re-check (optional).' }

        # ---------- Done ----------
        Write-Host ''
        Write-Host '  ================================================' -ForegroundColor Green
        Write-Host '   Installation complete!' -ForegroundColor Green
        Write-Host '  ================================================' -ForegroundColor Green
        Write-Host ("   App folder : {0}" -f $InstallDir)
        Write-Host '   Dashboard  : http://127.0.0.1:8765'
        Write-Host '   Start later: double-click "Visa Autopilot" on your Desktop'
        Write-Host ("   IMPORTANT  : back up {0}\data regularly - it holds the encrypted client records" -f $InstallDir)
        if ($DataBackup) { Write-Host ("   Data backup from this update: {0}" -f $DataBackup) }
        Write-Host ''
        Write-Host '   Starting the app...'
        Start-Process -FilePath $runBat -WorkingDirectory $InstallDir
    }
    catch {
        Write-Host ''
        Write-Host ("  INSTALL FAILED: {0}" -f $_.Exception.Message) -ForegroundColor Red
        if ($DataBackup -and (Test-Path $DataBackup)) { Write-Host ("  Your client data backup is safe at: {0}" -f $DataBackup) -ForegroundColor Yellow }
        Write-Host '  Fix the problem above and run the installer again. It is safe to re-run.' -ForegroundColor Yellow
    }
    finally {
        if (Test-Path $TempRoot) { Remove-Item -Path $TempRoot -Recurse -Force -ErrorAction SilentlyContinue }
    }
}
