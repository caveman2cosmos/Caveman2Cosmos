# Full modifier recalculation repairs

## One-shot city-event food (2026-11-28)

`CvCity::recalculateModifiers()` replays stored events through
`CvCity::applyEvent(event, NULL)`. The null argument means restore persistent
modifiers only. Food rewards and losses previously lacked that replay guard,
so a rebuild reapplied historical food effects to the current stockpile.
The repair adds `!adjustModifiersOnly` to the food branch; ordinary events
retain their original food and percentage calculations.

The original C2C block dates to at least 2019-08-12 (`7d8190740`) and is present
in the forum revision `388913840a0be9f21d0305660eff4835b51db428`.
No XML or save format changes are involved in this repair.

Validation:

* `Test/RecalculationFoodRegressionTest.py` compiles the production event prefix
  with Clang 23. It checks 125 initial-food/fixed-food/percentage combinations:
  normal application, two modifier-only replays, rejected events, persistent
  happiness/health and one-shot timers.
* Loaded the compatible original C2C/performanceFinal Sunlight save in the
  isolated original x86 game with the fixed Clang 23 DLL. Both full modifier
  recalculations preserved food in all **382 cities**, without advancing a turn.
  Previously, the first and second passes changed food in 184 and 157 cities.
* The initial snapshots match the retained unfixed run byte for byte. All
  non-food fields in both post-recalculation snapshots match the unfixed run.
  Both RNG seeds remain unchanged. This establishes that the food guard has no
  other recorded state effects in this zero-turn probe.
* Original save and live DLL unchanged; private runtime files restored; no
  Python tracebacks. Temporary native building diagnostics remain under Build.

Evidence: shared workspace `Build/RecalcFix_2026-11-28/food-test-results.json`,
`fixed-01`, and the earlier `Build/RecalculationCause_2026-11-28`.
Input SHA256:
`0e452d94b1bf191f47b3ab323a14bb06af84c37e46dbff68f540a366a57d9e1c`.

This repair does not certify that other fields reconstructed by a full rebuild
are identical to a normal load. Building activity, counts and economic outputs
are investigated separately; full-recalculation and normal-load runs must use
the same loading protocol when treated as a same-world performance pair.

## Building activity and economic state investigation (2026-11-28)

The following historical findings were confirmed separately from the food
repair above. The follow-up repair described below addresses them.

### Resource dependencies are checked against temporary supply

`CvCity::clearModifierTotals()` clears the disabled-building set.
City modifier reconstruction processes every owned, non-replaced valid
building. This includes producers that may later fail their resource
requirements. Their output is temporarily published by
`CvCity::processBuilding()` -> `changeFreeBonus()`.

After rebuilding plot groups and trade routes, `CvGame::recalculateModifiers()`
visits cities once and calls `checkBuildings(false)`. That call can disable a
producer and withdraw its supply after an earlier consumer has passed its
check. There is no final pass over consumers whose requirements just changed.
Thus repeating the *entire* recalculation repeats the same temporary supply
and ordering; identical active sets after two full recalculations do not prove
that the set satisfies the final requirements.

Evidence on the compatible Sunlight save, without advancing any turn:

* Native reason tracing accounts for the first recalculation's 315 newly
  disabled buildings: **295 missing resources**, **20 replaced buildings**.
  It also reproduces the 171 newly enabled buildings.
* Snapshotting actual resource availability shows **161** of those newly
  enabled buildings still fail their trade-resource requirements afterward.
  Example: player 1, city 8192 has active `BUILDING_COFFEE_SHOP` with
  `BONUS_ROASTED_COFFEE == 0`; player 2, city 8192 has active
  `BUILDING_SMITH_ELECTRUM` with `BONUS_ELECTRUM_INGOTS == 0`.
  The native check previously accepted them during temporary supply.
