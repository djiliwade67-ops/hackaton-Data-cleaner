param(
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8000
)

$previousProvider = $env:DATACOACH_PROVIDER
$previousModel = $env:DATACOACH_MODEL
$previousFallbackModel = $env:DATACOACH_FALLBACK_MODEL
$previousModelTimeout = $env:DATACOACH_MODEL_TIMEOUT
$previousGeminiKey = $env:GEMINI_API_KEY
$previousAnthropicKey = $env:ANTHROPIC_API_KEY
$previousGroqKey = $env:GROQ_API_KEY
$previousDeepseekKey = $env:DEEPSEEK_API_KEY
$previousDashscopeKey = $env:DASHSCOPE_API_KEY
$previousLocalToken = $env:DATACOACH_LOCAL_TOKEN
$previousLocalAuth = $env:DATACOACH_LOCAL_AUTH
$previousAccessTokens = $env:DATACOACH_ACCESS_TOKENS_JSON
$previousDatabasePath = $env:DATACOACH_DATABASE_PATH
$previousAllowedOrigins = $env:DATACOACH_ALLOWED_ORIGINS
$previousCookieSecure = $env:DATACOACH_COOKIE_SECURE
$previousSmtpHost = $env:DATACOACH_SMTP_HOST
$previousSmtpPort = $env:DATACOACH_SMTP_PORT
$previousSmtpUsername = $env:DATACOACH_SMTP_USERNAME
$previousSmtpPassword = $env:DATACOACH_SMTP_PASSWORD
$previousSmtpFrom = $env:DATACOACH_SMTP_FROM
$previousSmtpStartTls = $env:DATACOACH_SMTP_STARTTLS

$candidateRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
$envFile = Join-Path $candidateRoot ".env"
$localEnvironmentNames = @("DATACOACH_PROVIDER", "DATACOACH_MODEL",
    "DATACOACH_FALLBACK_MODEL", "DATACOACH_MODEL_TIMEOUT", "DATACOACH_LOCAL_TOKEN",
    "GEMINI_API_KEY", "ANTHROPIC_API_KEY", "GROQ_API_KEY", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY",
    "DATACOACH_SMTP_HOST", "DATACOACH_SMTP_PORT", "DATACOACH_SMTP_USERNAME", "DATACOACH_SMTP_PASSWORD",
    "DATACOACH_SMTP_FROM", "DATACOACH_SMTP_STARTTLS")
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
$localToken = $env:DATACOACH_LOCAL_TOKEN
if ([string]::IsNullOrWhiteSpace($localToken) -and (Test-Path -LiteralPath $tokenFile)) {
    $localToken = (Get-Content -LiteralPath $tokenFile -Raw).Trim()
}
if ([string]::IsNullOrWhiteSpace($localToken) -or $localToken.Length -lt 32) {
    $randomBytes = New-Object byte[] 32
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $random.GetBytes($randomBytes)
    } finally {
        $random.Dispose()
    }
    $localToken = [Convert]::ToBase64String($randomBytes).TrimEnd("=").Replace("+", "-").Replace("/", "_")
}
$envLines = if (Test-Path -LiteralPath $envFile) { @(Get-Content -LiteralPath $envFile) } else { @() }
$tokenLineFound = $false
for ($index = 0; $index -lt $envLines.Count; $index++) {
    if ($envLines[$index] -match '^\s*DATACOACH_LOCAL_TOKEN\s*=') {
        $envLines[$index] = "DATACOACH_LOCAL_TOKEN=$localToken"
        $tokenLineFound = $true
    }
}
if (-not $tokenLineFound) { $envLines += "DATACOACH_LOCAL_TOKEN=$localToken" }
[IO.File]::WriteAllLines($envFile, $envLines, [Text.UTF8Encoding]::new($false))
$env:DATACOACH_LOCAL_TOKEN = $localToken
$tokenEntry = @{ token = $localToken; user_id = "local-owner" }
$tokenConfiguration = ConvertTo-Json -InputObject @($tokenEntry) -Compress

