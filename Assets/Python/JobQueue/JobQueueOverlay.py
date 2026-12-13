# Job Queue mod - map overlay.
#
# Outlines every tile that holds a queued job of the active player, one area-border layer per kind:
#   green = improvement job, brown = route job, cyan = feature/other job, red = job that cannot be built now
#   (missing tech, obsolete, wrong terrain - the worker skips it until that changes) or that no worker reached at
#   the dispatcher's last run (see the painter's Debug view).
# Neighbouring tiles of the same kind merge into one outlined area, like the dot map's city crosses.
#
# Redraws only when something it shows can have changed: the job queue (CyPlayer.getJobQueueRevision), the
# active player (hotseat), the current map (multi-maps), the game turn (build status) or the viewport. The
# per-frame gameUpdate check is a handful of int compares.
# C2C viewports: jobs are kept in map coordinates, the engine draws in viewport coordinates. ViewportEngine
# converts them and skips plots outside the viewport; a moved viewport redraws everything (viewportStamp).
# A redraw is incremental. Area-border layers can only be cleared as a whole, so new tiles are added to their
# layer as they are, and only a layer that lost a tile is cleared and drawn again. Brightness, visibility, player
# and map changes still redraw everything.
#
# Ctrl+Shift+J toggles it (saved as the BUG option "Show job overlay"); while the painter (CvJobQueueScreen,
# Ctrl+J) is open it is always shown. Brightness is a BUG option too (BUG options screen, tab "Job Queue").
# Registered as a BUG mod in Assets/Config/Job Queue.xml.
#
# The whole feature follows the game option GAMEOPTION_JOB_QUEUE (isFeatureOn). Off: no overlay, the hotkeys only
# say so, no setting messages are sent. The BUG checkbox "Enable the Job Queue" mirrors the option (see the
# feature toggle section below).

from CvPythonExtensions import CyGlobalContext, CyEngine, CyMap, CyInterface, GameOptionTypes
import BugCore
import time

GC = CyGlobalContext()
JobQueueOpt = BugCore.game.JobQueue

# Area-border layers. The engine's own layers are 0..8 (AreaBorderLayers); BUG's dot map uses 8..44.
FIRST_LAYER = 45
LAYER_BLOCKED = 3
LAYER_COLORS = (
	"COLOR_PLAYER_GREEN",	# 0 improvement (= JOB_SLOT_IMPROVEMENT)
	"COLOR_PLAYER_BROWN",	# 1 route
	"COLOR_PLAYER_CYAN",	# 2 feature/other
	"COLOR_RED",			# 3 cannot be built now
)
BLOCKED_STATUSES = (2, 4, 5)  # CyPlayer.getJobBuildStatus: cannot build now / no unit type can work the plot / too close
UNREACHED_RESULTS = (4, 5, 6, 7)  # CyPlayer.getJobList dispatch result: no worker reached it / backing off / no unit type / too close

# CyPlayer.addJobQueuePerf types (JobPerfTypes in CvJobQueue.h)
PERF_PY_OVERLAY = 7
PERF_PY_SCREEN = 8
# CyPlayer.getJobSetting / CyMessageControl.sendJobSetting ids (JobSettingTypes)
SETTING_WORKERS_PER_JOB = 0
SETTING_TIEBREAK_1 = 1		# Slots 1..8 = settings 1..8 (CvJobQueue JOB_SETTING_TIEBREAK_1 + i; 8 slots, older saves had 7)
NUM_TIEBREAK_SLOTS = 8
SETTING_DISPATCH_MODE = 9		# 0 breadth first, 1 fill first
SETTING_HELPER_TARGET = 10		# 0 nearest job, 1 most urgent job
SETTING_HELPER_MAX_TURNS = 11	# Path turns, 0 = no limit
SETTING_PULL_HELPERS = 12		# 1 = free urgent jobs may pull workers from lower-priority jobs
SETTING_PULL_LAST = 13			# 1 = that may be a job's last worker group too
SETTING_OVERFLOW = 14			# 1 = workers left over once every job is full join one anyway
HELPER_MAX_TURNS_VALUES = (0, 2, 5, 10)	# the BUG list's index -> turns
# Synced dispatcher settings besides the tie-breakers: (BUG option name, setting id, index -> value table or None)
DISPATCH_SETTINGS = (
	("DispatchMode", SETTING_DISPATCH_MODE, None),
	("HelperTarget", SETTING_HELPER_TARGET, None),
	("HelperMaxTurns", SETTING_HELPER_MAX_TURNS, HELPER_MAX_TURNS_VALUES),
	("PullHelpers", SETTING_PULL_HELPERS, None),
	("PullLastWorker", SETTING_PULL_LAST, None),
	("OverflowWorkers", SETTING_OVERFLOW, None),
)


