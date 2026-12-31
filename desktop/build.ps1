param([string]$Python="python")
$ErrorActionPreference="Stop"
Push-Location (Split-Path $PSScriptRoot)
try {
    & $Python -m PyInstaller --noconfirm --clean --log-level WARN --onedir --noupx --name engine --distpath build/payload --specpath build --workpath build/temp --add-data "$PWD/desk.js:." --add-data "$PWD/review.js:." --add-data "$PWD/reading.js:." --add-data "$PWD/grouping.js:." --add-data "$PWD/align.js:." --add-data "$PWD/onboarding.html:." "$PWD/app_server.py"
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
    & $Python -c "import shutil;shutil.make_archive('desktop/engine','zip','build/payload/engine')"
    if ($LASTEXITCODE) { throw "Packaging failed" }
    & go build -trimpath -buildvcs=false -ldflags="-s -w -H=windowsgui" -o Draftfolio.exe ./desktop/main.go
    if ($LASTEXITCODE) { throw "Go build failed" }
    & $Python -c "from PyInstaller.utils.win32.icon import CopyIcons_FromIco; CopyIcons_FromIco('Draftfolio.exe', ['desktop/Draftfolio.ico'])"
    if ($LASTEXITCODE) { throw 'Icon embedding failed' }
    Get-Item Draftfolio.exe | Select-Object Name,Length
} finally { Pop-Location }
