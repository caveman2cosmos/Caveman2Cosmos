# Job Queue mod - the painter (P4b): paint planned worker jobs onto the map, and list the workers that do them.
#
# Opened and closed with Ctrl+J (BUG shortcut in Assets/Config/Job Queue.xml) or Esc. A panel on the left holds:
#   - category (improvements / routes / features & other = the job slots), priority 1-9, tool, and which
#     tiles to highlight where the selected build is possible (off / your territory / whole map);
#   - the palette: every unlocked, non-obsolete build of the category (DLL: CyPlayer.getJobPalette), with the
#     yield change on the tile under the mouse, greyed out where it cannot be built there, and marked
#     "no unit" when no unit you own can build it (still queueable; the BUG option can hide them).
#     With a target tile picked, the palette lists only the builds possible on that tile, with its yields;
#   - an info box for the tile under the mouse: its jobs, the selected build's status and yield change;
#   - three more views (links at the top; map clicks only paint in the painter):
#     "Workers": units on the queue, on the game's worker automation, or all that could work it, grouped
#       by type + tile + state, sortable; a click selects the unit; links put the selected line or all shown units
#       on the queue (CyMessageControl.sendJobAutomate - one net message per group);
#     "Jobs": every job on the map with the dispatcher's last result (units on it, waiting, no path, backoff,
#       blocked), filter + sort; a click centres the camera and picks the tile; remove / full-search links;
#     "Debug": the last dispatcher run's numbers and the jobs it could not assign; the full search tries
#       every unit with the build and writes the details to JobQueue.log (CyPlayer.debugJobSearch).
# Tools: paint (click/drag), rectangle (drag; takes the short way across a wrapping map edge), three flood fills
#, city-radius stamps (radius 2 = 21 tiles, radius 3 = 37, centred on the clicked tile), erase (drag, all
# jobs on a tile), pick a target tile. Right-click/drag removes the job of the selected category on a tile,
# whatever the tool. A dropdown outlines the radius 2 or 3 around each of your cities.
#
# Like the dot map (CvDotMapOverlayScreen) the screen borrows INTERFACEMODE_DOTMAP, so map clicks do not select
# or move units; the dot map is closed while the painter is open. Every change goes out as a net message
# (CyMessageControl.sendJob*), so it is multiplayer-safe; a fill is one message that the DLL expands.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

from CvPythonExtensions import *
import BugCore
import JobQueueOverlay
import time
import re

GC = CyGlobalContext()
JobQueueOpt = BugCore.game.JobQueue	# BUG options tab "Job Queue" (JobQueueOptionsTab)

SCREEN_NAME = "JobQueueScreen"

CATEGORIES = (u"Improvements", u"Routes", u"Vegetation, terrain & other")	# index = job slot
# The painter's palette: one collapsible group per slot (header rows carry data -2 - slot), sorted within each group.
PALETTE_HEADER_DATA = -2
MARKS_HINT = u"Ctrl+click a row: add or remove it; Shift+click: the rows from the last clicked one; Ctrl+click a header: its whole group."
PALETTE_SORT_NAME, PALETTE_SORT_YIELD, PALETTE_SORT_VIEW_YIELD, PALETTE_SORT_TECH, PALETTE_SORT_TIME = range(5)
PALETTE_SORTS = (u"Sort: name", u"Sort: yield gain on the tile", u"Sort: gain in the yield view's yield", u"Sort: newest tech first",
	u"Sort: quickest to build")
ALL_SLOTS = 3

TOOL_PAINT, TOOL_RECT, TOOL_FILL_CONNECTED, TOOL_FILL_BORDERS, TOOL_FILL_FULL, TOOL_FILL_CITY, TOOL_STAMP2, TOOL_STAMP3, \
	TOOL_ERASE, TOOL_PICK = range(10)
TOOLS = (u"Paint (click or drag)", u"Rectangle (drag)", u"Fill: connected", u"Fill: within your borders",
	u"Fill: whole map", u"Fill: radius of the clicked tile's city", u"Stamp: city radius 2 (21 tiles)", u"Stamp: city radius 3 (37 tiles)",
	u"Erase all jobs (click or drag)", u"Pick a tile: list only builds possible there")
STAMP_RADIUS = {TOOL_STAMP2: 2, TOOL_STAMP3: 3}
FILL_MODES = {TOOL_FILL_CONNECTED: 0, TOOL_FILL_BORDERS: 1, TOOL_FILL_FULL: 2, TOOL_FILL_CITY: 3}	# CvJobQueue::JobFillModes
RECT_MAX_PLOTS = 2000		# same cap as a fill

HIGHLIGHT_OFF, HIGHLIGHT_BORDERS, HIGHLIGHT_FULL = range(3)
HIGHLIGHTS = (u"Possible tiles: off", u"Possible tiles: territory", u"Possible tiles: whole map")
HIGHLIGHT_FILL_MODES = {HIGHLIGHT_BORDERS: 1, HIGHLIGHT_FULL: 2}	# same scan as the fills, without the origin
FILL_NO_SPACING = 0x1000	# getJobFillPlots: every plot a single job could take, not thinned by the spacing rule
# With a build selected, every tile it could go on gets a box coloured by what it gains there (planning view;
# queued jobs are not shown). Scope = the "Possible tiles" setting, your territory while that is off.
YIELD_VIEW_OFF, YIELD_VIEW_TOTAL, YIELD_VIEW_FOOD, YIELD_VIEW_PRODUCTION, YIELD_VIEW_COMMERCE = range(5)
YIELD_VIEWS = (u"Yield gain on map: off", u"Yield gain on map: total", u"Yield gain on map: food",
	u"Yield gain on map: production", u"Yield gain on map: commerce")
YIELD_VIEW_LAYER = PlotLandscapeLayers.PLOT_LANDSCAPE_LAYER_BASE	# not NUMPAD_HELP: the dot map's dots live there
YIELD_VIEW_STYLE = PlotStyles.PLOT_STYLE_BOX_FILL
# Debug view region display - same layer as the yield view (that one is painter-only); the largest region faint,
# the others strong, colours cycle.
REGION_COLORS = ("COLOR_GREEN", "COLOR_RED", "COLOR_YELLOW", "COLOR_CYAN", "COLOR_MAGENTA", "COLOR_BLUE", "COLOR_PLAYER_ORANGE",
	"COLOR_PLAYER_PURPLE", "COLOR_WHITE", "COLOR_PLAYER_PINK", "COLOR_PLAYER_LIGHT_BLUE", "COLOR_PLAYER_BROWN")
REGION_COLOR_NAMES = (u"green", u"red", u"yellow", u"cyan", u"magenta", u"blue", u"orange", u"purple", u"white", u"pink",
	u"light blue", u"brown")
REGION_ALPHA_LARGEST = 0.25
REGION_ALPHA = 0.75
YIELD_GAIN_COLOR = "COLOR_GREEN"
YIELD_LOSS_COLOR = "COLOR_RED"
RESOURCE_LOSS_COLOR = "COLOR_PLAYER_PURPLE"	# The tile would lose a resource (wins over the yield colour)
RESOURCE_LOSS_ALPHA = 0.8
YIELD_GAIN_ALPHA = (0.0, 0.3, 0.5, 0.7, 0.9)	# by gain 0, 1, 2, 3, 4+
YIELD_VIEW_CITY_RADIUS = 3	# Only tiles within this radius of one of your cities (city shape, 37 tiles)

CITY_RADII = ((u"City radii: off", 0), (u"City radius 2", 2), (u"City radius 3", 3))	# (label, radius)

PANEL_W = 560	# The drawer's width; the Recommended rows (tile, build, three yields, city) fit on one line from ~520

VIEW_PAINTER, VIEW_WORKERS, VIEW_JOBS, VIEW_DEBUG, VIEW_RECOMMEND = range(5)
# Widget names must not end in a digit: the exe splits trailing digits off as the widget ID, and the handler then
# sees the name without them ("JQWGroup2" arrived as "JQWGroup").
VIEW_LINKS = ("JQViewPainter", "JQViewWorkers", "JQViewJobs", "JQViewDebug", "JQViewRecommend")	# no trailing digits: the
VIEW_LINK_ORDER = (VIEW_PAINTER, VIEW_WORKERS, VIEW_JOBS, VIEW_RECOMMEND, VIEW_DEBUG)	# left to right; Debug last
VIEW_LINK_GAP = 12																				# exe splits those off as an ID
# CyPlayer.getJobWorkers state: 0 idle (a queue worker: its automation ran this turn and found no job), 1 on the way,
# 2 building, 3 queue worker idle because its automation has not run yet this turn (after a load, or just switched),
# 4 queue worker without a job on its way to wait in a city (target = the city);
# 5 has a job from this turn's last run, no moves left (starts next turn), 6 no job and no moves left (finished a
# build or a move this turn), 7 has a job and moves (starts as soon as nothing else moves) - 5 and 7 with build/target
WORKER_STATES = (u"idle", u"on the way", u"building", u"idle - automation not run yet this turn", u"idle - going to wait in the city at",
	u"no moves left, next turn:", u"no moves left this turn - finished a build or a move, no job found",
	u"has a job, starts in a moment:")
WORKER_IDLE_NO_JOB = u"idle - no job found"
WORKER_STATE_RANK = {0: 0, 3: 1, 6: 2, 4: 3, 5: 4, 7: 5, 1: 6, 2: 7}	# "idle first" sort
WORKER_STATE_GROUP_LABELS = {4: u"idle - going to wait in a city", 5: u"has a job - no moves left, starts next turn",
	7: u"has a job - starts in a moment"}

# Workers view: CyPlayer.getJobWorkers filters
WORKERS_QUEUE, WORKERS_REGULAR, WORKERS_ALL = range(3)
WORKER_FILTERS = (u"Show: queue workers", u"Show: regular automation", u"Show: all workers")
WORKER_SORT_TYPE, WORKER_SORT_STATE, WORKER_SORT_LOCATION = range(3)
WORKER_SORTS = (u"Sort: unit type", u"Sort: idle first", u"Sort: location")
# Workers view grouping: collapsible header rows; a header click selects every unit under it.
WORKER_GROUP_NONE, WORKER_GROUP_TYPE, WORKER_GROUP_STATE, WORKER_GROUP_DOMAIN, WORKER_GROUP_AUTOMATE, WORKER_GROUP_REGION = range(6)
WORKER_GROUPS = (u"Group: off", u"Group: unit type", u"Group: status", u"Group: domain (land/sea/...)", u"Group: automation",
	u"Group: region")
WORKER_HEADER_DATA = -2		# header rows carry data -2, -3, ... (-1 is the placeholder row)
WORKER_INDENT = u"      "
AUTOMATE_NAMES = {
	AutomateTypes.AUTOMATE_BUILD: u"auto build",
	AutomateTypes.AUTOMATE_NETWORK: u"auto network",
	AutomateTypes.AUTOMATE_CITY: u"auto city",
	AutomateTypes.AUTOMATE_JOBQUEUE: u"job queue",
}

# Jobs view and Debug view: CyPlayer.getJobList dispatch results (JobDispatchResultTypes)
RESULT_NONE, RESULT_ASSIGNED, RESULT_WORKED, RESULT_NO_WORKER, RESULT_NO_PATH, RESULT_BACKOFF, RESULT_UNREACHABLE, \
	RESULT_SPACING, RESULT_WAITING = range(9)	# RESULT_WAITING: not a failure
FAILED_RESULTS = (RESULT_SPACING, RESULT_NO_PATH, RESULT_BACKOFF, RESULT_NO_WORKER, RESULT_UNREACHABLE)	# Debug list order
# Debug view groups, one per failure reason, in the order above.
FAILED_RESULT_NAMES = {RESULT_SPACING: u"Too close to its family (spacing rule)", RESULT_NO_PATH: u"No worker reached it",
	RESULT_BACKOFF: u"Skipped for now (backoff after failed searches)", RESULT_NO_WORKER: u"No free worker can build it now",
	RESULT_UNREACHABLE: u"No unit type can work the tile"}
JOB_SORT_PRIORITY, JOB_SORT_LOCATION, JOB_SORT_AGE, JOB_SORT_STATUS = range(4)
JOB_SORTS = (u"Sort: priority (dispatch order)", u"Sort: location", u"Sort: oldest first", u"Sort: problems first")
# Jobs view grouping: collapsible header rows like the Workers view; a header click selects its jobs.
JOB_GROUP_NONE, JOB_GROUP_BUILD, JOB_GROUP_STATUS, JOB_GROUP_PRIORITY, JOB_GROUP_CATEGORY, JOB_GROUP_CITY, JOB_GROUP_REGION = range(7)
JOB_GROUP_REASON = 100	# the Debug view's fixed grouping by failure reason; not in the Jobs dropdown
JOB_GROUPS = (u"Group: off", u"Group: build", u"Group: status", u"Group: priority", u"Group: category", u"Group: city",
	u"Group: region")
# Group: region: the terrain's map category (Earth, Lunar, Martian, Cislunar, ...), numbered when the map has
# several bodies of it ("Martian 1", "Martian 2"); CyPlayer.getJobRegion, flood fill per map and turn in the DLL.
REGION_NONE = u"no region"
JOB_RANK_NAMES = (u"cannot be built / no unit type can work it", u"no worker reached it", u"no free worker can build it now",
	u"waiting", u"being worked")	# index = _jobRank
LIST_REFRESH_DELAY = 0.4	# s after a net message (automate, remove) before the lists read the game again
REC_PATCH_SECONDS = 5.0	# How long adds sent from Recommended may still explain a queue revision change

# Recommendations view: CyPlayer.getJobRecommendations(source, scope, rank yield, replace) ->
# (x, y, build, food, production, commerce, value, city ID, upgrades, slot, bonus, bonus tier, needs route,
# replaced build, its priority); at most one row per tile and slot (improvement, route, vegetation/terrain).
REC_X, REC_Y, REC_BUILD, REC_FOOD, REC_PROD, REC_COMM, REC_VALUE, REC_CITY, REC_UPGRADES, REC_SLOT, REC_BONUS, REC_TIER, REC_NEEDS_ROUTE = range(13)
REC_REPLACES, REC_REPLACES_PRIO = 13, 14	# The queued job the row would replace (-1: a free slot) and its priority
REC_GROWS_INTO, REC_GROW_TURNS = 15, 16	# The later form the row's yields are those of (-1: as built), turns while worked
REC_THEN_BUILD = 17	# The improvement build that follows the row's terrain or vegetation build (-1: none)
REC_AFTER_BUILD = 18	# The queued terrain or vegetation job an improvement row is judged after (-1: none)
REC_TIER_NONE, REC_TIER_COPY, REC_TIER_NEW = range(3)	# a gained resource ranks above every yield
REC_SOURCE_AI, REC_SOURCE_SCAN = range(2)
REC_SOURCES = (u"Source: city AI advice", u"Source: own scan")
REC_SCOPE_CITY, REC_SCOPE_OWNED, REC_SCOPE_FUTURE = range(3)
# Future radii = radius 3 around each city, owned or not yet owned (own scan; the city AI only knows city tiles)
REC_SCOPES = (u"Tiles: city radii", u"Tiles: all owned", u"Tiles: future radii (3)")
# Rank: value = the city AI's value (AI source) or the total gain (scan); a yield also leaves out rows without a gain in it
# (gained resources stay). Route upgrades: a mode of its own - the best route per tile that has one, own scan.
REC_RANK_VALUE, REC_RANK_TOTAL, REC_RANK_FOOD, REC_RANK_PRODUCTION, REC_RANK_COMMERCE, REC_RANK_TRANSPORT = range(6)
REC_RANKS = (u"Rank: value", u"Rank: total yield", u"Rank: food", u"Rank: production", u"Rank: commerce", u"Mode: route upgrades")
REC_RANK_YIELD = (-1, -1, 0, 1, 2, -2)	# the DLL's rank yield per rank (-1 = all yields summed, -2 = route upgrades)
REC_GROUP_NONE, REC_GROUP_BUILD, REC_GROUP_CITY, REC_GROUP_RESOURCE, REC_GROUP_REGION = range(5)
REC_GROUPS = (u"Group: off", u"Group: build", u"Group: city", u"Group: resource", u"Group: region")
# "Then by" dropdowns: the same groupings one level further in; "off", or the first level's, = one level.
WORKER_THEN, JOB_THEN, REC_THEN = [tuple([u"Then: " + szLabel[len(u"Group: "):] for szLabel in labels])
	for labels in (WORKER_GROUPS, JOB_GROUPS, REC_GROUPS)]
REC_HEADER_DATA = -2		# header rows carry data -2, -3, ... like the Jobs view
REC_MAP_COLOR = "COLOR_GREEN"
REC_MAP_ALPHA = (0.9, 0.65, 0.45, 0.25)	# by rank quartile, best first
REC_MAP_LABELS = (u"Recommended: off", u"Recommended: on map")

# Widgets of each view; _showView shows these and hides the others.
VIEW_WIDGETS = (
	("JQPSort", "JQPriority", "JQTool", "JQHighlight", "JQRadius", "JQYieldView", "JQRecMap", "JQTarget", "JQPalette"),
	("JQWShow", "JQWSort", "JQWGroup", "JQWThen", "JQWDispatch", "JQWSwitchSel", "JQWSwitchAll", "JQWorkers"),
	("JQJCat", "JQJSort", "JQJGroup", "JQJThen", "JQJRemove", "JQJSearch", "JQJobs"),
	("JQDSummary", "JQDSearch", "JQDRegion", "JQDThen", "JQDebug"),
	("JQRSource", "JQRScope", "JQRRank", "JQRGroup", "JQRThen", "JQRPriority", "JQRQueueSel", "JQRQueueAll", "JQRReplace", "JQRFollow",
		"JQRTerraform", "JQRMap", "JQRecs"),
)

PRIO_HIGHEST, PRIO_DEFAULT, PRIO_LOWEST = 1, 5, 9
STATUS_OK, STATUS_DONE, STATUS_BLOCKED, STATUS_INVALID, STATUS_UNREACHABLE, STATUS_SPACING = 0, 1, 2, 3, 4, 5	# CyPlayer.getJobBuildStatus
STATUS_WAITING = 6	# An improvement waiting for the terrain or vegetation job on its tile

# Area-border layers right after the overlay's (45-48).
PREVIEW_LAYER = JobQueueOverlay.FIRST_LAYER + len(JobQueueOverlay.LAYER_COLORS)	# 49: what a click would do
HIGHLIGHT_LAYER = PREVIEW_LAYER + 1		# 50: where the selected build is possible
TARGET_LAYER = PREVIEW_LAYER + 2		# 51: the picked target tile
PREVIEW_OK = "COLOR_WHITE"
PREVIEW_BAD = "COLOR_RED"
HIGHLIGHT_COLOR = "COLOR_YELLOW"
HIGHLIGHT_ALPHA = 0.5
TARGET_COLOR = "COLOR_MAGENTA"
# City radii: one layer per city, picked by its position modulo 7 like the dot map's crosses, so neighbouring
# cities get different layers and their outlines do not merge into one blob (layers 52-100).
RADIUS_FIRST_LAYER = PREVIEW_LAYER + 3
RADIUS_GRID = 7
RADIUS_COLORS = ("COLOR_PLAYER_LIGHT_BLUE", "COLOR_PLAYER_LIGHT_GREEN", "COLOR_PLAYER_PEACH", "COLOR_PLAYER_PINK")
RADIUS_ALPHA = 0.7

GREY = u"<color=150,150,150,255>%s</color>"
# Alt+click on a build row (palette, jobs, debug, recommended) opens the Civilopedia (Ctrl+click until then - the
# Recommended list needs Ctrl and Shift for its multi-selection). Right click is impossible: a GFC list row sends no
# event for it at all (checked in game 2026-11-29), and never reaches CvDLLWidgetData::executeAltAction.
PEDIA_LISTS = ("JQPalette", "JQJobs", "JQDebug", "JQRecs")
PALETTE_CACHE_MAX = 5000	# Entries before the palette cache starts over
WIDGET_BUILD = getattr(WidgetTypes, "WIDGET_JOBQUEUE_BUILD", WidgetTypes.WIDGET_GENERAL)	# an older DLL lacks it: no right-click pedia, but no broken Python init
LIST_PLACEHOLDER_PALETTE = u"- no build selected -"
LIST_PLACEHOLDER_WORKERS = u"- click a line to select its unit -"
LIST_PLACEHOLDER_JOBS = u"- click a job to go there -"
LINK = u"<color=150,200,255,255>%s</color>"
RED = u"<color=255,110,110,255>%s</color>"
ORANGE = u"<color=255,170,60,255>%s</color>"
YELLOW = u"<color=255,230,90,255>%s</color>"


def _player():
	return GC.getPlayer(GC.getGame().getActivePlayer())


def _axisRange(a, b, iSize, bWrap):
	"""Coordinates from a to b along one map axis. On a wrapping axis it takes the short way round, so a drag
	across the map edge covers the seam instead of the whole map between the two points."""
	d = b - a
	if bWrap and abs(d) * 2 > iSize:
		if d > 0:
			d -= iSize
		else:
			d += iSize
	if d >= 0:
		iStep = 1
	else:
		iStep = -1
	result = []
	for i in range(abs(d) + 1):
		c = a + i * iStep
		if bWrap:
			c = c % iSize
		result.append(c)
	return result


def _wrapCoord(c, iSize, bWrap):
	if bWrap:
		return c % iSize
	if 0 <= c < iSize:
		return c
	return None


def _stepDistance(x1, y1, x2, y2):
	"""Tiles between two plots counting diagonals as one (the DLL's stepDistance), the short way round a wrapping axis."""
	MAP = GC.getMap()
	dx, dy = abs(x1 - x2), abs(y1 - y2)
	if MAP.isWrapX():
		dx = min(dx, MAP.getGridWidth() - dx)
	if MAP.isWrapY():
		dy = min(dy, MAP.getGridHeight() - dy)
	return max(dx, dy)


