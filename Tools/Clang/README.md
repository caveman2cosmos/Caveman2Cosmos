# Clang 23 x86 Full LTO build

This opt-in release build keeps the original Civ4 x86 engine, VC71 STL layouts,
Python 2.4, Boost.Python and save fields. Existing FASTBuild configurations remain
available. No performance branches, profiling data or game installations are used
as build inputs. The script never deploys its output.

Requirements:

- Windows, Python 3.10 or later, and this repository's FASTBuild.
- LLVM 23 (`clang-cl.exe`, `lld-link.exe`, `llvm-lib.exe`, `llvm-readobj.exe`).
  The tested version is 23.1.6. Download the Windows toolchain from the
  [official LLVM releases](https://github.com/llvm/llvm-project/releases).
- The normal C2C dependency package, including VC71 and Windows SDK 6.0.
- [Xerces-C 3.1.1 source archive](https://archive.apache.org/dist/xerces/c/3/sources/xerces-c-3.1.1.zip),
  unpacked separately. The tested ZIP SHA-256 is
  `9f819de1fe453d42946f9e82fa7835a456fa2369c11304111aeb088bf5b70b2c`.
- MSVC x86 runtime libraries (`msvcrt.lib`, `vcruntime.lib`) and the Windows SDK
  x86 Universal CRT library directory. These supplement legacy runtime support;
  they do not replace the VC71 STL headers or the engine's string ABI.

From the repository root, replace the example tool paths with your installation:

```powershell
python Tools/Clang/Build.py --llvm-bin C:/LLVM23/bin --deps Build/deps `
  --xerces-source C:/Dependencies/xerces-c-3.1.1 `
  --msvc-lib C:/VS/VC/Tools/MSVC/14.44.35207/lib/x86 `
  --ucrt-lib "C:/Program Files (x86)/Windows Kits/10/Lib/10.0.26100.0/ucrt/x86" `
  --output Build/Clang23LTO --jobs 2
python Tools/Clang/Check.py --build Build/Clang23LTO `
  --llvm-bin C:/LLVM23/bin --deps Build/deps
```

All C2C translation units use `/O2`, SSE2 and `-flto=full`; LLD links the x86
large-address-aware DLL and its PDB. Xerces is also rebuilt as LLVM bitcode,
using its original Windows Release-Static source list and VC71 feature set.
The supplied Boost/Python libraries retain their original VC71-compatible ABI.
PGO is deliberately absent. No compiler/runtime binaries are committed.

Private copies of four VC71 headers supply required template syntax, `offsetof`,
the signed 64-bit minimum and compiler-backed variadic argument handling.
The dependency package itself is never modified. The legacy CRT archive copy
removes only its duplicate array-destructor helper before linking modern support.

The check verifies x86/LAA flags, legacy runtime imports and a VC71 caller using
Clang-returned short and heap-allocated strings, including destruction. It is not
a complete game ABI or gameplay-equivalence test. Before shipping, load an old
save in the actual game and compare a sufficiently long VC71/Clang replay with
matching RNG, decisions, save payloads and build settings. Benchmark the same
source and save separately; previous Performance Final percentages are not a
measurement of this master build.
