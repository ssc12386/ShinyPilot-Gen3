# Build-time dependencies only. No interpreter or MSI is registered on the PC.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string] $Directory)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$Directory = [IO.Path]::GetFullPath($Directory)
$packages = Join-Path $Directory 'packages'
$runtime = Join-Path $Directory 'runtime'
New-Item -ItemType Directory -Path $packages -Force | Out-Null

function Get-PinnedPackage([string]$Name, [string]$Url, [string]$Hash) {
    $target = Join-Path $packages $Name
    if (!(Test-Path -LiteralPath $target)) {
        Invoke-WebRequest -Uri $Url -OutFile $target -UseBasicParsing -TimeoutSec 240
    }
    if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ne $Hash) {
        throw "Unexpected SHA-256 of $target"
    }
    return $target
}

$msiHashes = [ordered]@{
    core = '9A60963CC3CF59CF9C89224D178ECE8B49C327C88A142F41293C7B6A3DC0C244'
    exe = '45D59CF16BC869B0798E640EE983D04C1F3CBC03B172B9DEEC81C0BA4CACFAEA'
    lib = '2F4E5061C8DBE6D5A85FA216EE7D12195B928363877A1D44BBA663908F6BD285'
    tcltk = '43645DF038A1FF5787F75ED1B2034727CFEE83C2B3CB9863B0A31D388EA4D065'
    ucrt = '40EBC49D8861B3292EA0E1C0EA289DB1E4777D5559AA12DB96B7EE375EF2ADFE'
}
$sdk = Get-PinnedPackage 'd3dx.nupkg' 'https://api.nuget.org/v3-flatcontainer/microsoft.dxsdk.d3dx/9.29.952.8/microsoft.dxsdk.d3dx.9.29.952.8.nupkg' 'EAD0906AE8A26C18A7525DA7490127A2110F7C58F18293738283E30E97C6EA4B'
foreach ($name in $msiHashes.Keys) {
    $msi = Get-PinnedPackage "$name.msi" "https://www.python.org/ftp/python/3.8.10/amd64/$name.msi" $msiHashes[$name]
    $signature = Get-AuthenticodeSignature -LiteralPath $msi
    if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notlike 'CN=Python Software Foundation,*') {
        throw "Invalid Python Software Foundation signature on $msi"
    }
    if (Test-Path -LiteralPath (Join-Path $runtime "$name.msi")) {continue}
    $arg = '/a "' + $msi + '" /qn /norestart TARGETDIR="' + $runtime + '" /L*v "' + $Directory + '\' + $name + '.log"'
    $process = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -ArgumentList $arg -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) {throw "Failed to extract $name.msi, code $($process.ExitCode)"}
}
Write-Output ('Standard build flags   --dxsdk "' + $sdk + '"')
Write-Output ('Win7 build flags       --dxsdk "' + $sdk + '" --win7-runtime "' + $runtime + '"')
