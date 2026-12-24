# Empire Production - BUG module (Assets/Config/Empire Production.xml): the feature toggle, the Ctrl+P shortcut, the
# turn-start message and what each idle city can build that it could not build last turn.
#
# The feature toggle (BUG option EmpireProduction__Enabled, tab "Empire Production", default off) is a local setting
# in "Empire Production.ini", not a game option: the screen only sends the game's own queue
# orders. The DLL's building chain rules (CvCity::pushOrder, doCheckProduction) do not depend on it. Off: no turn-start scan or message, no button on the main interface, Ctrl+P only says that it is off.
#
# "Idle" = on a process (wealth, research, culture, ...) or with an empty queue. At the start of the active player's
# turn every idle city is scanned (CyCity.getConstructableBuildings, one DLL call per city); a building is "new"
# when the city could not construct it at the previous turn start's scan. A city that was busy then has no previous
# scan, so it shows nothing new in its first idle turn. BUG fires BeginActivePlayerTurn again after a load: that scan
# finds nothing new (no previous one) and is the baseline, so marks start with the next turn.
#
# All of this is local (no game state, nothing saved, no net messages), so it is multiplayer-safe; queue edits are
# the screen's, through CyMessageControl.sendPushOrder / sendPopOrder.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

from CvPythonExtensions import *
import BugCore
import EmpireProductionData as EPD
import EmpireProductionLog as EPLog
import time

GC = CyGlobalContext()
EmpireProductionOpt = BugCore.game.EmpireProduction

BUTTON = "EmpireProdBtn0"	# the main interface's button (CvMainInterface.py)


def isOn():
	return EmpireProductionOpt.isEnabled()

class _PlayerState:
	def __init__(self):
		self.lastSets = {}		# city ID -> frozenset of buildings at the last scan (idle cities only)
		self.new = {}			# city ID -> set of buildings new at this turn's scan
		self.iTurn = -1			# game turn of the last scan
		self.iIdle = 0			# idle cities at the last scan
		self.fSeconds = 0.0		# how long the last scan took
		self.bMessage = False	# a turn-start message was shown since the screen was last opened

_states = {}				# player -> _PlayerState

def _state(ePlayer):
	s = _states.get(ePlayer)
	if s is None:
		s = _PlayerState()
		_states[ePlayer] = s
	return s

def newBuildings(ePlayer, iCity):
	"""Buildings the idle city can construct now but could not at the previous turn's scan (a set)."""
	return _state(ePlayer).new.get(iCity, set())

def scanInfo(ePlayer):
	s = _state(ePlayer)
	return (s.iTurn, s.iIdle, s.fSeconds)

def takeMessageFlag(ePlayer):
	"""True once after a turn-start message: the next opening of the screen starts on "Idle & new"."""
	s = _state(ePlayer)
	bMessage = s.bMessage
	s.bMessage = False
	return bMessage

def scanIdle(ePlayer):
	"""Scans every idle city of the player; returns (idle cities, cities with something new)."""
	s = _state(ePlayer)
	bLog = EPLog.isOn()
	fStart = time.clock()
	lastSets = {}
	new = {}
	iIdle = 0
	iCities = 0
	details = []
	for city in GC.getPlayer(ePlayer).cities():
		iCities += 1
		cd = EPD.CityData(city, None)
		if not cd.isIdle():
			continue
		iIdle += 1
		current = frozenset(cd.loadBuildings(city).keys())
		previous = s.lastSets.get(cd.id)
		fresh = EPD.newBuildings(previous, current)
		if fresh:
			new[cd.id] = fresh
		lastSets[cd.id] = current
		if bLog:
			szNew = u"-"
			if previous is None:
				szNew = u"(no previous scan)"
			elif fresh:
				names = [GC.getBuildingInfo(b).getDescription() for b in fresh]
				names.sort()
				szNew = u", ".join(names)
			details.append(u"  idle %s [%s]: %d production, %d buildable; new: %s" % (cd.name, EPD.currentText(cd),
				cd.perTurn, len(current), szNew))
	s.lastSets = lastSets
	s.new = new
	s.iTurn = GC.getGame().getGameTurn()
	s.iIdle = iIdle
	s.fSeconds = time.clock() - fStart
	if bLog:
		EPLog.write([u"turn start: player %d, %d cities, %d idle, %d with something new; scan %.3f s" % (ePlayer, iCities,
			iIdle, len(new), s.fSeconds)] + details)
	return (iIdle, len(new))


# --- BUG event and shortcut handlers ---------------------------------------------------------------------------

def onBeginActivePlayerTurn(argsList):
	if not isOn():
		return
	try:
		(ePlayer, iTurn) = argsList
		(iIdle, iNew) = scanIdle(ePlayer)
		if iIdle == 0 or not EmpireProductionOpt.isTurnMessage():
			return
		if iNew > 0:
			szText = u"Empire Production: %d of %d idle cities can build something new (Ctrl+P)" % (iNew, iIdle)
			szColor = "COLOR_YELLOW"
		else:
			szText = u"Empire Production: %d cities on a process or with an empty queue (Ctrl+P)" % iIdle
			szColor = "COLOR_WHITE"
		_state(ePlayer).bMessage = True
		CyInterface().addMessage(ePlayer, False, GC.getEVENT_MESSAGE_TIME(), szText, None, InterfaceMessageTypes.MESSAGE_TYPE_INFO,
			None, GC.getInfoTypeForString(szColor), -1, -1, False, False)
		EPLog.write(u"turn-start message: " + szText)
	except:
		EPLog.exception("onBeginActivePlayerTurn")
		raise

def onLoad(argsList):
	# Another game: its cities are other ones. The BeginActivePlayerTurn that BUG fires next is the baseline.
	global _states
	_states = {}
	EPLog.newGame(u"game loaded")
	refreshButton()

def onGameStart(argsList):
	global _states
	_states = {}
	EPLog.newGame(u"new game")
	refreshButton()

def toggleScreen(args=None):
	if _sayIfOff():
		return
	import CvScreensInterface
	CvScreensInterface.toggleEmpireProductionScreen()

def _sayIfOff():
	"True (after a message) when the feature is off."
	if isOn():
		return False
	CyInterface().addImmediateMessage(u"Empire Production is off. Switch it on in the BUG options, tab Empire Production.", "")
	return True


# --- option changes ----------------------------------------------------------------------------------------------

def onEnabledChanged(option, value):
	bOn = bool(value)
	if not bOn:
		import CvScreensInterface
		if CvScreensInterface.empireProductionScreen.bActive:
			CvScreensInterface.empireProductionScreen.hideScreen()
	global _states
	_states = {}	# a later switch-on starts with a fresh baseline
	refreshButton()
	import EmpireProductionOptionsTab
	EmpireProductionOptionsTab.refreshEnabled()
	if bOn:
		EPLog.write(u"feature switched on")

def onDetailedLogChanged(option, value):
	if value:
		EPLog.write(u"detailed log switched on")

def refreshButton():
	"""Shows the main interface's button when the feature is on and the main map interface is up."""
	try:
		import CvScreenEnums
		import CvMainInterface
		screen = CyGInterfaceScreen("MainInterface", CvScreenEnums.MAIN_INTERFACE)
		if CyInterface().getShowInterface() == InterfaceVisibility.INTERFACE_SHOW and not CyInterface().isCityScreenUp():
			CvMainInterface.g_mainInterface.placeEmpireProdButton(screen, isOn())	# the buttons after it close the gap
		else:
			screen.hide(BUTTON)
	except:
		pass	# main menu: there is no main interface yet
