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

* `Test/RecalculationFoodRegression.py` compiles the production event prefix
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

The following findings are confirmed separately from the food repair above;
they are not additional production changes in that repair.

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

A proper subsequent repair should update affected consumers until resource
dependencies settle, with an explicit convergence rule and handling for cycles.
Merely adding another full recalculation does not solve this problem. The
diagnostic repeated checks here are a reproduction, not a production algorithm.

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

A subsequent repair should separate restoring free-building entitlement
counters from granting buildings. Apply grants once destination modifiers and
technology-derived obsolescence are ready, then resolve resource dependencies.
This avoids both processing obsolete grants and replaying new grants twice.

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