* After two full recalculations, one ordinary global building check disables
  another **224 buildings**, changing yields in 133 cities and commerce in
  109. A second check disables another **14**, changing yields in 14 cities
  and commerce in four. A third makes no recorded state change. Owned building
  sets and aggregate building counts do not change during these extra checks.
* On an ordinary fresh load, without full recalculation, three ordinary checks
  disable 320, 59 and 10 buildings respectively (and enable six in the first
  pass). This demonstrates a dependency-order problem in normal maintenance
  too; it is not unique to the explicit rebuild.

The follow-up repair below updates consumers until resource dependencies
settle, with explicit convergence and cycle detection. Merely adding another
full recalculation does not solve this problem. The diagnostic repeated checks
above reproduce the fault; they are not the production algorithm.

### Free-building effects run while their destination is being rebuilt

`CvTeam::recalculateModifiers()` clears `m_paiObsoleteBuildingCount` before
calling player/city reconstruction, and calls `processTech()` afterward.
`CvCity::setFreeBuilding()` uses `CvTeam::isObsoleteBuilding()`, which reads that
temporarily cleared counter. However, city reconstruction tests obsolescence
using `isHasTech()`, whose stored knowledge is already present.

Consequently a replayed building can grant an obsolete free building to a
cleared destination city. The grant immediately runs `setupBuilding()` and
`processBuilding()`. When that destination is reconstructed, its obsolete
ledger entry is discarded through `alterBuildingLedger(false)` without undoing
those already-applied effects.

Native accounting identifies **44 counted buildings absent from the final
owned sets**: 27 `BUILDING_BONFIRE`, 11 `BUILDING_WALLS`, one
`BUILDING_WATER_PIPES`, and five `BUILDING_SCHOOL_OF_SCRIBES`.
These are effects introduced during the reconstruction itself, not physical
buildings removed by changed XML.

There is a related non-obsolete case: player 24, city 98314 receives
`BUILDING_INDIGO_GATHERER` during reconstruction of city 24578. The grant
increments its destination's cleared count from zero and applies its effects.
Later city 98314's own reconstruction processes that owned building again.
The trace records two `handleBuildingCounts(+1)` calls for this building.
Its count is therefore **301 after the first rebuild, 300 after the second**,
and the second pass removes the extra commerce yield and associated income.

The follow-up separates restoring free-building entitlement counters from
granting buildings. Grants wait until destination modifiers and technology
obsolescence are ready, before resource dependencies are resolved. This avoids
both processing obsolete grants and replaying new grants twice.

### The loaded aggregate counts are already inconsistent

Before any explicit rebuilding, 206 of 382 cities have building counts larger
than their actual owned-building lists, totaling **300 excess counts**.
The rebuild changes counts in 177 cities, but leaves the 44 ghost counts and
one doubled new building described above. The trace accounts for all 45 excess
counts after the first rebuild. A second full rebuild removes only the doubled
Indigo count; the 44 ghost counts reappear in the same way.

The save's building mapping table contains 5,086 distinct types, all present in
the actual current runtime. The observed counter mismatch is therefore not a
case of missing/deleted building type names being silently dropped on load.
This mapping check does not establish historical equality of every XML value
at save creation. No Assets changes exist between the retained forum source
revision and the current performance revision, and the earlier forum/current
zero-turn probes produced byte-identical recorded states.

These independently observed mechanisms explain why unchanged XML does not
make a full modifier rebuild a neutral operation. They account for concrete
building and economic discrepancies; this investigation does not provide an
exhaustive numerical decomposition of every city yield/commerce delta.

Evidence in shared workspace `Build/RecalcFix_2026-11-28`:
`building-reasons.json`, `resource-causality.json`, `count-causality.json`,
`building-check-results.json`, `post-results.json`,
`save-type-inspection.json`; raw runs `fixed-01`, `check-01`, `post-01`.
All runs used the compatible copied save, advanced zero turns, preserved both
RNG seeds and food, wrote no saves, and restored the private runtime files.
Building instrumentation and the private check binding exist only in Build.