def _spaceOut(plots, iBuild):
	"""Spacing rule: of the plots in their order, keeps those out of the build's range of plots kept before
	them - what the rectangle and the stamp send, so their preview matches. Builds without a rule: unchanged."""
	iRange = _player().getJobSpacing(iBuild)[0]
	if iRange <= 0:
		return plots
	kept = []
	for (x, y) in plots:
		for (kx, ky) in kept:
			if _stepDistance(x, y, kx, ky) <= iRange:
				break
		else:
			kept.append((x, y))
	return kept


def _levelsOf(iGroup, iGroup2, iNone):
	"""The groupings of a list, outermost first: "off" and a repeat of the first level drop out."""
	levels = []
	for g in (iGroup, iGroup2):
		if g != iNone and g not in levels:
			levels.append(g)
	return levels


def _groupBy(items, groupOf, bySize=None):
	"""[(sort key, label, members)] of items grouped by groupOf(item) -> (sort key, label), by sort key; bySize(members):
	largest first among keys with the same first element (Group: region - "no region" sorts last by its key)."""
	groups = {}
	for item in items:
		(sortKey, szLabel) = groupOf(item)
		if sortKey in groups:
			groups[sortKey][2].append(item)
		else:
			groups[sortKey] = [sortKey, szLabel, [item]]
	keys = list(groups.keys())
	keys.sort()
	if bySize is not None:
		keys.sort(key=lambda k: (k[0], -bySize(groups[k][2])))
	return [(groups[k][0], groups[k][1], groups[k][2]) for k in keys]


def _priorityLabel(i):
	szText = u"Priority %d" % i
	if i == PRIO_HIGHEST:
		szText += u" (highest)"
	elif i == PRIO_DEFAULT:
		szText += u" (default)"
	elif i == PRIO_LOWEST:
		szText += u" (lowest)"
	return szText


def _recAfter(row):
	"""The queued terrain or vegetation job a recommendation row is judged after, -1 for none."""
	if len(row) > REC_AFTER_BUILD:
		return row[REC_AFTER_BUILD]
	return -1


def _recThen(row):
	"""The improvement build that follows a recommendation row's terrain or vegetation build, -1 for none."""
	if len(row) > REC_THEN_BUILD:
		return row[REC_THEN_BUILD]
	return -1


def _recGrows(row):
	"""(improvement, turns) of the later form a recommendation row is scored as, (-1, 0) when scored as built."""
	if len(row) > REC_GROW_TURNS:
		return (row[REC_GROWS_INTO], row[REC_GROW_TURNS])
	return (-1, 0)


def _recReplaced(row):
	"""(build, priority) of the queued job a recommendation row would replace, (-1, -1) for a free slot."""
	if len(row) > REC_REPLACES_PRIO:
		return (row[REC_REPLACES], row[REC_REPLACES_PRIO])
	return (-1, -1)


def _spacingText(x, y, iBuild):
	"""What keeps the build off the tile by the spacing rule: u"the planned Fort at (3, 4)"."""
	(cx, cy, iImprovement, bPlanned) = _player().getJobSpacingConflict(x, y, iBuild)
	if cx < 0:
		return u"an improvement of its family"
	szName = u"improvement"
	if iImprovement >= 0:
		szName = GC.getImprovementInfo(iImprovement).getDescription()
	if bPlanned:
		return u"the planned %s at (%d, %d)" % (szName, cx, cy)
	return u"the %s at (%d, %d)" % (szName, cx, cy)


def _buildImprovement(iBuild):
	"""The improvement the build leaves on the tile, -1 for one that only changes terrain or vegetation (terraform,
	planting: its improvement is a placeholder the game never places) - the DLL files only those in the improvement slot."""
	if iBuild < 0 or _player().getJobSlot(iBuild) != 0:
		return -1
	return GC.getBuildInfo(iBuild).getImprovement()

def _chainText(x, y, iBuild):
	"""u" (3 steps, 8400 gold)" for a terraform the tile reaches only through a chain, else u""."""
	if iBuild < 0 or GC.getBuildInfo(iBuild).getTerrainChange() < 0:
		return u""
	path = _player().getJobTerraformPath(x, y, iBuild)
	if len(path) < 2:
		return u""
	iGold = 0
	for (iStep, iCost) in path:
		iGold += iCost
	return GREY % (u" (%d steps, %d gold)" % (len(path), iGold))

def _lostBonus(x, y, iBuild):
	"""the resource the tile loses when iBuild replaces its improvement (the old one trades it, the new one
	does not), else -1. Only resources the active team can see."""
	iNew = _buildImprovement(iBuild)
	if iNew < 0:
		return -1
	plot = CyMap().plot(x, y)
	iBonus = plot.getBonusType(GC.getGame().getActiveTeam())
	iOld = plot.getImprovementType()
	if iBonus < 0 or iOld < 0 or iOld == iNew:
		return -1
	if GC.getImprovementInfo(iOld).isImprovementBonusTrade(iBonus) and not GC.getImprovementInfo(iNew).isImprovementBonusTrade(iBonus):
		return iBonus
	return -1

def _lostBonusText(x, y, iBuild):
	iBonus = _lostBonus(x, y, iBuild)
	if iBonus < 0:
		return u""
	return RED % (u"loses %s" % GC.getBonusInfo(iBonus).getDescription())

def _vicinityLossText(x, y, iBuild):
	"""u"takes Cassini's last Planetary Ring (Saturn Ring Hotel needs it)" when the build leaves a city's vicinity
	without a terrain, vegetation or improvement a building needs there (after the queued jobs), else u"". A warning
	only: the job can be queued all the same."""
	(iCity, iKind, iType, iBuilding) = _player().getJobVicinityLoss(x, y, iBuild)
	if iCity < 0 or iType < 0:
		return u""
	if iKind == 0:
		szWhat = GC.getTerrainInfo(iType).getDescription()
	elif iKind == 1:
		szWhat = GC.getFeatureInfo(iType).getDescription()
	else:
		szWhat = GC.getImprovementInfo(iType).getDescription()
	city = _player().getCity(iCity)
	szCity = u"a city"
	if city is not None:	# C2C's CyPlayer.getCity returns None for an unknown ID; CyCity has no isNone()
		szCity = city.getName()
	szNeeds = u""
	if iBuilding >= 0:
		szNeeds = u" (%s needs it)" % GC.getBuildingInfo(iBuilding).getDescription()
	return RED % (u"takes %s's last %s%s" % (szCity, szWhat, szNeeds))

LINK_LINE_H = 20	# Height of one line of links (font 2)

def _measureLink(szText):
	"""Width of a link text in font 2; colour tags left out of the measure."""
	return CyInterface().determineWidth(u"<font=2>%s</font>" % re.sub(u"</?color[^>]*>", u"", szText))

def _splitLines(widths, iGap, iLines, iStart=0, memo=None):
	"""(widest line, [end index per line]) of the best split of widths[iStart:] into iLines lines in order: the one whose
	widest line is narrowest."""
	if memo is None:
		memo = {}
	key = (iStart, iLines)
	if key in memo:
		return memo[key]
	n = len(widths)
	lineWidth = lambda i, j: sum(widths[i:j]) + iGap * (j - i - 1)
	if iLines == 1:
		result = (lineWidth(iStart, n), [n])
	else:
		result = None
		for iEnd in range(iStart + 1, n - iLines + 2):
			(iRest, ends) = _splitLines(widths, iGap, iLines - 1, iEnd, memo)
			iWidest = max(lineWidth(iStart, iEnd), iRest)
			if result is None or iWidest < result[0]:
				result = (iWidest, [iEnd] + ends)
	memo[key] = result
	return result

def _flowLineEnds(widths, iWidth, iGap):
	"""The end index of each line - as few lines as fit iWidth, the links spread evenly over them."""
	n = len(widths)
	for iLines in range(1, n + 1):
		(iWidest, ends) = _splitLines(widths, iGap, iLines)
		if iWidest <= iWidth:
			return ends
	return range(1, n + 1)	# one link per line; a link wider than the panel still gets its own line

def _isAltDown():
	return _isModifierDown(0)

def _isShiftDown():
	return _isModifierDown(2)

def _isCtrlDown():
	return _isModifierDown(1)

def _isModifierDown(i):
	# wx key state, as the Civilopedia reads it (InputData.getModifierKeys: alt, ctrl, shift); False if that module is unavailable
	try:
		import InputData
		return bool(InputData.instance.getModifierKeys()[i])
	except:
		return False

def _openPedia(iBuild):
	"""the Civilopedia page of what the build makes - the improvement, else the route, else the first feature it
	removes, else the build's own page (same order as CvDLLWidgetData::doPediaJobQueueBuildJump)."""
	import CvScreensInterface
	info = GC.getBuildInfo(iBuild)
	if info.getImprovement() >= 0:
		CvScreensInterface.pediaJumpToImprovement([info.getImprovement()])
		return
	if info.getRoute() >= 0:
		CvScreensInterface.pediaJumpToRoute([info.getRoute()])
		return
	for iFeature in range(GC.getNumFeatureInfos()):
		if info.isFeatureRemove(iFeature):
			CvScreensInterface.pediaJumpToFeature([iFeature])
			return
	CvScreensInterface.pediaJumpToRoute([iBuild - 100000])

def _cityShape(cx, cy, iRadius):
	"""The tiles a city on (cx, cy) works with this radius - same shape as the DLL's aiCityPlotX/Y tables
	(radius 1 = 9, 2 = 21 (fat cross), 3 = 37 tiles): dx^2 + dy^2 <= r^2 + r."""
	MAP = GC.getMap()
	iW, iH, bWrapX, bWrapY = MAP.getGridWidth(), MAP.getGridHeight(), MAP.isWrapX(), MAP.isWrapY()
	plots = []
	for dx in range(-iRadius, iRadius + 1):
		for dy in range(-iRadius, iRadius + 1):
			if dx * dx + dy * dy > iRadius * iRadius + iRadius:
				continue
			x = _wrapCoord(cx + dx, iW, bWrapX)
			y = _wrapCoord(cy + dy, iH, bWrapY)
			if x is not None and y is not None:
				plots.append((x, y))
	return plots


def _builtText(x, y):
	"""What is on the tile now: improvement, route, feature, resource. Actual state like the DLL's "already there"
	check (CyPlot has no revealed-improvement getter), but nothing for a tile the active team has not seen."""
	plot = CyMap().plot(x, y)
	if plot is None:
		return u""
	eTeam = GC.getGame().getActiveTeam()
	if not plot.isRevealed(eTeam, False):
		return GREY % u"unexplored"
	parts = []
	if plot.getImprovementType() >= 0:
		parts.append(GC.getImprovementInfo(plot.getImprovementType()).getDescription())
	if plot.getRouteType() >= 0:
		parts.append(GC.getRouteInfo(plot.getRouteType()).getDescription())
	if plot.getFeatureType() >= 0:
		parts.append(GC.getFeatureInfo(plot.getFeatureType()).getDescription())
	if plot.getBonusType(eTeam) >= 0:
		parts.append(GC.getBonusInfo(plot.getBonusType(eTeam)).getDescription())
	if not parts:
		return GREY % u"nothing built"
	return u", ".join(parts)


def _groundText(x, y):
	"""Terrain and hills/peak - the drawer hides the game's own plot tooltip."""
	plot = CyMap().plot(x, y)
	if plot is None or not plot.isRevealed(GC.getGame().getActiveTeam(), False) or plot.getTerrainType() < 0:
		return u""
	szText = GC.getTerrainInfo(plot.getTerrainType()).getDescription()
	if plot.isPeak():
		szText += u", peak"
	elif plot.isHills():
		szText += u", hills"
	return szText


def _changeText(x, y, iBuild):
	"""What the build replaces, removes or changes on the tile."""
	plot = CyMap().plot(x, y)
	if plot is None or iBuild < 0:
		return u""
	info = GC.getBuildInfo(iBuild)
	parts = []
	iImprovement = _buildImprovement(iBuild)
	iOld = plot.getImprovementType()
	if iImprovement >= 0 and iOld >= 0 and iOld != iImprovement:
		parts.append(ORANGE % (u"replaces %s" % GC.getImprovementInfo(iOld).getDescription()))
	iRoute = info.getRoute()
	if iRoute >= 0:
		if plot.getRouteType() >= 0:
			parts.append(u"%s -> %s" % (GC.getRouteInfo(plot.getRouteType()).getDescription(), GC.getRouteInfo(iRoute).getDescription()))
		else:
			parts.append(u"new %s" % GC.getRouteInfo(iRoute).getDescription())
	iFeature = plot.getFeatureType()
	iNewFeature = info.getFeatureChange()
	if iNewFeature >= 0 and iNewFeature != iFeature:
		if iFeature >= 0:
			parts.append(u"%s -> %s" % (GC.getFeatureInfo(iFeature).getDescription(), GC.getFeatureInfo(iNewFeature).getDescription()))
		else:
			parts.append(u"plants %s" % GC.getFeatureInfo(iNewFeature).getDescription())
	elif iFeature >= 0 and info.isFeatureRemove(iFeature):
		parts.append(ORANGE % (u"removes %s" % GC.getFeatureInfo(iFeature).getDescription()))
	iTerrain = info.getTerrainChange()
	if iTerrain >= 0 and iTerrain != plot.getTerrainType() and plot.getTerrainType() >= 0:
		parts.append(u"%s -> %s" % (GC.getTerrainInfo(plot.getTerrainType()).getDescription(), GC.getTerrainInfo(iTerrain).getDescription()))
	szLost = _lostBonusText(x, y, iBuild)
	if szLost:
		parts.append(szLost)
	szLoss = _vicinityLossText(x, y, iBuild)
	if szLoss:
		parts.append(szLoss)
	if not parts:
		return GREY % u"nothing replaced"
	return u", ".join(parts)

# The views' dropdowns and toggles are kept in Job Queue.ini (hidden BUG option ViewPrefs, "Key=value;..."), so
# a new game or a restart opens them as they were left. Not kept: expanded groups, picks, tool, priority, the view.
# (attribute, key, lowest value, values end) - a stored value outside [lowest, end) is ignored.
VIEW_PREFS = (
	("iPaletteSort", "PaletteSort", 0, len(PALETTE_SORTS)),
	("iHighlight", "Highlight", 0, len(HIGHLIGHTS)),
	("iYieldView", "YieldView", 0, len(YIELD_VIEWS)),
	("iWorkerFilter", "WorkerShow", 0, len(WORKER_FILTERS)),
	("iWorkerSort", "WorkerSort", 0, len(WORKER_SORTS)),
	("iWorkerGroup", "WorkerGroup", 0, len(WORKER_GROUPS)),
	("iWorkerGroup2", "WorkerThen", 0, len(WORKER_THEN)),
	("iJobCategory", "JobCategory", -1, len(CATEGORIES)),
	("iJobSort", "JobSort", 0, len(JOB_SORTS)),
	("iJobGroup", "JobGroup", 0, len(JOB_GROUPS)),
	("iJobGroup2", "JobThen", 0, len(JOB_THEN)),
	("iDebugGroup2", "DebugThen", 0, len(JOB_THEN)),
	("iRecSource", "RecSource", 0, len(REC_SOURCES)),
	("iRecScope", "RecScope", 0, len(REC_SCOPES)),
	("iRecRank", "RecRank", 0, len(REC_RANKS)),
	("iRecGroup", "RecGroup", 0, len(REC_GROUPS)),
	("iRecGroup2", "RecThen", 0, len(REC_THEN)),
	("iRecMap", "RecMap", 0, 2),
	("iRecReplace", "RecReplace", 0, 2),
	("iRecFollow", "RecFollow", 0, 2),
	("iRecTerraform", "RecTerraform", 0, 3),
)

def _debugTabShown():
	# The Debug tab only with the BUG option "Debug tab" on (default off)
	return bool(JobQueueOpt.isDebugTab())


class ListMarks:
	"""Ctrl/Shift multi-selection of one GFC list box. The list highlights a single row only, so marked
	rows are rewritten in place with a yellow "[x]" - a refill would scroll the list back to the top."""

	def __init__(self):
		self.marked = {}	# key -> item
		self.anchor = None	# key of the last clicked row: where a Shift range starts
		self.rows = []		# keys in display order (last fill)
		self.items = {}		# key -> item (last fill)
		self.pos = {}		# key -> (list row, widget, data1, data2, indent, text) to rewrite the row

	def beginFill(self):
		self.rows = []
		self.items = {}
		self.pos = {}

	def add(self, key, item, data):
		self.rows.append(key)
		self.items[key] = item
		self.pos[key] = data
		if key in self.marked:
			self.marked[key] = item

	def isMarked(self, key):
		return key in self.marked

	def markedItems(self):
		return list(self.marked.values())

	def clear(self):
		keys = list(self.marked.keys())
		self.marked = {}
		self.anchor = None
		return keys

	def setMany(self, pairs, bOn):
		changed = []
		for (key, item) in pairs:
			if bOn and key not in self.marked:
				self.marked[key] = item
				changed.append(key)
			elif not bOn and key in self.marked:
				del self.marked[key]
				changed.append(key)
		return changed

	def click(self, key, bCtrl, bShift, selectedKey):
		"""A row click with modifiers; selectedKey = the row selected so far (or None). Returns the changed keys."""
		if bShift and self.anchor in self.items and key in self.items:
			(a, b) = (self.rows.index(self.anchor), self.rows.index(key))
			if a > b:
				(a, b) = (b, a)
			wanted = {}
			for k in self.rows[a:b + 1]:
				wanted[k] = self.items[k]
			changed = [k for k in self.marked.keys() if k not in wanted] + [k for k in wanted.keys() if k not in self.marked]
			self.marked = wanted
			return changed
		if bCtrl:
			changed = []
			if not self.marked and selectedKey is not None and selectedKey != key and selectedKey in self.items:
				self.marked[selectedKey] = self.items[selectedKey]	# the row selected so far belongs to the selection
				changed.append(selectedKey)
			if key in self.marked:
				del self.marked[key]
			else:
				self.marked[key] = self.items[key]
			changed.append(key)
			self.anchor = key
			return changed
		changed = self.clear()
		self.anchor = key
		return changed


