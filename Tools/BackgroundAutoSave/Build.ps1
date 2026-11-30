param([Parameter(Mandatory)][string]$WorkspaceRoot, [Parameter(Mandatory)][string]$Output)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $WorkspaceRoot).Path
$null = New-Item -ItemType Directory -Force -Path $Output
$outputRoot = (Resolve-Path -LiteralPath $Output).Path
$llvm = Join-Path $root 'Build/PerformanceFinalClang23_2026-11-25/llvm/bin'
$vc = Join-Path $root 'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207'
$kits = Join-Path $root 'Build/OpenCiv4/deps/msvc/Windows Kits/10'
$version = '10.0.26100.0'
$incs = @("/I$vc/include", "/I$kits/Include/$version/ucrt", "/I$kits/Include/$version/shared", "/I$kits/Include/$version/um")
$lib = Join-Path $vc 'lib/x86'
if (!(Test-Path -LiteralPath $lib)) { $lib = Join-Path $root 'Build/CrossCompilerDeterminism/msvc/lib/x86' }
$libs = @("/libpath:$lib", "/libpath:$kits/Lib/$version/ucrt/x86", "/libpath:$kits/Lib/$version/um/x86", "/libpath:$root/Build/deps/Microsoft SDKs/Windows/v6.0/Lib")
$legacy = Join-Path $root 'Build/deps/Microsoft Visual C++ Toolkit 2003/lib/msvcrt.lib'
$python = Join-Path $root 'Build/deps/Python24'
$cc = Join-Path $llvm 'clang-cl.exe'
$link = Join-Path $llvm 'lld-link.exe'
if ((& $cc --version | Out-String) -notmatch 'clang version 23\.') { throw 'Clang 23 is required' }
& $cc '--target=i686-pc-windows-msvc' /nologo /W0 /Zl /GS- /O2 @incs "/I$python/include" /c "$PSScriptRoot/Bridge.c" "/Fo$outputRoot/Bridge.obj"
if ($LASTEXITCODE) { throw 'Background save bridge compilation failed' }
& $link /dll /noentry /nodefaultlib @libs "/out:$outputRoot/_c2c_background_save.pyd" "$outputRoot/Bridge.obj" "$python/libs/python24.lib" $legacy kernel32.lib
if ($LASTEXITCODE) { throw 'Background save bridge link failed' }
& $cc '--target=i686-pc-windows-msvc' /nologo /W0 /Zl /GS- /O2 @incs /c "$PSScriptRoot/Worker.c" "/Fo$outputRoot/Worker.obj"
if ($LASTEXITCODE) { throw 'Background save worker compilation failed' }
& $link /subsystem:console /entry:worker_entry /nodefaultlib @libs "/out:$outputRoot/C2CBackgroundSave.exe" "$outputRoot/Worker.obj" $legacy kernel32.lib advapi32.lib shell32.lib
if ($LASTEXITCODE) { throw 'Background save worker link failed' }
Write-Output "Built V4 autosave runtime in $outputRoot"
