# Launches the existing postits_pc.py exactly as open_postits.bat did.
# Data lives at %APPDATA%\PostItsPC\postits.json - independent of this
# launcher's location, so nothing here can touch it.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$projectDir = $PSScriptRoot

$py = Get-Command pyw -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command pythonw -ErrorAction SilentlyContinue }
if (-not $py) {
    [System.Windows.Forms.MessageBox]::Show('Python 3 nao encontrado. Instale de python.org e marque "Add Python to PATH".', 'PostIts') | Out-Null
    exit 1
}
Start-Process -FilePath $py.Source -ArgumentList '-3', 'postits_pc.py' -WorkingDirectory $projectDir
