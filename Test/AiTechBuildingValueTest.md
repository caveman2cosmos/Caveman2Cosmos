# Technology building evaluation regression test

Run with Python 3 from the repository root:

```powershell
python -B Test/AiTechBuildingValueTest.py --mutations
```

The runner extracts and compiles the complete current
`CvPlayerAI::AI_techBuildingValue()` method from `Sources/CvPlayerAI.cpp`.
`AiTechBuildingValueFixtureTest.cpp` supplies scripted cities, buildings and game
services. The normally disabled `USE_BOTH_TECHBUILDING_EVALUATIONS` comparison
path stays disabled, as in the normal game build.

The 613 deterministic scenarios compare the returned score and wonder flag
against an independent Python integer model. They also check representative city
evaluation/cache call counts, with logging disabled and enabled. Coverage includes:

- Ordinary buildings, world/team/national wonders, maxed wonders and no cities.
- Certain, partial and impossible construction; representative city selection.
- Existing-building commerce, yield and specialist changes, including technology
  filtering and first-match behavior in the XML arrays.
- Negative contributions, C++ division rounding, signed 32-bit boundaries,
  weighted scores and cancellation before final saturation.

The executable must be x86 (`static_assert(sizeof(void*) == 4)`). Clang signed
overflow and invalid signed division instrumentation terminates on any detected
error. `--mutations` requires 15 deliberately broken variants to fail, including
each narrowed accumulator, original 32-bit products, missing return bounds and
an incorrect representative weighting factor. Logging mocks verify that both
active diagnostic calls use a 64-bit format for their widened value.

Inputs cover up to 64 cities and eight buildings per scenario. Percentage
modifiers are bounded to +/-1000; rates reach INT_MAX, while raw changes,
specialist changes and building scores include both signed 32-bit boundaries. These cases keep
intermediate arithmetic within signed 64-bit range. This tests the evaluator
with scripted inputs; it does not run the game or validate upstream scoring.

The default toolchain paths reuse retained local Clang 23, MSVC headers/libraries
and Windows SDK files under ignored `Build/`. Override them using `C2C_CLANG23`,
`C2C_TEST_MSVC`, `C2C_TEST_MSVC_LIB`, `C2C_TEST_WINDOWS_KITS` and
`C2C_TEST_WINDOWS_SDK` when needed. `--output` selects the artifact directory;
the default is `Build/AiTechBuildingValueTest`. Compiler/run logs and
`results.json` are kept there. No dependencies are downloaded and no save is
loaded or modified.
