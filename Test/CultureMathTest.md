# Culture arithmetic regression

Run from the repository root with Python 3 and retained Clang 23 inputs:

```powershell
python Test/CultureMathTest.py --mutations
```

The runner targets x86 explicitly. `CultureMathFixtureTest.cpp` receives the
current helper, extracted production functions and arithmetic blocks. No
historical Git source, external Python packages or sanitizer runtime is needed.
Results and build/run logs are written to `Build/CultureMathTest` by default;
use `--output <directory>` to choose another location.

The exact Python integer oracles cover:

* Saturation, scaled culture amounts and percentages, including signed changes,
  zero totals, extra decimal digits and large multi-player totals.
* City and plot totals/percentages, alive-player filtering and legacy city
  culture getters; friendly culture includes teams, vassals and open borders.
* Plot increments and the existing billion-culture rescaling rule; city culture
  unit conversion and its existing increment/saturation implementation.
* Cultural anger and war weariness, including war modifiers, rebel caps and
  large positive/negative weariness changes.
* Espionage city/plot amounts, mission base cost and the matching tooltip
  expression; Great Work distribution, remainder and national-culture updates.
* Combat/pillage transfer amounts, protected fort remainder, AI city-site
  cultural resistance and the culture-based liberation score.

The fixture supplies lightweight world adapters and records setter arguments.
It exercises arithmetic and forwarding behavior; it does not render UI, replay
missions, simulate a complete turn or certify save compatibility. Culture
values and totals follow the existing signed 32-bit storage and player bounds.
Scaled-amount divisors are positive, as at the production call sites. The
multi-player cases use the repository's current `MAX_PLAYERS`.

`--mutations` builds 16 deliberately broken variants of the helper/callers.
Each must compile and fail a fixture assertion or the local overflow handler;
an escaped mutation or an unrelated process crash fails the suite.

Tool locations may be overridden with `C2C_CLANG23`, `C2C_TEST_MSVC`,
`C2C_TEST_MSVC_LIB`, `C2C_TEST_WINDOWS_KITS` and `C2C_TEST_WINDOWS_SDK`.