class CvJobQueueScreen:

	def __init__(self, screenID):
		self.screenID = screenID
		self.iView = VIEW_PAINTER
		self.paletteCollapsed = {}	# slot -> True; every group starts expanded
		self.regionCacheKey = None	# (turn, map) the region cache belongs to
		self.regionCache = {}		# (x, y) -> (sort key, label), see _regionOf
		self.iPaletteSort = PALETTE_SORT_NAME
		self.buildSlot = {}			# build -> job slot, from the palettes seen (static per build)
		self.techColumn = {}		# build -> tech tree column of its prerequisite (static)
		self.iPriority = PRIO_DEFAULT
		self.bPriorityFromOption = False	# the next opening takes the BUG option's default priority (reset on close)
		self.iTool = TOOL_PAINT
		self.iToolBeforePick = TOOL_PAINT
		self.iHighlight = HIGHLIGHT_BORDERS
		self.iCityRadius = 0
		self.iBuild = -1
		self.palette = ([], [], [])	# per category: [(build, bUnitAvailable), ...]
		self.iYieldView = YIELD_VIEW_OFF
		self.paletteTile = None		# the tile the loaded palette is filtered by (None = all builds)
		self.paletteCache = {}		# Tile -> palette entries, ("text", tile, build, bUnit) -> row text
		self.paletteCacheKey = None	# (queue revision, game turn, hide-no-unit option) the cache is valid for
		self.iWorkerFilter = WORKERS_QUEUE
		self.iWorkerSort = WORKER_SORT_TYPE
		self.iWorkerGroup = WORKER_GROUP_NONE
		self.iWorkerGroup2 = WORKER_GROUP_NONE	# "Then by"
		self.workerExpanded = {}	# (grouping, group key) -> True for expanded groups
		self.iJobCategory = -1		# -1 = all, else job slot
		self.iJobSort = JOB_SORT_PRIORITY
		self.iJobGroup = JOB_GROUP_NONE
		self.iJobGroup2 = JOB_GROUP_NONE
		self.iDebugGroup2 = JOB_GROUP_NONE	# "Then by" inside the failure reasons
		self.jobExpanded = {}		# (grouping, group key) -> True for expanded groups
		self.iRecSource = REC_SOURCE_SCAN
		self.iRecScope = REC_SCOPE_CITY
		self.iRecRank = REC_RANK_VALUE
		self.iRecGroup = REC_GROUP_NONE
		self.iRecGroup2 = REC_GROUP_NONE
		self.recExpanded = {}		# (grouping, group key) -> True for expanded groups
		self.iRecMap = 0			# 1: recommended tiles on the map (painter without a build, Recommendations view)
		self.iRecReplace = 0		# 1: also suggest replacements for queued jobs
		self.iRecFollow = 0			# 1: queueing a terrain or vegetation row queues its improvement too
		self.iRecTerraform = 0		# 1 = terraforming builds are recommended too (each costs gold); 2 = chains too
		self.iRecPriority = PRIO_DEFAULT	# what the Recommended view queues at; reset like the painter's
		self.recCache = (None, [])	# ((DLL key, patch number), rows) - one DLL query per queue change, turn and setting
		self.recPending = None		# (revision, adds sent, deadline) of rows queued from the list and patched out locally
		self.viewPrefs = None		# The ViewPrefs text last read or written; None = not read yet
		self.bActive = False
		self._resetInput()

	def _resetInput(self):
		self.hover = None			# (x, y) of the map tile under the mouse
		self.bOverPanel = False		# The mouse is off the map (on the panel): the palette lists all builds
		self.target = None			# picked tile: the palette lists only builds possible there
		self.bLeftDown = False
		self.bRightDown = False
		self.bLeftDrag = False		# left button went down over the map
		self.bRightDrag = False
		self.lastTouched = None		# tile the current drag last changed (no duplicate net messages)
		self.rectStart = None
		self.fillCache = None		# (key, plots)
		self.armedFill = None		# key of a large fill waiting for its confirming click
		self.previewKey = None
		self.highlightKey = None
		self.radiusKey = None
		self.workersKey = None
		self.jobsKey = None
		self.debugKey = None
		self.iRegionType = -1		# Unit type whose reach regions the Debug view shows, -1 = off
		self.regionKey = None
		self.regionLegend = u""
		self.viewStamp = None		# JobQueueOverlay.viewportStamp() of the last frame: map drawings follow the viewport
		self.listsDirtyAt = None	# time.clock() after which the lists read the game again (net message sent)
		self.workerLines = {}		# first unit ID of a line -> [(unitID, groupID, automateType), ...]
		self.workerSel = None		# the selected line's entry of workerLines, or a whole group's entries
		self.workerSelName = u""	# what workerSel is, for the info box
		self.workerHeaders = {}		# header row data -> (group key, label, entries)
		self.armedSwitchAll = False
		self.jobLines = []			# index -> (x, y, build, slot)
		self.jobSel = None			# (x, y, build, slot) selected in the Jobs or Debug view
		self.jobGroupSel = None		# [(x, y, build, slot), ...] of the selected header, or None
		self.jobGroupSelName = u""
		self.jobHeaders = {}		# header row data -> (group key, label, [(x, y, build, slot), ...])
		self.armedJobRemove = False	# a group removal waits for its confirming click
		self.iJobRow = 0			# rows appended by the running _fillJobLines
		self.iJobSelectedRow = 0
		self.recsKey = None
		self.iRecShown = 0			# rows the last list fill showed (headers' members included)
		self.recLines = []			# index -> recommendation row (x, y, build, food, production, commerce, value, city, upgrades)
		self.recSel = None			# the selected row
		self.recGroupSel = None		# rows of the selected header, or None
		self.recGroupSelName = u""
		# Ctrl/Shift multi-selection per list and the data each list's marks belong to (new data clears them)
		self.marks = {"JQWorkers": ListMarks(), "JQJobs": ListMarks(), "JQDebug": ListMarks(), "JQRecs": ListMarks()}
		self.marksDataKey = {}
		self.workerSelKey = None	# unit ID of the selected worker line (None for a header's group)
		self.iWorkerRow = 0
		self.armedDebugSearch = False
		self.recHeaders = {}		# header row data -> (group key, label, rows)
		self.armedRecQueue = None	# "sel" or "all": a multi-tile queueing waits for its confirming click
		self.message = u""

	def getScreen(self):
		return CyGInterfaceScreen(SCREEN_NAME, self.screenID)

	# --- open / close ---------------------------------------------------------------------------------------

	def toggle(self):
		if self.bActive:
			self.hideScreen()
		else:
			self.interfaceScreen()

	def interfaceScreen(self):
		screen = self.getScreen()
		if screen.isActive():
			return
		self._closeDotMap()
		screen.setCloseOnEscape(True)	# Esc closes the painter; the exe then calls onClose()
		screen.setAlwaysShown(True)
		screen.setForcedRedraw(True)
		screen.setDimensions(0, 0, screen.getXResolution(), screen.getYResolution())
		screen.showScreen(PopupStates.POPUPSTATE_IMMEDIATE, True)

		self.bActive = True
		self._resetInput()
		self.iBuild = -1	# every opening starts with "no build selected"
		if self.viewPrefs is None:
			self._loadViewPrefs()
		if self.iView == VIEW_DEBUG and not _debugTabShown():
			self.iView = VIEW_PAINTER
		if not self.bPriorityFromOption:
			self.bPriorityFromOption = True
			iPriority = JobQueueOpt.getDefaultPriority()
			if PRIO_HIGHEST <= iPriority <= PRIO_LOWEST:
				self.iPriority = iPriority
				self.iRecPriority = iPriority
		self._loadPalette()
		self._drawPanel()
		JobQueueOverlay.g_overlay.setForced(True)	# jobs stay visible while painting
		self._setInterfaceMode()

	def hideScreen(self):
		self._cleanUp()
		self.getScreen().hideScreen()

	def onClose(self):
		self._cleanUp()

	def _cleanUp(self):
		if not self.bActive:
			return
		self.bActive = False
		# Every opening starts with single-tile painting at the default priority (the BUG option, 5 unless changed).
		self.iTool = TOOL_PAINT
		self.iToolBeforePick = TOOL_PAINT
		self.iPriority = PRIO_DEFAULT
		self.iRecPriority = PRIO_DEFAULT
		self.bPriorityFromOption = False
		engine = JobQueueOverlay.ViewportEngine()
		engine.clearAreaBorderPlots(PREVIEW_LAYER)
		engine.clearAreaBorderPlots(HIGHLIGHT_LAYER)
		engine.clearAreaBorderPlots(TARGET_LAYER)
		engine.clearColoredPlots(YIELD_VIEW_LAYER)
		self.regionKey = None
		self._clearCityRadii()
		JobQueueOverlay.g_overlay.setForced(False)
		if CyInterface().getInterfaceMode() == InterfaceModeTypes.INTERFACEMODE_DOTMAP:
			CyInterface().setInterfaceMode(InterfaceModeTypes.INTERFACEMODE_SELECTION)

	def _viewPrefsText(self):
		return u";".join([u"%s=%d" % (szKey, getattr(self, szAttr)) for (szAttr, szKey, iLow, iEnd) in VIEW_PREFS])

	def _loadViewPrefs(self):
		# Once per session, from Job Queue.ini; unknown keys and values out of range keep the default
		values = {}
		for szPair in (u"%s" % (JobQueueOpt.getViewPrefs() or u"")).split(u";"):
			parts = szPair.split(u"=", 1)
			if len(parts) == 2:
				try:
					values[parts[0].strip()] = int(parts[1])
				except ValueError:
					pass
		for (szAttr, szKey, iLow, iEnd) in VIEW_PREFS:
			if szKey in values and iLow <= values[szKey] < iEnd:
				setattr(self, szAttr, values[szKey])
		self.viewPrefs = self._viewPrefsText()

	def _saveViewPrefs(self):
		# After each click or selection; writes the ini only when a kept setting changed
		szPrefs = self._viewPrefsText()
		if self.viewPrefs is None or szPrefs == self.viewPrefs:
			return
		self.viewPrefs = szPrefs
		JobQueueOpt.setViewPrefs(szPrefs)
		import BugOptions
		BugOptions.write()

	def onDebugTabChanged(self):
		# The BUG option changed; an open painter drops or adds the tab (and leaves the Debug view)
		if not self.bActive:
			return
		if self.iView == VIEW_DEBUG and not _debugTabShown():
			self.iView = VIEW_PAINTER
			self.message = u""
		self._showView()

	def _closeDotMap(self):
		# Both screens use INTERFACEMODE_DOTMAP; never run them at the same time.
		import CvScreenEnums
		if CyGInterfaceScreen("DotMapOverlayScreen", CvScreenEnums.STRATEGY_OVERLAY_SCREEN).isActive():
			import CvScreensInterface
			CvScreensInterface.hideOverlayScreen()

	def _setInterfaceMode(self):
		# A right-click drops the interface mode; take it back, as the dot map does.
		if CyInterface().getInterfaceMode() != InterfaceModeTypes.INTERFACEMODE_DOTMAP:
			CyInterface().setInterfaceMode(InterfaceModeTypes.INTERFACEMODE_DOTMAP)

	# --- palette and panel ------------------------------------------------------------------------------------

	def _paletteCacheValid(self):
		# The palette and its row texts depend on the tile's state, the queue and the turn; one DLL query per build
		# and tile is ~1 ms, so hovering back and forth must not ask again. Cleared when any of those change.
		key = (_player().getJobQueueRevision(), GC.getGame().getGameTurn(), JobQueueOpt.getNoUnitBuilds())
		if key != self.paletteCacheKey or len(self.paletteCache) > PALETTE_CACHE_MAX:
			self.paletteCache = {}
			self.paletteCacheKey = key

	def _loadPalette(self):
		self.palette = ([], [], [])
		tile = self._paletteFilterTile()
		self.paletteTile = tile
		self._paletteCacheValid()
		entries = self.paletteCache.get(tile)
		if entries is None:
			entries = self._paletteEntries(tile)
			self.paletteCache[tile] = entries
		if self.iPaletteSort != PALETTE_SORT_NAME:
			# what is already there stays first; the name breaks ties
			entries = [(e[0], self._paletteSortValue(tile, e[2]), e[1], e[2], e[3], e[4]) for e in entries]
			entries.sort()
			entries = [(e[0], e[2], e[3], e[4], e[5]) for e in entries]
		for (bNotDone, szName, iBuild, iSlot, bUnit) in entries:
			self.palette[iSlot].append((iBuild, bUnit))
			self.buildSlot[iBuild] = iSlot
		# A picked tile drops a build it cannot take; the hovered tile keeps it selected while you paint.
		if self.target is not None and self.iBuild >= 0 and not self._inPalette(self.iBuild):
			self.iBuild = -1

	def _inPalette(self, iBuild):
		for entries in self.palette:
			for (b, bUnit) in entries:
				if b == iBuild:
					return True
		return False

	def _paletteSortValue(self, tile, iBuild):
		# Smaller first: the largest yield gain, the latest tech, the shortest build time.
		if self.iPaletteSort in (PALETTE_SORT_YIELD, PALETTE_SORT_VIEW_YIELD):
			if tile is None:
				return 0
			yields = range(YieldTypes.NUM_YIELD_TYPES)
			if self.iPaletteSort == PALETTE_SORT_VIEW_YIELD and self.iYieldView >= YIELD_VIEW_FOOD:
				yields = [self.iYieldView - YIELD_VIEW_FOOD]	# food 0, production 1, commerce 2; off/total = all
			key = ("gain", tile, iBuild, tuple(yields))
			iGain = self.paletteCache.get(key)
			if iGain is None:
				iGain = 0
				if _player().getJobBuildStatus(tile[0], tile[1], iBuild) == STATUS_OK:
					for iYield in yields:
						iGain += _player().getJobBuildYieldChange(tile[0], tile[1], iBuild, iYield)
				self.paletteCache[key] = iGain
			return -iGain
		if self.iPaletteSort == PALETTE_SORT_TECH:
			iColumn = self.techColumn.get(iBuild)
			if iColumn is None:
				iTech = GC.getBuildInfo(iBuild).getTechPrereq()
				iColumn = 0
				if iTech >= 0:
					iColumn = GC.getTechInfo(iTech).getGridX()
				self.techColumn[iBuild] = iColumn
			return -iColumn
		return GC.getBuildInfo(iBuild).getTime()

	def _paletteEntries(self, tile):
		player = _player()
		entries = []
		bHideNoUnit = JobQueueOpt.getNoUnitBuilds() == 1
		for (iBuild, iSlot, bUnit) in player.getJobPalette():
			if bHideNoUnit and not bUnit:
				continue
			bDone = False
			if tile is not None:
				iStatus = player.getJobBuildStatus(tile[0], tile[1], iBuild)
				if iStatus not in (STATUS_OK, STATUS_DONE):
					continue
				bDone = iStatus == STATUS_DONE
			if 0 <= iSlot < len(CATEGORIES):
				# what is already on a picked tile comes first (greyed "already there" by _paletteText)
				entries.append((not bDone, GC.getBuildInfo(iBuild).getDescription(), iBuild, iSlot, bUnit))
		entries.sort()
		return entries

	def _paletteFilterTile(self):
		# The palette follows the mouse on the map; a picked tile wins; on the panel: all builds.
		return self._paletteTile()

	def _drawPanel(self):
		screen = self.getScreen()
		x0, y0 = 0, 108
		w = PANEL_W
		h = max(440, screen.getYResolution() - y0 - 230)
		self.x0, self.y0, self.w, self.h = x0, y0, w, h
		self.listTop = {}	# List box tops below the link lines (set by _placeList)
		# Two control columns: left x0 + 12 .. + wL, right xR .. + wR, 12 px margins and gap.
		wL = (w - 36) // 2
		xR, wR = x0 + 24 + wL, w - 36 - wL
		self.xR, self.wR = xR, wR
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT

		screen.addPanel("JQPanel", u"", u"", True, False, x0, y0, w, h, PanelStyles.PANEL_STYLE_BLUELARGE)
		screen.setLabel("JQTitle", "Background", u"<font=3b>Job Queue</font>", 1<<0, x0 + 16, y0 + 14, 0, eFont, eWidGen, -1, -1)
		screen.setText("JQClose", "Background", u"<font=3>Close (Ctrl+J / Esc)</font>", 1<<1, x0 + w - 16, y0 + 14, 0, eFont, eWidGen, -1, -1)

		y = y0 + 44
		self.viewY = y
		self.foldY = y + 22		# Expand all / Collapse all, a row of their own under the tabs
		self._drawViewLink()

		y += 50
		self.rowY = [y, y + 34, y + 68, y + 102, y + 136]	# control rows; Workers and Recommended list from row 4
		screen.addDropDownBoxGFC("JQPriority", x0 + 12, y, wL, eWidGen, -1, -1, eFont)
		for i in range(PRIO_HIGHEST, PRIO_LOWEST + 1):
			screen.addPullDownString("JQPriority", _priorityLabel(i), i, i, i == self.iPriority)
		screen.addDropDownBoxGFC("JQPSort", xR, y, wR, eWidGen, -1, -1, eFont)
		for i in range(len(PALETTE_SORTS)):
			screen.addPullDownString("JQPSort", PALETTE_SORTS[i], i, i, i == self.iPaletteSort)

		y += 34
		self.toolY = y
		self._drawToolDropdown()

		y += 34
		screen.addDropDownBoxGFC("JQHighlight", x0 + 12, y, wL, eWidGen, -1, -1, eFont)
		for i in range(len(HIGHLIGHTS)):
			screen.addPullDownString("JQHighlight", HIGHLIGHTS[i], i, i, i == self.iHighlight)
		screen.addDropDownBoxGFC("JQRadius", xR, y, wR, eWidGen, -1, -1, eFont)
		for (szLabel, iRadius) in CITY_RADII:
			screen.addPullDownString("JQRadius", szLabel, iRadius, iRadius, iRadius == self.iCityRadius)

		y += 34
		screen.addDropDownBoxGFC("JQYieldView", x0 + 12, y, wL, eWidGen, -1, -1, eFont)
		for i in range(len(YIELD_VIEWS)):
			screen.addPullDownString("JQYieldView", YIELD_VIEWS[i], i, i, i == self.iYieldView)
		self.recMapY = y
		self._drawRecMapDropdown()

		y += 34
		self.targetY = y
		self._drawTargetLink()

		y += 28
		self.infoH = 190
		self.listY = y
		self.listH = y0 + h - y - self.infoH - 16
		screen.addListBoxGFC("JQPalette", u"", x0 + 12, y, w - 24, self.listH, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect("JQPalette", True)
		screen.setStyle("JQPalette", "Table_StandardCiv_Style")

		# Workers view: two dropdowns, two links, the list from row 3 on.
		r = self.rowY
		screen.addDropDownBoxGFC("JQWShow", x0 + 12, r[0], wL, eWidGen, -1, -1, eFont)
		for i in range(len(WORKER_FILTERS)):
			screen.addPullDownString("JQWShow", WORKER_FILTERS[i], i, i, i == self.iWorkerFilter)
		screen.addDropDownBoxGFC("JQWSort", xR, r[0], wR, eWidGen, -1, -1, eFont)
		for i in range(len(WORKER_SORTS)):
			screen.addPullDownString("JQWSort", WORKER_SORTS[i], i, i, i == self.iWorkerSort)
		screen.addDropDownBoxGFC("JQWGroup", x0 + 12, r[1], wL, eWidGen, -1, -1, eFont)
		for i in range(len(WORKER_GROUPS)):
			screen.addPullDownString("JQWGroup", WORKER_GROUPS[i], i, i, i == self.iWorkerGroup)
		screen.addDropDownBoxGFC("JQWThen", xR, r[1], wR, eWidGen, -1, -1, eFont)
		for i in range(len(WORKER_THEN)):
			screen.addPullDownString("JQWThen", WORKER_THEN[i], i, i, i == self.iWorkerGroup2)
		screen.setText("JQWDispatch", "Background", u"<font=2>" + (LINK % u"Idle queue workers: ask for a job now") + u"</font>",
			1<<0, x0 + 16, r[2] + 4, 0, eFont, eWidGen, -1, -1)
		self._drawWorkerLinks()	# places JQWorkers below its links

		# Jobs view
		screen.addDropDownBoxGFC("JQJCat", x0 + 12, r[0], wL, eWidGen, -1, -1, eFont)
		screen.addPullDownString("JQJCat", u"All categories", -1, -1, self.iJobCategory == -1)
		for i in range(len(CATEGORIES)):
			screen.addPullDownString("JQJCat", CATEGORIES[i], i, i, i == self.iJobCategory)
		screen.addDropDownBoxGFC("JQJSort", xR, r[0], wR, eWidGen, -1, -1, eFont)
		for i in range(len(JOB_SORTS)):
			screen.addPullDownString("JQJSort", JOB_SORTS[i], i, i, i == self.iJobSort)
		screen.addDropDownBoxGFC("JQJGroup", x0 + 12, r[1], wL, eWidGen, -1, -1, eFont)
		for i in range(len(JOB_GROUPS)):
			screen.addPullDownString("JQJGroup", JOB_GROUPS[i], i, i, i == self.iJobGroup)
		screen.addDropDownBoxGFC("JQJThen", xR, r[1], wR, eWidGen, -1, -1, eFont)
		for i in range(len(JOB_THEN)):
			screen.addPullDownString("JQJThen", JOB_THEN[i], i, i, i == self.iJobGroup2)
		self._drawJobLinks()	# places JQJobs below its links

		# Debug view: summary of the last dispatcher run, a search link, the failed jobs.
		self._drawDebugSummary()
		self._drawDebugLinks()
		# Show the reach regions of one worker type on the map.
		screen.addDropDownBoxGFC("JQDRegion", xR, r[2], wR, eWidGen, -1, -1, eFont)
		screen.addPullDownString("JQDRegion", u"Regions: off", -1, -1, self.iRegionType < 0)
		for (szName, iType) in self._regionUnitTypes():
			screen.addPullDownString("JQDRegion", u"Regions: " + szName, iType, iType, iType == self.iRegionType)
		# Then by left of the regions dropdown; the search link moves to row 3, right above the list.
		screen.addDropDownBoxGFC("JQDThen", x0 + 12, r[2], wL, eWidGen, -1, -1, eFont)
		for i in range(len(JOB_THEN)):
			screen.addPullDownString("JQDThen", JOB_THEN[i], i, i, i == self.iDebugGroup2)
		screen.addListBoxGFC("JQDebug", u"", x0 + 12, r[4], w - 24, y0 + h - r[4] - self.infoH - 16, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect("JQDebug", True)
		screen.setStyle("JQDebug", "Table_StandardCiv_Style")

		# Recommendations view: source and scope, rank and grouping, the queue links, the list.
		# Rows: source | scope, rank | priority, group | then by, the links, the list.
		for (szName, labels, iCurrent, x, wBox, iRow) in (("JQRSource", REC_SOURCES, self.iRecSource, x0 + 12, wL, 0),
				("JQRScope", REC_SCOPES, self.iRecScope, xR, wR, 0), ("JQRRank", REC_RANKS, self.iRecRank, x0 + 12, wL, 1),
				("JQRGroup", REC_GROUPS, self.iRecGroup, x0 + 12, wL, 2), ("JQRThen", REC_THEN, self.iRecGroup2, xR, wR, 2)):
			screen.addDropDownBoxGFC(szName, x, r[iRow], wBox, eWidGen, -1, -1, eFont)
			for i in range(len(labels)):
				screen.addPullDownString(szName, labels[i], i, i, i == iCurrent)
		screen.addDropDownBoxGFC("JQRPriority", xR, r[1], wR, eWidGen, -1, -1, eFont)
		for i in range(PRIO_HIGHEST, PRIO_LOWEST + 1):
			screen.addPullDownString("JQRPriority", _priorityLabel(i), i, i, i == self.iRecPriority)
		self._drawRecLinks()	# places JQRecs below its links
		self._showView()

	def _drawViewLink(self):
		screen = self.getScreen()
		player = _player()
		summary = player.getJobDispatchSummary()
		iFailed = 0
		if summary[0] >= 0:
			iFailed = summary[9] + summary[10] + summary[11] + summary[12]
			if len(summary) > 13:
				iFailed += summary[13]	# too close to its family
		szRecs = u"Recommended"
		if self.recCache[0] is not None:
			szRecs = u"Recommended (%d)" % len(self.recCache[1])	# known once the view or the overlay asked
		labels = (u"Painter", u"Workers (%d)" % len(player.getJobQueueWorkers()), u"Jobs (%d)" % player.getNumJobs(),
			u"Debug (%d)" % iFailed, szRecs)
		# Five links need the smaller font; placed by their measured width.
		x = self.x0 + 16
		bDebugTab = _debugTabShown()
		for i in VIEW_LINK_ORDER:
			if i == VIEW_DEBUG and not bDebugTab:
				screen.deleteWidget(VIEW_LINKS[i])
				continue
			if i == self.iView:
				szText = u"<font=2b>%s</font>" % labels[i]
				szMeasure = szText
			else:
				szText = u"<font=2>%s</font>" % (LINK % labels[i])
				szMeasure = u"<font=2>%s</font>" % labels[i]	# measured without the colour tag (font tags are understood)
			screen.deleteWidget(VIEW_LINKS[i])
			screen.setText(VIEW_LINKS[i], "Background", szText, 1<<0, x, self.viewY, 0, FontTypes.GAME_FONT,
				WidgetTypes.WIDGET_GENERAL, -1, -1)
			x += CyInterface().determineWidth(szMeasure) + VIEW_LINK_GAP
		self._drawFoldLinks()

	def _hasGroups(self):
		# Whether the shown list has foldable groups: the palette and Debug always, the others with a grouping chosen.
		if self.iView == VIEW_PAINTER:
			return True
		return len(self._viewLevels()) > 0

	def _viewLevels(self):
		# The groupings of the shown list, outermost first; [] = flat.
		if self.iView == VIEW_WORKERS:
			return _levelsOf(self.iWorkerGroup, self.iWorkerGroup2, WORKER_GROUP_NONE)
		if self.iView == VIEW_JOBS:
			return _levelsOf(self.iJobGroup, self.iJobGroup2, JOB_GROUP_NONE)
		if self.iView == VIEW_RECOMMEND:
			return _levelsOf(self.iRecGroup, self.iRecGroup2, REC_GROUP_NONE)
		if self.iView == VIEW_DEBUG:
			return _levelsOf(JOB_GROUP_REASON, self.iDebugGroup2, JOB_GROUP_NONE)
		return []

	def _drawFoldLinks(self):
		# Expand all / Collapse all, only where the shown list has groups. Right-aligned on a row of their own
		# under the tabs: the five counted tabs fill the tab row on their own.
		screen = self.getScreen()
		screen.deleteWidget("JQExpandAll")
		screen.deleteWidget("JQCollapseAll")
		if not self._hasGroups():
			return
		xRight = self.x0 + self.w - 16
		wCollapse = CyInterface().determineWidth(u"<font=2>Collapse all</font>")
		screen.setText("JQCollapseAll", "Background", u"<font=2>%s</font>" % (LINK % u"Collapse all"), 1<<1, xRight, self.foldY, 0,
			FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
		screen.setText("JQExpandAll", "Background", u"<font=2>%s</font>" % (LINK % u"Expand all"), 1<<1,
			xRight - wCollapse - VIEW_LINK_GAP, self.foldY, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)

	def _foldAll(self, bOpen):
		# Opens or closes every group of the shown list. Selection and marks stay, as with a header click.
		if self.iView == VIEW_PAINTER:
			self.paletteCollapsed = {}
			if not bOpen:
				for iSlot in range(len(CATEGORIES)):
					self.paletteCollapsed[iSlot] = True
			self._fillPaletteList()
			return
		levels = self._viewLevels()
		if not levels:
			return
		if self.iView == VIEW_WORKERS:
			(expanded, fill) = (self.workerExpanded, self._fillWorkerList)
		elif self.iView == VIEW_JOBS:
			(expanded, fill) = (self.jobExpanded, self._fillJobList)
		elif self.iView == VIEW_DEBUG:
			(expanded, fill) = (self.jobExpanded, self._fillDebugList)
		else:
			(expanded, fill) = (self.recExpanded, self._fillRecList)
		for k in list(expanded.keys()):
			if k[0] == levels[0]:
				del expanded[k]		# both levels: an inner key starts with its outer one
		if not bOpen:
			fill()
			return
		# Open level by level: the inner headers only exist once their outer group is open.
		for iLevel in range(len(levels)):
			for header in self._viewHeaders().values():
				expanded[header[0]] = True	# header[0]: the group's key, as a header click uses it
			fill()

	def _viewHeaders(self):
		if self.iView == VIEW_WORKERS:
			return self.workerHeaders
		if self.iView == VIEW_RECOMMEND:
			return self.recHeaders
		return self.jobHeaders

	def _hideOutsideView(self, szName, iView):
		# Widgets that are re-created (deleteWidget + add) must hide again when their view is not shown.
		if self.iView != iView:
			self.getScreen().hide(szName)

	def _flowLinks(self, links, y, iView):
		"""Puts the links [(widget, text), ...] in order on as few lines as fit the panel, from y down, spread evenly:
		each line's links share its width (one link alone stays left). An empty text only removes its widget. Returns the
		y below the last line."""
		screen = self.getScreen()
		for (szName, szText) in links:
			screen.deleteWidget(szName)
		links = [l for l in links if l[1]]
		if not links:
			return y
		widths = [_measureLink(szText) for (szName, szText) in links]
		xLeft = self.x0 + 16
		iWidth = self.w - 32
		iStart = 0
		for iEnd in _flowLineEnds(widths, iWidth, VIEW_LINK_GAP):
			line = range(iStart, iEnd)
			iFree = iWidth - sum([widths[i] for i in line])
			iGap = VIEW_LINK_GAP
			if len(line) > 1:
				iGap = max(VIEW_LINK_GAP, iFree // (len(line) - 1))
			x = xLeft
			for i in line:
				(szName, szText) = links[i]
				screen.setText(szName, "Background", u"<font=2>%s</font>" % szText, 1<<0, x, y, 0, FontTypes.GAME_FONT,
					WidgetTypes.WIDGET_GENERAL, -1, -1)
				self._hideOutsideView(szName, iView)
				x += widths[i] + iGap
			y += LINK_LINE_H
			iStart = iEnd
		return y

	def _placeList(self, szList, iView, y):
		"""(Re)creates a view's list box from y down when its top moved (the links above took more or fewer lines);
		the list is filled anew."""
		if self.listTop.get(szList) == y:
			return
		self.listTop[szList] = y
		screen = self.getScreen()
		screen.deleteWidget(szList)
		screen.addListBoxGFC(szList, u"", self.x0 + 12, y, self.w - 24, self.y0 + self.h - y - self.infoH - 16, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect(szList, True)
		screen.setStyle(szList, "Table_StandardCiv_Style")
		self._hideOutsideView(szList, iView)
		if szList == "JQWorkers":
			self.workersKey = None
		elif szList == "JQJobs":
			self.jobsKey = None
		elif szList == "JQRecs":
			self.recsKey = None

	def _drawWorkerLinks(self):
		screen = self.getScreen()
		r = self.rowY
		if self.iWorkerFilter == WORKERS_QUEUE:
			szSel = GREY % u"(switch: choose another Show filter)"
			szAll = u""
		else:
			if self.marks["JQWorkers"].marked:
				szSel = LINK % (u"Put the %d selected line(s) on the queue" % len(self.marks["JQWorkers"].marked))
			else:
				szSel = LINK % u"Put selection on the queue"
			if self.armedSwitchAll:
				szAll = YELLOW % u"Click again: all shown -> queue"
			else:
				szAll = LINK % u"Put all shown on the queue"
		yBelow = self._flowLinks([("JQWSwitchSel", szSel), ("JQWSwitchAll", szAll)], r[3] + 4, VIEW_WORKERS)
		self._placeList("JQWorkers", VIEW_WORKERS, max(r[4], yBelow + 6))

	def _drawDebugSummary(self):
		screen = self.getScreen()
		s = _player().getJobDispatchSummary()
		(iTurn, iJobs, iFreeJobs, iFreeGroups, iBusyGroups, iAssigned, iHelpers, iIdle, iPaths, iNoPath, iNoWorker, iBackoff, iUnreachable) = s[:13]
		iSpacing = 0
		if len(s) > 13:
			iSpacing = s[13]
		if iTurn < 0:
			szText = GREY % u"No dispatcher run on this map since the game was loaded (it runs when a queue worker moves)."
		else:
			szText = u"Last run T%d: %d jobs (%d free), %d free + %d busy workers -> %d assigned, %d helpers, %d idle; %d path searches.\n" % (
				iTurn, iJobs, iFreeJobs, iFreeGroups, iBusyGroups, iAssigned, iHelpers, iIdle, iPaths)
			szText += u"Not assigned: %s no path, %d no free worker can build it now, %d no unit type ever can, %d skipped (backoff)" % (
				RED % (u"%d" % iNoPath), iNoWorker, iUnreachable, iBackoff)
			if iSpacing > 0:
				szText += u", %s too close to their family (spacing rule)" % (RED % (u"%d" % iSpacing))
			szText += u"."
		screen.deleteWidget("JQDSummary")
		screen.addMultilineText("JQDSummary", u"<font=2>%s</font>" % szText, self.x0 + 12, self.rowY[0], self.w - 24, 64,
			WidgetTypes.WIDGET_GENERAL, -1, -1, 1<<0)
		self._hideOutsideView("JQDSummary", VIEW_DEBUG)

	def _drawRecMapDropdown(self):
		screen = self.getScreen()
		screen.deleteWidget("JQRecMap")
		screen.addDropDownBoxGFC("JQRecMap", self.xR, self.recMapY, self.wR, WidgetTypes.WIDGET_GENERAL, -1, -1, FontTypes.GAME_FONT)
		for i in range(len(REC_MAP_LABELS)):
			screen.addPullDownString("JQRecMap", REC_MAP_LABELS[i], i, i, i == self.iRecMap)
		self._hideOutsideView("JQRecMap", VIEW_PAINTER)

	def _drawRecLinks(self):
		screen = self.getScreen()
		r = self.rowY
		multi = self._recMulti()
		if multi is not None:
			if self.armedRecQueue == "sel":
				szSel = YELLOW % (u"Click again: queue %d" % len(multi[0]))
			else:
				szSel = LINK % (u"Queue the %d selected" % len(multi[0]))
		else:
			szSel = LINK % u"Queue selected"
		if self.armedRecQueue == "all":
			szAll = YELLOW % u"Click again: queue all"
		else:
			szAll = LINK % u"Queue all shown"
		# The six links in order on as few lines as fit, spread evenly; the list moves below them.
		links = [("JQRQueueSel", szSel), ("JQRQueueAll", szAll),
			("JQRReplace", LINK % (u"Replace queued: %s" % (self.iRecReplace and u"on" or u"off"))),
			("JQRFollow", LINK % (u"Improve too: %s" % (self.iRecFollow and u"on" or u"off"))),
			("JQRTerraform", LINK % (u"Terraform: %s" % (u"off", u"on", u"chains")[self.iRecTerraform])),
			("JQRMap", LINK % (u"Map: %s" % (self.iRecMap and u"on" or u"off")))]
		yBelow = self._flowLinks(links, r[3] + 4, VIEW_RECOMMEND)
		self._placeList("JQRecs", VIEW_RECOMMEND, max(r[4], yBelow + 6))

	def _drawToolDropdown(self):
		screen = self.getScreen()
		screen.deleteWidget("JQTool")
		screen.addDropDownBoxGFC("JQTool", self.x0 + 12, self.toolY, self.w - 24, WidgetTypes.WIDGET_GENERAL, -1, -1, FontTypes.GAME_FONT)
		for i in range(len(TOOLS)):
			screen.addPullDownString("JQTool", TOOLS[i], i, i, i == self.iTool)
		self._hideOutsideView("JQTool", VIEW_PAINTER)

	def _drawTargetLink(self):
		screen = self.getScreen()
		if self.target is not None:
			szText = u"<font=2>Palette: builds possible on (%d, %d) - <color=150,200,255,255>show all</color></font>" % self.target
		else:
			szText = u"<font=2>Palette: builds on the hovered tile, all on the panel - <color=150,200,255,255>pick a tile to keep it</color></font>"
		screen.deleteWidget("JQTarget")
		screen.setText("JQTarget", "Background", szText, 1<<0, self.x0 + 16, self.targetY, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
		self._hideOutsideView("JQTarget", VIEW_PAINTER)
		self._drawTarget()

	def _drawTarget(self):
		engine = JobQueueOverlay.ViewportEngine()
		engine.clearAreaBorderPlots(TARGET_LAYER)
		if self.target is not None:
			engine.fillAreaBorderPlotAlt(self.target[0], self.target[1], TARGET_LAYER, TARGET_COLOR, 1.0)

	def _showView(self):
		screen = self.getScreen()
		self._drawViewLink()
		for iView in range(len(VIEW_WIDGETS)):
			if iView != self.iView:
				for szName in VIEW_WIDGETS[iView]:
					screen.hide(szName)
		for szName in VIEW_WIDGETS[self.iView]:
			screen.show(szName)
		self.armedSwitchAll = False
		self.previewKey = None
		self._drawPreview()
		if self.iView == VIEW_PAINTER:
			self._fillPaletteList()
		elif self.iView == VIEW_WORKERS:
			self._drawWorkerLinks()
			self.workersKey = None
			self._fillWorkerList()
		elif self.iView == VIEW_JOBS:
			self.armedJobRemove = False
			self._drawJobLinks()
			self.jobsKey = None
			self._fillJobList()
		elif self.iView == VIEW_DEBUG:
			self._drawDebugSummary()
			self.debugKey = None
			self._fillDebugList()
		else:
			self.armedRecQueue = None
			self._drawRecLinks()
			self.recsKey = None
			self._fillRecList()
		self._drawRegions()
		self._drawHighlight()
		self._drawInfo()

	def _yieldText(self, x, y, iBuild):
		player = _player()
		parts = []
		for iYield in range(YieldTypes.NUM_YIELD_TYPES):
			iChange = player.getJobBuildYieldChange(x, y, iBuild, iYield)
			if iChange:
				parts.append(u"%+d%c" % (iChange, GC.getYieldInfo(iYield).getChar()))
		return u" ".join(parts)

	def _paletteTile(self):
		# The picked target tile wins over the tile under the mouse; off the map no tile (all builds, no yields).
		if self.target is not None:
			return self.target
		if self.bOverPanel:
			return None
		return self.hover

	def _paletteText(self, iBuild, bUnit):
		tile = self._paletteTile()
		self._paletteCacheValid()
		key = ("text", tile, iBuild, bUnit)
		szText = self.paletteCache.get(key)
		if szText is None:
			szText = self._paletteTextUncached(tile, iBuild, bUnit)
			self.paletteCache[key] = szText
		return szText

	def _paletteTextUncached(self, tile, iBuild, bUnit):
		info = GC.getBuildInfo(iBuild)
		szText = info.getDescription()
		if tile is not None:
			x, y = tile
			iStatus = _player().getJobBuildStatus(x, y, iBuild)
			if iStatus == STATUS_OK:
				szYields = self._yieldText(x, y, iBuild)
				if szYields:
					szText += u"  " + szYields
				szLost = _lostBonusText(x, y, iBuild)
				if szLost:
					szText += u"  " + szLost
				szText += _chainText(x, y, iBuild)
				szLoss = _vicinityLossText(x, y, iBuild)
				if szLoss:
					szText += u"  " + szLoss
			elif iStatus == STATUS_DONE:
				szText = GREY % (szText + u" (already there)")
			else:
				szText = GREY % szText
		if info.isKill():
			szText += GREY % u" (consumes unit)"
		if not bUnit:
			szText += ORANGE % u" (no unit)"
		return szText

	def _fillPaletteList(self):
		if self.iView != VIEW_PAINTER:
			return
		screen = self.getScreen()
		screen.clearListBoxGFC("JQPalette")
		# Row 0 is a placeholder (data -1), selected while no build is: a GFC list box only reports a click that
		# CHANGES the selection, and with nothing selected it treats row 0 as selected - so a palette whose only (or
		# first) entry sat on row 0 could not be picked.
		screen.appendListBoxStringNoUpdate("JQPalette", GREY % LIST_PLACEHOLDER_PALETTE, WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		iSelected = 0
		iRow = 0
		for iSlot in range(len(CATEGORIES)):
			entries = self.palette[iSlot]
			if not entries:
				continue
			bOpen = iSlot not in self.paletteCollapsed
			szSign = u"[+]"
			if bOpen:
				szSign = u"[-]"
			screen.appendListBoxStringNoUpdate("JQPalette", u"%s <font=2b>%s</font> (%d)" % (szSign, CATEGORIES[iSlot], len(entries)),
				WidgetTypes.WIDGET_GENERAL, PALETTE_HEADER_DATA - iSlot, 0, 1<<0)
			iRow += 1
			if not bOpen:
				continue
			for (iBuild, bUnit) in entries:
				screen.appendListBoxStringNoUpdate("JQPalette", WORKER_INDENT + self._paletteText(iBuild, bUnit), WIDGET_BUILD, iBuild, iBuild, 1<<0)
				iRow += 1
				if iBuild == self.iBuild:
					iSelected = iRow
		screen.updateListBox("JQPalette")
		screen.setSelectedListBoxStringGFC("JQPalette", iSelected)

	def _fillWorkerList(self):
		# Refreshed when the queue or the turn changes (workers decide at the start of the turn).
		if self.iView != VIEW_WORKERS:
			return
		player = _player()
		expanded = list(self.workerExpanded.keys())
		expanded.sort()
		key = (player.getJobQueueRevision(), GC.getGame().getGameTurn(), self.iWorkerFilter, self.iWorkerSort, self.iWorkerGroup,
			self.iWorkerGroup2, tuple(expanded))
		if key == self.workersKey:
			return
		self.workersKey = key
		self.workerLines = {}
		self.workerHeaders = {}
		self.iWorkerRow = 0
		self._beginMarks("JQWorkers", key[:-1])	# without the open groups: folding keeps the marks
		screen = self.getScreen()
		screen.clearListBoxGFC("JQWorkers")
		# Same unit type on the same tile doing the same thing -> one line "4x Clones at ...". A click selects the
		# first unit of the line.
		lines = {}
		order = []
		domains = {}	# line key -> domain of its unit type
		for (iID, iUnitType, x, y, tx, ty, iBuild, iState, iAutomate, iGroup) in player.getJobWorkers(self.iWorkerFilter):
			if iState == 3:
				iBuild, tx, ty = -1, -1, -1
			elif iState in (4, 6):
				iBuild = -1
			elif iState == 0 or iBuild < 0:
				iState, iBuild, tx, ty = 0, -1, -1, -1
			key = (GC.getUnitInfo(iUnitType).getDescription(), x, y, iState, iBuild, tx, ty, iAutomate)
			if key in lines:
				lines[key].append((iID, iGroup, iAutomate))
			else:
				lines[key] = [(iID, iGroup, iAutomate)]
				order.append(key)
				domains[key] = GC.getUnitInfo(iUnitType).getDomainType()
		if self.iWorkerSort == WORKER_SORT_STATE:
			order.sort(lambda a, b: cmp((WORKER_STATE_RANK[a[3]], a[0], a[1], a[2]), (WORKER_STATE_RANK[b[3]], b[0], b[1], b[2])))
		elif self.iWorkerSort == WORKER_SORT_LOCATION:
			order.sort(lambda a, b: cmp((a[1], a[2], a[0]), (b[1], b[2], b[0])))
		else:
			order.sort()
		# Placeholder row 0 (data -1), selected: see _fillPaletteList - otherwise the first line cannot be clicked.
		# It is selected again after every fill, so a header row can always be clicked again (expand <-> collapse).
		screen.appendListBoxStringNoUpdate("JQWorkers", GREY % LIST_PLACEHOLDER_WORKERS, WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		# Header rows per group (sorted by its sort key), one level or two, the lines in the chosen sort under them.
		def groupFn(iGrouping):
			def groups(keys):
				bySize = None
				if iGrouping == WORKER_GROUP_REGION:
					bySize = lambda members: sum([len(lines[m]) for m in members])	# largest region (units) first
				return _groupBy(keys, lambda k: self._workerGroupOf(k, domains[k], iGrouping), bySize)
			return groups
		levels = [(g, groupFn(g)) for g in _levelsOf(self.iWorkerGroup, self.iWorkerGroup2, WORKER_GROUP_NONE)]
		self.iHeaderData = WORKER_HEADER_DATA

		def header(hKey, szLabel, members, bOpen, szIndent):
				entries = []
				counts = [0] * len(WORKER_STATES)
				for key in members:
					entries.extend(lines[key])
					counts[key[3]] += len(lines[key])
				iData = self.iHeaderData
				self.iHeaderData -= 1
				self.workerHeaders[iData] = (hKey, szLabel, entries, [(lines[m][0][0], lines[m]) for m in members])
				parts = []
				if counts[0] + counts[3] + counts[4] + counts[6] > 0:
					parts.append(GREY % (u"%d idle" % (counts[0] + counts[3] + counts[4] + counts[6])))
				if counts[5] + counts[7] > 0:
					parts.append(u"%d with a job, not started" % (counts[5] + counts[7]))
				if counts[1] > 0:
					parts.append(u"%d on the way" % counts[1])
				if counts[2] > 0:
					parts.append(u"%d building" % counts[2])
				szSign = u"[+]"
				if bOpen:
					szSign = u"[-]"
				szText = u"%s%s <font=2b>%s</font>: %d unit(s) - %s" % (szIndent, szSign, szLabel, len(entries), u", ".join(parts))
				screen.appendListBoxStringNoUpdate("JQWorkers", szText, WidgetTypes.WIDGET_GENERAL, iData, 0, 1<<0)
				self.iWorkerRow += 1

		self._emitGroups(order, levels, self.workerExpanded, header, lambda key, szIndent: self._appendWorkerLine(key, lines[key], szIndent))
		screen.updateListBox("JQWorkers")
		screen.setSelectedListBoxStringGFC("JQWorkers", 0)
		self._drawWorkerLinks()
		self._drawViewLink()

	def _workerGroupOf(self, key, iDomain, iGrouping):
		# (sort key, label) of the group a worker line belongs to under iGrouping.
		(szUnit, x, y, iState, iBuild, tx, ty, iAutomate) = key
		if iGrouping == WORKER_GROUP_STATE:
			if iState == 0 and iAutomate == AutomateTypes.AUTOMATE_JOBQUEUE:
				szLabel = WORKER_IDLE_NO_JOB
			elif iState in WORKER_STATE_GROUP_LABELS:
				szLabel = WORKER_STATE_GROUP_LABELS[iState]
			else:
				szLabel = WORKER_STATES[iState]
			return ((WORKER_STATE_RANK[iState], szLabel), szLabel)
		if iGrouping == WORKER_GROUP_DOMAIN:
			if iDomain >= 0:
				szLabel = GC.getDomainInfo(iDomain).getDescription()
			else:
				szLabel = u"no domain"
			return ((iDomain, szLabel), szLabel)
		if iGrouping == WORKER_GROUP_AUTOMATE:
			szLabel = AUTOMATE_NAMES.get(iAutomate, u"manual")
			return ((szLabel,), szLabel)
		if iGrouping == WORKER_GROUP_REGION:
			return self._regionOf(x, y)	# where the unit stands
		return ((szUnit,), szUnit)

	def _appendWorkerLine(self, key, entries, szIndent):
		(szUnit, x, y, iState, iBuild, tx, ty, iAutomate) = key
		screen = self.getScreen()
		ids = [e[0] for e in entries]
		self.workerLines[ids[0]] = entries
		szText = szUnit
		if len(ids) > 1:
			szText = u"%dx %s" % (len(ids), szUnit)
		if self.iWorkerFilter != WORKERS_QUEUE:
			szName = AUTOMATE_NAMES.get(iAutomate, u"manual")
			if iAutomate == AutomateTypes.AUTOMATE_JOBQUEUE:
				szText += u" [%s]" % szName
			else:
				szText += u" " + (ORANGE % (u"[%s]" % szName))
		szText += u" at (%d, %d): " % (x, y)
		if iState == 0:
			if iAutomate == AutomateTypes.AUTOMATE_JOBQUEUE:
				szText += GREY % WORKER_IDLE_NO_JOB
			else:
				szText += GREY % WORKER_STATES[0]
		elif iState == 3:
			szText += GREY % WORKER_STATES[3]
		elif iState == 4:
			szText += GREY % (u"%s (%d, %d)" % (WORKER_STATES[4], tx, ty))
		elif iState == 6:
			szText += GREY % WORKER_STATES[6]
		elif iState in (5, 7):
			szText += u"%s %s at (%d, %d)" % (WORKER_STATES[iState], GC.getBuildInfo(iBuild).getDescription(), tx, ty)
		elif iState == 1:
			szText += u"%s %s at (%d, %d)" % (WORKER_STATES[1], GC.getBuildInfo(iBuild).getDescription(), tx, ty)
		else:
			szText += u"%s %s" % (WORKER_STATES[2], GC.getBuildInfo(iBuild).getDescription())
		self.iWorkerRow += 1
		self._appendMarkable("JQWorkers", self.iWorkerRow, ids[0], entries, szIndent, szText, WidgetTypes.WIDGET_GENERAL, ids[0], 0)

	def _jobStatusText(self, iStatus, iWorkers, iResult, iTried, iRetry, x=-1, y=-1, iBuild=-1):
		if iStatus == STATUS_SPACING or iResult == RESULT_SPACING:
			# An error, not a wait - the game refuses the build next to its family (or will, once the other is done)
			return RED % (u"too close to %s (spacing rule)" % _spacingText(x, y, iBuild))
		if iStatus == STATUS_WAITING or iResult == RESULT_WAITING:
			return GREY % u"waits for the terrain or vegetation job on its tile"
		if iStatus == STATUS_BLOCKED:
			return RED % u"cannot be built now"
		if iStatus == STATUS_UNREACHABLE:
			return RED % u"no unit type can work this tile"
		if iStatus == STATUS_DONE:
			return GREY % u"done (removed next run)"
		if iResult == RESULT_NO_PATH:
			return ORANGE % (u"no worker reached it (%d tried)" % iTried)
		if iResult == RESULT_BACKOFF:
			return ORANGE % (u"unreachable so far - retried T%d" % iRetry)
		if iResult == RESULT_NO_WORKER:
			return ORANGE % u"no free worker can build it now"
		if iResult == RESULT_UNREACHABLE:
			return RED % u"no unit type can work this tile"
		if iWorkers > 0:
			return u"%d unit(s) on it" % iWorkers
		return GREY % u"waiting"

	def _jobRank(self, job):
		# "problems first": blocked, no path / backoff, no capable worker, waiting, worked
		(x, y, iBuild, iPrio, iTurn, iSlot, iStatus, iWorkers, iResult, iTried, iRetry) = job
		if iStatus in (STATUS_BLOCKED, STATUS_UNREACHABLE, STATUS_SPACING) or iResult == RESULT_SPACING:
			return 0
		if iResult in (RESULT_NO_PATH, RESULT_BACKOFF):
			return 1
		if iResult == RESULT_NO_WORKER:
			return 2
		if iWorkers == 0:
			return 3
		return 4

	def _fillJobLines(self, szList, jobs, groupings=(), dataKey=None):
		# Fills a job list box (Jobs and Debug view); line data = index into self.jobLines. Header rows carry
		# data -2, -3, ... (-1 is the placeholder row). groupings: outermost first, [] = flat.
		screen = self.getScreen()
		screen.clearListBoxGFC(szList)
		self.jobLines = []
		self.jobHeaders = {}
		self._beginMarks(szList, dataKey)
		screen.appendListBoxStringNoUpdate(szList, GREY % LIST_PLACEHOLDER_JOBS, WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		self.iJobRow = 0
		self.iJobSelectedRow = 0
		def groupFn(iGrouping):
			def groups(items):
				bySize = None
				if iGrouping == JOB_GROUP_REGION:
					bySize = len	# largest region first, "no region" last
				return _groupBy(items, lambda job: self._jobGroupOf(job, iGrouping), bySize)
			return groups
		levels = [(g, groupFn(g)) for g in groupings]
		self.iHeaderData = WORKER_HEADER_DATA

		def header(hKey, szLabel, members, bOpen, szIndent):
				counts = [0, 0, 0, 0, 0]
				for job in members:
					counts[self._jobRank(job)] += 1
				iData = self.iHeaderData
				self.iHeaderData -= 1
				self.jobHeaders[iData] = (hKey, szLabel, [(j[0], j[1], j[2], j[5]) for j in members])
				parts = []
				if counts[4] > 0:
					parts.append(u"%d worked" % counts[4])
				if counts[3] > 0:
					parts.append(GREY % (u"%d waiting" % counts[3]))
				if counts[0] + counts[1] + counts[2] > 0:
					parts.append(ORANGE % (u"%d with problems" % (counts[0] + counts[1] + counts[2])))
				szSign = u"[+]"
				if bOpen:
					szSign = u"[-]"
				szText = u"%s%s <font=2b>%s</font>: %d job(s) - %s" % (szIndent, szSign, szLabel, len(members), u", ".join(parts))
				screen.appendListBoxStringNoUpdate(szList, szText, WidgetTypes.WIDGET_GENERAL, iData, 0, 1<<0)
				self.iJobRow += 1

		self._emitGroups(jobs, levels, self.jobExpanded, header, lambda job, szIndent: self._appendJobLine(szList, job, szIndent))
		screen.updateListBox(szList)
		screen.setSelectedListBoxStringGFC(szList, self.iJobSelectedRow)

	def _appendJobLine(self, szList, job, szIndent):
		(x, y, iBuild, iPrio, iTurn, iSlot, iStatus, iWorkers, iResult, iTried, iRetry) = job
		szText = u"(%d, %d) %s p%d: %s" % (x, y, GC.getBuildInfo(iBuild).getDescription(), iPrio,
			self._jobStatusText(iStatus, iWorkers, iResult, iTried, iRetry, x, y, iBuild))
		iFinal = _player().getJobFinalBuild(x, y, iSlot)
		if iFinal >= 0:
			szText += GREY % (u" - chain to %s" % GC.getBuildInfo(iFinal).getDescription())
		szLost = _lostBonusText(x, y, iBuild)
		if szLost:
			szText += u" - " + szLost
		self.iJobRow += 1
		self._appendMarkable(szList, self.iJobRow, (x, y, iSlot), (x, y, iBuild, iSlot), szIndent, szText, WIDGET_BUILD,
			len(self.jobLines), iBuild)
		self.jobLines.append((x, y, iBuild, iSlot))
		if self.jobSel == (x, y, iBuild, iSlot):
			self.iJobSelectedRow = self.iJobRow

	def _rowBuild(self, szList, iData):
		# The build of a list row (iData1 of the row), -1 for headers and placeholders.
		if szList == "JQPalette":
			if iData < 0:
				return -1	# placeholder and group headers
			return iData
		if szList == "JQRecs":
			if 0 <= iData < len(self.recLines):
				return self.recLines[iData][2]
			return -1
		if szList == "JQJobs" and iData in self.jobHeaders:
			return -1
		if 0 <= iData < len(self.jobLines):
			return self.jobLines[iData][2]
		return -1

	def _regionOf(self, x, y):
		# (sort key, label) of the tile's region; the DLL computes regions once per map and turn, this caches the
		# per-tile answer for the same turn (thousands of rows per fill).
		key = (GC.getGame().getGameTurn(), CyMap().getType())
		if self.regionCacheKey != key:
			self.regionCacheKey = key
			self.regionCache = {}
		result = self.regionCache.get((x, y))
		if result is None:
			(iBody, szLabel) = _player().getJobRegion(x, y)
			if iBody < 0 or not szLabel:
				result = ((1, u""), REGION_NONE)
			else:
				result = ((0, szLabel), szLabel)
			self.regionCache[(x, y)] = result
		return result

	def _jobGroupOf(self, job, iGrouping):
		# (sort key, label) of the group a job belongs to under the chosen grouping.
		(x, y, iBuild, iPrio, iTurn, iSlot, iStatus, iWorkers, iResult, iTried, iRetry) = job
		if iGrouping == JOB_GROUP_REASON:
			order = list(FAILED_RESULTS)	# Python 2.4: tuples have no index()
			if iResult in order:
				return ((order.index(iResult),), FAILED_RESULT_NAMES[iResult])
			return ((len(order),), u"Other")
		if iGrouping == JOB_GROUP_STATUS:
			iRank = self._jobRank(job)
			return ((iRank,), JOB_RANK_NAMES[iRank])
		if iGrouping == JOB_GROUP_PRIORITY:
			return ((iPrio,), u"Priority %d" % iPrio)
		if iGrouping == JOB_GROUP_CATEGORY:
			return ((iSlot,), CATEGORIES[iSlot])
		if iGrouping == JOB_GROUP_REGION:
			return self._regionOf(x, y)
		if iGrouping == JOB_GROUP_CITY:
			# The city whose radius claims the tile (CvPlot::getWorkingCity); None outside every radius.
			city = CyMap().plot(x, y).getWorkingCity()
			if city is None:
				return ((1, u""), u"outside city radii")
			szName = city.getName()
			return ((0, szName), szName)
		szName = GC.getBuildInfo(iBuild).getDescription()
		return ((szName,), szName)

	def _jobMulti(self):
		# (jobs, label) the Jobs view's remove link works on when it is more than one job: the marked rows, else the
		# selected header's group; None for a single job.
		jobs = self.marks["JQJobs"].markedItems()
		if jobs:
			jobs.sort()
			return (jobs, u"%d marked" % len(jobs))
		if self.jobGroupSel is not None:
			return (self.jobGroupSel, self.jobGroupSelName)
		return None

	def _drawJobLinks(self):
		screen = self.getScreen()
		r = self.rowY
		multi = self._jobMulti()
		if multi is not None:
			if self.armedJobRemove:
				szRemove = YELLOW % (u"Click again: remove %d job(s)" % len(multi[0]))
			else:
				szRemove = LINK % (u"Remove the %d selected job(s)" % len(multi[0]))
			szSearch = GREY % u"(full search: select a single job)"
		else:
			szRemove = LINK % u"Remove selected job"
			szSearch = LINK % u"Full search for it (JobQueue.log)"
		yBelow = self._flowLinks([("JQJRemove", szRemove), ("JQJSearch", szSearch)], r[2] + 4, VIEW_JOBS)
		self._placeList("JQJobs", VIEW_JOBS, max(r[3], yBelow + 6))

	def _fillJobList(self):
		if self.iView != VIEW_JOBS:
			return
		player = _player()
		expanded = list(self.jobExpanded.keys())
		expanded.sort()
		key = (player.getJobQueueRevision(), GC.getGame().getGameTurn(), player.getJobDispatchSummary(), self.iJobCategory, self.iJobSort,
			self.iJobGroup, self.iJobGroup2, tuple(expanded))
		if key == self.jobsKey:
			return
		self.jobsKey = key
		dataKey = key[:-1]	# without the open groups: folding keeps the marks
		jobs = []
		for job in player.getJobList():
			if self.iJobCategory < 0 or job[5] == self.iJobCategory:
				jobs.append(job)
		if self.iJobSort == JOB_SORT_LOCATION:
			jobs.sort(lambda a, b: cmp((a[0], a[1], a[5]), (b[0], b[1], b[5])))
		elif self.iJobSort == JOB_SORT_AGE:
			jobs.sort(lambda a, b: cmp((a[4], a[3], a[0], a[1]), (b[4], b[3], b[0], b[1])))
		elif self.iJobSort == JOB_SORT_STATUS:
			jobs.sort(lambda a, b: cmp((self._jobRank(a), a[3], a[0], a[1]), (self._jobRank(b), b[3], b[0], b[1])))
		else:
			# The dispatcher's order - priority, then the tie-breakers from the options
			rank = {}
			order = player.getJobOrder()
			for i in range(len(order)):
				rank[order[i]] = i
			jobs.sort(lambda a, b: cmp(rank.get((a[0], a[1], a[5]), len(rank)), rank.get((b[0], b[1], b[5]), len(rank))))
		self._fillJobLines("JQJobs", jobs, _levelsOf(self.iJobGroup, self.iJobGroup2, JOB_GROUP_NONE), dataKey)
		self._drawJobLinks()
		self._drawViewLink()

	def _fillDebugList(self):
		if self.iView != VIEW_DEBUG:
			return
		player = _player()
		summary = player.getJobDispatchSummary()
		expanded = [k for k in self.jobExpanded.keys() if k[0] == JOB_GROUP_REASON]
		expanded.sort()
		key = (player.getJobQueueRevision(), GC.getGame().getGameTurn(), summary, self.iDebugGroup2, tuple(expanded))
		if key == self.debugKey:
			return
		self.debugKey = key
		self._drawDebugSummary()
		jobs = []
		for job in player.getJobList():
			if job[8] in FAILED_RESULTS:
				jobs.append(job)
		order = list(FAILED_RESULTS)	# Python 2.4: tuples have no index()
		jobs.sort(lambda a, b: cmp((order.index(a[8]), a[3], a[0], a[1]), (order.index(b[8]), b[3], b[0], b[1])))
		self._fillJobLines("JQDebug", jobs, _levelsOf(JOB_GROUP_REASON, self.iDebugGroup2, JOB_GROUP_NONE), key[:-1])	# without the open groups: folding keeps the marks
		if not self.marks["JQDebug"].marked:
			self.armedDebugSearch = False
		self._drawDebugLinks()
		self._drawViewLink()

	# --- multi-selection -----------------------------------------------------------------------------

	def _beginMarks(self, szList, dataKey):
		# At a list fill: new data (turn, queue, a setting) drops the marks; folding a group keeps them.
		m = self.marks[szList]
		if self.marksDataKey.get(szList) != dataKey:
			m.clear()
			self.marksDataKey[szList] = dataKey
		m.beginFill()

	def _markedText(self, szList, key, szIndent, szBody):
		if self.marks[szList].isMarked(key):
			return szIndent + (YELLOW % u"[x] ") + szBody
		return szIndent + szBody

	def _appendMarkable(self, szList, iRow, key, item, szIndent, szBody, eWidget, iData1, iData2):
		self.marks[szList].add(key, item, (iRow, eWidget, iData1, iData2, szIndent, szBody))
		self.getScreen().appendListBoxStringNoUpdate(szList, self._markedText(szList, key, szIndent, szBody), eWidget, iData1, iData2, 1<<0)

	def _redrawMarks(self, szList, keys):
		screen = self.getScreen()
		m = self.marks[szList]
		for key in keys:
			if key in m.pos:
				(iRow, eWidget, iData1, iData2, szIndent, szBody) = m.pos[key]
				screen.setListBoxStringGFC(szList, iRow, self._markedText(szList, key, szIndent, szBody), eWidget, iData1, iData2, 1<<0)

	def _isCtrlClick(self, inputClass):
		return _isCtrlDown() or inputClass.isCtrlKeyDown()

	def _clickMarks(self, szList, key, inputClass, selectedKey):
		bShift = _isShiftDown() or inputClass.isShiftKeyDown()
		self._redrawMarks(szList, self.marks[szList].click(key, self._isCtrlClick(inputClass), bShift, selectedKey))

	def _markGroup(self, szList, pairs):
		# Ctrl+click on a header: mark the whole group, or unmark it when all of it is marked.
		m = self.marks[szList]
		bAll = True
		for (key, item) in pairs:
			if not m.isMarked(key):
				bAll = False
		self._redrawMarks(szList, m.setMany(pairs, not bAll))

	def _clearMarks(self, szList):
		self._redrawMarks(szList, self.marks[szList].clear())

	# --- Recommendations view ---------------------------------------------------------------------------------

	def _recommendations(self):
		# DLL rows for the current settings; asked again only when the queue, the turn, the cities or a setting change.
		player = _player()
		key = (player.getJobQueueRevision(), GC.getGame().getGameTurn(), player.getNumCities(), self.iRecSource, self.iRecScope,
			REC_RANK_YIELD[self.iRecRank], self.iRecReplace, self.iRecTerraform)
		cached = self.recCache[0]
		if cached is None or key != cached[0]:
			if cached is not None and self._recPatchCovers(key, cached[0]):
				# Only the adds this list sent moved the queue on, and _patchRecs already took their rows out
				self.recCache = ((key, cached[1]), self.recCache[1])
			else:
				self.recPending = None
				# the last argument is a bit set: 1 replace queued, 2 terraforming too, 4 chains of them
				self.recCache = ((key, 0), player.getJobRecommendations(self.iRecSource, self.iRecScope, REC_RANK_YIELD[self.iRecRank],
					self.iRecReplace | (self.iRecTerraform and 2 or 0) | (self.iRecTerraform == 2 and 4 or 0)))
		return self.recCache[1]

	def _recPatchCovers(self, key, oldKey):
		"""True when the queue revision rose by no more than the adds sent from the list (each accepted add raises it
		by one) and nothing else in the key changed. Removals, painter edits, a new turn or setting still ask the DLL."""
		pending = self.recPending
		if pending is None or key[1:] != oldKey[1:] or time.clock() > pending[2]:
			return False
		return pending[0] < key[0] <= pending[0] + pending[1]

	def _patchRecs(self, rows, nSent):
		"""Take queued rows out of the cached DLL result instead of a full new scan (~1 s on a large empire).
		Gone: the queued tile and slot; for a terrain or vegetation row the tile's improvement row too (the DLL would judge
		it after that job); rows of the same improvement family too close to a new job (spacing rule).
		Left as they were until the next full scan: resource tiers ("+X" vs "copy") and guard warnings on other tiles."""
		cached = self.recCache[0]
		if cached is None or nSent <= 0:
			return
		player = _player()
		gone = {}
		placed = []	# (x, y, range, family) of the queued builds that keep a distance
		spacing = {}
		for row in rows:
			x, y = row[REC_X], row[REC_Y]
			gone[(x, y, row[REC_SLOT])] = True
			builds = [row[REC_BUILD]]
			if row[REC_SLOT] == 2:
				gone[(x, y, 0)] = True
				if self.iRecFollow and _recThen(row) >= 0:
					builds.append(_recThen(row))
			for iBuild in builds:
				if iBuild not in spacing:
					spacing[iBuild] = player.getJobSpacing(iBuild)
				(iRange, iFamily) = spacing[iBuild]
				if iRange > 0:
					placed.append((x, y, iRange, iFamily))
		kept = []
		for row in self.recCache[1]:
			if (row[REC_X], row[REC_Y], row[REC_SLOT]) in gone:
				continue
			iBuild = row[REC_BUILD]
			if placed:
				if iBuild not in spacing:
					spacing[iBuild] = player.getJobSpacing(iBuild)
				(iRange, iFamily) = spacing[iBuild]
				bClose = False
				if iRange > 0:
					for (px, py, iOtherRange, iOtherFamily) in placed:
						if iOtherFamily == iFamily and _stepDistance(row[REC_X], row[REC_Y], px, py) <= max(iRange, iOtherRange):
							bClose = True
							break
				if bClose:
					continue
			kept.append(row)
		now = time.clock()
		(iBase, iCount) = (cached[0][0], nSent)	# the revision the DLL rows were computed at, adds since
		if self.recPending is not None and now <= self.recPending[2]:
			(iBase, iCount) = (self.recPending[0], self.recPending[1] + nSent)
		self.recPending = (iBase, iCount, now + REC_PATCH_SECONDS)
		self.recCache = ((cached[0], cached[1] + 1), kept)

	def _shownRecs(self):
		"""The rows the list and the map show, best first: by the chosen rank; a yield rank only keeps rows that gain
		that yield (the AI source can recommend an improvement for its later upgrades or the city's needs)."""
		rows = list(self._recommendations())
		# A gained resource first (new before copy), then the rank.
		if REC_RANK_FOOD <= self.iRecRank <= REC_RANK_COMMERCE:
			i = REC_FOOD + self.iRecRank - REC_RANK_FOOD
			rows = [row for row in rows if row[i] > 0 or row[REC_TIER] != REC_TIER_NONE]
			rows.sort(key=lambda r: (-r[REC_TIER], -r[i], -(r[REC_FOOD] + r[REC_PROD] + r[REC_COMM]), r[REC_X], r[REC_Y], r[REC_SLOT]))
		elif self.iRecRank == REC_RANK_TOTAL:
			rows.sort(key=lambda r: (-r[REC_TIER], -(r[REC_FOOD] + r[REC_PROD] + r[REC_COMM]), -r[REC_VALUE], r[REC_X], r[REC_Y], r[REC_SLOT]))
		else:
			rows.sort(key=lambda r: (-r[REC_TIER], -r[REC_VALUE], r[REC_X], r[REC_Y], r[REC_SLOT]))
		return self._spacedRecs(rows)

	def _spacedRecs(self, rows):
		# Spacing rule: of rows too close to each other in one improvement family, the better ranked one stays,
		# so queueing them all never plans two the game would refuse. Rows next to built or queued ones the DLL left out.
		player = _player()
		spacing = {}	# build -> (range, family)
		kept = []
		for row in rows:
			iBuild = row[REC_BUILD]
			if iBuild not in spacing:
				spacing[iBuild] = player.getJobSpacing(iBuild)
			(iRange, iFamily) = spacing[iBuild]
			bFree = True
			if iRange > 0:
				for other in kept:
					(iOtherRange, iOtherFamily) = spacing[other[REC_BUILD]]
					if iOtherFamily == iFamily and iOtherRange > 0 and \
							_stepDistance(row[REC_X], row[REC_Y], other[REC_X], other[REC_Y]) <= max(iRange, iOtherRange):
						bFree = False
						break
			if bFree:
				kept.append(row)
		return kept

	def _recBonusText(self, row):
		# "+Iron" (a resource none of your cities has), "+Iron (copy)", plus a route still missing.
		if row[REC_TIER] == REC_TIER_NONE or row[REC_BONUS] < 0:
			return u""
		szName = GC.getBonusInfo(row[REC_BONUS]).getDescription()
		if row[REC_TIER] == REC_TIER_NEW:
			szText = YELLOW % (u"+%s" % szName)
		else:
			szText = u"+%s (copy)" % szName
		if row[REC_NEEDS_ROUTE]:
			szText += ORANGE % u", needs a route"
		return szText

	def _recYieldText(self, row):
		parts = []
		for iYield in range(YieldTypes.NUM_YIELD_TYPES):
			iChange = row[3 + iYield]
			if iChange:
				parts.append(u"%+d%c" % (iChange, GC.getYieldInfo(iYield).getChar()))
		if not parts:
			return GREY % u"no gain now"
		return u" ".join(parts)

	def _recCityName(self, iCityID):
		if iCityID < 0:
			return u"outside city radii"
		city = _player().getCity(iCityID)
		if city is None:	# C2C's CyPlayer.getCity returns None for an unknown ID; CyCity has no isNone()
			return u"?"
		return city.getName()

	def _fillRecList(self):
		if self.iView != VIEW_RECOMMEND:
			return
		expanded = list(self.recExpanded.keys())
		expanded.sort()
		self._recommendations()	# refreshes the cache key; the sort below only runs when something changed
		key = (self.recCache[0], self.iRecRank, self.iRecGroup, self.iRecGroup2, tuple(expanded))
		if key == self.recsKey:
			return
		self.recsKey = key
		rows = self._shownRecs()
		self.iRecShown = len(rows)
		self.recLines = []
		self.recHeaders = {}
		self.iRecListRow = 0
		self._beginMarks("JQRecs", self.recCache[0])	# a new DLL result (turn, queue, setting) drops the marks
		screen = self.getScreen()
		screen.clearListBoxGFC("JQRecs")
		# Placeholder row 0, selected after every fill (see _fillPaletteList).
		screen.appendListBoxStringNoUpdate("JQRecs", GREY % u"- click a tile to go there -", WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		cityNames = {}
		for row in rows:
			if row[7] not in cityNames:
				cityNames[row[7]] = self._recCityName(row[7])
		def groupFn(iGrouping):
			def groups(items):
				byLabel = {}
				order = []
				for row in items:
					szLabel = self._recGroupLabel(row, iGrouping, cityNames)
					if szLabel in byLabel:
						byLabel[szLabel].append(row)
					else:
						byLabel[szLabel] = [row]
						order.append(szLabel)	# groups in the order of their best row
				if iGrouping == REC_GROUP_REGION:
					order.sort(key=lambda l: (l == REGION_NONE, -len(byLabel[l])))	# largest region first; stable sort
				return [(l, l, byLabel[l]) for l in order]
			return groups
		levels = [(g, groupFn(g)) for g in _levelsOf(self.iRecGroup, self.iRecGroup2, REC_GROUP_NONE)]
		self.iHeaderData = REC_HEADER_DATA

		def header(hKey, szLabel, members, bOpen, szIndent):
				iData = self.iHeaderData
				self.iHeaderData -= 1
				self.recHeaders[iData] = (hKey, szLabel, members)
				totals = [0, 0, 0]
				for row in members:
					for j in range(3):
						totals[j] += row[3 + j]
				szSign = u"[+]"
				if bOpen:
					szSign = u"[-]"
				szText = u"%s%s <font=2b>%s</font>: %d tile(s), %s" % (szIndent, szSign, szLabel, len(members),
					self._recYieldText((0, 0, 0, totals[0], totals[1], totals[2])))
				screen.appendListBoxStringNoUpdate("JQRecs", szText, WidgetTypes.WIDGET_GENERAL, iData, 0, 1<<0)
				self.iRecListRow += 1

		self._emitGroups(rows, levels, self.recExpanded, header, lambda row, szIndent: self._appendRecLine(row, cityNames, szIndent))
		screen.updateListBox("JQRecs")
		screen.setSelectedListBoxStringGFC("JQRecs", 0)
		self._drawViewLink()

	def _recGroupLabel(self, row, iGrouping, cityNames):
		if iGrouping == REC_GROUP_BUILD:
			return GC.getBuildInfo(row[REC_BUILD]).getDescription()
		if iGrouping == REC_GROUP_REGION:
			return self._regionOf(row[REC_X], row[REC_Y])[1]
		if iGrouping == REC_GROUP_RESOURCE:
			if row[REC_TIER] == REC_TIER_NONE or row[REC_BONUS] < 0:
				return u"no resource gained"
			return GC.getBonusInfo(row[REC_BONUS]).getDescription()
		return cityNames[row[REC_CITY]]

	def _emitGroups(self, items, levels, expanded, emitHeader, emitItem, prefix=(), iDepth=0):
		"""Nested grouping. levels: [(grouping, groupFn)], outermost first; groupFn(items) -> [(sort key, label,
		members)] in display order. A header's key is prefix + (grouping, sort key) - the outer key for an outer group,
		as before, and the outer key + (grouping, sort key) for an inner one; it is open while in expanded.
		emitHeader(key, label, members, bOpen, indent); emitItem(item, indent)."""
		szIndent = WORKER_INDENT * iDepth
		if iDepth >= len(levels):
			for item in items:
				emitItem(item, szIndent)
			return
		(iGrouping, groupFn) = levels[iDepth]
		for (sortKey, szLabel, members) in groupFn(items):
			key = prefix + (iGrouping, sortKey)
			bOpen = key in expanded
			emitHeader(key, szLabel, members, bOpen, szIndent)
			if bOpen:
				self._emitGroups(members, levels, expanded, emitHeader, emitItem, key, iDepth + 1)

	def _appendRecLine(self, row, cityNames, szIndent):
		self.iRecListRow += 1	# row 0 is the placeholder
		self._appendMarkable("JQRecs", self.iRecListRow, self._recKey(row), row, szIndent, self._recLineText(row, cityNames),
			WIDGET_BUILD, len(self.recLines), row[REC_BUILD])
		self.recLines.append(row)

	def _recLineText(self, row, cityNames):
		(x, y, iBuild, iValue, iCity, bUpgrades) = (row[REC_X], row[REC_Y], row[REC_BUILD], row[REC_VALUE], row[REC_CITY], row[REC_UPGRADES])
		szText = u"(%d, %d) %s" % (x, y, GC.getBuildInfo(iBuild).getDescription())
		szText += _chainText(x, y, iBuild)
		iThen = _recThen(row)
		if iThen >= 0:
			szText += u", then %s" % GC.getBuildInfo(iThen).getDescription()	# The yields below are those of both
		iAfter = _recAfter(row)
		if iAfter >= 0:
			# Judged on the tile the queued job leaves; the yields below are what it adds to that
			szText += GREY % (u", after the queued %s" % GC.getBuildInfo(iAfter).getDescription())
		szText += u": "
		szBonus = self._recBonusText(row)
		if szBonus and not (row[REC_FOOD] or row[REC_PROD] or row[REC_COMM]):
			szText += szBonus	# a road that only connects: no "no gain now"
		elif szBonus:
			szText += szBonus + u" " + self._recYieldText(row)
		else:
			szText += self._recYieldText(row)
		(iGrowsInto, iGrowTurns) = _recGrows(row)
		if iGrowsInto >= 0:
			# The yields above are those of the grown form; the build itself places its base form.
			szText += YELLOW % (u", as %s once grown (~%d turns while worked)" % (GC.getImprovementInfo(iGrowsInto).getDescription(),
				iGrowTurns))
		elif bUpgrades:
			szText += GREY % u", grows"
		(iReplaces, iOldPriority) = _recReplaced(row)
		if iReplaces >= 0:
			szText += ORANGE % (u", instead of the queued %s (p%d)" % (GC.getBuildInfo(iReplaces).getDescription(), iOldPriority))
		if REC_GROUP_CITY not in (self.iRecGroup, self.iRecGroup2):
			szText += GREY % (u" - %s" % cityNames[iCity])
		if self.iRecSource == REC_SOURCE_AI and self.iRecRank != REC_RANK_TRANSPORT:	# route upgrades always come from the scan
			szText += GREY % (u" (AI value %d)" % iValue)
		return szText

	def _recKey(self, row):
		return (row[REC_X], row[REC_Y], row[REC_SLOT])

	def _recMulti(self):
		# (rows, label) the "Queue selected" link works on when it is more than one tile: the marked rows, else the
		# selected header's group; None for a single row.
		rows = self.marks["JQRecs"].markedItems()
		if rows:
			rows.sort(key=lambda r: (r[REC_X], r[REC_Y], r[REC_SLOT]))
			return (rows, u"%d marked" % len(rows))
		if self.recGroupSel is not None:
			return (self.recGroupSel, self.recGroupSelName)
		return None

	def _selectRecLine(self, iIndex):
		if iIndex < 0 or iIndex >= len(self.recLines):
			self.recSel = None
			return
		self.recSel = self.recLines[iIndex]
		x, y = self.recSel[0], self.recSel[1]
		_player().lookAtJobPlot(x, y)
		self._setTarget((x, y))

	def _queueRecs(self, rows):
		# One add message per tile at the painter's priority; the DLL leaves queued tiles out of the next query.
		# A replacement takes the slot of the queued job (addJob replaces it) and keeps that job's priority.
		# Returns the number of jobs sent: with "Improve too", a pair row sends two.
		n = 0
		for row in rows:
			(iReplaces, iOldPriority) = _recReplaced(row)
			iPriority = self.iRecPriority
			if iReplaces >= 0 and PRIO_HIGHEST <= iOldPriority <= PRIO_LOWEST:
				iPriority = iOldPriority
			CyMessageControl().sendJobAdd(row[0], row[1], row[2], iPriority)
			n += 1
			if self.iRecFollow and _recThen(row) >= 0:
				# The improvement waits in its slot until the terrain or vegetation job is done
				CyMessageControl().sendJobAdd(row[0], row[1], _recThen(row), iPriority)
				n += 1
		self._patchRecs(rows, n)
		self.listsDirtyAt = time.clock() + LIST_REFRESH_DELAY
		return n

	def _replaceNote(self, rows):
		n = len([row for row in rows if _recReplaced(row)[0] >= 0])
		if n == 0:
			return u""
		if n == 1:
			return u" 1 of them replaces a queued job and keeps its priority."
		return u" %d of them replace a queued job and keep their priority." % n

	def _onRecQueue(self, szWhich):
		multi = self._recMulti()
		if szWhich == "sel" and multi is None:
			self.armedRecQueue = None
			if self.recSel is None:
				self.message = u"Select a tile in the list first."
			else:
				self._queueRecs([self.recSel])
				(iReplaces, iOldPriority) = _recReplaced(self.recSel)
				if iReplaces >= 0:
					self.message = u"Queued (%d, %d) %s instead of %s, at its priority %d." % (self.recSel[0], self.recSel[1],
						GC.getBuildInfo(self.recSel[2]).getDescription(), GC.getBuildInfo(iReplaces).getDescription(), iOldPriority)
				else:
					self.message = u"Queued (%d, %d) %s at priority %d." % (self.recSel[0], self.recSel[1],
						GC.getBuildInfo(self.recSel[2]).getDescription(), self.iRecPriority)
				iThen = _recThen(self.recSel)
				if iThen >= 0 and self.iRecFollow:
					self.message += u" %s follows on the tile." % GC.getBuildInfo(iThen).getDescription()
				elif iThen >= 0:
					self.message += u" %s not queued (Improve too: off)." % GC.getBuildInfo(iThen).getDescription()
				self.recSel = None
			self._drawRecLinks()
			return
		if szWhich == "sel":
			(rows, szWhat) = multi
		else:
			rows = self._shownRecs()
			szWhat = u"all shown"
		if not rows:
			self.message = u"Nothing to queue."
			self.armedRecQueue = None
		elif self.armedRecQueue != szWhich:
			self.armedRecQueue = szWhich
			self.message = u"%d job(s) (%s) would be queued at priority %d - click the link again to confirm.%s" % (len(rows), szWhat,
				self.iRecPriority, self._replaceNote(rows))
		else:
			self.armedRecQueue = None
			self.message = u"Queued %d job(s) (%s) at priority %d.%s" % (self._queueRecs(rows), szWhat, self.iRecPriority, self._replaceNote(rows))
			self.recGroupSel = None
			self._clearMarks("JQRecs")
		self._drawRecLinks()

	def _selectJobLine(self, iIndex):
		if iIndex < 0 or iIndex >= len(self.jobLines):
			self.jobSel = None
			return
		self.jobSel = self.jobLines[iIndex]
		(x, y, iBuild, iSlot) = self.jobSel
		_player().lookAtJobPlot(x, y)	# not CyCamera().JustLookAtPlot: that raises a C++ exception under C2C viewports
		self._setTarget((x, y))		# magenta marker; in the painter the palette then shows this tile

	def _drawDebugLinks(self):
		screen = self.getScreen()
		n = len(self.marks["JQDebug"].marked)
		if n and self.armedDebugSearch:
			szText = YELLOW % (u"Click again: full search for %d jobs" % n)
		elif n:
			szText = LINK % (u"Full search: the %d selected jobs" % n)
		else:
			szText = LINK % u"Full search: selected job"
		screen.deleteWidget("JQDSearch")
		screen.setText("JQDSearch", "Background", u"<font=2>%s</font>" % szText, 1<<0, self.x0 + 16, self.rowY[3] + 4, 0,
			FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
		self._hideOutsideView("JQDSearch", VIEW_DEBUG)

	def _searchMarkedJobs(self):
		# Debug view: one full search per marked job, after a confirming click (each one runs path searches).
		jobs = self.marks["JQDebug"].markedItems()
		if not self.armedDebugSearch:
			self.armedDebugSearch = True
			self.message = u"%d full searches would run (path searches for every unit with the build) - click the link again to confirm." % len(jobs)
		else:
			self.armedDebugSearch = False
			counts = [0, 0, 0]	# jobs some unit can build there / reaches like the dispatcher / reaches at all
			for (x, y, iBuild, iSlot) in jobs:
				(iUnits, iCanBuild, iReach, iReachAny) = _player().debugJobSearch(x, y, iBuild)
				for (i, n) in ((0, iCanBuild), (1, iReach), (2, iReachAny)):
					if n > 0:
						counts[i] += 1
			self.message = (u"Full search for %d jobs: %d have a unit that can build there, %d are reached like the dispatcher "
				u"(no enemy territory), %d without restrictions. Details in JobQueue.log if the log option is on.") % (
				len(jobs), counts[0], counts[1], counts[2])
			self._clearMarks("JQDebug")
			self.listsDirtyAt = time.clock()	# a search ends the jobs' backoff
		self._drawDebugLinks()

	def _searchSelectedJob(self):
		if self.iView == VIEW_DEBUG and self.marks["JQDebug"].marked:
			self._searchMarkedJobs()
			return
		if self.iView == VIEW_JOBS and self._jobMulti() is not None:
			self.message = u"The full search works on one job: click a single job (without Ctrl/Shift)."
			return
		if self.jobSel is None:
			self.message = u"Select a job in the list first."
			return
		(x, y, iBuild, iSlot) = self.jobSel
		(iUnits, iCanBuild, iReach, iReachAny) = _player().debugJobSearch(x, y, iBuild)
		self.message = (u"Full search (%d, %d) %s: %d unit(s) have the build, %d can build it there, %d reach it like the "
			u"dispatcher (no enemy territory), %d without restrictions. Details in JobQueue.log if the log option is on.") % (
			x, y, GC.getBuildInfo(iBuild).getDescription(), iUnits, iCanBuild, iReach, iReachAny)
		self.listsDirtyAt = time.clock()	# a search ends the job's backoff

	def _removeSelectedJob(self):
		multi = self._jobMulti()
		if multi is not None:
			# Marked rows or a whole group, after a confirming second click.
			(jobs, szWhat) = multi
			if not self.armedJobRemove:
				self.armedJobRemove = True
				self.message = u"%d job(s) (%s) would be removed - click the link again to confirm." % (len(jobs), szWhat)
			else:
				for (x, y, iBuild, iSlot) in jobs:
					CyMessageControl().sendJobRemove(x, y, iSlot)
				self.message = u"Removed %d job(s) (%s)." % (len(jobs), szWhat)
				self.armedJobRemove = False
				self.jobGroupSel = None
				self._clearMarks("JQJobs")
				self.listsDirtyAt = time.clock() + LIST_REFRESH_DELAY
			self._drawJobLinks()
			return
		if self.jobSel is None:
			self.message = u"Select a job in the list first."
			return
		(x, y, iBuild, iSlot) = self.jobSel
		CyMessageControl().sendJobRemove(x, y, iSlot)
		self.message = u"Removed (%d, %d) %s." % (x, y, GC.getBuildInfo(iBuild).getDescription())
		self.jobSel = None
		self.listsDirtyAt = time.clock() + LIST_REFRESH_DELAY

	def _switchToQueue(self, entries):
		# entries: [(unitID, groupID, automateType)]; one message per group that is not on the queue yet.
		seen = {}
		for (iID, iGroup, iAutomate) in entries:
			if iAutomate == AutomateTypes.AUTOMATE_JOBQUEUE or iGroup in seen:
				continue
			seen[iGroup] = True
			CyMessageControl().sendJobAutomate(iID)
		self.listsDirtyAt = time.clock() + LIST_REFRESH_DELAY
		return len(seen)

	def _onSwitchSelected(self):
		lines = self.marks["JQWorkers"].markedItems()
		if lines:
			entries = []
			for line in lines:
				entries.extend(line)
			iGroups = self._switchToQueue(entries)
			self.message = u"%d group(s) of %d marked line(s) put on the job queue; they ask for a job right away." % (iGroups, len(lines))
			self._clearMarks("JQWorkers")
			self._drawWorkerLinks()
			return
		if self.workerSel is None:
			self.message = u"Select a line in the list first."
			return
		iGroups = self._switchToQueue(self.workerSel)
		self.message = u"%d group(s) put on the job queue; they ask for a job right away." % iGroups
		self.workerSel = None

	def _onSwitchAll(self):
		entries = []
		for line in self.workerLines.values():
			entries.extend(line)
		iCandidates = len([e for e in entries if e[2] != AutomateTypes.AUTOMATE_JOBQUEUE])
		if iCandidates == 0:
			self.message = u"Nothing to switch: every shown unit is on the job queue already."
			self.armedSwitchAll = False
		elif not self.armedSwitchAll:
			self.armedSwitchAll = True
			self.message = u"%d unit(s) would go on the job queue - click the link again to confirm." % iCandidates
		else:
			self.armedSwitchAll = False
			self.message = u"%d group(s) put on the job queue." % self._switchToQueue(entries)
		self._drawWorkerLinks()

	def _drawInfo(self):
		screen = self.getScreen()
		player = _player()
		lines = []
		if self.iView == VIEW_WORKERS:
			if self.iWorkerFilter == WORKERS_QUEUE:
				lines.append(u"Units on \"Work the Job Queue\". Click one to select it and centre the map on it.")
			elif self.iWorkerFilter == WORKERS_REGULAR:
				lines.append(u"Units on the game's worker automation (orange). Select a line, then put it on the job queue with the link above.")
			else:
				lines.append(u"Every unit that can work the job queue; orange = not on it yet.")
			if self.iWorkerGroup != WORKER_GROUP_NONE:
				lines.append(GREY % u"Click a group's header to open or close it; that also selects all of its units.")
			marked = self.marks["JQWorkers"].markedItems()
			if marked:
				lines.append(u"Selected: %d marked line(s), %d unit(s)" % (len(marked), sum([len(l) for l in marked])))
			elif self.workerSel is not None:
				lines.append(u"Selected: %s" % self.workerSelName)
			lines.append(GREY % MARKS_HINT)
			lines.append(GREY % u"To give a unit orders, close the painter first (Ctrl+J or Esc).")
			lines.append(u"%d job(s) on this map." % player.getNumJobs())
			if self.message:
				lines.append(YELLOW % self.message)
		elif self.iView == VIEW_JOBS:
			lines.append(u"%d job(s) on this map. Click one to go there (it becomes the picked tile)." % player.getNumJobs())
			if self.iJobGroup != JOB_GROUP_NONE:
				lines.append(GREY % u"Click a group's header to open or close it; that also selects all of its jobs.")
			multi = self._jobMulti()
			if multi is not None:
				lines.append(u"Selected: %s (%d job(s))" % (multi[1], len(multi[0])))
			lines.append(GREY % MARKS_HINT)
			lines.append(GREY % u"Worker counts and problems come from the dispatcher's last run.")
			if self.message:
				lines.append(YELLOW % self.message)
		elif self.iView == VIEW_DEBUG:
			lines.append(u"Jobs the dispatcher's last run could not assign. Click one to go there.")
			lines.append(GREY % u"The full search tries every unit that has the build - any automation, cargo too - with the dispatcher's path rules and without, and writes each result to JobQueue.log in the mod folder (BUG option 'Log to JobQueue.log').")
			if self.marks["JQDebug"].marked:
				lines.append(u"Selected: %d marked job(s)" % len(self.marks["JQDebug"].marked))
			lines.append(GREY % u"Ctrl+click a row: add or remove it; Shift+click: the rows from the last clicked one.")
			if self.regionLegend:
				lines.append(self.regionLegend)
			if self.message:
				lines.append(YELLOW % self.message)
		elif self.iView == VIEW_RECOMMEND:
			lines.append(u"%d recommended build(s) on this map. Click one to go there; the links queue at priority %d." % (
				self.iRecShown, self.iRecPriority))	# from the last list fill: this runs on every hovered tile
			# The drawer hides the game's plot tooltip: what is on the selected and the hovered tile, and what changes.
			if self.recSel is not None:
				(x, y, iBuild) = (self.recSel[REC_X], self.recSel[REC_Y], self.recSel[REC_BUILD])
				lines.append(u"Selected (%d, %d): %s" % (x, y, GC.getBuildInfo(iBuild).getDescription()))
				lines.append(u"  now: %s - %s" % (_groundText(x, y), _builtText(x, y)))
				lines.append(u"  changes: %s" % _changeText(x, y, iBuild))
			if self.hover is not None and (self.recSel is None or self.hover != (self.recSel[REC_X], self.recSel[REC_Y])):
				(x, y) = self.hover
				lines.append(u"Tile (%d, %d): %s - %s" % (x, y, _groundText(x, y), _builtText(x, y)))
			if self.iRecRank == REC_RANK_TRANSPORT:
				lines.append(GREY % u"Route upgrades: per tile that has a route, the best route you can build there (own scan, either source).")
			elif self.iRecSource == REC_SOURCE_AI:
				lines.append(GREY % u"City AI advice: what Automate Build would build - weighs each city's food/production/commerce needs and later upgrades. City radii only.")
			else:
				lines.append(GREY % u"Own scan: per tile and slot (improvement, route, vegetation/terrain) the build with the largest gain now in the ranked yield (total for 'value'). Routes only for a yield or to connect a resource.")
			if self.iRecRank != REC_RANK_TRANSPORT:
				lines.append(GREY % u"Resources first: +name = one none of your cities has, (copy) = another one; 'needs a route' = not on your trade network yet.")
			lines.append(GREY % u"Left out: slots with a job, builds already there, builds no unit can reach or nobody has, builds that cost a resource or break the improvement there.")
			multi = self._recMulti()
			if multi is not None:
				lines.append(u"Selected: %s (%d tile(s))" % (multi[1], len(multi[0])))
			lines.append(GREY % MARKS_HINT)
			if self.message:
				lines.append(YELLOW % self.message)
		else:
			if self.iBuild < 0:
				lines.append(YELLOW % u"Pick a build from the list.")
				if self.iRecMap:
					lines.append(GREY % u"Map: recommended tiles (Recommended view settings), stronger green = ranked higher.")
			else:
				lines.append(u"<font=3b>%s</font>, priority %d" % (GC.getBuildInfo(self.iBuild).getDescription(), self.iPriority))
				if self.iYieldView != YIELD_VIEW_OFF:
					lines.append(GREY % u"Map (near your cities): green = gain (stronger = more), red = loss, purple = loses a resource.")

			if self.target is not None and self.target != self.hover:
				lines.append(u"Picked tile (%d, %d): %s" % (self.target[0], self.target[1], _builtText(self.target[0], self.target[1])))
			if self.hover is not None:
				x, y = self.hover
				lines.append(u"Tile (%d, %d): %s" % (x, y, _builtText(x, y)))
				bAny = False
				for iSlot in range(len(CATEGORIES)):
					iJob = player.getJobBuild(x, y, iSlot)
					if iJob >= 0:
						lines.append(u"  job: %s (priority %d)" % (GC.getBuildInfo(iJob).getDescription(), self._jobPriority(x, y, iJob)))
						bAny = True
				if not bAny:
					lines.append(GREY % u"  no jobs")
				if self.iBuild >= 0:
					iStatus = player.getJobBuildStatus(x, y, self.iBuild)
					if iStatus == STATUS_OK:
						szYields = self._yieldText(x, y, self.iBuild)
						if not szYields:
							szYields = u"no yield change"
						szLost = _lostBonusText(x, y, self.iBuild)
						if szLost:
							szYields += u", " + szLost
						szLoss = _vicinityLossText(x, y, self.iBuild)
						if szLoss:
							szYields += u", " + szLoss
						lines.append(u"  selected build: possible, %s" % szYields)
					elif iStatus == STATUS_DONE:
						lines.append(GREY % u"  selected build: already there")
					elif iStatus == STATUS_UNREACHABLE:
						lines.append(GREY % u"  selected build: no unit type can ever work this tile")
					elif iStatus == STATUS_SPACING:
						lines.append(ORANGE % (u"  selected build: too close to %s (spacing rule)" % _spacingText(x, y, self.iBuild)))
					else:
						lines.append(GREY % u"  selected build: not possible here now")

			if self.message:
				lines.append(YELLOW % self.message)
			if self.iBuild >= 0 and self.iBuild in self.buildSlot:
				szWhat = u"the %s job" % CATEGORIES[self.buildSlot[self.iBuild]].lower()
			else:
				szWhat = u"all jobs"
			lines.append(GREY % (u"Right-click/drag: remove %s on a tile." % szWhat))
			lines.append(GREY % u"Ctrl+click a tile: pick it for the palette. Ctrl+right-click: clear the picked tile.")
		if self.iView != VIEW_PAINTER:
			lines.append(GREY % u"Ctrl+click a tile: the painter, with that tile picked.")
		if self.iView != VIEW_WORKERS:
			lines.append(GREY % u"Alt+click a build in the list: its Civilopedia page.")

		screen.deleteWidget("JQInfo")
		screen.addMultilineText("JQInfo", u"\n".join(lines), self.x0 + 12, self.y0 + self.h - self.infoH - 8, self.w - 24, self.infoH,
			WidgetTypes.WIDGET_GENERAL, -1, -1, 1<<0)

	def _jobPriority(self, x, y, iBuild):
		for (jx, jy, jBuild, iPrio, iTurn) in _player().getJobs():
			if jx == x and jy == y and jBuild == iBuild:
				return iPrio
		return PRIO_DEFAULT

	def _setTarget(self, xy):
		self.target = xy
		if xy is not None and self.iTool == TOOL_PICK:
			self.iTool = self.iToolBeforePick	# picking is a one-shot: go back to the tool used before
			self._drawToolDropdown()
		self._loadPalette()
		self._fillPaletteList()
		self._drawTargetLink()
		self.highlightKey = None
		self.previewKey = None
		self._drawPreview()
		self._drawInfo()

	# --- input ------------------------------------------------------------------------------------------------

	def handleInput(self, inputClass):
		iResult = self._handleInput(inputClass)
		if inputClass.getNotifyCode() in (NotifyCode.NOTIFY_CLICKED, NotifyCode.NOTIFY_LISTBOX_ITEM_SELECTED):
			self._saveViewPrefs()	# A dropdown or toggle may have changed
		return iResult

	def _handleInput(self, inputClass):
		if not self.bActive:
			return 0
		screen = self.getScreen()
		iCode = inputClass.getNotifyCode()
		szName = inputClass.getFunctionName()

		if szName in PEDIA_LISTS:
			# Alt+click opens the Civilopedia. The key is read from the keyboard (as the Civilopedia does): the
			# event's own flag is not reliable for list rows.
			if iCode == NotifyCode.NOTIFY_LISTBOX_ITEM_SELECTED and (_isAltDown() or inputClass.isAltKeyDown()):
				iBuild = self._rowBuild(szName, inputClass.getData1())
				if iBuild >= 0:
					# The painter is always shown on top: close it, or the Civilopedia opens behind it. Ctrl+J reopens it.
					self.hideScreen()
					_openPedia(iBuild)
					return 1

		if iCode == NotifyCode.NOTIFY_CLICKED:
			if szName == "JQClose":
				self.hideScreen()
				return 1
			if szName in VIEW_LINKS:
				self.iView = list(VIEW_LINKS).index(szName)
				self.message = u""
				self._showView()
				return 1
			if szName in ("JQWSwitchSel", "JQWSwitchAll"):
				if self.iWorkerFilter != WORKERS_QUEUE:
					if szName == "JQWSwitchSel":
						self._onSwitchSelected()
					else:
						self._onSwitchAll()
					self._drawInfo()
				return 1
			if szName == "JQWDispatch":
				# Every idle queue worker asks the dispatcher again, on every machine.
				CyMessageControl().sendJobDispatchIdle()
				self.message = u"Idle queue workers ask for a job now (JobQueue.log has the result if the log option is on)."
				self.listsDirtyAt = time.clock() + LIST_REFRESH_DELAY
				self._drawInfo()
				return 1
			if szName == "JQJRemove":
				self._removeSelectedJob()
				self._drawInfo()
				return 1
			if szName in ("JQJSearch", "JQDSearch"):
				self._searchSelectedJob()
				self._drawInfo()
				return 1
			if szName in ("JQRQueueSel", "JQRQueueAll"):
				if szName == "JQRQueueSel":
					self._onRecQueue("sel")
				else:
					self._onRecQueue("all")
				self._drawInfo()
				return 1
			if szName in ("JQExpandAll", "JQCollapseAll"):
				self._foldAll(szName == "JQExpandAll")
				return 1
			if szName == "JQRMap":
				self._setRecMap(1 - self.iRecMap)
				return 1
			if szName == "JQRFollow":
				# Only what the queue links send changes; the list stays
				self.iRecFollow = 1 - self.iRecFollow
				self.armedRecQueue = None
				self.message = u""
				if self.iRecFollow:
					self.message = u"Rows with \"then <improvement>\" queue both jobs; the improvement waits for the first."
				self._drawRecLinks()
				self._drawInfo()
				return 1
			if szName == "JQRTerraform":
				# A new DLL query, as for "Replace queued"
				self.iRecTerraform = (self.iRecTerraform + 1) % 3	# off -> on -> chains
				self.recSel = None
				self.recGroupSel = None
				self.marks["JQRecs"].clear()
				self.armedRecQueue = None
				self.message = u""
				if self.iRecTerraform == 1:
					self.message = u"Terraforming is recommended too (alone or before an improvement) - each one costs gold."
				elif self.iRecTerraform == 2:
					self.message = u"Terraform chains too: the best terrain a row of terraforms reaches; queueing one queues the chain."
				self._drawRecLinks()
				self._fillRecList()
				self._drawHighlight()
				self._drawInfo()
				return 1
			if szName == "JQRReplace":
				# A new DLL query; the list is filled anew like after a setting change
				self.iRecReplace = 1 - self.iRecReplace
				self.recSel = None
				self.recGroupSel = None
				self.marks["JQRecs"].clear()
				self.armedRecQueue = None
				self.message = u""
				if self.iRecReplace:
					self.message = u"Queued jobs: a build that beats one is listed as its replacement (orange)."
				self._drawRecLinks()
				self._fillRecList()
				self._drawHighlight()
				self._drawInfo()
				return 1
			if szName == "JQTarget":
				if self.target is not None:
					self._setTarget(None)
				else:
					self._selectTool(TOOL_PICK)
				return 1
			return 0

		if iCode == NotifyCode.NOTIFY_LISTBOX_ITEM_SELECTED:
			if szName == "JQWorkers":
				iData = inputClass.getData1()
				if iData in self.workerHeaders and self._isCtrlClick(inputClass):
					self._markGroup("JQWorkers", self.workerHeaders[iData][3])
					self._drawWorkerLinks()
					self._drawInfo()
					return 1
				if iData in self.workerHeaders:
					# A header toggles its group and selects all of its units.
					self._clearMarks("JQWorkers")
					self.workerSelKey = None
					(k, szLabel, entries, pairs) = self.workerHeaders[iData]	# k: the group's key
					if k in self.workerExpanded:
						del self.workerExpanded[k]
					else:
						self.workerExpanded[k] = True
					self.workerSel = entries
					self.workerSelName = u"%s (%d unit(s))" % (szLabel, len(entries))
					self.message = u""
					self._fillWorkerList()
					self._drawInfo()
					return 1
				if iData < 0 or iData not in self.workerLines:
					return 1	# placeholder row (selected again after every fill - keeps the selection)
				self._clickMarks("JQWorkers", iData, inputClass, self.workerSelKey)
				self._drawWorkerLinks()
				self.workerSelKey = iData
				self.workerSel = self.workerLines.get(iData)
				if self.workerSel is not None:
					self.workerSelName = u"%d unit(s) on one tile" % len(self.workerSel)
				self.message = u""
				if not _player().selectJobQueueWorker(inputClass.getData1()):
					self.message = u"That unit is gone."
					self.workersKey = None
					self._fillWorkerList()
				self._drawInfo()
				return 1
			if szName in ("JQJobs", "JQDebug"):
				iData = inputClass.getData1()
				self.message = u""
				if iData in self.jobHeaders and self._isCtrlClick(inputClass):
					self.jobGroupSel = None
					self.armedJobRemove = False
					self.armedDebugSearch = False
					self._markGroup(szName, [((j[0], j[1], j[3]), j) for j in self.jobHeaders[iData][2]])
					if szName == "JQJobs":
						self._drawJobLinks()
					else:
						self._drawDebugLinks()
					self._drawInfo()
					return 1
				if szName == "JQDebug" and iData in self.jobHeaders:
					# A Debug header folds its failure reason in or out.
					self._clearMarks("JQDebug")
					self.armedDebugSearch = False
					k = self.jobHeaders[iData][0]
					if k in self.jobExpanded:
						del self.jobExpanded[k]
					else:
						self.jobExpanded[k] = True
					self.jobSel = None
					self._fillDebugList()
					self._drawDebugLinks()
					self._drawInfo()
					return 1
				if szName == "JQJobs" and iData in self.jobHeaders:
					# A header toggles its group and selects all of its jobs.
					self._clearMarks("JQJobs")
					(k, szLabel, members) = self.jobHeaders[iData]	# k: the group's key
					if k in self.jobExpanded:
						del self.jobExpanded[k]
					else:
						self.jobExpanded[k] = True
					self.jobSel = None
					self.jobGroupSel = members
					self.jobGroupSelName = szLabel
					self.armedJobRemove = False
					self._drawJobLinks()
					self._fillJobList()
					self._drawInfo()
					return 1
				if iData < 0 or iData >= len(self.jobLines):
					return 1	# placeholder row (selected again after a header click - keeps the selection)
				self.jobGroupSel = None
				self.armedJobRemove = False
				self.armedDebugSearch = False
				selectedKey = None
				if self.jobSel is not None:
					selectedKey = (self.jobSel[0], self.jobSel[1], self.jobSel[3])
				line = self.jobLines[iData]
				self._clickMarks(szName, (line[0], line[1], line[3]), inputClass, selectedKey)
				if szName == "JQJobs":
					self._drawJobLinks()
				else:
					self._drawDebugLinks()
				self._selectJobLine(iData)
				self._drawInfo()
				return 1
			if szName == "JQRecs":
				iData = inputClass.getData1()
				self.message = u""
				self.armedRecQueue = None
				if iData in self.recHeaders and self._isCtrlClick(inputClass):
					# Ctrl+click on a header: mark its whole group, or unmark it when all of it is marked.
					self.recGroupSel = None
					self._markGroup("JQRecs", [(self._recKey(row), row) for row in self.recHeaders[iData][2]])
					self._drawRecLinks()
					self._drawInfo()
					return 1
				if iData in self.recHeaders:
					self._clearMarks("JQRecs")
					# A header toggles its group and selects all of its tiles.
					(k, szLabel, members) = self.recHeaders[iData]	# k: the group's key
					if k in self.recExpanded:
						del self.recExpanded[k]
					else:
						self.recExpanded[k] = True
					self.recSel = None
					self.recGroupSel = members
					self.recGroupSelName = szLabel
					self._drawRecLinks()
					self._fillRecList()
					self._drawInfo()
					return 1
				if iData < 0 or iData >= len(self.recLines):
					return 1	# placeholder row
				self.recGroupSel = None
				selectedKey = None
				if self.recSel is not None:
					selectedKey = self._recKey(self.recSel)
				self._clickMarks("JQRecs", self._recKey(self.recLines[iData]), inputClass, selectedKey)
				self._drawRecLinks()
				self._selectRecLine(iData)
				self._drawInfo()
				return 1
			if szName == "JQRPriority":
				self.iRecPriority = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if self.armedRecQueue is not None:
					self.armedRecQueue = None	# the armed confirmation named the old priority
					self._drawRecLinks()
				self.message = u""
				self._drawInfo()
				return 1
			if szName in ("JQRSource", "JQRScope", "JQRRank", "JQRGroup", "JQRThen"):
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if szName == "JQRSource":
					self.iRecSource = iValue
				elif szName == "JQRScope":
					self.iRecScope = iValue
				elif szName == "JQRRank":
					self.iRecRank = iValue
				elif szName == "JQRThen":
					self.iRecGroup2 = iValue
				else:
					self.iRecGroup = iValue
				self.recSel = None
				self.recGroupSel = None
				self.marks["JQRecs"].clear()	# the list is filled anew below
				self.armedRecQueue = None
				self.message = u""
				self._drawRecLinks()
				self._fillRecList()
				self._drawHighlight()
				self._drawInfo()
				return 1
			if szName == "JQRecMap":
				self._setRecMap(screen.getPullDownData(szName, screen.getSelectedPullDownID(szName)))
				return 1
			if szName == "JQDThen":
				self.iDebugGroup2 = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				self.armedDebugSearch = False
				self.message = u""
				self._fillDebugList()	# a new grouping drops the marks (their key changes)
				self._drawDebugLinks()
				self._drawInfo()
				return 1
			if szName == "JQDRegion":
				self.iRegionType = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				self._drawRegions()
				self._drawInfo()
				return 1
			if szName in ("JQWShow", "JQWSort", "JQWGroup", "JQWThen"):
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if szName == "JQWShow":
					self.iWorkerFilter = iValue
				elif szName == "JQWSort":
					self.iWorkerSort = iValue
				elif szName == "JQWThen":
					self.iWorkerGroup2 = iValue
				else:
					self.iWorkerGroup = iValue
				if szName != "JQWSort":
					self.workerSel = None
				self.armedSwitchAll = False
				self.message = u""
				self._drawWorkerLinks()
				self._fillWorkerList()
				self._drawInfo()
				return 1
			if szName in ("JQJCat", "JQJSort", "JQJGroup", "JQJThen"):
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if szName == "JQJCat":
					self.iJobCategory = iValue
				elif szName == "JQJSort":
					self.iJobSort = iValue
				elif szName == "JQJThen":
					self.iJobGroup2 = iValue
				else:
					self.iJobGroup = iValue
				if szName != "JQJSort" and self.jobGroupSel is not None:
					self.jobGroupSel = None
					self.armedJobRemove = False
					self._drawJobLinks()
				self._fillJobList()
				self._drawInfo()
				return 1
			if szName == "JQPalette" and inputClass.getData1() <= PALETTE_HEADER_DATA:
				# A group header: fold it in or out; the selected build stays selected.
				iSlot = PALETTE_HEADER_DATA - inputClass.getData1()
				if iSlot in self.paletteCollapsed:
					del self.paletteCollapsed[iSlot]
				else:
					self.paletteCollapsed[iSlot] = True
				self._fillPaletteList()
				return 1
			if szName == "JQPSort":
				self.iPaletteSort = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				self._loadPalette()
				self._fillPaletteList()
			elif szName == "JQPriority":
				self.iPriority = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
			elif szName == "JQTool":
				self._selectTool(screen.getPullDownData(szName, screen.getSelectedPullDownID(szName)), False)
			elif szName == "JQHighlight":
				self.iHighlight = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
			elif szName == "JQYieldView":
				self.iYieldView = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if self.iPaletteSort == PALETTE_SORT_VIEW_YIELD:
					self._loadPalette()
					self._fillPaletteList()
			elif szName == "JQRadius":
				self.iCityRadius = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				self._drawCityRadii()
			elif szName == "JQPalette":
				self.iBuild = inputClass.getData1()
			else:
				return 0
			self.armedFill = None
			self.message = u""
			self.previewKey = None
			self._drawPreview()
			self._drawHighlight()
			self._drawInfo()
			return 1
		return 0

	def _setRecMap(self, iOn):
		# The painter's dropdown and the Recommendations view's link switch the same overlay.
		self.iRecMap = iOn
		self._drawRecMapDropdown()
		self._drawRecLinks()
		self._drawHighlight()
		self._drawInfo()

	def _selectTool(self, iTool, bRedrawDropdown=True):
		if iTool == TOOL_PICK and self.iTool != TOOL_PICK:
			self.iToolBeforePick = self.iTool
		self.iTool = iTool
		if iTool == TOOL_PICK:
			self.message = u"Click a tile: the palette then lists only the builds possible there."
		if bRedrawDropdown:
			self._drawToolDropdown()
			self.previewKey = None
			self._drawPreview()
			self._drawInfo()

	def onMouseOverPlot(self):
		# Called by CvScreensInterface.mouseOverPlot; update() polls as well, so this is only a fast path.
		self._pollHover()

	def update(self, fDelta):
		if not self.bActive:
			return
		if not JobQueueOverlay.isFeatureOn():
			self.hideScreen()	# the game option went off while the painter was open
			return
		fStart = time.clock()
		self._update()
		JobQueueOverlay.addPerf(JobQueueOverlay.PERF_PY_SCREEN, fStart)

	def _update(self):
		bOverMap = isMouseOverGameSurface()
		self._pollHover()
		stamp = JobQueueOverlay.viewportStamp()
		if stamp != self.viewStamp:
			# The viewport moved: the highlight, regions and radii follow through their keys; redraw the rest.
			self.viewStamp = stamp
			self._drawTarget()
			self.previewKey = None
			self._drawPreview()

		bLeft = CyInterface().isLeftMouseDown()
		bRight = CyInterface().isRightMouseDown()
		if self.iView != VIEW_PAINTER:
			if bLeft and not self.bLeftDown and bOverMap and self.hover is not None and _isCtrlDown():
				# Ctrl+click on the map opens the painter on any tab, with that tile picked
				self.iView = VIEW_PAINTER
				self._showView()
				self._saveViewPrefs()
			else:
				bOverMap = False	# the map only paints and erases in the painter view
		# Ctrl+click on the map picks the tile for the palette (like the pick tool, without changing the tool);
		# Ctrl+right-click clears the picked tile. Neither paints, erases or starts a drag.
		bCtrl = (bLeft and not self.bLeftDown or bRight and not self.bRightDown) and bOverMap and _isCtrlDown()
		if bLeft and not self.bLeftDown and bOverMap:
			if bCtrl:
				self._pickAt(self.hover)
			else:
				self._onLeftPress()
		elif not bLeft and self.bLeftDown:
			self._onLeftRelease()
		if bRight and not self.bRightDown and bOverMap:
			if bCtrl:
				self._clearPick()
			else:
				self.bRightDrag = True
				self.lastTouched = None
				self._removeSlotAt(self.hover)
		elif not bRight:
			self.bRightDrag = False
		self.bLeftDown = bLeft
		self.bRightDown = bRight

		if not self.bLeftDrag and not self.bRightDrag:
			# Cheap key compares; the real work only happens when the queue, the turn or the selection changed.
			if self.listsDirtyAt is not None and time.clock() >= self.listsDirtyAt:
				self.listsDirtyAt = None
				self.workersKey = None
				self.jobsKey = None
				self.debugKey = None
				self.recsKey = None
				self._drawViewLink()
			self._drawHighlight()
			self._drawCityRadii()
			self._fillWorkerList()
			self._fillJobList()
			self._fillDebugList()
			self._fillRecList()
			self._drawRegions()
		self._setInterfaceMode()

	def _pollHover(self):
		if not isMouseOverGameSurface():
			# Over the panel: the map keeps the last tile; the palette lists all builds unless a tile is picked
			if not self.bOverPanel:
				self.bOverPanel = True
				if not self.bLeftDrag and not self.bRightDrag and self.target is None:
					self._loadPalette()
					self._fillPaletteList()
					self._drawInfo()
			return
		plot = CyInterface().getMouseOverPlot()
		if plot is None or plot.getX() < 0:
			return
		xy = (plot.getX(), plot.getY())
		bBack = self.bOverPanel
		self.bOverPanel = False
		if xy == self.hover and not bBack:
			return
		self.hover = xy
		if self.bLeftDrag:
			if self.iTool == TOOL_PAINT:
				self._paintAt(xy)
			elif self.iTool == TOOL_ERASE:
				self._eraseAt(xy)
		if self.bRightDrag:
			self._removeSlotAt(xy)
		self._drawPreview()
		if not self.bLeftDrag and not self.bRightDrag and self.target is None:
			if self.paletteTile != self.hover:
				self._loadPalette()	# Only the builds possible on this tile
			self._fillPaletteList()	# yields follow the mouse unless a target tile is picked
		self._drawInfo()

	def _onLeftPress(self):
		self.bLeftDrag = True
		self.lastTouched = None
		self.message = u""
		if self.hover is None:
			return
		if self.iBuild < 0 and self.iTool != TOOL_ERASE:
			# Nothing to paint with: a click picks the tile for the palette filter.
			self.bLeftDrag = False
			self._setTarget(self.hover)
			self._drawInfo()
			return
		if self.iTool == TOOL_PAINT:
			self._paintAt(self.hover)
		elif self.iTool == TOOL_ERASE:
			self._eraseAt(self.hover)
		elif self.iTool == TOOL_RECT:
			self.rectStart = self.hover
			self._drawPreview()
		elif self.iTool in FILL_MODES:
			self._fill()
		elif self.iTool in STAMP_RADIUS:
			self._applyStamp()
		elif self.iTool == TOOL_PICK:
			self.bLeftDrag = False
			self._setTarget(self.hover)
		self._drawInfo()

	def _pickAt(self, xy):
		# Ctrl+click.
		self.bLeftDrag = False
		if xy is None:
			return
		self.message = u"Picked (%d, %d) - the palette lists the builds possible there. Ctrl+right-click clears it." % xy
		self._setTarget(xy)

	def _clearPick(self):
		# Ctrl+right-click.
		self.bRightDrag = False
		if self.target is None:
			self.message = u"No tile picked."
			self._drawInfo()
			return
		self.message = u"Picked tile cleared - the palette follows the mouse again."
		self._setTarget(None)

	def _onLeftRelease(self):
		if self.iTool == TOOL_RECT and self.rectStart is not None and self.bLeftDrag:
			self._applyRect()
		self.bLeftDrag = False
		self.rectStart = None
		self.previewKey = None
		self._drawPreview()
		self._drawInfo()

	# --- actions (all go out as net messages) -----------------------------------------------------------------

	def _paintAt(self, xy):
		if xy is None or self.iBuild < 0 or xy == self.lastTouched:
			return
		self.lastTouched = xy
		x, y = xy
		if _player().getJobBuildStatus(x, y, self.iBuild) == STATUS_OK and not self._isQueuedAsIs(x, y):
			CyMessageControl().sendJobAdd(x, y, self.iBuild, self.iPriority)

	def _eraseAt(self, xy):
		if xy is None or xy == self.lastTouched:
			return
		self.lastTouched = xy
		x, y = xy
		player = _player()
		for iSlot in range(len(CATEGORIES)):
			if player.getJobBuild(x, y, iSlot) >= 0:
				CyMessageControl().sendJobRemove(x, y, ALL_SLOTS)
				return

	def _removeSlotAt(self, xy):
		if xy is None or xy == self.lastTouched:
			return
		self.lastTouched = xy
		x, y = xy
		# The selected build's slot; without a build, every slot (the erase tool's rule).
		if self.iBuild < 0 or self.iBuild not in self.buildSlot:
			self.lastTouched = None
			self._eraseAt(xy)
			return
		iSlot = self.buildSlot[self.iBuild]
		if _player().getJobBuild(x, y, iSlot) >= 0:
			CyMessageControl().sendJobRemove(x, y, iSlot)

	def _rectPlots(self):
		if self.rectStart is None or self.hover is None or self.iBuild < 0:
			return []
		(x1, y1), (x2, y2) = self.rectStart, self.hover
		MAP = GC.getMap()
		xs = _axisRange(x1, x2, MAP.getGridWidth(), MAP.isWrapX())
		ys = _axisRange(y1, y2, MAP.getGridHeight(), MAP.isWrapY())
		player = _player()
		plots = []
		for x in xs:
			for y in ys:
				if len(plots) >= RECT_MAX_PLOTS:
					return plots
				if player.getJobBuildStatus(x, y, self.iBuild) == STATUS_OK and not self._isQueuedAsIs(x, y):
					plots.append((x, y))
		return _spaceOut(plots, self.iBuild)

	def _stampPlots(self):
		if self.hover is None or self.iBuild < 0 or self.iTool not in STAMP_RADIUS:
			return []
		player = _player()
		plots = []
		for (x, y) in _cityShape(self.hover[0], self.hover[1], STAMP_RADIUS[self.iTool]):
			if player.getJobBuildStatus(x, y, self.iBuild) == STATUS_OK and not self._isQueuedAsIs(x, y):
				plots.append((x, y))
		return _spaceOut(plots, self.iBuild)

	def _applyStamp(self):
		# Like the rectangle: every possible tile in the shape gets the job (an existing job in the slot is replaced).
		plots = self._stampPlots()
		for (x, y) in plots:
			CyMessageControl().sendJobAdd(x, y, self.iBuild, self.iPriority)
		self.message = u"Stamp: %d job(s) sent." % len(plots)

	def _applyRect(self):
		plots = self._rectPlots()
		for (x, y) in plots:
			CyMessageControl().sendJobAdd(x, y, self.iBuild, self.iPriority)
		self.message = u"Rectangle: %d job(s) sent." % len(plots)

	def _fillKey(self):
		if self.iBuild < 0 or self.hover is None or self.iTool not in FILL_MODES:
			return None
		player = _player()
		key = (self.iTool, self.iBuild, player.getJobQueueRevision(), GC.getGame().getGameTurn(), self.iPriority)
		if self.iTool == TOOL_FILL_CONNECTED:
			key += (self.hover,)
		elif self.iTool == TOOL_FILL_CITY:
			key += (self.iCityRadius, self.hover)
		return key

	def _fillMode(self):
		# The city fill carries the radius of the "City radius" dropdown (0 = the city's current radius).
		iMode = FILL_MODES[self.iTool]
		if self.iTool == TOOL_FILL_CITY:
			iMode |= self.iCityRadius << 4
		return iMode

	def _isQueuedAsIs(self, x, y):
		# The tile holds the selected build at the selected priority already - nothing to send.
		player = _player()
		iSlot = player.getJobSlot(self.iBuild)
		return player.getJobBuild(x, y, iSlot) == self.iBuild and player.getJobPriority(x, y, iSlot) == self.iPriority

	def _fillPlots(self):
		key = self._fillKey()
		if key is None:
			return key, []
		if self.fillCache is not None:
			cachedKey, plots = self.fillCache
			# A connected region is the same from every tile in it: reuse it while the mouse stays inside.
			if cachedKey == key or (self.iTool == TOOL_FILL_CONNECTED and cachedKey[:-1] == key[:-1] and self.hover in plots):
				return cachedKey, plots
		x, y = self.hover
		# With the priority, the preview also takes this build queued at another priority (it gets re-prioritised).
		plots = _player().getJobFillPlots(self._fillMode() | (self.iPriority << 8), x, y, self.iBuild)
		self.fillCache = (key, plots)
		return key, plots

	def _fill(self):
		key, plots = self._fillPlots()
		if not plots:
			if self.iTool == TOOL_FILL_CITY:
				self.message = u"City fill: click a tile in one of your cities' radius (none of its tiles takes this build otherwise)."
			else:
				self.message = u"Fill: no tile here takes this build."
			return
		if len(plots) > JobQueueOpt.getFillConfirm() and self.armedFill != key:
			self.armedFill = key
			self.message = u"Fill would queue %d tile(s) - click again to confirm." % len(plots)
			return
		x, y = self.hover
		CyMessageControl().sendJobFill(self._fillMode(), x, y, self.iBuild, self.iPriority)
		self.armedFill = None
		self.message = u"Fill sent: %d tile(s)." % len(plots)

	# --- map drawing ------------------------------------------------------------------------------------------

	def _drawHighlight(self):
		# Every tile where the selected build could be queued now (and its slot is free); painted tiles drop out
		# because the overlay shows them already. Same DLL scan as the fills, drawn once per key.
		# Without a build, the recommended tiles take the yield view's layer (painter and Recommendations view).
		bBuild = self.iView == VIEW_PAINTER and self.iBuild >= 0
		if bBuild and (self.iHighlight != HIGHLIGHT_OFF or self.iYieldView != YIELD_VIEW_OFF):
			key = (self.iHighlight, self.iYieldView, self.iBuild, _player().getJobQueueRevision(), GC.getGame().getGameTurn(),
				_player().getNumCities(), self.viewStamp)
		elif self.iRecMap and not bBuild and self.iView in (VIEW_PAINTER, VIEW_RECOMMEND):
			self._recommendations()
			key = ("rec", self.recCache[0], self.iRecRank, self.viewStamp)
		else:
			key = None
		if key == self.highlightKey:
			return
		self.highlightKey = key
		engine = JobQueueOverlay.ViewportEngine()
		engine.clearAreaBorderPlots(HIGHLIGHT_LAYER)
		engine.clearColoredPlots(YIELD_VIEW_LAYER)
		if key is None:
			return
		if key[0] == "rec":
			self._drawRecOverlay(engine)
			return
		iMode = HIGHLIGHT_FILL_MODES.get(self.iHighlight, HIGHLIGHT_FILL_MODES[HIGHLIGHT_BORDERS]) | FILL_NO_SPACING
		plots = _player().getJobFillPlots(iMode, 0, 0, self.iBuild)
		if self.iHighlight != HIGHLIGHT_OFF:
			for (x, y) in plots:
				engine.fillAreaBorderPlotAlt(x, y, HIGHLIGHT_LAYER, HIGHLIGHT_COLOR, HIGHLIGHT_ALPHA)
		if self.iYieldView != YIELD_VIEW_OFF:
			self._drawYieldView(engine, plots)

	def _regionUnitTypes(self):
		# (name, unit type) of every type the player has units of that can work the queue, by name.
		types = {}
		for w in _player().getJobWorkers(2):
			types[w[1]] = True
		result = [(GC.getUnitInfo(iType).getDescription(), iType) for iType in types.keys()]
		result.sort()
		return result

	def _drawRegions(self):
		# One colour per reach region of the chosen type (largest faint green), Debug view only; redrawn per turn.
		if self.iView != VIEW_DEBUG or self.iRegionType < 0:
			key = None
		else:
			key = (self.iRegionType, GC.getGame().getGameTurn(), self.viewStamp)
		if key == self.regionKey:
			return
		bWasShown = self.regionKey is not None
		self.regionKey = key
		engine = JobQueueOverlay.ViewportEngine()
		if key is None:
			if bWasShown:
				engine.clearColoredPlots(YIELD_VIEW_LAYER)
				self.highlightKey = None	# the painter's yield view shares the layer
			self.regionLegend = u""
			return
		engine.clearColoredPlots(YIELD_VIEW_LAYER)
		self.highlightKey = None
		plots = _player().getJobRegions(self.iRegionType)
		sizes = {}
		for (x, y, iRegion) in plots:
			sizes[iRegion] = sizes.get(iRegion, 0) + 1
		order = [(-n, r) for (r, n) in sizes.items()]
		order.sort()
		colour = {}
		parts = []
		for i in range(len(order)):
			iRegion = order[i][1]
			colour[iRegion] = i % len(REGION_COLORS)
			if i < 8:
				parts.append(u"%s %d" % (REGION_COLOR_NAMES[colour[iRegion]], -order[i][0]))
		for (x, y, iRegion) in plots:
			c = colour[iRegion]
			if c == 0 and iRegion == order[0][1]:
				fAlpha = REGION_ALPHA_LARGEST
			else:
				fAlpha = REGION_ALPHA
			engine.addColoredPlotAlt(x, y, YIELD_VIEW_STYLE, YIELD_VIEW_LAYER, REGION_COLORS[c], fAlpha)
		szMore = u""
		if len(order) > 8:
			szMore = u", ..."
		self.regionLegend = u"Regions of %s: %d (plots: %s%s). Largest faint green; colours repeat after %d." % (
			GC.getUnitInfo(self.iRegionType).getDescription(), len(order), u", ".join(parts), szMore, len(REGION_COLORS))

	def _drawRecOverlay(self, engine):
		# One green box per recommended tile; the best quarter (by the chosen rank) strongest.
		rows = self._shownRecs()
		n = len(rows)
		drawn = {}
		for i in range(n):
			xy = (rows[i][0], rows[i][1])
			if xy in drawn:
				continue	# a tile with rows in several slots: its best row decides
			drawn[xy] = True
			fAlpha = REC_MAP_ALPHA[min(i * len(REC_MAP_ALPHA) // n, len(REC_MAP_ALPHA) - 1)]
			engine.addColoredPlotAlt(xy[0], xy[1], YIELD_VIEW_STYLE, YIELD_VIEW_LAYER, REC_MAP_COLOR, fAlpha)
		self._drawViewLink()	# the tab shows the count once it is known

	def _drawYieldView(self, engine, plots):
		# Green box, stronger with more gain of the chosen yield (total = all yields summed); red = a loss.
		# Purple where the build would lose a resource - an outline drowned in the overlay's route borders. Only
		# near your cities.
		player = _player()
		if self.iYieldView == YIELD_VIEW_TOTAL:
			yields = range(YieldTypes.NUM_YIELD_TYPES)
		else:
			yields = [self.iYieldView - YIELD_VIEW_FOOD]	# food 0, production 1, commerce 2
		nearCities = {}
		for city in player.cities():
			for xy in _cityShape(city.getX(), city.getY(), YIELD_VIEW_CITY_RADIUS):
				nearCities[xy] = True
		for (x, y) in plots:
			if (x, y) not in nearCities:
				continue
			if _lostBonus(x, y, self.iBuild) >= 0:
				engine.addColoredPlotAlt(x, y, YIELD_VIEW_STYLE, YIELD_VIEW_LAYER, RESOURCE_LOSS_COLOR, RESOURCE_LOSS_ALPHA)
				continue
			iGain = 0
			for iYield in yields:
				iGain += player.getJobBuildYieldChange(x, y, self.iBuild, iYield)
			if iGain > 0:
				engine.addColoredPlotAlt(x, y, YIELD_VIEW_STYLE, YIELD_VIEW_LAYER, YIELD_GAIN_COLOR,
					YIELD_GAIN_ALPHA[min(iGain, len(YIELD_GAIN_ALPHA) - 1)])
			elif iGain < 0:
				engine.addColoredPlotAlt(x, y, YIELD_VIEW_STYLE, YIELD_VIEW_LAYER, YIELD_LOSS_COLOR, 0.5)

	def _drawPreview(self):
		engine = JobQueueOverlay.ViewportEngine()
		if self.iView != VIEW_PAINTER or self.hover is None or (self.iBuild < 0 and self.iTool != TOOL_PICK):
			if self.previewKey is not None:
				engine.clearAreaBorderPlots(PREVIEW_LAYER)
				self.previewKey = None
			return

		if self.iTool in FILL_MODES:
			key, plots = self._fillPlots()
			if self.previewKey == ("fill", key, self.viewStamp):
				return	# whole-map fills do not change with the mouse: draw them once (per viewport)
			self.previewKey = ("fill", key, self.viewStamp)
			engine.clearAreaBorderPlots(PREVIEW_LAYER)
			if plots:
				for (x, y) in plots:
					engine.fillAreaBorderPlotAlt(x, y, PREVIEW_LAYER, PREVIEW_OK, 0.9)
			else:
				x, y = self.hover
				engine.fillAreaBorderPlotAlt(x, y, PREVIEW_LAYER, PREVIEW_BAD, 0.9)
			return

		self.previewKey = ("tile", self.hover)
		engine.clearAreaBorderPlots(PREVIEW_LAYER)
		if self.iTool == TOOL_RECT and self.rectStart is not None:
			for (x, y) in self._rectPlots():
				engine.fillAreaBorderPlotAlt(x, y, PREVIEW_LAYER, PREVIEW_OK, 0.9)
			return
		if self.iTool in STAMP_RADIUS:
			plots = self._stampPlots()
			if plots:
				for (x, y) in plots:
					engine.fillAreaBorderPlotAlt(x, y, PREVIEW_LAYER, PREVIEW_OK, 0.9)
			else:
				engine.fillAreaBorderPlotAlt(self.hover[0], self.hover[1], PREVIEW_LAYER, PREVIEW_BAD, 0.9)
			return
		x, y = self.hover
		if self.iTool == TOOL_PICK:
			color = TARGET_COLOR
		elif self.iTool == TOOL_ERASE:
			color = PREVIEW_BAD
		elif _player().getJobBuildStatus(x, y, self.iBuild) == STATUS_OK:
			color = PREVIEW_OK
		else:
			color = PREVIEW_BAD
		engine.fillAreaBorderPlotAlt(x, y, PREVIEW_LAYER, color, 0.9)

	def _clearCityRadii(self):
		engine = JobQueueOverlay.ViewportEngine()
		for i in range(RADIUS_GRID * RADIUS_GRID):
			engine.clearAreaBorderPlots(RADIUS_FIRST_LAYER + i)

	def _drawCityRadii(self):
		# Redrawn when the choice, the turn or the number of cities changes.
		player = _player()
		if self.iCityRadius == 0:
			key = None
		else:
			key = (self.iCityRadius, GC.getGame().getGameTurn(), player.getNumCities(), self.viewStamp)
		if key == self.radiusKey:
			return
		bWasDrawn = self.radiusKey is not None
		self.radiusKey = key
		if bWasDrawn:
			self._clearCityRadii()
		if key is None:
			return
		engine = JobQueueOverlay.ViewportEngine()
		for city in player.cities():
			cx, cy = city.getX(), city.getY()
			iLayer = (cx % RADIUS_GRID) * RADIUS_GRID + (cy % RADIUS_GRID)
			color = RADIUS_COLORS[iLayer % len(RADIUS_COLORS)]
			for (x, y) in _cityShape(cx, cy, self.iCityRadius):
				engine.fillAreaBorderPlotAlt(x, y, RADIUS_FIRST_LAYER + iLayer, color, RADIUS_ALPHA)
