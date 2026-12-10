# Peacekeeping Missions

The startup option is off by default. It requires Enable – United Nations and
uses the existing United Nations, Apostolic Palace and Congress of Vienna vote
sources. The existing BUG interface displays the option and unit markings;
there is no runtime settings toggle.

A peace proposal names a target team A and protected team B from a current war.
The vote determines which side the organization condemns; the implementation
does not maintain a separate history of the original declaration of war.
The existing weighted majority is required, together with B's YES vote.
A then receives a separate accept/refuse decision. Acceptance concludes peace
with B only. Refusal preserves the existing source-specific unrest/loyalty
consequences and authorizes intervention without a second vote.

Before a human player's first entry under each mandate, the normal movement
confirmation asks whether to join the mission. The Apostolic Palace uses
"Defense of the Faith?"; the UN and Congress use "Peacekeeping Mission?".
Declining leaves the movement order unsent. Actual eligible entry records
participation and gives the aggressor a non-stacking -1 diplomatic memory
against the participant; further units do not add penalties. Entry history
survives saves and participates in the multiplayer checksum. Version 1 mandate
saves remain readable with no recorded entries. AI entry applies the same
penalty without a popup.

Only players recorded as YES voters may intervene. Their combat-capable land
units automatically participate within territory currently owned by B's team.
They and A's land units may attack each other there without a formal war.
Civilian units, cargo, naval and air units gain no mandate combat rights.
Normal formal wars retain their existing rights. A lost plot stops qualifying;
the mandate does not authorize reclaiming former territory. Peace or the death
of either party ends it.

The save contains the mandate, source, parties, pending/active state and voter
snapshot. Unit promotions are display-only queries. The three labels are UN
Peacekeeping Mission, Defender of the Faith and Congressional Intervention.
For an Apostolic Palace mandate, the target's units are labelled Condemned.
UN and Congress mandates instead label them as targets of an authorized
intervention. These target labels have no explanatory paragraph. Hostile units
use the executable's standard red enemy glow and plot indicators, plus a red
plot-list frame. Mission badges appear in the plot list and unit tooltip;
national flags on the map remain unchanged. Hidden units are not revealed.

The new diplomatic memory is a fixed, non-stacking -1 from YES voters toward
the refusing players. Endorsing a later successful resolution clears it.
Religious voting membership remains based on the existing religion-presence
rules. A different state religion does not prevent participation.

## AI policy and scope

Voting considers the named parties, wars, relationships and leader peace
weight. Compliance considers finances, relative strength, war progress and
leader personality, using the synchronized game RNG.

Aid willingness is zero toward a liked aggressor or during financial trouble.
It increases with hostility to A and friendship with B. The initial troop
budget is at most 25% of available land combat units; an existing war reduces
willingness. For a religious source, a different state religion scales it by
half the share of population in cities with the source religion. Garrisons and
threatened home plots are protected. At most one new group is dispatched per
player per turn. Initial routing uses reachable cities in the same land area,
with a 16-turn path limit. Overseas expedition planning is not included.

Local tactical queries recognize mandate enemies. Peace evaluation counts
visible, living contingents actually inside B, adjusted for health; it does not
add the donors' entire armies. Overlapping mandates do not double-count troops
or battle results. Mandates and ballot snapshots enter the multiplayer sync
checksum. Multiplayer still needs a live session test.

Territorial checks use the plot's constant-time current owner/team lookup.
There is no per-unit status write or full-map border scan. The owned-plot index
from other development branches is not present on this branch.

## Regression checks

Run `Test/PeacekeepingMissionsTest.py` with the native regression toolchain. It
executes production predicates, troop motivation, visible-contingent power,
peace pressure and the save codec, including a 50-player fixture. It checks
mixed ballots, mixed-vote teammates, reciprocal rights, current borders,
excluded domains, religious willingness, overlapping mandates, sync hashes,
old absent fields and malformed data. It also executes the production
`shouldShowEnemyGlow` function for reciprocal mandate enemies, neutral voters,
current borders, excluded units and the original formal-war warning.
XML checks cover appended enum entries,
default-off behavior, badge text and unique substitution parameters.

Also run `Test/TerritoryIncursionsTest.py` and
`Test/FixedBorderDecisionTest.py`. Their fixtures explicitly exercise Peacekeeping Missions disabled while retaining the production border rules.

Run `Test/ContractAssignmentTest.py` for the contract-broker regression found
during AI play. A fixed plot/city assignment legitimately has no join unit;
a missing named unit instead cancels the stale assignment safely.

For an isolated in-game test, generate a fixture with
`Test/PeacekeepingMissionsScenario.py <output.CivBeyondSwordWBSave>`. Select the
first civilization. Use a private DLL/assets directory and profile, with
`CheatCode = chipotle`; never stage over a running installation.

The optional `PeacekeepingMissionsGameTest.py` harness belongs only in that private
installation's Python directory. Set `C2C_PEACE_TEST_OUT` to a private output
directory, and call its `onUpdate()` from the private `CvEventInterface`'s
`gameUpdate` event. Do not add this hook to production assets. Send distinct
commands through `command.txt`, for example `1:setup`, `2:vote,DIPLOVOTE_UN`,
`3:refuse`, `4:verify,DIPLOVOTE_UN`, `5:save`. The first YES vote is B's consent;
player 2 supports, player 3 opposes, and player 4 abstains. Close result popups
before advancing turns.

The developer-only game API can trigger the real vote/result path with an
explicit whitespace-separated `player vote` ballot, inspect mandate states and
resolve the target's decision. Mutation requires debug mode or enabled cheats.
Use it to additionally check B refusing consent, acceptance preserving other
wars, religious outsiders, all three sources and a pending-decision reload.
Validate the saved container and actually reload it before reporting save
success; a header-only file is not a valid save.

## Isolated game validation (2026-12-03)

The Assert DLL was tested with all three vote sources, refusal, bilateral
acceptance preserving an unrelated war, B withholding consent, religious
outsiders, reciprocal combat without a full war, non-stacking diplomatic
memory, and current-border changes. AI sent two groups in two turns; the first
entered the protected territory and acquired its derived mission status.

A complete save with an active UN mandate and a pending Congress decision was
validated and loaded with the final test DLL. The active mandate, ballot
snapshot, diplomatic memory and pending decision survived. Refusing through the
restored popup activated the second mandate without a global war. The red map
circle, hostile plot-list frame, mission badge and explanatory tooltip were
visually checked. The plot-list overlay check used a temporary shared-plot
fixture, then restored the units to adjacent plots. A follow-up build replaced
the custom map circle with the executable's normal enemy glow/indicator path.
It loaded the same save and passed all three sources' compact target-label
checks: Condemned appears only for the Apostolic Palace. The standard enemy
marker and tooltip mission icon were checked in the running game.

This is a focused regression scenario, not a long campaign balance test.
Multiplayer and overseas aid routing have not been validated in a live game.