def addPerf(iType, fStart):
	"Adds the time since fStart (time.clock()) to the per-turn perf line in JobQueue.log."
	ePlayer = GC.getGame().getActivePlayer()
	if ePlayer >= 0:
		GC.getPlayer(ePlayer).addJobQueuePerf(iType, int((time.clock() - fStart) * 1000000))


def viewportStamp():
	"The visible part of the map (None without viewports): a map drawing is redrawn when it changes."
	map = CyMap()
	if not map.viewportsEnabled():
		return None
	return (map.getViewportWidth(), map.getViewportHeight(), map.getMapXFromViewportX(0), map.getMapYFromViewportY(0),
		map.getMapXFromViewportX(1), map.getMapYFromViewportY(1))


class ViewportEngine:
	"""CyEngine's plot drawing, called with map coordinates. The engine draws in viewport coordinates (C2C
	viewports): a plot outside the viewport is skipped. Without viewports both are the same."""

	def __init__(self):
		self.engine = CyEngine()
		self.map = CyMap()
		self.bViewports = self.map.viewportsEnabled()

	def _toViewport(self, x, y):
		if not self.bViewports:
			return (x, y)
		if not self.map.isInViewport(x, y):
			return None
		return (self.map.getViewportXFromMapX(x), self.map.getViewportYFromMapY(y))

	def fillAreaBorderPlotAlt(self, x, y, iLayer, szColor, fAlpha):
		xy = self._toViewport(x, y)
		if xy is not None:
			self.engine.fillAreaBorderPlotAlt(xy[0], xy[1], iLayer, szColor, fAlpha)

	def addColoredPlotAlt(self, x, y, eStyle, iLayer, szColor, fAlpha):
		xy = self._toViewport(x, y)
		if xy is not None:
			self.engine.addColoredPlotAlt(xy[0], xy[1], eStyle, iLayer, szColor, fAlpha)

	def clearAreaBorderPlots(self, iLayer):
		self.engine.clearAreaBorderPlots(iLayer)

	def clearColoredPlots(self, iLayer):
		self.engine.clearColoredPlots(iLayer)


class JobQueueOverlay:

	def __init__(self):
		self.bForced = False	# the painter is open
		self.lastState = None
		self.drawn = {}			# (x, y, slot) -> layer currently drawn
		self.drawnKey = None	# (alpha, player, map, viewport) the drawn tiles belong to; None = nothing drawn

	def _state(self):
		ePlayer = GC.getGame().getActivePlayer()
		if ePlayer < 0:
			return None
		player = GC.getPlayer(ePlayer)
		# The dispatch summary changes with every dispatcher run, whose results colour unreached jobs red.
		return (self._isShown(), JobQueueOpt.getOverlayBrightness(), ePlayer, player.getJobQueueRevision(), GC.getGame().getCurrentMap(),
			GC.getGame().getGameTurn(), player.getJobDispatchSummary(), viewportStamp())

	def update(self):
		state = self._state()
		if state != self.lastState:
			self.lastState = state
			self.redraw()

	def reset(self):
		self.lastState = None
		self.drawnKey = None	# the next redraw starts from scratch

	def _isShown(self):
		return isFeatureOn() and (self.bForced or JobQueueOpt.isOverlayVisible())

	def toggle(self):
		# Flip the saved option (its change handler redraws) and write the ini, so it survives a restart.
		JobQueueOpt.setOverlayVisible(not JobQueueOpt.isOverlayVisible())
		import BugOptions
		BugOptions.write()
		self.update()

	def setForced(self, bForced):
		self.bForced = bForced
		self.update()

	def clear(self):
		engine = ViewportEngine()
		for i in range(len(LAYER_COLORS)):
			engine.clearAreaBorderPlots(FIRST_LAYER + i)
		self.drawn = {}
		self.drawnKey = None

	def redraw(self):
		fStart = time.clock()
		self._redraw()
		addPerf(PERF_PY_OVERLAY, fStart)

	def _redraw(self):
		ePlayer = GC.getGame().getActivePlayer()
		if not self._isShown() or ePlayer < 0:
			self.clear()
			return
		player = GC.getPlayer(ePlayer)
		fAlpha = min(100, max(10, JobQueueOpt.getOverlayBrightness())) / 100.0
		key = (fAlpha, ePlayer, GC.getGame().getCurrentMap(), viewportStamp())
		if key != self.drawnKey:
			self.clear()
			self.drawnKey = key
		wanted = {}
		for (x, y, iBuild, iPriority, iTurn, iSlot, iStatus, iWorkers, iResult, iTried, iRetry) in player.getJobList():
			layer = iSlot
			if layer < 0 or layer >= LAYER_BLOCKED:
				continue
			if iStatus in BLOCKED_STATUSES or iResult in UNREACHED_RESULTS:
				layer = LAYER_BLOCKED
			wanted[(x, y, iSlot)] = layer
		# A layer that lost a tile (job gone, or moved to another layer) is cleared and drawn again in full.
		dirty = {}
		for (k, layer) in self.drawn.items():
			if wanted.get(k) != layer:
				dirty[layer] = True
		engine = ViewportEngine()
		for layer in dirty.keys():
			engine.clearAreaBorderPlots(FIRST_LAYER + layer)
		for (k, layer) in wanted.items():
			if layer in dirty or self.drawn.get(k) != layer:
				engine.fillAreaBorderPlotAlt(k[0], k[1], FIRST_LAYER + layer, LAYER_COLORS[layer], fAlpha)
		self.drawn = wanted