## Grant, dependency and economic-total repairs (2026-11-28)

Full recalculation now separates entitlement reconstruction from granting free
buildings. `CvCity::setFreeBuilding()` defers grants/removals while city/team
modifiers are incomplete. Once technology obsolescence and initial plot groups
are ready, the final dependency sweeps reconcile existing free flags, apply new
grants and remove expired grants. The saved free/manual distinction survives
`clearModifierTotals()`. No new persistent fields or save-format changes are
required.

Building requirements are then checked until the owned/active/free/religious
state and local/corporation resource production stop changing. Each sweep
refreshes vicinity caches and corporation production before checking consumers.
This allows a late producer loss to reach earlier consumers. A repeated
non-stable state is detected and reported to `Recalculation.log`, preventing a
hang on contradictory dependency rules; no such cycle occurred in the game
test. Ordinary `checkBuildings()` also repairs an active building that should
be disabled by a replacement.

`doVicinityBonus()` consumes each processed vicinity transition. Repeated
dependency checks therefore do not add or remove the same premium multiple
times before the next city turn.

After dependencies settle, `recalculateYieldTotals()` reconstructs the final
building override vector and yield totals from actual inputs, rather than
retaining the activation/deactivation delta history. It includes city and global
event overrides, religious vote-source bonuses, available/vicinity resources,
active building output and yield per population, fractional technology yield,
specialists and corporations. Technology yield is included once. Persistent
overrides for buildings not currently owned are retained. Python's existing
modifier-restoration hook runs afterward, followed by the existing commerce
publication. The extra reconstruction runs only during an explicit full
modifier rebuild, not every normal AI turn.

Native regression coverage:

* `RecalculationBuildingsRegressionTest.py`: actual grant setter/reconciliation and
  deferral scope; obsolete grants, global and area sources, free/manual status,
  expired and missing grants, nested removal callbacks, reversed dependency
  chains of lengths 1–64, stable supply and cycle detection.
* `RecalculationVicinityRegressionTest.py`: actual vicinity handler; a gain and loss
  each apply once across 64 repeated sweeps, including inactive consumers.
* `RecalculationYieldTotalsRegressionTest.py`: actual final reconstruction; local
  and global events, vote-source religion, resource/vicinity output, fractional
  technology, inactive buildings, specialists, corporations and repeatability.
* The earlier `RecalculationFoodRegressionTest.py` covers 125 event combinations;
  its food guard remains in place.

Integration result: compatible original C2C/performanceFinal Sunlight, 382
cities, native Clang 23 x86 DLL with Full LTO and retained PGO/CS-PGO profiles.
Three full recalculations at T3622 and ordinary requirement checks after the
first and third rebuilds produced **byte-identical recorded states** after the
first rebuild. This includes city food/counts/yields/commerce, owned and active
building sets, free flags, resources, worked plots, native yield components,
specialist counts and building yield overrides. Both RNG seeds were preserved
through all rebuilds. The same game then completed **three native AI turns**,
T3623–T3625; city building counts continued to match the owned sets.

| Check | Retained legacy result | Fixed result |
| --- | ---: | ---: |
| Excess aggregate building counts after first rebuild | 45 | 0 |
| Obsolete ghost building counts | 44 | 0 |
| Indigo Gatherer counted in its destination | Twice | Once |
| Additional ordinary checks after rebuilding | Disable 224, then 14 buildings | No state changes |
| Cities whose stored food changes on rebuild | 184, then 157 | 0 in all three rebuilds |
| First/second/third corrected economic snapshots | Not guaranteed equal | Equal |

The original save contains 300 excess counts across 206 cities before the
first explicit rebuild. One fixed recalculation repairs these historical
inconsistencies; equality with the uncorrected loaded world is not expected.
No timing comparison against that different world is claimed.

