# Property propagation regression

Run from the repository root with Python 3 and the retained Clang 23 toolchain:

```powershell
python Test/PropertyPropagationScratchRegression.py --mutations
```

The default target is x86, matching the game. An additional native x64 check is
available with `--arch x64`. Use `--output <directory>` to keep build/run logs and
`results.json` in a chosen directory. No save file or game installation is used.

The runner extracts current functions from `CvPropertySolver.cpp` and
`CvPropertyPropagator.cpp`, and the current paged storage/context declarations
from `CvPropertySolver.h`. The C++ fixture supplies small game-object and stage
adapters. It executes the actual propagation formulas, context construction,
prediction/correction loops and `gatherAndSolve` stage ordering.

Coverage includes:

* Hand-calculated Crime spread, Disease gather and Education diffusion results,
  signed values and a source with no other targets.
* Poisoned shared input/output buffers, with different previous sizes, to catch
  stale predictions and accidental copying of the output cache.
* 18,035 contexts and 907,416 captured targets over 80 simulated turns. All three
  properties use all three propagation modes. Results must match independent
  per-context storage, with conservation checked for Gather and Diffuse.
* Inactive rules, changing target counts, duplicate/overlapping targets and
  changes to live amounts, target membership and activity after capture. Both
  passes must retain their original snapshot and avoid another target scan.
* Empty storage, boundaries at 127/128/129 and 255/256/257 entries, larger storage,
  clearing and reuse; real solver stage order and cleanup before publication.

`--mutations` additionally builds nine intentionally broken versions. Each must
compile and fail a regression assertion, rather than merely crash: stale input,
copied output buffer, live values replacing snapshots, lost context offsets,
mixed properties, accumulated targets, incomplete clear, publication before
cleanup and inactive-rule application. A surviving mutation fails the suite.

The tests need no historical Git objects or extra Python packages. Toolchain/SDK
locations can be overridden with `C2C_CLANG23`, `C2C_TEST_MSVC`,
`C2C_TEST_MSVC_LIB`, `C2C_TEST_WINDOWS_KITS` and `C2C_TEST_WINDOWS_SDK`.
The defaults locate this workspace's retained tools through the common Git root.

These are native numeric/storage regression tests; they do not validate the
entire game engine, XML loading or save compatibility.