g_overlay = JobQueueOverlay()


# --- BUG event and shortcut handlers (Assets/Config/Job Queue.xml) -------------------------------------------

def onGameUpdate(argsList):
	g_overlay.update()

def onLoad(argsList):
	# A loaded game carries its own settings: show them in the options.
	g_overlay.reset()
	syncFeatureOption()
	ePlayer = GC.getGame().getActivePlayer()
	if ePlayer >= 0:
		iWorkers = GC.getPlayer(ePlayer).getJobSetting(SETTING_WORKERS_PER_JOB)
		if iWorkers > 0 and iWorkers != JobQueueOpt.getWorkersPerJob():
			JobQueueOpt.setWorkersPerJob(iWorkers)
		for i in range(NUM_TIEBREAK_SLOTS):
			iValue = GC.getPlayer(ePlayer).getJobSetting(SETTING_TIEBREAK_1 + i)
			if iValue >= 0 and iValue != _getTieBreak(i):
				getattr(JobQueueOpt, "setTieBreak%d" % (i + 1))(iValue)
		for (szName, iSetting, values) in DISPATCH_SETTINGS:
			iIndex = _gameToIndex(GC.getPlayer(ePlayer).getJobSetting(iSetting), values)
			if iIndex >= 0 and iIndex != getattr(JobQueueOpt, "get" + szName)():
				getattr(JobQueueOpt, "set" + szName)(iIndex)
	_applyDetailedLog()

def onGameStart(argsList):
	# A new game takes the settings from the options.
	g_overlay.reset()
	syncFeatureOption()
	_sendWorkersPerJob(JobQueueOpt.getWorkersPerJob())
	_sendTieBreaks()
	_applyDetailedLog()

def _getTieBreak(i):
	return getattr(JobQueueOpt, "getTieBreak%d" % (i + 1))()

def _indexToGame(iIndex, values):
	# A BUG list index -> the game setting's value (the index itself without a table); -1 if out of range
	if values is None:
		return iIndex
	if 0 <= iIndex < len(values):
		return values[iIndex]
	return -1

def _gameToIndex(iValue, values):
	if values is None:
		return iValue
	for i in range(len(values)):
		if values[i] == iValue:
			return i
	return -1	# a value the list does not offer: leave the option as it is

def _sendTieBreaks():
	# Every slot whose option differs from the game's value goes out as a setting message.
	if not GC.getGame().isFinalInitialized() or not isFeatureOn():
		return
	ePlayer = GC.getGame().getActivePlayer()
	if ePlayer < 0:
		return
	from CvPythonExtensions import CyMessageControl
	for i in range(NUM_TIEBREAK_SLOTS):
		iValue = _getTieBreak(i)
		if GC.getPlayer(ePlayer).getJobSetting(SETTING_TIEBREAK_1 + i) != iValue:
			CyMessageControl().sendJobSetting(SETTING_TIEBREAK_1 + i, iValue)
	# the dispatcher settings travel the same way
	for (szName, iSetting, values) in DISPATCH_SETTINGS:
		iValue = _indexToGame(getattr(JobQueueOpt, "get" + szName)(), values)
		if iValue >= 0 and GC.getPlayer(ePlayer).getJobSetting(iSetting) != iValue:
			CyMessageControl().sendJobSetting(iSetting, iValue)

