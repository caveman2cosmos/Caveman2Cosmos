# Job Queue – design notes

The player paints tile-improvement jobs on the map; worker units automated with **Job Queue** work them off. This file
explains the pieces and the rules behind them, for reviewers and later maintainers.

## Data

- `CvJobQueue` (`Sources/CvJobQueue.*`) – one per player (`CvPlayer::m_jobQueue`), saved with the player in the
  tagged save format; a save without it loads with an empty queue.
- A **job** is (plot, build, priority 1–9, turn painted), kept per map. Each plot has three **slots** – improvement,
  route, everything else (feature removal etc.) – so one plot can carry one job of each kind; painting a slot again
  replaces its job.
- A job is checked off when any unit finishes that build on that plot (`CvUnit` build hook), and pruned once per run
  when it can no longer be built (tech lost, plot changed, already there).
- A route job is there once the plot's layer for that route (`CvPlot::getRouteTypeForBuild`: road or railway) holds
  it or a route of a higher value. Both layers share the plot's one route slot.
- **Settings** per player, saved and synced (BUG tab "Job Queue" mirrors them): workers per job, dispatch mode,
  helper target, helper travel limit, pulling helpers (and whether a job's last worker may be pulled), eight
  tie-breaker slots.

## The game option (`GAMEOPTION_JOB_QUEUE`, off by default)

- Everything above only acts while the game option is on (`CvJobQueue::isEnabled`). Off, the feature leaves the game
  exactly as without it: the two automate actions are unavailable (`CvUnit::canAutomate`), the AI never uses them, a
  group still carrying one is released (`CvUnitAI::AI_update`), finished builds are not checked off, the pending
  dispatch in `CvGame::updateMoves` is skipped, the plot tooltip shows no jobs, and job net messages are consumed
  without effect. The queue code uses no random numbers. Checked with a 50-turn AI autoplay from the same save:
  upstream's DLL and this one with the option off end in byte-identical OOS-logger dumps.
- Still on while off, all inert: the saved queue block (empty or dormant), the per-turn perf counters (local only),
  the read-only `CyPlayer` queries.
- In the game setup screen like any option. In single player it can also be switched in a running game from the BUG
  tab ("Enable the Job Queue", mirrored onto the game option); in any multiplayer game (network, hotseat, PBEM) it
  is fixed at setup. Switching off releases every queue worker where it stands (missions, automation and mission AI
  cleared) and keeps the jobs; switching on prunes the jobs finished meanwhile.
- Saves from before the option load with it off, unless they already hold a job queue (saves of earlier builds of
  this feature): then it is switched on (`CvInitCore::readJobQueueOption`, `CvJobQueue::read`).
- Python: `JobQueueOverlay.isFeatureOn` gates the overlay, the painter and its hotkeys (a message instead) and the
  setting messages; the BUG tab greys its controls while off.

## Changes travel as net messages

Every change (add, remove, clear, fill, setting, automate, "idle workers ask now") goes out through
`CvMessageControl::sendModNetMessage` with the prefix `0x4A51` in the high word of `iData1` and is applied by
`CvJobQueue::executeNetMessage` on every machine; such messages are not passed on to Python. Fills (connected area,
within borders, whole map, a city's radius) are sent as one message and expanded on each machine by the same
deterministic `collectFillPlots`.

## The automation

`AUTOMATE_JOBQUEUE` is offered to every unit with `UNITAI_WORKER`/`UNITAI_WORKER_SEA` and at least one build. Its AI
(`CvUnitAI::AI_jobQueueMove`, `Sources/CvUnitAI_JobQueue.cpp`) only:

**Split, then Work the Job Queue** (`AUTOMATE_JOBQUEUE_SPLIT`) is offered to a group of two or more with at least
one queue worker. The group is put on the queue at once and split at the next pending update (not inside the group
command loop): every unit on its own, every worker automated alone; other units stay single and unautomated.

1. flees like `AI_workerMove` when in danger and not defended;
2. asks the dispatcher for its job (`CvJobQueue::getAssignment`), moves there and builds;
3. without a job: walks to the nearest own city of its reach region (mission AI `MISSIONAI_JOBQUEUE_PARK`) and waits.

It never builds cities, consumes itself for buildings, or scraps – special units are safe on the queue.

Its button (`automate_jobqueue.dds`, the Automate arrows around a checklist) and the plot list badge of queue
workers (`medallion_action_auto_jobqueue.dds`, a blue disc with a checklist; art define `OVERLAY_ACTION_AUTO_JOBQUEUE`,
branch in `CvMainInterface.py`) live in `UnpackedArt/art/`.

## The dispatcher (`CvJobQueue::dispatch`)

Runs when a queue worker asks and something changed (turn, queue, a worker became free). One run assigns all free
queue workers of the player on the current map; the result is cached until the next change.

1. **Collect** busy units per plot and the free queue groups (no missions, or on their way to wait in a city).
2. **Jobs in dispatch order** – priority, then the eight tie-breaker slots (new resource, connects a resource or an
   improvement, tile worked now, in a city radius, near a city, yield gain, older first; any order), then nearer to a
   city, then the map order. *Breadth first*: every job gets one worker
   before any gets a second. *Fill first*: each job is filled up to "workers per job" before the next one.
   Candidates are the free groups whose unit can build it, nearest first by step distance; up to three path searches
   per job; the fewest path turns wins.
3. **Helpers** – groups still free join a job that has room: the nearest, or the most urgent one they reach; never one
   further away than the travel limit.
4. **Pulls** – a job still without a worker may take a group from a job of strictly lower priority (equal jobs never
   trade); never a job's last group unless the setting allows it. Civ4 keeps the build progress on the old plot.

A group that gets a job while it waits (on its way to a city, or after skipping its turn) is woken at once.

**Waiting jobs** (an improvement held back by a terrain or vegetation job on its tile) reserve idle workers at the end
of every full run: up to "workers per job" of the nearest idle groups that have the build. Those wait in the own city
nearest to the job, moving there even from another city. When the blocking job is done or removed, the next ask is a
full run, so they can take the job in the same turn. Reserved groups stay out of overflow, and overflow fills a job
up to 3x "workers per job" at most. Idle groups pick their city without a path search (the move checks it; a city
the move failed for is passed over). A group whose every path search fails while its type finds paths is "stuck":
it sits out the turn, its failures put no job on backoff, and a land unit stuck on a water tile (a tunnel) steps onto
land first. A land unit that starts on a water tile with moves left steps onto land before it asks at all, and no run
searches paths from there - unless a queued job on that tile (a tunnel route) is one it can build. The step goes
towards the tile the group's last move was heading for: the enterable neighbour nearest to it, a land tile or
the tunnel's next water tile if that is nearer than the current one. Only a group with no such target takes the first
land neighbour.

### Keeping it fast

- **Reach regions:** per unit type and turn, a flood fill over the plots that type may stand on (map category,
  domain, sea tunnels, impassable terrain/features without the tech, impassable plots; peaks and cities count as
  passable – never stricter than `CvUnit::canEnterPlot`). A group is only a candidate for jobs in its own region, so
  no path search crosses an ocean or a planet. ~0.8 ms per type.
- **Path memo:** path search results (both found and not found) are kept for the turn per (group, from, to).
- **Presumed unreachable:** after a group's second failed search for a build in a region within one run, its other
  jobs of that build in that region are skipped for that run.
- **Backoff:** a job nobody reached is skipped for 1, 2, 4, then 8 turns; it ends early when more units of a type with
  the build join the queue, or with a manual full search in the Debug view.
- **Build pre-check:** a job is only offered to free groups whose unit type has the build at all.
- **Partial runs:** when jobs only went away since the last run of the turn (built, removed, pruned), the plan stands:
  a group whose job still exists keeps it, a group that got nothing stays idle. Only a group new to the plan (its
  build just finished) or one whose job is gone triggers a run, and that run plans just those groups. It reuses the
  last full run's per-job verdicts and re-checks only the jobs that were held for spacing or waiting (the job that went
  away may have been the reason). No pulls, no idle analysis; the Debug numbers stay those of the last full run. The
  log line reads `dispatch map N (partial): ...`. Anything else (new turn, a job added or changed, a setting, a manual
  full search) is a full run.
- **Shared path memo:** single-unit groups share their path results by unit type, moves left and max moves, so a
  stack of one worker type on a tile searches each target once.
- **Helpers and overflow without a path search:** the reach region already holds their target, and in the logs these
  searches practically never changed the pick. So helpers and overflow take the first candidate in their order that
  `canBuild` accepts and that has no visible enemy; the unit's own move checks the path. If that move fails, the
  assignment is dropped and the group is searched as before from then on. The same goes for a job's extra workers in
  *fill first* (step 2). First workers and pulls still search.
  The log line counts these as "taken without a path search".

## Screen and overlay (`Assets/Python/JobQueue/`)

- `CvJobQueueScreen.py` – the painter (Ctrl+J): palette in one collapsible group per slot (improvements, routes,
  vegetation/terrain/other; expanded by default), sorted by name, yield gain on the hovered or picked tile (all yields, or
  the yield view's yield), newest tech or build time; priority, tools, possible-tile highlight, yield gain view; views **Workers** (state of every worker, put units on the queue), **Jobs** (sort, group, remove) and
  **Debug** (jobs nobody could reach, a full path search per job, reach regions per worker type).
  Alt+click on a list row opens the build's Civilopedia page; Ctrl+click on the map picks the tile the palette
  lists builds for, Ctrl+right-click clears it. Without a picked tile the palette follows the hovered map tile, and lists all builds while the mouse is on the panel. Ctrl+click on the map in any other tab switches to the Painter with
  that tile picked.
- **Recommended** view – where a build would pay off, without picking a build first
  (`CvJobQueue::collectRecommendations`, `CyPlayer.getJobRecommendations`); at most one row per tile and slot. Two
  sources to compare:
  - *own scan* (default) – per tile in scope (city radii, or every owned tile) and slot the unlocked build with the
    largest gain now in the ranked yield (`getBuildYieldChange`, terraforming included): improvements
    (`canHaveImprovement` filters first), routes (only for a yield or to connect a resource) and vegetation/terrain
    builds (skipped where the improvement build clears the feature anyway, or where they would take away what the
    tile's improvement or resource stands on). The costly `canBuild` only runs for the best options until one passes.
  - *city AI advice* – per tile a city works, the city AI's cached best build (`CvCity::AI_getBestBuild`, refreshed in
    every city's turn, human cities too; what Automate Build follows), whatever its slot. Weighs the city's needs and
    improvement upgrades; costs nothing to read.

  **Resources first:** a build whose improvement trades the tile's resource (visible, not obsolete) while the current
  one does not ranks above every yield – a resource none of your cities has ("+Iron") before another copy ("+Iron
  (copy)"). A resource only reaches a city over the trade network, so such a row says "needs a route" when the tile is
  not connected; if a neighbour with a route already reaches the tile's city, the tile also gets the quickest route.
  **Route upgrades** are a mode of their own (rank dropdown): per tile with a route, the best route buildable there.

  Left out: slots with a job, builds already there, builds no unit type can reach or no unit of the player has, builds
  that cost a resource. Rank by value, total yield or one yield (which also drops rows without a gain in it, gained
  resources excepted), group by build, city or resource, queue one tile, a group or everything shown at the painter's
  priority. The same rows can be drawn on the map (painter without a build, and the view itself). The drawer hides
  the game's plot tooltip, so the bottom panel shows the selected row's tile (terrain, what is built there) and what the
  build replaces, removes or changes, plus the hovered tile. Rows can be multi-selected: Ctrl+click adds or
  removes a row (marked "[x]", redrawn in place), Shift+click takes the rows from the last clicked one, Ctrl+click on a
  header its whole group; "Queue the n selected" queues them after a confirming click.
- **Multi-select** works the same in the Workers, Jobs and Debug lists (one `ListMarks` helper per list): put the
  marked worker lines on the queue, remove the marked jobs, or run the full search for each marked Debug job (both
  after a confirming click). New data drops the marks; folding a group keeps them. Tab order: Painter, Workers, Jobs,
  Recommended, Debug.
- **Expand all / Collapse all** – two links right-aligned under the tab row open or close every group of the shown
  list (palette, Debug, and Workers, Jobs, Recommended with a grouping chosen); hidden where the list has no groups.
  The Debug list is grouped by failure reason.
- **Two-level grouping** – Workers, Jobs and Recommended have a "Then: ..." dropdown beside "Group: ..." (Debug: inside
  its failure reasons) that groups
  again inside each group; Expand/Collapse all work on both levels, Ctrl+click on an outer header marks all inside.
- **Overflow workers** (BUG option, saved with the game, off by default): workers left over once every job they can
  work has "workers per job" join the started job with the fewest workers (then nearest / most urgent, within the
  travel limit), in both dispatch modes. Such extras are spare: a free job that finds no worker pulls them back.
- **Replace queued** (Recommended view link): also suggests a build for slots that hold a queued job, when it beats
  that job (resource tier, then the ranked gain); queueing it replaces the job and keeps its priority.
- The Recommended view has its own **priority** dropdown (default: the BUG default priority); its queue links use it.
- **Grown forms** (own scan, tiles in a city radius): an improvement build counts as the best form its improvement
  grows into on that tile, with the techs the team has (growth needs the form's own tech and a worked tile). So a Farm
  can be recommended for the Vertical Farm it becomes, though only modern workers build that directly. A grown form
  loses a tie to a direct build; the row reads "as <form> once grown (~N turns while worked)" and shows that form's
  yields. The tile's own improvement and a queued job count by their grown forms too, so a growing Farm is not
  replaced by something only better than today's Farm. Forms that grow under a fortified unit are left out; the
  forms are checked on the tile as it is before the build. The city AI source is unchanged.
- **Terrain + improvement pairs** (own scan, both slots free): a planting or terraforming build is also scored
  together with the best improvement for the changed tile (`CvPlot::canHaveImprovementAs`); such a row reads
  "A, then B". **Improve too** (Recommended link, default off) queues B with A; B then waits in its slot - status
  "waits for the terrain or vegetation job on its tile", not dispatched, not a Debug failure - and is an ordinary
  job once A is done (or removed).
- **A city's last tile a building needs**: Recommended (every source and slot, and pairs) never suggests
  a build that takes the last tile of a terrain, vegetation or improvement a building needs in a city's vicinity
  (`PrereqOrTerrain`, `PrereqAndTerrain`, `PrereqOrFeature`, `PrereqOrImprovements`; every building not obsolete
  for you that fits the city's map), counted after the queued jobs and the run's own suggestions, so one such tile
  stays per city. A built building keeps working without it (the game only checks it to build one). The painter
  does not block such a job; it warns in red: "takes Cassini's last Planetary Ring (Saturn Ring Hotel needs it)".
  The check runs once per tile and only for what some city needs, so it adds little to a refresh.
- **Terraforming**: a terraform build is a terrain job (other slot), not an improvement - the game keeps
  the tile's improvement and only changes the terrain. Recommended suggests terraforming (alone, or before a better
  improvement) only with its "Terraform" link on (default off: each one costs gold).
- **Terraform chains**: most terraforms start only from certain terrains (Ice > Permafrost > Tundra >
  Taiga > Plains > Grassland > Lush, ...). Painting a terraform the tile cannot take directly queues the shortest chain
  to it: the first step now, each next one when a step finishes (same priority). The palette row shows the steps and
  their gold, the Jobs view "chain to <terraform>". The Recommended link "Terraform" cycles off / on / chains; with
  chains the best terrain any chain reaches counts.
- **Tiles: future radii (3)** (Recommended scope): every tile within radius 3 of a city - what the city radius grows
  to - owned by you or by nobody yet; each belongs to the city working it, else the nearest one.
- A tile with a queued planting or terraforming job gets its improvement suggestion for the tile that job leaves,
  scored by what it adds ("B, after the queued A").
- **Spacing rule** – improvements with `iUniqueRange` (Geoglyph, the Fort family, Aquatic Forcefield) keep that
  distance from their family (same final upgrade), built or queued (`CvJobQueue::getSpacingConflict`). Fills,
  rectangle and stamp keep only spaced-out tiles in their order; a single job next to one is refused; Recommended
  keeps the better of two close rows. The possible-tile highlight is not thinned. A queued job that ends up too close
  (status 5, dispatch result 7) is an error: not dispatched, red in the Jobs view, listed in Debug, until removed.
- **Remembered view settings:** the views' dropdowns and toggles (palette sort, highlight, yield view; Workers show,
  sort, group, then; Jobs category, sort, group, then; Debug then; Recommended source, scope, rank, group, then, map, terraform,
  replace queued, improve too) are kept in `Job Queue.ini` (hidden option `ViewPrefs`), so every game and every
  restart opens them as they were left. Not kept: expanded groups, the picked tile, tool, priority, the open view.
- **Link rows**: a view's links take as many lines as the panel needs, spread evenly; its list starts below them.
- **Queueing from Recommended** takes the queued rows (and rows now too close in their spacing family) out of the
  cached list instead of a new scan; resource tiers and guard warnings elsewhere update with the next full scan (a new
  turn, another queue change or any Recommended setting).
- **Debug tab** only with the BUG option "Debug tab in the painter" (default off).
- `JobQueueOverlay.py` – the painted jobs on the map (colour per slot), redrawn incrementally; BUG options handlers.
- **C2C viewports**: jobs, fills and highlights stay in map coordinates; every map drawing goes through
  `JobQueueOverlay.ViewportEngine`, which converts them to viewport coordinates and skips plots outside the viewport.
  The overlay's and the painter's draw keys carry `viewportStamp()`, so a moved viewport redraws them. Jumping to a job
  or selecting a worker outside the viewport (or near its edge) moves the viewport first, as
  `CvGame::cycleSelectionGroups` does.
- `JobQueueOptionsTab.py` – the BUG options tab.

- **Group: region** (Recommended, Jobs, Workers) – the terrain's first map category (Earth, Lunar, Martian, ...), split
  into connected bodies; several bodies of one category are numbered in map order (`CvJobQueue::getRegion`, a flood
  fill per map and turn).
  Space is split further: Solar System into Inner Solar System, Outer Solar System and Transneptunian Space
  (its plain space terrains), Galactic into Interstellar and Milky Way (the terrain's second category); planets, moons
  and stars take the zone around them.

## Log

With the BUG option "Log to JobQueue.log" on, the dispatcher writes every run, candidate and worker decision plus the
per-turn performance lines to `JobQueue.log` in the mod folder; the previous game's log is kept as `JobQueue.prev.log`.
Off (default): nothing is written.

Performance lines, written when the next turn starts, each entry as `name <calls>x <total> ms (max <longest>)`:
- `perf T<turn>:` the job queue's own work (`unitMove` is one call of the automation, inclusive of a dispatcher run).
- `perf T<turn> unit moves:` the steps of `unitMove`, which add up to it: `danger`, `waterStep`, `getOrder`
  (inclusive of a dispatcher run), `wait` (no job: city or skip), `canBuild`, `move` (the move mission), `build` and
  `buildDone` (the build mission; `buildDone` when it finished the build).
- `perf T<turn> turn:` the human's turn around it: `autoUnits` (every automated-unit update, inclusive of all
  `unitMove`) and `endMoves` (the pass over all groups after End Turn, where running builds advance).

`turn clock HH:MM:SS:` lines carry the wall clock for the active human: "End Turn pressed" (how long the turn lasted
and when the automated units moved), "your turn is over", and "turn N began" with the wait since End Turn split into
your units, the other players with the game's turn, and your empire's turn. Hooks: `CvPlayer::setTurnActive`,
`CvPlayer::changeEndTurn`, `CvGame::updateMoves`.
