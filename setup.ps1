# Run with PowerShell 7 and uv on Windows x64.
[CmdletBinding()]
param([ValidateNotNullOrEmpty()][string]$OfflineAssets)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Set-Location -LiteralPath $PSScriptRoot
if ($PSBoundParameters.ContainsKey('OfflineAssets')) {
    # 4.4 uses the local wheelhouse exclusively. No fall-through to the historical installer.
    $assetsRoot = (Resolve-Path -LiteralPath $OfflineAssets).Path
    $base = Join-Path $assetsRoot 'python\python.exe'
    if (!(Test-Path -LiteralPath $base -PathType Leaf)) {throw 'Missing offline CPython: python/python.exe'}
    $expected = (Get-Content -Raw -Encoding UTF8 delivery44/manifest.json | ConvertFrom-Json).python.sha256
    if ((Get-FileHash -LiteralPath $base -Algorithm SHA256).Hash -ne $expected) {throw 'Unexpected python/python.exe'}
    if (!(Get-Command uv -ErrorAction SilentlyContinue)) {throw 'Install uv for Windows first.'}
    & $base -B -E -s -X utf8 -m delivery44.install $assetsRoot
    if ($LASTEXITCODE) {throw 'Offline setup failed. Follow the recovery guide.'}
    return
}
if (Test-Path -LiteralPath '.cache/installed44') {
    throw 'Existing offline install. Use -OfflineAssets or start in a new directory.'
}
$env:UV_CACHE_DIR = "$PSScriptRoot\.cache\uv"
$env:UV_PYTHON_INSTALL_DIR = "$PSScriptRoot\.cache\python"
$env:UV_LINK_MODE = 'copy'
$env:UV_HTTP_TIMEOUT = '120'

function Get-VerifiedAsset([string]$Url, [string]$Path, [string]$Hash) {
    if (!(Test-Path -LiteralPath $Path)) {
        Write-Host "Downloading $Path"
        Invoke-WebRequest -Uri $Url -OutFile "$Path.part" -MaximumRetryCount 2 -TimeoutSec 600
        if ((Get-FileHash -LiteralPath "$Path.part").Hash -ne $Hash) {throw "Bad checksum: $Path.part"}
        Move-Item -LiteralPath "$Path.part" -Destination $Path
    }
    if ((Get-FileHash -LiteralPath $Path).Hash -ne $Hash) {throw "Bad checksum: $Path"}
}

Get-VerifiedAsset 'https://codeload.github.com/superlinear-ai/raglite/zip/refs/tags/v1.1.1' 'raglite-v1.1.1.zip' '68875be38341adfaeb14a000d91651598893e768a8b733a06b3cfda505639627'
if (!(Test-Path raglite-1.1.1)) { Expand-Archive raglite-v1.1.1.zip -DestinationPath . }
if (!(Test-Path .venv)) {
    uv venv --managed-python --python 3.12.15 .venv
    if ($LASTEXITCODE) {throw 'uv venv failed'}
}
$python = '.\.venv\Scripts\python.exe'
& $python -X utf8 -c 'from local_runtime import check_source; check_source()'
if ($LASTEXITCODE) {throw 'Invalid source baseline'}
uv pip install --python $python --index-url https://pypi.org/simple -r requirements-win.lock
if ($LASTEXITCODE) {throw 'uv install failed'}
uv pip check --python $python
if ($LASTEXITCODE) {throw 'Dependency check failed'}
New-Item -ItemType Directory -Force models,reports,.cache | Out-Null
foreach ($asset in (Get-Content -Raw assets.json | ConvertFrom-Json)) {
    Get-VerifiedAsset $asset.url "models/$($asset.name)" $asset.sha256
}
& $python -X utf8 local_runtime.py
if ($LASTEXITCODE) {throw 'Asset setup failed'}

# The runtime always loads its weights locally. Only this installer uses the network.
if (-not $env:VR_RECALL_MODELS) {
    New-Item -ItemType Directory -Force -Path 'models/extras/minilm' | Out-Null
    $mini = 'https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/resolve/e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
    Get-VerifiedAsset "$mini/tokenizer.json?download=true" 'models/extras/minilm/tokenizer.json' '2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8'
    Get-VerifiedAsset "$mini/onnx/model_quint8_avx2.onnx?download=true" 'models/extras/minilm/model_quint8_avx2.onnx' '98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f'
    Get-VerifiedAsset 'https://huggingface.co/Qwen/Qwen3-1.7B-GGUF/resolve/90862c4b9d2787eaed51d12237eafdfe7c5f6077/Qwen3-1.7B-Q8_0.gguf?download=true' 'models/extras/qwen.gguf' '061b54daade076b5d3362dac252678d17da8c68f07560be70818cace6590cb1a'
}
& $python -B -X utf8 -c "from phase3.resources import weight,locked; locked(); [weight(k) for k in ('mini','tokenizer','q3','bge','q2')]"
if ($LASTEXITCODE) { throw 'Model or input validation failed' }
& $python -B -X utf8 -m vr.index
if ($LASTEXITCODE) { throw 'Failed to build local DuckDB index' }
& $python -B -X utf8 -c "from phase3.resources import locked; locked()"
if ($LASTEXITCODE) { throw 'Generated chunks differ from the frozen corpus' }
& $python -B -X utf8 -c "from delivery44.checks import record_database; record_database()"
if ($LASTEXITCODE) { throw 'Database fingerprint mismatch. Rebuild in a clean directory.' }
