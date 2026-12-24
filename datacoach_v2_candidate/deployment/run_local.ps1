param(
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8000
)

$previousProvider = $env:DATACOACH_PROVIDER
$previousModel = $env:DATACOACH_MODEL
$previousFallbackModel = $env:DATACOACH_FALLBACK_MODEL
$previousModelTimeout = $env:DATACOACH_MODEL_TIMEOUT
$previousGeminiKey = $env:GEMINI_API_KEY

$candidateRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$envFile = Join-Path $candidateRoot ".env"
$localEnvironmentNames = @("DATACOACH_PROVIDER", "DATACOACH_MODEL",
    "DATACOACH_FALLBACK_MODEL", "DATACOACH_MODEL_TIMEOUT", "GEMINI_API_KEY")
if (Test-Path -LiteralPath $envFile) {
    foreach ($line in Get-Content -LiteralPath $envFile) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $name = $Matches[1]
            $value = $Matches[2]
            if ($name -notin $localEnvironmentNames) { continue }
            if ($value.Length -ge 2 -and (($value.StartsWith('"') -and $value.EndsWith('"')) -or
                    ($value.StartsWith("'") -and $value.EndsWith("'")))) {
                $value = $value.Substring(1, $value.Length - 2)
            }
            if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($name, "Process"))) {
                [Environment]::SetEnvironmentVariable($name, $value, "Process")
            }
        }
    }
}
$databaseDirectory = Join-Path $candidateRoot "data"
New-Item -ItemType Directory -Path $databaseDirectory -Force | Out-Null

$tokenFile = Join-Path $candidateRoot ".local-token"
$createdToken = $false
$localToken = if (Test-Path -LiteralPath $tokenFile) {
    (Get-Content -LiteralPath $tokenFile -Raw).Trim()
} else { "" }
if ($localToken.Length -lt 32) {
    $randomBytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $random.GetBytes($randomBytes)
    } finally {
        $random.Dispose()
    }
    $localToken = [Convert]::ToBase64String($randomBytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
    [IO.File]::WriteAllText($tokenFile, $localToken, [Text.UTF8Encoding]::new($false))
    $createdToken = $true
}
$tokenEntry = @{ token = $localToken; user_id = "local-owner" }
$tokenConfiguration = ConvertTo-Json -InputObject @($tokenEntry) -Compress

$env:DATACOACH_DATABASE_PATH = Join-Path $databaseDirectory "datacoach-local.sqlite3"
$env:DATACOACH_ACCESS_TOKENS_JSON = $tokenConfiguration
$env:DATACOACH_ALLOWED_ORIGINS = "http://${HostAddress}:${Port}"
$env:DATACOACH_COOKIE_SECURE = "false"

if ([string]::IsNullOrWhiteSpace($env:DATACOACH_PROVIDER)) {
    $env:DATACOACH_PROVIDER = "gemini"
}
if ([string]::IsNullOrWhiteSpace($env:DATACOACH_MODEL)) {
    $env:DATACOACH_MODEL = "gemini-3.5-flash-lite"
}
if ($env:DATACOACH_PROVIDER -eq "gemini" -and [string]::IsNullOrWhiteSpace($env:GEMINI_API_KEY)) {
    $secureKey = Read-Host "Clé API Gemini (saisie masquée)" -AsSecureString
    if (-not $secureKey -or $secureKey.Length -eq 0) {
        throw "La clé GEMINI_API_KEY est requise pour utiliser Gemini."
    }
    $keyPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureKey)
    try {
        $env:GEMINI_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($keyPointer)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($keyPointer)
        $secureKey.Dispose()
    }
}

Write-Host "API locale: http://${HostAddress}:${Port}"
Write-Host "Workspace: http://${HostAddress}:${Port}/"
Write-Host "Documentation API: http://${HostAddress}:${Port}/docs"
if ($createdToken) {
    Write-Host "Jeton local initial (garde-le local): $localToken"
} else {
    Write-Host "Jeton local réutilisé depuis .local-token."
}
Write-Host "Fournisseur local: $($env:DATACOACH_PROVIDER); modèle: $($env:DATACOACH_MODEL)"
Write-Host "La clé fournisseur n’est pas affichée."

Push-Location -LiteralPath $candidateRoot
try {
    $pythonExe = Join-Path $candidateRoot '.venv\Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $pythonExe = Join-Path (Split-Path $candidateRoot -Parent) '.venv\Scripts\python.exe'
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) { $pythonExe = 'python' }
    & $pythonExe -m uvicorn backend.api.app:app --host $HostAddress --port $Port
} finally {
    Pop-Location
    $env:DATACOACH_PROVIDER = $previousProvider
    $env:DATACOACH_MODEL = $previousModel
    $env:DATACOACH_FALLBACK_MODEL = $previousFallbackModel
    $env:DATACOACH_MODEL_TIMEOUT = $previousModelTimeout
    $env:GEMINI_API_KEY = $previousGeminiKey
}
