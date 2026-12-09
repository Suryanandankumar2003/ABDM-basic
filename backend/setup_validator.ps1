$ErrorActionPreference = "Stop"
$tools = Join-Path $PSScriptRoot "tools"
$jarPath = Join-Path $tools "validator_cli.jar"
$igPackage = Join-Path $tools "ndhm.in-6.5.0.tgz"
New-Item -ItemType Directory -Path $tools -Force | Out-Null

function Find-Java21 {
    $ErrorActionPreference = "Continue"
    $candidates = @()
    if ($env:JAVA_PATH) { $candidates += $env:JAVA_PATH }
    $candidates += (Get-Command java -ErrorAction SilentlyContinue | ForEach-Object Source)
    $candidates += Get-ChildItem $tools -Filter java.exe -Recurse -ErrorAction SilentlyContinue | ForEach-Object FullName
    foreach ($candidate in $candidates) {
        if (-not $candidate) { continue }
        $version = & $candidate -version 2>&1 | Out-String
        if ($version -match 'version "21\.') { return $candidate }
    }
    return $null
}

$java = Find-Java21
if (-not $java) {
    Write-Host "Downloading Eclipse Temurin Java 21..."
    $assets = Invoke-RestMethod "https://api.adoptium.net/v3/assets/latest/21/hotspot?architecture=x64&image_type=jdk&os=windows&vendor=eclipse"
    $package = $assets[0].binary.package
    $zipPath = Join-Path $tools "temurin-21.zip"
    Invoke-WebRequest $package.link -OutFile $zipPath
    $actualHash = (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $package.checksum.ToLowerInvariant()) { throw "Java download checksum did not match Adoptium's published checksum." }
    $extractPath = Join-Path $tools "jdk-extract"
    Expand-Archive $zipPath $extractPath -Force
    $jdk = Get-ChildItem $extractPath -Directory | Select-Object -First 1
    Move-Item $jdk.FullName (Join-Path $tools "jdk-21-temurin") -Force
    Remove-Item $zipPath, $extractPath -Recurse -Force
    $java = Join-Path $tools "jdk-21-temurin\bin\java.exe"
}

if (-not (Test-Path $jarPath)) {
    Write-Host "Downloading official HL7 FHIR Validator CLI 7.0.1..."
    $release = Invoke-RestMethod "https://api.github.com/repos/hapifhir/org.hl7.fhir.core/releases/tags/7.0.1"
    $asset = $release.assets | Where-Object name -eq "validator_cli.jar" | Select-Object -First 1
    if (-not $asset) { throw "Validator CLI 7.0.1 was not present in the official release." }
    Invoke-WebRequest $asset.browser_download_url -OutFile $jarPath
    if ($asset.digest -match '^sha256:(.+)$') {
        $actualHash = (Get-FileHash $jarPath -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($actualHash -ne $Matches[1].ToLowerInvariant()) { Remove-Item $jarPath; throw "Validator checksum did not match GitHub's published digest." }
    } else {
        Write-Warning "The official release did not publish a SHA-256 digest; the download used GitHub HTTPS but could not be checksum-verified."
    }
}

$cacheRoot = Join-Path $env:USERPROFILE ".fhir\packages\ndhm.in#6.5.0"
$cachedManifest = Join-Path $cacheRoot "package\package.json"
if (-not (Test-Path $cachedManifest)) {
    if (-not (Test-Path $igPackage)) {
        Write-Host "Downloading the official NRCES ndhm.in#6.5.0 FHIR R4 package..."
        Invoke-WebRequest "https://www.nrces.in/ndhm/fhir/r4/package.tgz" -OutFile $igPackage
    }
    $extract = Join-Path $tools "ndhm-package-extract"
    if (Test-Path $extract) { Remove-Item $extract -Recurse -Force }
    New-Item -ItemType Directory -Path $extract | Out-Null
    & tar.exe -xzf $igPackage -C $extract
    if ($LASTEXITCODE -ne 0) { throw "Could not extract the NRCES implementation guide package." }
    $manifestPath = Join-Path $extract "package\package.json"
    if (-not (Test-Path $manifestPath)) { throw "The downloaded NRCES package has no package/package.json." }
    $manifest = Get-Content $manifestPath -Raw | ConvertFrom-Json
    if ($manifest.name -ne "ndhm.in" -or $manifest.version -ne "6.5.0") {
        throw "The NRCES package did not match the required ndhm.in#6.5.0 version."
    }
    New-Item -ItemType Directory -Path (Join-Path $cacheRoot "package") -Force | Out-Null
    Copy-Item (Join-Path $extract "package\*") (Join-Path $cacheRoot "package") -Recurse -Force
    Remove-Item $extract -Recurse -Force
}

$env:JAVA_PATH = $java
Write-Host "Java 21: $java"
Write-Host "Validator JAR: $jarPath"
Write-Host "NRCES package cached at: $cacheRoot"
Write-Host "Use FHIR_TX_SERVER=n/a for offline profile checks; terminology checks require the configured terminology server."
Write-Host "Set JAVA_PATH and FHIR_VALIDATOR_JAR in backend/.env if the paths differ."