if ([string]::IsNullOrWhiteSpace($env:DATACOACH_PROVIDER)) {
    $env:DATACOACH_PROVIDER = "gemini"
}
if ([string]::IsNullOrWhiteSpace($env:DATACOACH_MODEL)) {
    $env:DATACOACH_MODEL = "gemini-3.5-flash-lite"
}
$providerKeyNames = @{
    gemini = "GEMINI_API_KEY"
    claude = "ANTHROPIC_API_KEY"
    anthropic = "ANTHROPIC_API_KEY"
    groq = "GROQ_API_KEY"
    deepseek = "DEEPSEEK_API_KEY"
    qwen = "DASHSCOPE_API_KEY"
    dashscope = "DASHSCOPE_API_KEY"
}
$requiredProviderKey = $providerKeyNames[$env:DATACOACH_PROVIDER]
if ($requiredProviderKey -and [string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($requiredProviderKey, "Process"))) {
    throw "Renseigne $requiredProviderKey dans .env pour utiliser $($env:DATACOACH_PROVIDER)."
}

# Auto-select next free port if requested port is already in use
function Test-PortInUse {
    param([string]$Addr, [int]$TestPort)
    $listener = $null
    try {
        $ip = [System.Net.IPAddress]::Parse($Addr)
        $listener = New-Object System.Net.Sockets.TcpListener($ip, $TestPort)
        $listener.Start()
        return $false
    } catch {
        return $true
    } finally {
        if ($listener) { $listener.Stop() }
    }
}

$requestedPort = $Port
if (Test-PortInUse -Addr $HostAddress -TestPort $Port) {
    $freePort = $null
    for ($candidate = $Port + 1; $candidate -le $Port + 20; $candidate++) {
        if (-not (Test-PortInUse -Addr $HostAddress -TestPort $candidate)) {
            $freePort = $candidate
            break
        }
    }
    if (-not $freePort) {
        throw "Le port $requestedPort est occupé et aucun port libre n’a été trouvé entre $($requestedPort + 1) et $($requestedPort + 20)."
    }
    Write-Host "Le port $requestedPort est déjà utilisé — bascule automatique vers le port $freePort." -ForegroundColor Yellow
    $Port = $freePort
}

$env:DATACOACH_DATABASE_PATH = Join-Path $databaseDirectory "datacoach-local.sqlite3"
$env:DATACOACH_ACCESS_TOKENS_JSON = $tokenConfiguration
$env:DATACOACH_ALLOWED_ORIGINS = "http://${HostAddress}:${Port}"
$env:DATACOACH_COOKIE_SECURE = "false"
$env:DATACOACH_LOCAL_AUTH = "true"

Write-Host "API locale: http://${HostAddress}:${Port}"
Write-Host "Workspace: http://${HostAddress}:${Port}/"
Write-Host "Documentation API: http://${HostAddress}:${Port}/docs"
Write-Host "Session locale prête: le workspace se connecte automatiquement."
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
    $env:ANTHROPIC_API_KEY = $previousAnthropicKey
    $env:GROQ_API_KEY = $previousGroqKey
    $env:DEEPSEEK_API_KEY = $previousDeepseekKey
    $env:DASHSCOPE_API_KEY = $previousDashscopeKey
    $env:DATACOACH_LOCAL_TOKEN = $previousLocalToken
    $env:DATACOACH_LOCAL_AUTH = $previousLocalAuth
    $env:DATACOACH_ACCESS_TOKENS_JSON = $previousAccessTokens
    $env:DATACOACH_DATABASE_PATH = $previousDatabasePath
    $env:DATACOACH_ALLOWED_ORIGINS = $previousAllowedOrigins
    $env:DATACOACH_COOKIE_SECURE = $previousCookieSecure
    $env:DATACOACH_SMTP_HOST = $previousSmtpHost
    $env:DATACOACH_SMTP_PORT = $previousSmtpPort
    $env:DATACOACH_SMTP_USERNAME = $previousSmtpUsername
    $env:DATACOACH_SMTP_PASSWORD = $previousSmtpPassword
    $env:DATACOACH_SMTP_FROM = $previousSmtpFrom
    $env:DATACOACH_SMTP_STARTTLS = $previousSmtpStartTls
}