Evidence: shared workspace `Build/RecalcComplete_2026-11-28`,
`results-complete-05.json`, raw run `complete-05`, native source/build records,
and the test sources above. The original save and live DLL were unchanged, all
private runtime files were restored, no saves were written, and there were no
Python tracebacks or dependency-cycle errors.

## Original C2C backport: fixSaveRecalc (2026-11-29)

Backported only `34850dcdc` (one-shot food) and `d097c8fa6` (free grants,
building dependencies and final yield totals) onto master `27d6b2e4d`.
Independent recalculation versioning, checksum policy, save serialization,
XML and unrelated performance changes are outside this backport.

The original city has no `updateVicinityBonusHistory()` performance helper;
the final reconstruction updates its existing vicinity/raw-vicinity history
arrays directly. Performance-only disabled-building lookup invalidation and
road-connectivity reset calls were not introduced. A small Clang 23 fixture
runner makes the four imported regression suites self-contained on this branch.

Validation of this backport, rather than the historical donor results above:

* All four extracted-production-function suites pass with Clang 23.1.6:
  food (125 cases), free grants/dependency convergence, vicinity transitions,
  and final yield reconstruction including both original history arrays.
* The actual x86 game loaded a byte-identical isolated copy of the established
  original-C2C Sunlight T3622 input, SHA256
  `0e452d94b1bf191f47b3ab323a14bb06af84c37e46dbff68f540a366a57d9e1c`,
  with branch-matched assets and the backported native implementation.
* Three full recalculations and ordinary vicinity/building maintenance after
  the first and third passes preserved stored food in all **382 cities**.
  The loaded save had inconsistent building counts in **206 cities**; the
  first repair removed every count mismatch. Initial correction changed yield
  rates in 378 cities and commerce in 345, so equivalence to that previously
  inconsistent loaded state is not claimed.
* After the first repair, city yields and their native components, commerce,
  owned/disabled/religiously-limited/free building flags, building yield
  overrides, resource counts and specialist counts were identical across both
  further full recalculations and both ordinary maintenance passes.
* There were no Python tracebacks or convergence errors, no turns advanced,
  and no binary saves written. The baseline automatic scratch WB export was
  retained. All **60 original user save files**, the source input and the private
  input retained their hashes. The test game was closed; installed game files
  were not modified.

Separate existing limitation: the baseline `InitFogDecay(true)` still consumes
the gameplay RNG during full recalculation. Each of the three observed Soren
seed transitions exactly matches **13,824** LCG draws, one for each plot of the
144 x 96 map. Thus economic/building equality above excludes the RNG record;
this two-commit backport does not certify full game-state idempotence or change
the fog/RNG implementation.

Evidence: shared workspace `Build/FixSaveRecalc_2026-11-29/results.json`, six
native snapshots, `prepared.json`, compiler inputs, private Python 2.4 probe
and game logs. The tested production Sources tree is
`804447730692a86babee4cd0f415254003654fb0`. The private DLL additionally exposed
guarded diagnostic bindings; those bindings and compiler staging adaptations
are not part of the branch changes.

## Master merge and test naming (2026-11-30)

Merged local master `208350262` into `fixSaveRecalc`. The adjacent function
conflict retains both free-building deferral and master's native-promotion
building refresh. The recalculation fixes remain in place.

The four regression runners and their shared `NativeRegressionTest.py` helper
now end in `Test` before the extension. Their imports, generated test filenames
and references above were updated. The helper targets x86 explicitly and uses
Clang's varargs builtins with the retained modern test headers.

All four suites passed on x86 after the merge. The merged `CvGame.cpp` and
`CvCity.cpp` also compiled with Clang 23 using legacy x86 game ABI headers and
the normal unity-build header prelude. This validation did not launch the game
or repeat the historical save/recalculation runs above. Local compilation
evidence is under `Build/FixSaveRecalcMerge_2026-11-30`.
