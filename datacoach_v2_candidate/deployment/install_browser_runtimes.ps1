$ErrorActionPreference = 'Stop'
$candidateRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$stageRoot = Join-Path $candidateRoot ('.vendor-stage-' + [guid]::NewGuid().ToString('N'))
$pyStage = Join-Path $stageRoot 'pyodide'
$duckStage = Join-Path $stageRoot 'duckdb'
$pyExtract = Join-Path $pyStage 'package'
$duckExtract = Join-Path $duckStage 'package'
$pyTarget = Join-Path $candidateRoot 'frontend\vendor\pyodide\314.0.8\full'
$duckTarget = Join-Path $candidateRoot 'frontend\vendor\duckdb\1.32.0'

New-Item -ItemType Directory -Path $pyExtract,$duckExtract,$pyTarget,$duckTarget -Force | Out-Null
try {
    $pyTarballName = (& npm pack pyodide@314.0.8 --silent --pack-destination $pyStage `
        --registry=https://registry.npmjs.org --offline=false | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $pyTarballName) { throw 'Téléchargement npm Pyodide impossible.' }
    $duckTarballName = (& npm pack @duckdb/duckdb-wasm@1.32.0 --silent --pack-destination $duckStage `
        --registry=https://registry.npmjs.org --offline=false | Select-Object -Last 1).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $duckTarballName) { throw 'Téléchargement npm DuckDB-WASM impossible.' }

    & tar -xzf (Join-Path $pyStage $pyTarballName) -C $pyExtract --strip-components=1
    if ($LASTEXITCODE -ne 0) { throw 'Extraction Pyodide impossible.' }
    & tar -xzf (Join-Path $duckStage $duckTarballName) -C $duckExtract --strip-components=1
    if ($LASTEXITCODE -ne 0) { throw 'Extraction DuckDB-WASM impossible.' }

    $buildRoot = Join-Path $duckStage 'build'
    New-Item -ItemType Directory -Path $buildRoot | Out-Null
    & npm install --prefix $buildRoot --no-save --ignore-scripts `
        '@duckdb/duckdb-wasm@1.32.0' 'esbuild@0.28.2' `
        --registry=https://registry.npmjs.org --offline=false
    if ($LASTEXITCODE -ne 0) { throw 'Installation des outils de bundling DuckDB impossible.' }
    $duckEntry = Join-Path $buildRoot 'node_modules\@duckdb\duckdb-wasm\dist\duckdb-browser.mjs'
    $duckBundle = Join-Path $duckTarget 'duckdb-browser.bundle.mjs'
    & (Join-Path $buildRoot 'node_modules\.bin\esbuild.cmd') $duckEntry `
        --bundle --format=esm --platform=browser "--outfile=$duckBundle"
    if ($LASTEXITCODE -ne 0) { throw 'Création du bundle DuckDB-WASM impossible.' }

    $pyFiles = @('pyodide.mjs','pyodide.js','pyodide.asm.mjs','pyodide.asm.wasm',
                 'python_stdlib.zip','pyodide-lock.json')
    foreach ($name in $pyFiles) {
        Copy-Item -LiteralPath (Join-Path $pyExtract $name) -Destination $pyTarget -Force
    }
    foreach ($item in @(
        @{ Path = (Join-Path $pyTarget 'pyodide.mjs') },
        @{ Path = (Join-Path $pyTarget 'pyodide.js') },
        @{ Path = (Join-Path $duckTarget 'duckdb-browser.bundle.mjs') }
    )) {
        $path = $item.Path
        $content = [System.IO.File]::ReadAllText($path)
        $content = [System.Text.RegularExpressions.Regex]::Replace(
            $content, '(?m)^//# sourceMappingURL=.*\r?\n?', '')
        [System.IO.File]::WriteAllText($path, $content, [System.Text.UTF8Encoding]::new($false))
    }
    foreach ($name in @('duckdb-browser-mvp.worker.js','duckdb-mvp.wasm')) {
        Copy-Item -LiteralPath (Join-Path $duckExtract (Join-Path 'dist' $name)) `
            -Destination $duckTarget -Force
    }

    $lock = Get-Content -LiteralPath (Join-Path $pyTarget 'pyodide-lock.json') -Raw | ConvertFrom-Json
    $names = [System.Collections.Generic.HashSet[string]]::new([System.StringComparer]::OrdinalIgnoreCase)
    $queue = [System.Collections.Generic.Queue[string]]::new()
    foreach ($name in @('numpy','pandas','scipy')) { $queue.Enqueue($name) }
    while ($queue.Count -gt 0) {
        $name = $queue.Dequeue()
        if (-not $names.Add($name)) { continue }
        $entryProperty = $lock.packages.PSObject.Properties[$name]
        if (-not $entryProperty) { throw "Paquet absent du lockfile Pyodide : $name" }
        foreach ($dependency in $entryProperty.Value.depends) { $queue.Enqueue([string]$dependency) }
    }

    $packageBase = 'https://cdn.jsdelivr.net/pyodide/v314.0.8/full/'
    foreach ($name in $names) {
        $entry = $lock.packages.PSObject.Properties[$name].Value
        $fileName = [string]$entry.file_name
        $targetFile = Join-Path $pyTarget $fileName
        Invoke-WebRequest -Uri ($packageBase + $fileName) -OutFile $targetFile -UseBasicParsing
        $actualHash = (Get-FileHash -LiteralPath $targetFile -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -ne ([string]$entry.sha256).ToLowerInvariant()) {
            Remove-Item -LiteralPath $targetFile -Force
            throw "SHA-256 incorrect pour le paquet Pyodide $name."
        }
    }

    Write-Host 'Pyodide 314.0.8 et DuckDB-WASM 1.32.0 installés dans frontend/vendor.'
} finally {
    if (Test-Path -LiteralPath $stageRoot) {
        $resolvedStage = (Resolve-Path -LiteralPath $stageRoot).Path
        if (-not $resolvedStage.StartsWith($candidateRoot + '\',[System.StringComparison]::OrdinalIgnoreCase)) {
            throw "Refus de supprimer le dossier temporaire hors projet : $resolvedStage"
        }
        Remove-Item -LiteralPath $resolvedStage -Recurse -Force
    }
}