def onTieBreakChanged(option, value):
	_sendTieBreaks()

def onDispatchSettingChanged(option, value):
	_sendTieBreaks()	# sends every synced dispatcher setting that differs, the dispatcher modes included

def _sendWorkersPerJob(iValue):
	if not GC.getGame().isFinalInitialized() or not isFeatureOn():
		return	# main menu: the next new game sends it from onGameStart; option off: sent when it is switched on
	ePlayer = GC.getGame().getActivePlayer()
	if ePlayer >= 0 and GC.getPlayer(ePlayer).getJobSetting(SETTING_WORKERS_PER_JOB) != iValue:
		from CvPythonExtensions import CyMessageControl
		CyMessageControl().sendJobSetting(SETTING_WORKERS_PER_JOB, iValue)

def _applyDetailedLog():
	ePlayer = GC.getGame().getActivePlayer()
	if ePlayer >= 0:
		GC.getPlayer(ePlayer).setJobQueueDetailedLog(JobQueueOpt.isDetailedLog())

def onWorkersPerJobChanged(option, value):
	_sendWorkersPerJob(JobQueueOpt.getWorkersPerJob())

def onDetailedLogChanged(option, value):
	_applyDetailedLog()

def onDebugTabChanged(option, value):
	import CvScreensInterface
	CvScreensInterface.jobQueueScreen.onDebugTabChanged()

def onOptionChanged(option, value):
	g_overlay.reset()
	g_overlay.update()

def toggleOverlay(args=None):
	if _sayIfOff():
		return
	g_overlay.toggle()

def togglePainter(args=None):
	if _sayIfOff():
		return
	import CvScreensInterface
	CvScreensInterface.toggleJobQueueScreen()


# --- The feature toggle (GAMEOPTION_JOB_QUEUE) ---------------------------------------------------------------
# The game option is saved with the game and authoritative; the BUG checkbox JobQueue__Enabled only mirrors it, as
# DoctrineOptions does for Military Doctrines. Single player can switch it any time; in multiplayer it is fixed at
# game setup (the checkbox is greyed out). The DLL side of a switch is CvJobQueue::onOptionChanged.

_syncing = False

def isFeatureOn():
	return GC.getGame().isOption(GameOptionTypes.GAMEOPTION_JOB_QUEUE)

def canChangeFeature():
	game = GC.getGame()
	return game.isFinalInitialized() and not game.isGameMultiPlayer()  # network, hotseat and PBEM: fixed at setup

def syncFeatureOption():
	"Shows the game's value in the checkbox (without acting on it)."
	global _syncing
	if not GC.getGame().isFinalInitialized():
		return
	_syncing = True
	try:
		JobQueueOpt.setEnabled(isFeatureOn())
	finally:
		_syncing = False

def onFeatureChanged(option, value):
	if _syncing:
		return
	if not canChangeFeature():
		syncFeatureOption()
		return
	bOn = bool(value)
	if isFeatureOn() != bOn:
		GC.getGame().setOption(GameOptionTypes.GAMEOPTION_JOB_QUEUE, bOn)
		_applyFeature(bOn)
	syncFeatureOption()

def _applyFeature(bOn):
	import CvScreensInterface
	if not bOn and CvScreensInterface.jobQueueScreen.bActive:
		CvScreensInterface.jobQueueScreen.hideScreen()
	g_overlay.reset()
	g_overlay.update()
	if bOn:
		# The game kept its own dispatcher settings; the options may have changed meanwhile.
		_sendWorkersPerJob(JobQueueOpt.getWorkersPerJob())
		_sendTieBreaks()
		_applyDetailedLog()
	import JobQueueOptionsTab
	JobQueueOptionsTab.refreshEnabled()

def _sayIfOff():
	"True (after a message) when the feature is off."
	if isFeatureOn():
		return False
	import BugUtil
	CyInterface().addImmediateMessage(BugUtil.getPlainText("TXT_KEY_JOBQUEUE_FEATURE_OFF",
		"The Job Queue is off. Switch it on in the BUG options, tab Job Queue."), "")
	return True
