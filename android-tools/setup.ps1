# Installs the Android command-line tools in %LOCALAPPDATA%\dincharya-android. Run by the owner only; it asks for Google's licence.
# No administrator rights, no PATH change, no service. Run it again after an interruption. Undo: TOOLCHAIN.md section 9.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$R = "$env:LOCALAPPDATA\dincharya-android"
New-Item -ItemType Directory -Force "$R\sdk\cmdline-tools" | Out-Null

function Install-Checked($Name, $Url, $Kind, $Sum, $Inside, $Target) {
  if (Test-Path $Target) { Write-Host "$Name is already there"; return }
  $D = "$R\download"
  if (Test-Path $D) { Remove-Item $D -Recurse -Force }
  New-Item -ItemType Directory $D | Out-Null
  Write-Host "Downloading $Name ..."
  curl.exe -fL --retry 3 --silent --show-error -o "$D\file.zip" $Url
  if ($LASTEXITCODE) { throw "$Name could not be downloaded" }
  if ((Get-FileHash -Algorithm $Kind "$D\file.zip").Hash -ne $Sum) { throw "$Name is not the expected file" }
  tar.exe -xf "$D\file.zip" -C $D
  if ($LASTEXITCODE) { throw "$Name could not be unpacked" }
  Move-Item "$D\$Inside" $Target
  Remove-Item $D -Recurse -Force
}

try {
  Install-Checked 'Java' 'https://github.com/adoptium/temurin21-binaries/releases/download/jdk-21.0.13.1%2B2/OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip' `
    'SHA256' 'bbebea1469996b276683c9299c227b294f85c847039c82633218186a4ad4fbf2' 'jdk-21.0.13.1+2' "$R\jdk"
  Install-Checked 'Android command-line tools' 'https://dl.google.com/android/repository/commandlinetools-win-17093898_latest.zip' `
    'SHA1' '967ec3b35648fec8bb5720e2745b04073767a1ce' 'cmdline-tools' "$R\sdk\cmdline-tools\latest"
  $env:JAVA_HOME = "$R\jdk"
  Write-Host "`nGoogle's Android SDK licence follows. Read it, and type y only if you agree.`n"
  & "$R\sdk\cmdline-tools\latest\bin\sdkmanager.bat" "--sdk_root=$R\sdk" 'platform-tools' 'platforms;android-37.0' 'build-tools;36.0.0'
  foreach ($File in 'platform-tools\adb.exe', 'platforms\android-37.0\android.jar', 'build-tools\36.0.0\aapt2.exe') {
    if (-not (Test-Path "$R\sdk\$File")) { throw "the package with $File is missing (licence not accepted, or no internet)" }
  }
  Write-Host "`nDONE. The Android tools are ready."
} catch {
  Write-Host "`nSTOPPED: $($_.Exception.Message). You can run this again."
  exit 1
}
