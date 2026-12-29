# Empire Production - one screen for the production of every city (Ctrl+P, or the button beside the build lists).
#
# Five views (links at the top):
#   "Idle & new": cities on a process or with an empty queue, with what each can build now; builds the city could
#     not build at the last turn start are marked "new" (EmpireProduction.py scans the idle cities every turn).
#   "Buildings": every building (no wonders) some city can build: how many cities, best and worst turns.
#   "Wonders": world, team, national and limited wonders some city can build, who already has one queued, and per
#     qualifying city the turns at the front of its queue and its first queue items.
#   "Units": a unit type and a count, spread over the cities either as "N total" (each unit to the city that would
#     finish it first) or "N per city", with a preview before the orders go out.
#   "Cities": one row per city with its stats; the city's queue, process, builds and the queue optimizer on the right.
# The first three views list (city, building) rows, grouped by city, building or region (the Job Queue's regions,
# CyPlayer.getJobRegion) on two levels, with the Job Queue's multi-selection (Ctrl/Shift+click, Ctrl+click on a
# header). Orders go to the marked rows, else to the selected row or group, at the front or the back of the queue.
#
# Every item carries its button (inline <img>); the right panel shows the selected (or hovered) city's whole queue.
# The search box in the top bar filters every view by item name; it is read in update(), as the box sends no event.
#
# Queue edits go out as CyMessageControl.sendPushOrder / sendPopOrder net messages (EmpireProductionData.planOrders),
# so they are multiplayer-safe; the lists read the game again shortly after.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

from CvPythonExtensions import *
import BugCore
import EmpireProductionData as EPD
import EmpireProductionLog as EPLog
import EmpireProduction
import re
import time
from CvJobQueueScreen import ListMarks, _groupBy, _levelsOf, _isAltDown, _isCtrlDown, _isShiftDown

# Row widgets of this DLL: the tooltip is the
# building's or unit's help, a right click opens its Civilopedia page, a left click only selects the row. iData2 is the
# building or unit; in the CITY ones iData1 is the city (the help the city screen shows there). An older DLL lacks
# them: plain rows.
WIDGET_EP_BUILDING = getattr(WidgetTypes, "WIDGET_EMPIRE_BUILDING", WidgetTypes.WIDGET_GENERAL)
WIDGET_EP_UNIT = getattr(WidgetTypes, "WIDGET_EMPIRE_UNIT", WidgetTypes.WIDGET_GENERAL)
WIDGET_EP_CITY_BUILDING = getattr(WidgetTypes, "WIDGET_EMPIRE_CITY_BUILDING", WidgetTypes.WIDGET_GENERAL)
WIDGET_EP_CITY_UNIT = getattr(WidgetTypes, "WIDGET_EMPIRE_CITY_UNIT", WidgetTypes.WIDGET_GENERAL)

GC = CyGlobalContext()
EmpireProductionOpt = BugCore.game.EmpireProduction

SCREEN_NAME = "EmpireProductionScreen"

VIEW_IDLE, VIEW_BUILDINGS, VIEW_WONDERS, VIEW_UNITS, VIEW_CITIES = range(5)
VIEW_NAMES = (u"Idle & new", u"Buildings", u"Wonders", u"Units", u"Cities")
# Widget names must not end in a digit: the exe splits trailing digits off as the widget ID.
VIEW_LINKS = ("EPViewIdle", "EPViewBuildings", "EPViewWonders", "EPViewUnits", "EPViewCities")

GROUP_NONE, GROUP_CITY, GROUP_BUILDING, GROUP_REGION = range(4)
GROUP_NAMES = (u"off", u"city", u"building", u"region")
GROUP_LABELS = tuple([u"Group: " + s for s in GROUP_NAMES])
THEN_LABELS = tuple([u"Then: " + s for s in GROUP_NAMES])
REGION_NONE = u"no region"

# The third dropdown of the list views
IDLE_SHOW = (u"Show: everything buildable", u"Show: new builds only")
BUILDING_CITIES = (u"Cities: all", u"Cities: idle only")
WONDER_KINDS = (u"Kind: all wonders", u"Kind: world", u"Kind: team", u"Kind: national", u"Kind: limited")
WONDER_KIND_FILTER = (None, EPD.KIND_WORLD, EPD.KIND_TEAM, EPD.KIND_NATIONAL, EPD.KIND_LIMITED)

# The city build screen's filters, as its icon row (CvMainInterface.fillBuildingCityTabHeader): (C2C enum value,
# art define or path, tooltip key TXT_KEY_LIST_BUILDING_FILTER_..., label for the log); CvBuildingFilters.h
FILTER_ART_DIR = "Art/Interface/buttons/filters/"
BUILDING_FILTERS = (
	(5, "INTERFACE_FILTER_RESEARCH", "SHOW_SCIENCE", u"science"), (8, "INTERFACE_FILTER_ESPIONAGE", "SHOW_ESPIONAGE", u"espionage"),
	(7, "INTERFACE_FILTER_CULTURE", "SHOW_CULTURE", u"culture"), (9, "RAW_YIELDS_COMMERCE", "SHOW_GOLD", u"gold"),
	(6, "RAW_YIELDS_FOOD", "SHOW_FOOD", u"food"), (10, "RAW_YIELDS_PRODUCTION", "SHOW_PRODUCTION", u"production"),
	(11, "ART_DEF_FILTER_SHOW_HAPPY", "SHOW_HAPPINESS", u"happiness"),
	(15, "ART_DEF_FILTER_HIDE_UNHAPPY", "HIDE_UNHAPPINESS", u"hide unhappiness"),
	(12, "ART_DEF_FILTER_SHOW_HEALTH", "SHOW_HEALTH", u"health"),
	(16, "ART_DEF_FILTER_HIDE_UNHEALTH", "HIDE_UNHEALTHINESS", u"hide unhealthiness"),
	(13, "ART_DEF_FILTER_SHOW_MILITARY", "SHOW_MILITARY", u"military"), (14, "INTERFACE_BTN_MILITARY", "SHOW_CITY_DEFENSE", u"city defense"),
	(17, FILTER_ART_DIR + "showcrimeOff.dds", "SHOW_CRIME", u"crime"),
	(20, FILTER_ART_DIR + "showdiseaseOff.dds", "SHOW_DISEASE", u"disease"),
	(19, FILTER_ART_DIR + "showeducationOff.dds", "SHOW_EDUCATION", u"education"),
	(18, FILTER_ART_DIR + "showfireOff.dds", "SHOW_FLAMMABILITY", u"flammability"),
	(22, FILTER_ART_DIR + "showwaterpollutionOff.dds", "SHOW_WATER_POLLUTION", u"water pollution"),
	(21, FILTER_ART_DIR + "showairpollutionoff.dds", "SHOW_AIR_POLLUTION", u"air pollution"),
	(23, FILTER_ART_DIR + "showtourismOff.dds", "SHOW_TOURISM", u"tourism"))
FILTER_SIZE = 30			# one toggle of an icon row
NO_RANKS_TEXT = u"The city screen's filters, sorts and yield changes need the Empire Production DLL (CyCity.getBuildingListRanks)."
SORT_TURNS, SORT_NAME, SORT_YIELD = -1, 0, -2
# (sort, label); new entries go at the end: the prefs keep the index
BUILDING_SORTS = ((SORT_TURNS, u"turns"), (SORT_NAME, u"name"), (1, u"cost"), (2, u"science"), (3, u"culture"),
	(4, u"espionage"), (5, u"gold"), (6, u"food"), (7, u"production"), (8, u"happiness"), (9, u"health"), (10, u"crime"),
	(11, u"flammability"), (SORT_YIELD, u"total yield change"))
# How a sort value reads: (icon, divisor, sign): commerce comes x100, cost and the properties come negated (lower first)
SORT_VALUES = {1: (("yield", 1), 1, -1), 2: (("commerce", 1), 100, 1), 3: (("commerce", 2), 100, 1),
	4: (("commerce", 3), 100, 1), 5: (("commerce", 0), 100, 1), 6: (("yield", 0), 1, 1), 7: (("yield", 1), 1, 1),
	8: (("happy",), 1, 1), 9: (("health",), 1, 1), 10: (("propname", "PROPERTY_CRIME"), 1, -1),
	11: (("propname", "PROPERTY_FLAMMABILITY"), 1, -1)}
# The sort direction link: (normal, reversed) per sort; the rest: highest first / lowest first
SORT_DIRECTIONS = {SORT_TURNS: (u"fastest first", u"slowest first"), SORT_NAME: (u"A to Z", u"Z to A"),
	1: (u"cheapest first", u"dearest first"), 10: (u"least first", u"most first"), 11: (u"least first", u"most first")}
YIELD_WORDS = (u"food", u"production", u"commerce")
COMMERCE_WORDS = (u"gold", u"science", u"culture", u"espionage")
# CyCity.getBuildingEffects: (icon, divisor, word); behind these the DLL adds one value per property
EFFECTS = ((("yield", 0), 1, u"food"), (("yield", 1), 1, u"production"), (("yield", 2), 1, u"commerce"),
	(("commerce", 1), 100, u"science"), (("commerce", 0), 100, u"gold"), (("commerce", 2), 100, u"culture"),
	(("commerce", 3), 100, u"espionage"), (("happy",), 1, u"happiness"), (("health",), 1, u"health"))
YIELD_MASK_DEFAULT = 7		# the total yield change sort counts food, production and commerce

# Units view
UNIT_MODES = (u"Mode: N total (earliest finish)", u"Mode: N per city")
UNIT_MODE_TOTAL, UNIT_MODE_PER_CITY = range(2)
UNIT_COUNT_MAX = 999
UNIT_COUNT_LINKS = (("EPUCountDownTen", -10, u"-10"), ("EPUCountDown", -1, u"-1"), ("EPUCountUp", 1, u"+1"),
	("EPUCountUpTen", 10, u"+10"))
UNIT_PLACES = (u"Queue: at the back", u"Queue: at the front")
UNIT_PLACE_VALUES = (EPD.PLACE_BACK, EPD.PLACE_FRONT)
UNIT_CITIES = (u"Cities: all", u"Cities: idle only")
UNIT_MAX = (0, 1, 2, 3, 5, 10)
# C2C's unit list groupings (CvUnitGrouping.h: single, combat, domain, hero)
UNIT_GROUP_NONE, UNIT_GROUP_COMBAT, UNIT_GROUP_DOMAIN, UNIT_GROUP_HERO = range(4)
UNIT_GROUP_NAMES = (u"off", u"combat type", u"domain", u"hero")
UNIT_GROUP_LABELS = tuple([u"Group: " + s for s in UNIT_GROUP_NAMES])
UNIT_THEN_LABELS = tuple([u"Then: " + s for s in UNIT_GROUP_NAMES])
# The city screen's unit filters (CvUnitFilters.h, its icon row: CvMainInterface.fillUnitCityTabHeader), as BUILDING_FILTERS
# (tooltip key TXT_KEY_LIST_UNIT_FILTER_...), and sorts (CvUnitSort.h): (C2C enum value, label)
UNIT_FILTERS = (
	(2, "ART_DEF_FILTER_SHOW_UNLIMITED", "HIDE_LIMITED", u"hide limited"), (3, "PLE_FILTER_LAND", "SHOW_LAND", u"land"),
	(4, "PLE_FILTER_AIR", "SHOW_AIR", u"air"), (5, "PLE_FILTER_SEA", "SHOW_WATER", u"water"),
	(6, "INTERFACE_TECH_WORKER_SPEED", "SHOW_WORKERS", u"workers"), (7, "PLE_FILTER_DOM", "SHOW_CIVILIAN", u"civilian"),
	(8, "PLE_GRP_UNITTYPE", "SHOW_SIEGE", u"siege"), (9, "INTERFACE_TECH_MOVE_BONUS", "SHOW_MOUNTED", u"mounted"),
	(10, "PLE_FILTER_MIL", "SHOW_HEROES", u"heroes"), (11, "ART_DEF_FILTER_SHOW_MILITARY", "SHOW_MILITARY", u"military"),
	(12, "INTERFACE_BTN_MILITARY", "SHOW_DEFENSE", u"defense"), (13, "INTERFACE_ANGRYCITIZEN_TEXTURE", "SHOW_MISSIONARY", u"missionaries"))
UNIT_SORT_CITIES, UNIT_SORT_FASTEST, UNIT_SORT_OWNED, UNIT_SORT_QUEUED = -2, -3, -4, -5
UNIT_SORT_LIST = ((SORT_NAME, u"name"), (UNIT_SORT_CITIES, u"most cities"), (UNIT_SORT_FASTEST, u"fastest"), (1, u"cost"),
	(2, u"strength"), (3, u"moves"), (4, u"collateral damage"), (5, u"range"), (6, u"bombard"), (7, u"cargo"),
	(8, u"withdrawal"), (9, u"power"), (UNIT_SORT_OWNED, u"owned"), (UNIT_SORT_QUEUED, u"queued"))	# new ones at the end (prefs)
# The right side of the Units view, drawn again when the unit or a setting changes
UNIT_RIGHT_WIDGETS = ("EPUMode", "EPUCountLabel", "EPUCountBox", "EPUCountDownTen", "EPUCountDown", "EPUCountUp",
	"EPUCountUpTen", "EPUPlace", "EPURegion", "EPUCities", "EPUMax", "EPUSend", "EPUCityLabel", "EPUMarkAll",
	"EPUClearMarks", "EPUCityList", "EPUPreview", "EPURemove")

HEADER_DATA = -2		# header rows carry data -2, -3, ...; -1 is the placeholder row
INDENT = u"      "
ARM_ABOVE = 10			# more orders than this wait for a confirming click (the default of the ConfirmOrders option)
REFRESH_DELAY = 0.5		# s after sending before the lists read the queues again
KEY_REOPEN_GUARD = 0.4	# s after Ctrl+P closed the screen in which BUG's Ctrl+P shortcut does not reopen it
KEY_CLOSE_GUARD = 1.0	# s after opening in which Ctrl+P closes only once P was released (the opening press reaches the screen too)
NOTIFY_KEY_UP = 17		# the notify code of a released key (as CvTechChooser)
SEARCH_DELAY = 0.3		# s the search text must stay unchanged before the lists are filtered again

GREY = u"<color=150,150,150,255>%s</color>"
LINK = u"<color=150,200,255,255>%s</color>"
YELLOW = u"<color=255,230,90,255>%s</color>"
ORANGE = u"<color=255,170,60,255>%s</color>"
GREEN = u"<color=120,230,120,255>%s</color>"
PICK_ROWS_SHOWN = 12		# the target list's height in rows; more rows scroll (no pages)
MARKS_HINT = u"Ctrl+click a row: add or remove it; Shift+click: the rows from the last clicked one; Ctrl+click a header: its whole group. Alt+click: Civilopedia."
PROCESS_ARM_ABOVE = 5		# a process for more target cities than this waits for a confirming click (ConfirmCities)
VIEW_TEXTS = (u"Cities on a process or with an empty queue, with what each can build now. \"new\": it could not build it at the last turn start.",
	u"Every building (no wonders) one of your cities can build now. Turns: at the front of the queue.",
	u"Wonders one of your cities can build now, and who has one queued.",
	u"",
	u"Every city with its production, current order and queue. Click a city: its queue, its process and the queue optimizer.")
# The right panel of the list views, drawn again on every change
PANEL_WIDGETS = ("EPFront", "EPBack", "EPReplace", "EPOpenCity", "EPClearMarks", "EPSelTitle", "EPSelSub",
	"EPTargets", "EPMessage", "EPPickLabel", "EPPickAll", "EPPickNone", "EPPickList", "EPTProcLabel", "EPTProcPanel",
	"EPCityTitle", "EPCityEffects", "EPProcLabel", "EPProcPanel", "EPQueueList", "EPHelp", "EPStats", "EPInfo",
	"EPOpt", "EPOptAdd", "EPOptText", "EPOptApply", "EPOptMarked", "EPCMarkNone",
	"EPFrontArt", "EPBackArt", "EPReplaceArt", "EPOptApplyArt", "EPOptMarkedArt", "EPRemoveQueued", "EPPrereqLabel",
	"EPExclusive")
# Order buttons: name -> art define of the icon beside the text (a click on the icon counts as one on the button)
BUTTON_ART = {"EPFront": "SCROLL_TOP_ARROW", "EPBack": "SCROLL_BOTTOM_ARROW", "EPReplace": "SCROLL_UP_ARROW",
	"EPOptApply": "SCROLL_UP_ARROW", "EPOptMarked": "SCROLL_UP_ARROW"}
BUTTON_H = 30
PANEL_ROW_H = 26		# a list row in the game's font (the lists of the right panel are sized by it)
PANEL_GAP = 12		# space between the right panel's sections

# The Cities view
CITY_GROUP_NONE, CITY_GROUP_REGION, CITY_GROUP_STATE, CITY_GROUP_OPTIMIZE = range(4)
CITY_GROUP_NAMES = (u"off", u"region", u"state", u"can optimize")
CITY_GROUP_LABELS = tuple([u"Group: " + s for s in CITY_GROUP_NAMES])
CITY_THEN_LABELS = tuple([u"Then: " + s for s in CITY_GROUP_NAMES])
CITY_OPTIMIZE_GROUPS = (u"queue can finish sooner", u"queue in its quickest order")
CITY_TAB_QUEUE, CITY_TAB_BUILD = range(2)		# the Cities view's right panel
BUILD_KIND_BUILDINGS, BUILD_KIND_WONDERS, BUILD_KIND_UNITS = range(3)	# the Build tab's lists
BUILD_KIND_LABELS = (u"Buildings", u"Wonders", u"Units")
CITY_STAT_MIN_W = 40	# a stat column of the city table is as wide as its widest value or header, at least this
CITY_STAT_PAD = 16
CITY_STATES = (u"idle (process or empty queue)", u"orders stranded behind a process", u"busy")
CITY_SORT_NAME, CITY_SORT_PRODUCTION, CITY_SORT_ORDERS, CITY_SORT_DONE, CITY_SORT_SAVES, CITY_SORT_NOW = range(6)
CITY_SORT_LABELS = (u"Sort: name", u"Sort: production", u"Sort: queue length", u"Sort: queue done in",
	u"Sort: optimizer saves", u"Sort: current order")
CITY_SORT_DIRECTIONS = {CITY_SORT_NAME: (u"A to Z", u"Z to A"), CITY_SORT_DONE: (u"soonest first", u"latest first"),
	CITY_SORT_NOW: (u"idle first", u"idle last")}
# The city table's text columns: Now, Queue, Notes can be switched off; bits of iCityCols
CITY_COL_NOW, CITY_COL_QUEUE, CITY_COL_NOTES = range(3)
CITY_COL_LABELS = (u"Now", u"Queue", u"Notes")
CITY_COL_TIPS = (u"the current order (idle cities in orange)", u"how many orders and when the queue is done",
	u"orders stranded behind a process; how many turns the optimizer saves")
# The left lists as tables: a row's
# text is split into cells at CELL; (header, width, justify) per column, width 0 = what is left
CELL = u"\t"
LIST_COLUMNS = {
	"EPList": ((u"Building", 340, 1<<0), (u"Cities, turns", 170, 1<<0), (u"Effects", 270, 1<<0), (u"Value", 180, 1<<0),
		(u"Queued", 0, 1<<0)),
	"EPUnits": ((u"Unit", 300, 1<<0), (u"Owned", 70, 1<<1), (u"Cities, fastest", 200, 1<<0), (u"Value", 180, 1<<0),
		(u"Queued", 0, 1<<0)),
}
REGION_INTERSTELLAR = u"Interstellar Space"
REGION_INTERSTELLAR_PREFIXES = (u"plasma", u"interstellar")		# region labels (the Job Queue's) merged into it
LIST_HEAD_PREFIX = {"EPList": "EPLHead", "EPUnits": "EPUHead"}
LIST_SORT_COLUMNS = (0, 1, 3)		# the Buildings table's columns that sort: name, turns, the value
CITY_HEAD_H = 24		# the game's table header row; our click catchers lie on it
CITY_WIDGETS = ("EPCGroup", "EPCThen", "EPCSort", "EPCDir", "EPCities", "EPCShowLabel", "EPCPrev", "EPCNext", "EPCCol0",
	"EPCCol1", "EPCCol2", "EPCCompact")
# The Build tab: the Buildings view's filter icons and sort, the list of what the chosen cities can build
BUILD_TAB_WIDGETS = tuple(["EPBFlt" + str(f[0]) for f in BUILDING_FILTERS] + ["EPYld" + str(i) for i in range(len(EFFECTS))]) + (
	"EPBFltPanel", "EPSort", "EPSortDir", "EPBuildList", "EPBuildLabel", "EPTabQueue", "EPTabBuild", "EPCMarkedLabel",
	"EPCNoOpt", "EPBKind0", "EPBKind1", "EPBKind2")

# View settings kept in Empire Production.ini (hidden option ViewPrefs): (attribute, key, number of values)
VIEW_PREFS = (
	("iIdleGroup", "IdleGroup", 4), ("iIdleThen", "IdleThen", 4), ("iIdleShow", "IdleShow", len(IDLE_SHOW)),
	("iBldGroup", "BldGroup", 4), ("iBldThen", "BldThen", 4), ("iBldCities", "BldCities", len(BUILDING_CITIES)),
	("iWonGroup", "WonGroup", 4), ("iWonThen", "WonThen", 4), ("iWonKind", "WonKind", len(WONDER_KINDS)),
	("iIdleMask", "IdleMask", 1 << 25), ("iIdleSort", "IdleSort", len(BUILDING_SORTS)),
	("iBldMask", "BldMask", 1 << 25), ("iBldSort", "BldSort", len(BUILDING_SORTS)),
	("iWonMask", "WonMask", 1 << 25), ("iWonSort", "WonSort", len(BUILDING_SORTS)),
	("iIdleDir", "IdleDir", 2), ("iBldDir", "BldDir", 2), ("iWonDir", "WonDir", 2), ("iYieldMask", "YieldMask", 1 << 9),
	("iUnitMode", "UnitMode", len(UNIT_MODES)), ("iUnitN", "UnitN", UNIT_COUNT_MAX + 1),
	("iUnitGroup", "UnitGroup", 4), ("iUnitThen", "UnitThen", 4), ("iUnitMask", "UnitMask", 1 << 15),
	("iUnitPlace", "UnitPlace", len(UNIT_PLACES)), ("iUnitCities", "UnitCities", len(UNIT_CITIES)),
	("iUnitMax", "UnitMax", len(UNIT_MAX)), ("iUnitSort", "UnitSort", len(UNIT_SORT_LIST)), ("iUnitDir", "UnitDir", 2), ("iView", "View", 5),
	("iCityGroup", "CityGroup", len(CITY_GROUP_LABELS)), ("iCitySort", "CitySort", 1000), ("iCityShow", "CityShow", 1 << 62),
	("iCityDir", "CityDir", 2), ("iOptAdd", "OptAdd", 2), ("iCityThen", "CityThen", len(CITY_THEN_LABELS)),
	("iCityTab", "CityTab", 2), ("iCityCols", "CityCols", 1 << len(CITY_COL_LABELS)), ("iCityCompact", "CityCompact", 2), ("iBuildKind", "CityBuildKind", len(BUILD_KIND_LABELS)),
	("iChains", "Chains", 2),
)

def _player():
	return GC.getPlayer(GC.getGame().getActivePlayer())

def _confirmAbove(szOption, iDefault):
	"""The BUG option above which an order needs a second click: ConfirmOrders (ARM_ABOVE) or ConfirmCities (PROCESS_ARM_ABOVE)."""
	try:
		return int(getattr(EmpireProductionOpt, "get" + szOption)())
	except:
		return iDefault

def _icon(eType, iData):
	"""The item's button as inline art, for list rows and the queue panel."""
	szButton = EPD.orderButton(eType, iData)
	if not szButton:
		return u""
	return u"<img=%s size=16></img> " % szButton

def _unicode(szText):
	"""Text of an edit box as unicode (the exe may hand back a byte string)."""
	if isinstance(szText, unicode):
		return szText
	try:
		return unicode(szText, "latin-1")
	except:
		return u""

_SYMBOLS = {}

def _char(fn, szFallback):
	try:
		return u"%c" % int(fn())
	except:
		return szFallback

def _symbols():
	"""Font icons of the yields, commerce, happiness, health and properties; a word where the font has none."""
	if not _SYMBOLS:
		_SYMBOLS["yield"] = [_char(lambda i=i: GC.getYieldInfo(i).getChar(), u" " + YIELD_WORDS[i]) for i in range(len(YIELD_WORDS))]
		_SYMBOLS["commerce"] = [_char(lambda i=i: GC.getCommerceInfo(i).getChar(), u" " + COMMERCE_WORDS[i])
			for i in range(len(COMMERCE_WORDS))]
		for (szName, szSymbol) in (("happy", "HAPPY_CHAR"), ("unhappy", "UNHAPPY_CHAR"), ("healthy", "HEALTHY_CHAR"),
				("unhealthy", "UNHEALTHY_CHAR")):
			_SYMBOLS[szName] = _char(lambda s=szSymbol: CyGame().getSymbolID(getattr(FontSymbols, s)), u" " + szName)
		properties = []
		try:
			nProperties = int(GC.getNumPropertyInfos())
		except:
			nProperties = 0
		for i in range(nProperties):
			try:
				szWord = u" " + GC.getPropertyInfo(i).getDescription()
			except:
				szWord = u" property %d" % i
			properties.append(_char(lambda i=i: GC.getPropertyInfo(i).getChar(), szWord))
		_SYMBOLS["property"] = properties
	return _SYMBOLS

_CITY_STATS = []

def _cityStats():
	"""The city stats the Cities view sorts by and shows:
	[(label, symbol, value(CyCity), format)], format "n" plain, "+" signed, "%" a percentage, "t" a change a turn.
	Every C2C property (crime, disease, ...) comes twice: its value and its change a turn."""
	if not _CITY_STATS:
		symbols = _symbols()
		def font(szSymbol, szWord):
			return _char(lambda s=szSymbol: CyGame().getSymbolID(getattr(FontSymbols, s)), u" " + szWord)
		stats = [
			(u"population", font("CITIZEN_CHAR", u"pop"), lambda c: c.getPopulation(), "n"),
			(u"happiness", symbols["happy"], lambda c: c.happyLevel() - c.unhappyLevel(0), "+"),
			(u"health", symbols["healthy"], lambda c: c.goodHealth() - c.badHealth(False), "+"),
			(u"food surplus", symbols["yield"][0], lambda c: c.foodDifference(True), "+"),
			(u"commerce", symbols["yield"][2], lambda c: c.getYieldRate(2), "n")]
		for i in range(len(COMMERCE_WORDS)):
			stats.append((COMMERCE_WORDS[i], symbols["commerce"][i], lambda c, i=i: c.getCommerceRate(i), "n"))
		stats.extend([
			(u"great people", font("GREAT_PEOPLE_CHAR", u"GP"), lambda c: c.getGreatPeopleRate(), "n"),
			(u"defense", font("DEFENSE_CHAR", u"defense"), lambda c: c.getDefenseModifier(False), "%"),
			(u"maintenance", font("BAD_GOLD_CHAR", u"upkeep"), lambda c: c.getMaintenance(), "n")])
		for i in range(len(symbols["property"])):
			try:
				szName = GC.getPropertyInfo(i).getDescription().lower()
			except:
				szName = u"property %d" % i
			stats.append((szName, symbols["property"][i], lambda c, i=i: c.getProperties().getValueByProperty(i), "n"))
			stats.append((szName + u" a turn", symbols["property"][i], lambda c, i=i: c.getProperties().getChangeByProperty(i), "t"))
		_CITY_STATS.extend(stats)
	return _CITY_STATS

def _nowText(cd, szPrefix=u""):
	"""The current order as EPD.currentText, grey; an idle city (process, empty queue) orange."""
	if cd.isIdle():
		return (GREY % szPrefix) + (ORANGE % EPD.currentText(cd))
	return GREY % (szPrefix + EPD.currentText(cd))

COMPACT_UNITS = ((1000, u"k"), (1000000, u"M"), (1000000000, u"G"))

def _compactNumber(iValue, bSign=False):
	"""A rounded value with a k/M/G suffix: 950, 1.2k, 12k, 350k, 1.5M, 4.1G; one
	decimal below 10 of a unit. bSign: a + in front of positive values."""
	szSign = u""
	if iValue < 0:
		szSign = u"-"
	elif bSign:
		szSign = u"+"
	iAbs = abs(iValue)
	iPick = -1		# the largest unit iAbs reaches; the next one where rounding makes it 1000 (999.5k is 1.0M)
	for i in range(len(COMPACT_UNITS)):
		if iAbs >= COMPACT_UNITS[i][0]:
			iPick = i
	if 0 <= iPick < len(COMPACT_UNITS) - 1 and float(iAbs) / COMPACT_UNITS[iPick][0] >= 999.5:
		iPick += 1
	if iPick < 0:
		return szSign + (u"%d" % iAbs)
	(iUnit, szUnit) = COMPACT_UNITS[iPick]
	fValue = float(iAbs) / iUnit
	if fValue < 9.95:
		return szSign + (u"%.1f%s" % (fValue, szUnit))
	return szSign + (u"%d%s" % (int(fValue + 0.5), szUnit))

def _selectedName(szName):
	"""The selected row's name: a yellow "> " and the name in yellow, as the
	selected group header shows. The table's own highlight is hidden while the row is hovered; text is not."""
	return (YELLOW % u"> ") + (YELLOW % szName)

TAG = re.compile(r"<[^>]*>")

def _plainLength(szText):
	"""How long a text reads: without its tags, an icon as 2 characters."""
	return len(TAG.sub(u"", szText)) + 2 * szText.count(u"<img")

def _amountText(ref, iValue, iDiv=1, szSuffix=u""):
	"""A change as "+3<icon>": yields and commerce green or orange by sign, happiness and health with the happy
	or unhappy (healthy, unhealthy) icon, properties uncoloured (more crime is bad, more education good). "" for 0."""
	if not iValue:
		return u""
	if iDiv == 1:
		szNumber = u"%+d" % iValue
	else:
		fValue = iValue / float(iDiv)
		if abs(fValue) < 0.05:
			return u""
		szNumber = u"%+.1f" % fValue
	szNumber += szSuffix
	symbols = _symbols()
	kind = ref[0]
	if kind in ("happy", "health"):
		(szGood, szBad) = {"happy": ("happy", "unhappy"), "health": ("healthy", "unhealthy")}[kind]
		if iValue > 0:
			return GREEN % (szNumber + symbols[szGood])
		return ORANGE % (u"+" + szNumber[1:] + symbols[szBad])
	if kind in ("property", "propname"):
		iProperty = ref[1]
		if kind == "propname":
			iProperty = GC.getInfoTypeForString(ref[1])
		szIcon = u" property"
		if 0 <= iProperty < len(symbols["property"]):
			szIcon = symbols["property"][iProperty]
		return szNumber + szIcon
	szText = szNumber + symbols[kind][ref[1]]
	if iValue > 0:
		return GREEN % szText
	return ORANGE % szText

def _effectIcon(ref):
	symbols = _symbols()
	if ref[0] == "happy":
		return symbols["happy"]
	if ref[0] == "health":
		return symbols["healthy"]
	return symbols[ref[0]][ref[1]]

def _sortValueText(iSort, iValue):
	"""A city screen sort value as icons: "+1.5<science>", "120<production> left", "+2<crime>"."""
	if iSort not in SORT_VALUES:
		return u""
	(ref, iDiv, iSign) = SORT_VALUES[iSort]
	iValue = iValue * iSign
	if iValue == 0:
		return u""
	if iSort == 1:
		return u"%d%s left" % (iValue, _symbols()["yield"][1])
	return _amountText(ref, iValue, iDiv)

def _processIds():
	return range(GC.getNumProcessInfos())

def _unitValueText(iSort, iValue):
	"""A city screen unit sort value as text: "strength 12", "cost 120" (cost comes negated: cheapest first)."""
	if iValue == 0:
		return u""
	szLabel = u""
	for (i, s) in UNIT_SORT_LIST:
		if i == iSort:
			szLabel = s
	if iSort == 1:
		return u"cost %d" % -iValue
	return u"%s %d" % (szLabel, iValue)

def _plural(n, szOne, szMany):
	if n == 1:
		return u"%d %s" % (n, szOne)
	return u"%d %s" % (n, szMany)


class CvEmpireProductionScreen:

	def __init__(self, screenID):
		self.screenID = screenID
		self.prereqDrawn = []		# the drawn prerequisite links (EPPrereq<building>): kept over a reopen, so
									# that a redraw still deletes them
		self.bActive = False
		self.iView = VIEW_IDLE
		self.iIdleGroup, self.iIdleThen, self.iIdleShow = GROUP_CITY, GROUP_NONE, 0
		self.iBldGroup, self.iBldThen, self.iBldCities = GROUP_REGION, GROUP_NONE, 0
		self.iWonGroup, self.iWonThen, self.iWonKind = GROUP_NONE, GROUP_NONE, 0
		self.iIdleMask, self.iIdleSort = 0, 0	# the city screen's filters (bits of the C2C enum) and sort (index into BUILDING_SORTS)
		self.iBldMask, self.iBldSort = 0, 0
		self.iWonMask, self.iWonSort = 0, 0
		self.iIdleDir, self.iBldDir, self.iWonDir = 0, 0, 0	# sort direction: 0 = best first, 1 = reversed
		self.iYieldMask = YIELD_MASK_DEFAULT		# bits of EFFECTS the total yield change sort counts
		self.bHelp = False			# the panel's hints are shown
		self.iCityGroup, self.iCitySort, self.iCityDir = CITY_GROUP_NONE, CITY_SORT_NAME, 0	# the Cities view
		self.iCityThen = CITY_GROUP_NONE
		self.iCityShow = 0		# the city stats shown in the rows (bits of _cityStats())
		self.statErrors = {}
		self.iCityTab = CITY_TAB_QUEUE
		self.iBuildKind = BUILD_KIND_BUILDINGS
		self.iCityCols = (1 << len(CITY_COL_LABELS)) - 1		# Now, Queue, Notes on
		self.iCityCompact = 0		# 1: numbers in the city table as 1.2k, 35M, 4.1G
		self.iChains = 0			# 1: buildings that need prerequisite buildings first are listed too
		self.iCityColOffset = 0		# the first stat column shown when they do not all fit
		self.tableRects = {}		# list table -> (x, y, w, h)
		self.tableRowData = {}		# list table -> [row data by row], as the list boxes' data1
		self.tableWidths = {}		# list table -> its column widths
		self.buildTurns = {}		# (city ID, unit) -> turns, for the Build tab's unit rows
		self.cityRowData = []		# city table row -> the row's data (city row index, header data, -1)
		self.iOptAdd = 0			# the queue optimizer also tries production buildings not yet queued
		self.bNoNeeded = False
		self.bNoChains = False		# the DLL lacks CyCity.getBuildingChains
		self.buildingNeeds = {}		# city -> {building: production still needed}, dropped with the city data		# the DLL lacks getBuildingProductionNeeded: the optimizer adds nothing
		self.bNoRanks = False		# the DLL lacks getBuildingListRanks (an older C2C DLL)
		self.iUnitMode, self.iUnitN, self.iUnitPlace = UNIT_MODE_TOTAL, 5, 0
		self.iUnitGroup, self.iUnitThen, self.iUnitMask = UNIT_GROUP_NONE, UNIT_GROUP_NONE, 0
		self.iHeroCombat = None
		self.unitMarks = ListMarks()	# marked cities of the Units view's city list (key: city ID)
		self.unitMarksKey = None
		self.bCountBox = False
		self.tooltip = None			# PythonToolTip for the filter toggles (False: not available)
		self.iUnitCities, self.iUnitMax, self.iUnitSort = 0, 0, 0
		self.iUnitDir = 0			# 1: the unit sort reversed
		self.headCounts = {}		# header row prefix -> how many head widgets it drew
		self.iUnitRegion = -1		# index into self.unitRegions, -1 = all regions (not kept: regions change)
		self.viewPrefs = None
		self.expanded = {}			# (view, group key) -> True for open groups
		self.marks = ListMarks()
		self.marksKey = None
		self.fKeyClosed = 0.0		# time.clock() when Ctrl+P closed the screen (BUG's shortcut must not reopen it)
		self.fOpened = 0.0			# time.clock() when the screen finished opening
		self.bKeyReleased = True	# P was released since the screen opened
		self.bSearchBox = False		# the search box could be made
		self._reset()

	def _reset(self):
		self.cities = {}			# city ID -> EPD.CityData
		self.cityOrder = []			# city IDs by name
		self.loadSeconds = 0.0		# the last read of city data (queues, buildings or units)
		self.citiesSeconds = 0.0	# the read of the queues when the screen opened
		self.entries = []			# list row data -> (key, building, [(city ID, building)]): one building in a group
		self.entryByKey = {}
		self.headers = {}			# header row data -> (group key, label, rows)
		self.headerByKey = {}		# group key -> (label, rows)
		self.headerText = {}		# group key -> (list row, data, indent, sign, label, rest of the text)
		self.bCityLevel = False		# a city grouping: every row is one city's building
		self.selKey = None			# key of the selected row or header
		self.selIdent = None		# what the target marks belong to
		self.groupSel = None		# (label, [(city ID, building)]) of the selection, see _syncSelection
		self.pickRows = []			# target list row data -> (city ID, building)
		self.pickMarked = {}		# marked target rows: only they get the orders
		self.pickRow = None			# the last clicked target row: the city section shows its city
		self.pickAnchor = None		# the city where a Shift+click range in the target list starts
		self.pickCityOrder = []		# the target list's rows: one per city
		self.pickByCity = {}		# city -> its (city, building) rows of the selection
		self.pickLogged = None
		self.queueCity = None		# the city whose queue the panel shows
		self.effectValues = {}		# (city ID, building) -> CyCity.getBuildingEffects
		self.baseCache = {}			# building -> its base effects as icon texts
		self.yieldTotals = {}		# (city ID, building) -> total yield change for the sort, for yieldTotalsMask
		self.iCitySel = None		# the Cities view's selected city
		self.cityMarked = {}		# its marked cities
		self.cityAnchor = None		# where a Shift+click range starts
		self.cityRows = []			# its list data -> city ID
		self.cityHeaders = {}		# header data -> (group key, members)
		self.cityRowPos = {}		# city ID -> (list row, data, indent)
		self.optCache = {}			# (city ID, also add) -> optimizer result, see _optimize
		self.optShown = None		# the city whose optimizer proposal the panel shows
		self.buildSel = {}			# the Build tab's chosen buildings
		self.buildAnchor = None
		self.buildEntries = []		# its list data -> (building, [(city ID, building)])
		self.yieldTotalsMask = None
		self.iSelRow = 0
		self.iUnit = -1				# the Units view's unit type
		self.unitRows = []			# Units list row data -> unit type
		self.unitRegions = []		# [(sort key, label)] of the Region dropdown
		self.armed = None			# (action, number of orders) waiting for its confirming click
		self.message = u""
		self.dirtyAt = None			# time.clock() after which the queues are read again
		self.touched = []			# cities whose orders were sent
		self.pending = {}			# detailed log: city ID -> (expected orders, (unit, predicted turns, bFront) or None)
		self.szSearch = u""			# the search text in effect (lower case, stripped)
		self.szSearchSeen = u""		# the box's text at the last update()
		self.fSearchAt = None		# time.clock() at which the seen text takes effect
		self.bestRank = {}			# building -> its best sort value over the listed cities
		self.ranks = None			# (city, building) -> sort value while the city screen's filters or a value sort are on
		self.unitRanks = None		# the same for (city, unit)
		self.unitHeaders = {}		# Units list header data -> group key
		self.unitCityRows = []		# Units city list row data -> city ID
		self.unitNext = {}			# city ID -> turns for its next unit of the picked type
		self.szCountSeen = u""
		self.fCountAt = None
		self.bHoverLogged = False

	def getScreen(self):
		return CyGInterfaceScreen(SCREEN_NAME, self.screenID)

	# --- open / close -----------------------------------------------------------------------------------------

	def toggle(self):
		if self.bActive:
			self.hideScreen()
		elif time.clock() - self.fKeyClosed > KEY_REOPEN_GUARD:
			self.interfaceScreen()

	def interfaceScreen(self):
		try:
			self._interfaceScreen()
		except:
			EPLog.exception("interfaceScreen")
			raise

	def _interfaceScreen(self):
		screen = self.getScreen()
		if screen.isActive():
			return
		if GC.getGame().getActivePlayer() < 0 or not EmpireProduction.isOn():
			return
		fStart = time.clock()
		if self.viewPrefs is None:
			self._loadViewPrefs()
		self._reset()
		bMessage = EmpireProduction.takeMessageFlag(GC.getGame().getActivePlayer())
		if bMessage:
			self.iView = VIEW_IDLE	# the turn-start message points here
		screen.setCloseOnEscape(True)
		screen.setForcedRedraw(True)
		screen.setDimensions(0, 0, screen.getXResolution(), screen.getYResolution())
		screen.showScreen(PopupStates.POPUPSTATE_IMMEDIATE, False)
		self.bActive = True
		self._loadCities()
		self._drawFrame()
		self._showView()
		self.fOpened = time.clock()
		self.bKeyReleased = False
		if EPLog.isOn():
			EPLog.write(u"screen opened on %s (after a turn-start message: %d); %d cities read in %.3f s, open took %.3f s" % (
				VIEW_NAMES[self.iView], bMessage, len(self.cities), self.citiesSeconds, time.clock() - fStart))

	def hideScreen(self):
		self.bActive = False
		self.getScreen().hideScreen()
		EPLog.write(u"screen closed")

	def onClose(self):
		if self.bActive:
			EPLog.write(u"screen closed (Esc)")
		self.bActive = False

	def update(self, fDelta):
		if not self.bActive:
			return
		try:
			self._pollSearch()
			self._pollCount()
			if self.tooltip and self.tooltip.bLockedTT:
				self.tooltip.handle(self.getScreen())
			if self.dirtyAt is None or time.clock() < self.dirtyAt:
				return
			self.dirtyAt = None
			ids = self.touched
			self._reloadCities(ids)
			self.touched = []
			self._verifySent(ids)
			self._showView()
		except:
			EPLog.exception("update")
			raise

	# --- view settings --------------------------------------------------------------------------------------------

	def _viewPrefsText(self):
		return u";".join([u"%s=%d" % (szKey, getattr(self, szAttr)) for (szAttr, szKey, iEnd) in VIEW_PREFS])

	def _loadViewPrefs(self):
		values = {}
		for szPair in (u"%s" % (EmpireProductionOpt.getViewPrefs() or u"")).split(u";"):
			parts = szPair.split(u"=", 1)
			if len(parts) == 2:
				try:
					values[parts[0].strip()] = int(parts[1])
				except ValueError:
					pass
		for (szAttr, szKey, iEnd) in VIEW_PREFS:
			if szKey in values and 0 <= values[szKey] < iEnd:
				setattr(self, szAttr, values[szKey])
		self.iUnitN = max(1, self.iUnitN)
		if self.iCitySort >= len(CITY_SORT_LABELS) + len(_cityStats()):
			self.iCitySort = CITY_SORT_NAME
		self.iCityShow = self.iCityShow & ((1 << len(_cityStats())) - 1)
		for szAttr in ("iIdleGroup", "iIdleThen", "iBldGroup", "iBldThen", "iWonGroup", "iWonThen"):
			if getattr(self, szAttr) == GROUP_BUILDING:	# no longer a grouping: a row is a building
				setattr(self, szAttr, GROUP_NONE)
		self.viewPrefs = self._viewPrefsText()

	def _saveViewPrefs(self):
		szPrefs = self._viewPrefsText()
		if self.viewPrefs is None or szPrefs == self.viewPrefs:
			return
		self.viewPrefs = szPrefs
		EmpireProductionOpt.setViewPrefs(szPrefs)
		import BugOptions
		BugOptions.write()

	# --- game data ------------------------------------------------------------------------------------------------

	def _region(self, city):
		(iBody, szLabel) = _player().getJobRegion(city.getX(), city.getY())
		if iBody < 0 or not szLabel:
			return ((1, u""), REGION_NONE)
		# Plasma and interstellar plots count as one Interstellar Space: every plasma or interstellar body is one region
		szLower = szLabel.lower()
		for szPrefix in REGION_INTERSTELLAR_PREFIXES:
			if szLower.startswith(szPrefix):
				szLabel = REGION_INTERSTELLAR
				break
		return ((0, szLabel), szLabel)

	def _loadCities(self):
		fStart = time.clock()
		self.cities = {}
		self.buildingNeeds = {}
		for city in _player().cities():
			cd = EPD.CityData(city, self._region(city))
			self.cities[cd.id] = cd
		order = [(cd.name, cd.id) for cd in self.cities.values()]
		order.sort()
		self.cityOrder = [i for (szName, i) in order]
		self.loadSeconds = time.clock() - fStart
		self.citiesSeconds = self.loadSeconds
		if EPLog.isOn():
			self._logCities()

	def _logCities(self):
		"""Detailed log: every city's queue with the projected finish turns, checked against the game's own turns for
		the current order (CyCity.getProductionTurnsLeft)."""
		lines = [u"cities (production a turn, overflow, food for food units; queue with projected finish turns):"]
		iChecked = 0
		iOff = 0
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			szCheck = u""
			if cd.orders and cd.orders[0][0] != EPD.ORDER_MAINTAIN:
				iGame = self._city(iCity).getProductionTurnsLeft()
				iOurs = cd.schedule()[0][0]
				iChecked += 1
				if iGame != iOurs:
					iOff += 1
					szCheck = u" - MISMATCH current order: game %d turns, projection %s" % (iGame, iOurs)
			stranded = EPD.strandedPositions(cd.orders)
			if stranded:
				szCheck += u" - STRANDED behind a process: %s" % EPLog.ordersText([cd.orders[i] for i in stranded])
			lines.append(u"  %s [%s]: %d/t, overflow %d, food %d; %s%s" % (cd.name, cd.region[1], cd.perTurn, cd.overflow,
				cd.foodExtra, EPLog.scheduleText(cd), szCheck))
		lines.append(u"current orders checked against the game: %d, mismatches: %d" % (iChecked, iOff))
		EPLog.write(lines)

	def _reloadCities(self, ids):
		# After orders went out: their queues (and what they can build: a queued building is no longer offered)
		player = _player()
		for iCity in ids:
			city = player.getCity(iCity)
			if city is None:
				if iCity in self.cities:
					del self.cities[iCity]
				continue
			self.cities[iCity] = EPD.CityData(city, self._region(city))
			self.buildingNeeds.pop(iCity, None)
		self.cityOrder = [i for i in self.cityOrder if i in self.cities]
		self.optCache = {}

	def _city(self, iCity):
		return _player().getCity(iCity)

	# --- detailed log: what was sent and what the game made of it -----------------------------------------------

	def _logSend(self, cd, steps, szItems, unitCheck=None):
		"""Detailed log: one city's orders as they go out; remembers the queue they should leave."""
		if not EPLog.isOn():
			return
		expected = EPD.simulatePlan(cd.orders, steps)
		self.pending[cd.id] = (expected, unitCheck)
		EPLog.write([u"  %s: %s" % (cd.name, szItems),
			u"    before: %s" % EPLog.scheduleText(cd),
			u"    messages: %s" % EPLog.stepsText(steps),
			u"    expected: %s" % EPLog.ordersText(expected)])

	def _verifySent(self, ids):
		"""Detailed log: the queues the game reports once the orders went out, against what was expected."""
		if not self.pending:
			return
		lines = [u"after the orders (queues read again):"]
		iBad = 0
		for iCity in ids:
			if iCity not in self.pending:
				continue
			(expected, unitCheck) = self.pending[iCity]
			del self.pending[iCity]
			cd = self.cities.get(iCity)
			if cd is None:
				lines.append(u"  city %d: gone" % iCity)
				continue
			actual = [(o[0], o[1]) for o in cd.orders]
			szState = u"OK"
			if actual != expected:
				szState = u"MISMATCH, expected %s" % EPLog.ordersText(expected)
				iBad += 1
			lines.append(u"  %s: %s - %s" % (cd.name, EPLog.scheduleText(cd), szState))
			stranded = EPD.strandedPositions(cd.orders)
			if stranded:
				iBad += 1
				lines.append(u"  %s: STRANDED behind a process: %s" % (cd.name, EPLog.ordersText([cd.orders[i] for i in stranded])))
			if unitCheck is not None:
				(iUnit, predicted, bFront) = unitCheck
				positions = cd.queuedPositions(EPD.ORDER_TRAIN, iUnit)
				if bFront:
					positions = positions[:len(predicted)]
				else:
					positions = positions[len(positions) - len(predicted):]
				finishes = cd.schedule()[0]
				actualTurns = [finishes[i] for i in positions]
				szUnits = u"OK"
				if actualTurns != predicted:
					szUnits = u"MISMATCH"
					iBad += 1
				lines.append(u"  %s: %s predicted in turns %s, the queue gives %s - %s" % (cd.name,
					GC.getUnitInfo(iUnit).getDescription(), predicted, actualTurns, szUnits))
			if cd.orders and cd.orders[0][0] != EPD.ORDER_MAINTAIN:
				city = self._city(iCity)
				if city is not None:
					iGame = city.getProductionTurnsLeft()
					if iGame != cd.schedule()[0][0]:
						iBad += 1
						lines.append(u"  %s: MISMATCH current order: game %d turns, projection %s" % (cd.name, iGame, cd.schedule()[0][0]))
		lines.append(u"problems: %d" % iBad)
		EPLog.write(lines)

	def _ensureBuildings(self, ids):
		fStart = time.clock()
		bRead = False
		for iCity in ids:
			cd = self.cities[iCity]
			if cd.buildings is None:
				cd.loadBuildings(self._city(iCity))
				bRead = True
			if self.iChains and not self.bNoChains and cd.chains is None:
				# Buildings that lack only prerequisite buildings join the list, with the turns of the whole chain
				city = self._city(iCity)
				try:
					chains = cd.loadChains(city)
				except AttributeError:
					self.bNoChains = True
					EPLog.write(u"prerequisite chains: the DLL lacks CyCity.getBuildingChains")
					continue
				queued = cd.queuedBuildings()
				for (iBuilding, links) in chains.items():
					clash = [b for b in links + (iBuilding,) if EPD.exclusiveWith(b, queued) is not None]
					if clash:
						cd.excluded[iBuilding] = EPD.exclusiveWith(clash[0], queued)
						continue
					if iBuilding not in cd.buildings:
						cd.buildings[iBuilding] = cd.chainTurns(city, iBuilding)
				cd.rankCache = {}
				bRead = True
		if bRead:
			self.loadSeconds = time.clock() - fStart

	def _ensureUnits(self):
		fStart = time.clock()
		bRead = False
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			if cd.units is None:
				cd.loadUnits(self._city(iCity))
				bRead = True
		if bRead:
			self.loadSeconds = time.clock() - fStart

	def _idleIds(self):
		return [i for i in self.cityOrder if self.cities[i].isIdle()]

	def _newOf(self, iCity):
		return EmpireProduction.newBuildings(GC.getGame().getActivePlayer(), iCity)

	# --- frame ----------------------------------------------------------------------------------------------------

	def _drawFrame(self):
		screen = self.getScreen()
		W = screen.getXResolution()
		H = screen.getYResolution()
		self.W, self.H = W, H
		wLeftPanel = (W * 58) // 100
		# The left panel's content (from x 12) ends 12 px inside the frame (x 4 to wLeftPanel + 12)
		self.leftW = wLeftPanel - 12
		self.xR = wLeftPanel + 24
		self.rightW = W - self.xR - 12
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		screen.addDDSGFC("EPBackground", CyArtFileMgr().getInterfaceArtInfo("SCREEN_BG_OPAQUE").getPath(), 0, 0, W, H, eWidGen, -1, -1)
		screen.addPanel("EPTopPanel", u"", u"", True, False, 0, 0, W, 64, PanelStyles.PANEL_STYLE_TOPBAR)
		screen.setLabel("EPTitle", "Background", u"<font=4b>Empire Production</font>", 1<<0, 16, 8, 0, eFont, eWidGen, -1, -1)
		szClose = u"<font=3>" + (LINK % u"Close (Ctrl+P / Esc)") + u"</font>"
		screen.setText("EPClose", "Background", szClose, 1<<1, W - 16, 10, 0, eFont, eWidGen, -1, -1)
		screen.addPanel("EPLeftPanel", u"", u"", True, False, 4, 70, wLeftPanel + 8, H - 78, PanelStyles.PANEL_STYLE_MAIN)
		screen.addPanel("EPRightPanel", u"", u"", True, False, self.xR - 8, 70, self.rightW + 16, H - 78, PanelStyles.PANEL_STYLE_MAIN)

	# --- search --------------------------------------------------------------------------------------------------

	def _drawSearch(self, x, y, w):
		"""The search box above the list (inline, in every view; it keeps its text across views)."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		szLabel = u"<font=2>Search:</font>"
		szClear = u"<font=2>" + (LINK % u"clear") + u"</font>"
		wLabel = CyInterface().determineWidth(szLabel) + 8
		wClear = CyInterface().determineWidth(szClear) + 8
		screen.setLabel("EPSearchLabel", "Background", szLabel, 1<<0, x, y + 6, 0, eFont, eWidGen, -1, -1)
		try:
			screen.addEditBoxGFC("EPSearch", x + wLabel, y, w - wLabel - wClear, 28, eWidGen, -1, -1, eFont)
			screen.setActivation("EPSearch", ActivationTypes.ACTIVATE_NORMAL)
			screen.setEditBoxMaxCharCount("EPSearch", 40, 32)
			screen.setEditBoxString("EPSearch", self.szSearchSeen)
			self.bSearchBox = True
		except:
			self.bSearchBox = False
			EPLog.exception("search box")
		screen.setText("EPSearchClear", "Background", szClear, 1<<1, x + w, y + 6, 0, eFont, eWidGen, -1, -1)

	def _pollSearch(self):
		if not self.bSearchBox:
			return
		szText = _unicode(self.getScreen().getEditBoxString("EPSearch"))
		fNow = time.clock()
		if szText != self.szSearchSeen:
			self.szSearchSeen = szText
			self.fSearchAt = fNow + SEARCH_DELAY
			return
		if self.fSearchAt is None or fNow < self.fSearchAt:
			return
		self.fSearchAt = None
		self._setSearch(szText)

	def _setSearch(self, szText):
		szSearch = szText.strip().lower()
		if szSearch == self.szSearch:
			return
		fStart = time.clock()
		self.szSearch = szSearch
		self.armed = None
		self.message = u""
		if self.iView == VIEW_UNITS:
			self._fillUnitList()
			iRows = len(self.unitRows)
		elif self.iView == VIEW_CITIES:
			self._fillCityList()
			iRows = len(self.cityRows)
		else:
			self.groupSel = None
			self._fillList()
			self._drawActions()
			iRows = self.iShown
		EPLog.write(u"search \"%s\": %d rows in %.3f s" % (self.szSearch, iRows, time.clock() - fStart))

	def _matches(self, szName):
		return not self.szSearch or self.szSearch in szName.lower()

	def _drawViewLinks(self):
		screen = self.getScreen()
		x = 300
		for i in range(len(VIEW_LINKS)):
			szName = VIEW_NAMES[i]
			if i == VIEW_IDLE:
				szName += u" (%d)" % len(self._idleIds())
			if i == self.iView:
				szText = u"<font=3b>" + (YELLOW % szName) + u"</font>"
			else:
				szText = u"<font=3>" + (LINK % szName) + u"</font>"
			screen.setText(VIEW_LINKS[i], "Background", szText, 1<<0, x, 12, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
			x += CyInterface().determineWidth(szText) + 28

	# The widgets each view creates; _showView deletes the other views' ones
	VIEW_WIDGETS = tuple(["EPBFlt" + str(f[0]) for f in BUILDING_FILTERS] + ["EPUFlt" + str(f[0]) for f in UNIT_FILTERS]) + (
		"EPBFltPanel", "EPUFltPanel", "EPSearchLabel", "EPSearch", "EPSearchClear", "EPGroup", "EPThen", "EPFilter", "EPSort", "EPList", "EPExpandAll", "EPCollapseAll", "EPChains",
		"EPSortDir", "EPUGroup", "EPUThen", "EPUSort", "EPUnits") + tuple(["EPYld" + str(i) for i in range(len(EFFECTS))]) + PANEL_WIDGETS + UNIT_RIGHT_WIDGETS + CITY_WIDGETS + BUILD_TAB_WIDGETS

	def _showView(self):
		fStart = time.clock()
		screen = self.getScreen()
		for szName in self.VIEW_WIDGETS:
			screen.deleteWidget(szName)
		for i in range(len(_cityStats())):
			screen.deleteWidget("EPCStat" + str(i))
		self._deleteHeads()
		for iProcess in _processIds():
			screen.deleteWidget("EPProc" + str(iProcess))
			screen.deleteWidget("EPTProc" + str(iProcess))
		self._deletePrereqs(screen)
		self._drawViewLinks()
		if self.iView == VIEW_UNITS:
			self._drawUnitsView()
		elif self.iView == VIEW_CITIES:
			self._drawCitiesView()
		else:
			self._drawListView()
		if EPLog.isOn():
			self._logView(time.clock() - fStart)

	def _logView(self, fSeconds):
		if self.iView == VIEW_UNITS:
			szUnit = u"none"
			if self.iUnit >= 0:
				szUnit = GC.getUnitInfo(self.iUnit).getDescription()
			szSettings = u"unit %s, %s, count %d, %s, %s, filters %s, sort %s" % (szUnit, UNIT_MODES[self.iUnitMode], self.iUnitN,
				UNIT_GROUP_LABELS[self.iUnitGroup], UNIT_THEN_LABELS[self.iUnitThen], self._unitFilterNames() or u"off",
				UNIT_SORT_LIST[self.iUnitSort][1])
			iRows = len(self.unitRows)
		elif self.iView == VIEW_CITIES:
			szSettings = u"%s, %s" % (CITY_GROUP_LABELS[self.iCityGroup], self._citySortLabel(self.iCitySort))
			iRows = len(self.cityRows)
		else:
			(iGroup, iThen, iFilter, filterLabels) = self._groupSettings()
			(iMask, iSortPos) = self._filterSort()
			szSettings = u"%s, %s, %s, filters %s, sort %s" % (GROUP_LABELS[iGroup], THEN_LABELS[iThen], filterLabels[iFilter],
				self._filterNames(iMask) or u"off", BUILDING_SORTS[iSortPos][1])
			iRows = getattr(self, "iShown", 0)
		EPLog.write(u"view %s (%s): %d rows; drawn in %.3f s, of which reading city data %.3f s" % (VIEW_NAMES[self.iView],
			szSettings, iRows, fSeconds, self.loadSeconds))

	# --- the three list views -------------------------------------------------------------------------------------

	def _levels(self):
		"""The header levels of the shown list view; "building" is no level: a row is a building."""
		if self.iView == VIEW_IDLE:
			levels = _levelsOf(self.iIdleGroup, self.iIdleThen, GROUP_NONE)
		elif self.iView == VIEW_BUILDINGS:
			levels = _levelsOf(self.iBldGroup, self.iBldThen, GROUP_NONE)
		else:
			levels = _levelsOf(self.iWonGroup, self.iWonThen, GROUP_NONE)
		return [g for g in levels if g != GROUP_BUILDING]

	def _groupSettings(self):
		"""(group, then, filter, filter labels) of the shown list view."""
		if self.iView == VIEW_IDLE:
			return (self.iIdleGroup, self.iIdleThen, self.iIdleShow, IDLE_SHOW)
		if self.iView == VIEW_BUILDINGS:
			return (self.iBldGroup, self.iBldThen, self.iBldCities, BUILDING_CITIES)
		return (self.iWonGroup, self.iWonThen, self.iWonKind, WONDER_KINDS)

	def _setGroupSetting(self, szName, iValue):
		attrs = {VIEW_IDLE: ("iIdleGroup", "iIdleThen", "iIdleShow"), VIEW_BUILDINGS: ("iBldGroup", "iBldThen", "iBldCities"),
			VIEW_WONDERS: ("iWonGroup", "iWonThen", "iWonKind")}[self.iView]
		setattr(self, attrs[list(("EPGroup", "EPThen", "EPFilter")).index(szName)], iValue)	# tuple.index: Python 2.6

	def _filterSort(self):
		"""(filter bits, index into BUILDING_SORTS) of the shown list view (or the Build tab's)."""
		iView = self._settingsView()
		if iView == VIEW_IDLE:
			return (self.iIdleMask, self.iIdleSort)
		if iView == VIEW_BUILDINGS:
			return (self.iBldMask, self.iBldSort)
		return (self.iWonMask, self.iWonSort)

	def _settingsView(self):
		"""The list view whose filters and sort apply: the Cities view's Build tab uses the Buildings or the Wonders
		view's."""
		if self.iView == VIEW_CITIES:
			if self.iBuildKind == BUILD_KIND_WONDERS:
				return VIEW_WONDERS
			return VIEW_BUILDINGS
		return self.iView

	def _sortDir(self):
		return {VIEW_IDLE: self.iIdleDir, VIEW_BUILDINGS: self.iBldDir}.get(self._settingsView(), self.iWonDir)

	def _flipSortDir(self):
		szAttr = {VIEW_IDLE: "iIdleDir", VIEW_BUILDINGS: "iBldDir"}.get(self._settingsView(), "iWonDir")
		setattr(self, szAttr, 1 - getattr(self, szAttr))

	def _setFilterSort(self, iMask, iSortPos):
		iView = self._settingsView()
		if iView == VIEW_IDLE:
			(self.iIdleMask, self.iIdleSort) = (iMask, iSortPos)
		elif iView == VIEW_BUILDINGS:
			(self.iBldMask, self.iBldSort) = (iMask, iSortPos)
		else:
			(self.iWonMask, self.iWonSort) = (iMask, iSortPos)

	def _filterNames(self, iMask):
		return u", ".join([f[3] for f in BUILDING_FILTERS if iMask & (1 << f[0])])

	def _drawFilterRow(self, szPrefix, x, y, w, filters, iMask):
		"""The city screen's icon row of filter toggles (as CvMainInterface): one checkbox per filter, named szPrefix +
		its C2C enum value (the exe hands the number back as the ID); several on = a row must pass them all."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		szPanel = szPrefix + "Panel"
		for f in filters:
			screen.deleteWidget(szPrefix + str(f[0]))
		screen.deleteWidget(szPanel)
		screen.addScrollPanel(szPanel, u"", x, y - 9, w, 17, PanelStyles.PANEL_STYLE_EMPTY)
		screen.setStyle(szPanel, "ScrollPanel_CityTabFilter_Style")
		szHilite = CyArtFileMgr().getInterfaceArtInfo("BUTTON_HILITE_SQUARE").getPath()
		xBtn = -1
		for (iBit, szArt, szKey, szLabel) in filters:
			if szArt.startswith("Art/"):
				szPath = szArt
			else:
				szPath = CyArtFileMgr().getInterfaceArtInfo(szArt).getPath()
			szName = szPrefix + str(iBit)
			screen.addCheckBoxGFCAt(szPanel, szName, szPath, szHilite, xBtn, 1, FILTER_SIZE, FILTER_SIZE, eWidGen, 1, 2,
				ButtonStyles.BUTTON_STYLE_LABEL, False)
			screen.setState(szName, (iMask & (1 << iBit)) != 0)
			xBtn += FILTER_SIZE

	def _filterTooltip(self, szName, iBit):
		"""The city screen's own tooltip text of a filter toggle."""
		if szName == "EPBFlt":
			(filters, szBase) = (BUILDING_FILTERS, "TXT_KEY_LIST_BUILDING_FILTER_")
		else:
			(filters, szBase) = (UNIT_FILTERS, "TXT_KEY_LIST_UNIT_FILTER_")
		for f in filters:
			if f[0] == iBit:
				return CyTranslator().getText(szBase + f[2], ())
		return u""

	def _tooltip(self):
		if self.tooltip is None:
			try:
				import PythonToolTip
				self.tooltip = PythonToolTip.PythonToolTip()
			except:
				EPLog.exception("tooltip")
				self.tooltip = False
		return self.tooltip

	def _drawFilterSort(self):
		"""The city screen's filters (an icon row) and below it the sort row."""
		(iMask, iSortPos) = self._filterSort()
		self._drawFilterRow("EPBFlt", 12, self.filterY, self.leftW, BUILDING_FILTERS, iMask)
		self._drawSortRow()

	def _drawSortRow(self):
		"""Sort pull-down, its direction and, for the total yield change, which yields count."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		(iMask, iSortPos) = self._filterSort()
		iSort = BUILDING_SORTS[iSortPos][0]
		wBox = (self.sortW - 24) // 3
		y = self.filterY + 36
		for szWidget in ("EPSort", "EPSortDir") + tuple(["EPYld" + str(i) for i in range(len(EFFECTS))]):
			screen.deleteWidget(szWidget)
		screen.addDropDownBoxGFC("EPSort", self.sortX, y, wBox, eWidGen, -1, -1, eFont)
		for i in range(len(BUILDING_SORTS)):
			screen.addPullDownString("EPSort", u"Sort: " + BUILDING_SORTS[i][1], i, i, i == iSortPos)
		x = self.sortX + wBox + 10
		szDir = SORT_DIRECTIONS.get(iSort, (u"highest first", u"lowest first"))[self._sortDir()]
		szDir = u"<font=2>" + (LINK % szDir) + u"</font>"
		screen.setText("EPSortDir", "Background", szDir, 1<<0, x, y + 6, 0, eFont, eWidGen, -1, -1)
		x += 110
		if iSort == SORT_YIELD:
			for i in range(len(EFFECTS)):
				szIcon = _effectIcon(EFFECTS[i][0])
				if self.iYieldMask & (1 << i):
					szText = YELLOW % (u"[" + szIcon + u"]")
				else:
					szText = GREY % (u" " + szIcon + u" ")
				screen.setText("EPYld" + str(i), "Background", u"<font=3>" + szText + u"</font>", 1<<0, x, y + 4, 0, eFont,
					eWidGen, -1, -1)
				x += 30

	def _drawListView(self):
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		(iGroup, iThen, iFilter, filterLabels) = self._groupSettings()
		x0 = 12
		y = 80
		wBox = (self.leftW - 24) // 3
		screen.addDropDownBoxGFC("EPGroup", x0, y, wBox, eWidGen, -1, -1, eFont)
		for i in range(len(GROUP_LABELS)):
			if i != GROUP_BUILDING:		# the row is the building
				screen.addPullDownString("EPGroup", GROUP_LABELS[i], i, i, i == iGroup)
		screen.addDropDownBoxGFC("EPThen", x0 + wBox + 12, y, wBox, eWidGen, -1, -1, eFont)
		for i in range(len(THEN_LABELS)):
			if i != GROUP_BUILDING:
				screen.addPullDownString("EPThen", THEN_LABELS[i], i, i, i == iThen)
		screen.addDropDownBoxGFC("EPFilter", x0 + 2 * (wBox + 12), y, self.leftW - 2 * (wBox + 12), eWidGen, -1, -1, eFont)
		for i in range(len(filterLabels)):
			screen.addPullDownString("EPFilter", filterLabels[i], i, i, i == iFilter)
		y += 36
		self.filterY = y
		(self.sortX, self.sortW) = (x0, self.leftW)
		self._drawFilterSort()		# the filter icons, below them the sort, its direction and the yields of the total
		y += 36
		xSearch = x0 + wBox + 130 + 30 * len(EFFECTS)
		self._drawSearch(xSearch, y, self.leftW - xSearch)
		y += 36
		if self._levels():
			szAll = u"<font=2>" + (LINK % u"Expand all") + u"</font>"
			screen.setText("EPExpandAll", "Background", szAll, 1<<0, x0, y, 0, eFont, eWidGen, -1, -1)
			screen.setText("EPCollapseAll", "Background", u"<font=2>" + (LINK % u"Collapse all") + u"</font>", 1<<0,
				x0 + CyInterface().determineWidth(szAll) + 20, y, 0, eFont, eWidGen, -1, -1)
		if self.iView in (VIEW_BUILDINGS, VIEW_WONDERS):
			screen.setText("EPChains", "Background", u"<font=2>%s</font>" % (LINK % self._chainsLabel()), 1<<1,
				x0 + self.leftW, y, 0, eFont, eWidGen, -1, -1)
		y += 24
		self.listY = y
		self._addListTable("EPList", x0, y, self.leftW, self.H - y - 16)
		self._fillList()
		self._drawActions()

	def _loadRanks(self, ids):
		"""self.ranks for the shown view: (city, building) -> sort value of the pairs the city screen's filters keep, or
		None while no filter and no value sort is on (or the DLL cannot tell)."""
		self.ranks = None
		(iMask, iSortPos) = self._filterSort()
		iSort = BUILDING_SORTS[iSortPos][0]
		if self.bNoRanks or (iMask == 0 and iSort <= 0):
			return
		fStart = time.clock()
		ranks = {}
		try:
			for iCity in ids:
				cd = self.cities[iCity]
				for (iBuilding, iValue) in cd.loadRanks(self._city(iCity), iMask, max(iSort, 0)).items():
					ranks[(iCity, iBuilding)] = iValue
		except AttributeError:
			self.bNoRanks = True	# _drawInfo says so
			EPLog.exception("ranks")
			return
		self.ranks = ranks
		fSeconds = time.clock() - fStart
		self.loadSeconds += fSeconds
		if EPLog.isOn():
			EPLog.write(u"city screen filters %s, sort %s: %d of the pairs kept, %d cities, %.3f s" % (
				self._filterNames(iMask) or u"off", BUILDING_SORTS[iSortPos][1], len(ranks), len(ids), fSeconds))

	def _sortKey(self, iCity, iBuilding, szName, szCity, bNew):
		"""The order of the rows within a group: by the view's sort."""
		iSort = BUILDING_SORTS[self._filterSort()[1]][0]
		iTurns = self.cities[iCity].buildings[iBuilding]
		if iSort == SORT_NAME:
			return (szName, iTurns, szCity)
		if iSort == SORT_YIELD:
			return (-self._yieldTotal((iCity, iBuilding)), iTurns, szName, szCity)
		if iSort > 0 and self.ranks is not None:
			return (-self._rankValue((iCity, iBuilding)), iTurns, szName, szCity)
		if self.iView == VIEW_IDLE:
			return (not bNew, iTurns, szName, szCity)
		return (iTurns, szCity, szName)

	def _yieldTotal(self, row):
		"""The building's change of the counted yields in the city: science, gold, culture and espionage count as
		their commerce, happiness and health one each."""
		if self.yieldTotalsMask != self.iYieldMask:
			self.yieldTotals = {}
			self.yieldTotalsMask = self.iYieldMask
		if row not in self.yieldTotals:
			values = self._chainEffectValues(row)
			fTotal = 0.0
			if values is not None:
				for i in range(len(EFFECTS)):
					if self.iYieldMask & (1 << i):
						fTotal += values[i] / float(EFFECTS[i][1])
			self.yieldTotals[row] = fTotal
		return self.yieldTotals[row]

	def _chainEffectValues(self, row):
		"""The value gain of the entire chain: the building's effect values plus
		those of the prerequisites End of the queue adds with it (each on its own: a later link's percentages do not
		see the earlier links' gains). The Effects column keeps the building's own."""
		values = self._effectValues(row)
		links = self._chainOf(row[0], row[1])
		if values is None or not links:
			return values
		values = list(values)
		for iBuilding in links:
			more = self._effectValues((row[0], iBuilding))
			if more is not None:
				for i in range(min(len(values), len(more))):
					values[i] += more[i]
		return values

	def _rankValue(self, row):
		"""The row's value of the city screen's sort: with its chain's links, read without the filters (a link
		the filters hide still comes along)."""
		iValue = self.ranks[row]
		links = self._chainOf(row[0], row[1])
		if links:
			iSort = max(BUILDING_SORTS[self._filterSort()[1]][0], 0)
			try:
				every = self.cities[row[0]].loadRanks(self._city(row[0]), 0, iSort)
			except AttributeError:
				every = {}
			for iBuilding in links:
				iValue += every.get(iBuilding, 0)
		return iValue

	def _yieldNames(self):
		return u", ".join([EFFECTS[i][2] for i in range(len(EFFECTS)) if self.iYieldMask & (1 << i)]) or u"nothing"

	def _entryValueText(self, members):
		"""The row's best value of a value sort: "best +2<food>", "best +12.5 total"."""
		iSort = BUILDING_SORTS[self._filterSort()[1]][0]
		szValue = u""
		if iSort == SORT_YIELD:
			if not members:
				return u""
			best = members[0]
			for m in members:
				if self._yieldTotal(m) > self._yieldTotal(best):
					best = m
			fBest = self._yieldTotal(best)
			if abs(fBest) < 0.05:
				return u""
			# the counted changes of the best city as icons, the total only when several add up
			values = self._chainEffectValues(best)
			parts = []
			if values is not None:
				for i in range(min(len(EFFECTS), len(values))):
					if self.iYieldMask & (1 << i):
						szPart = _amountText(EFFECTS[i][0], values[i], EFFECTS[i][1])
						if szPart:
							parts.append(szPart)
			szValue = u" ".join(parts)
			if len(parts) != 1:
				szTotal = u"%+.1f total" % fBest
				if fBest > 0:
					szTotal = GREEN % szTotal
				else:
					szTotal = ORANGE % szTotal
				if parts:
					szValue += u" = " + szTotal
				else:
					szValue = szTotal
			if self._chainOf(best[0], best[1]):
				szValue += GREY % u" (chain)"
		elif iSort > 0 and self.ranks is not None:
			values = [(self._rankValue(m), m) for m in members if m in self.ranks]
			if values:
				values.sort()
				szValue = _sortValueText(iSort, values[-1][0])
				if self._chainOf(values[-1][1][0], values[-1][1][1]):
					szValue += GREY % u" (chain)"
		if szValue and len(members) > 1:
			szValue = u"best " + szValue
		return szValue

	def _chainsLabel(self):
		if self.bNoChains:
			return u"Prerequisite chains: need the Empire Production DLL"
		if self.iChains:
			return u"Prerequisite chains: shown"
		return u"Prerequisite chains: hidden"

	def _toggleChains(self):
		"""Lists the buildings with prerequisite chains, or no longer: the city data drop the merged entries."""
		self.iChains = 1 - self.iChains
		self.yieldTotalsMask = None		# the totals count the chains
		for cd in self.cities.values():
			if cd.chains:
				cd.buildings = None
				cd.rankCache = {}
			cd.chains = None
		self._showView()

	def _chainOf(self, iCity, iBuilding):
		"""The prerequisite buildings queued before the building, or None if it needs none."""
		cd = self.cities.get(iCity)
		if not self.iChains or cd is None or not cd.chains:
			return None
		return cd.chains.get(iBuilding)

	def _frontChainOf(self, iCity, iBuilding):
		"""The prerequisite buildings put in front of it at the front of the queue, queued ones included."""
		if self._chainOf(iCity, iBuilding) is None:
			return None
		return self.cities[iCity].frontChains.get(iBuilding)

	def _chainMark(self, members):
		"""" (+2 prerequisites)" when every row of the entry needs a chain, else in how many cities it does."""
		counts = [len(self._chainOf(c, b)) for (c, b) in members if self._chainOf(c, b) is not None]
		if counts and len(counts) == len(members):
			if not max(counts):
				return GREY % u" (after its queued prerequisites)"
			return self._chainText(counts)
		if counts:
			return GREY % (u" (prerequisites first in %s)" % _plural(len(counts), u"city", u"cities"))
		return u""

	def _chainText(self, counts):
		"""" (+2 prerequisites)" for the chain lengths of the rows."""
		(iLow, iHigh) = (min(counts), max(counts))
		szCount = u"%d" % iLow
		if iHigh > iLow:
			szCount = u"%d-%d" % (iLow, iHigh)
		if iHigh == 1:
			return GREY % (u" (+%s prerequisite)" % szCount)
		return GREY % (u" (+%s prerequisites)" % szCount)

	def _pairRows(self):
		"""[(city ID, building)] of the shown view, before grouping, in the order they are listed within a group."""
		rows = []
		if self.iView == VIEW_IDLE:
			ids = self._idleIds()
			self._ensureBuildings(ids)
			self._loadRanks(ids)
			for iCity in ids:
				cd = self.cities[iCity]
				new = self._newOf(iCity)
				for iBuilding in cd.buildings.keys():
					bNew = iBuilding in new
					if self.iIdleShow == 1 and not bNew:
						continue
					szName = GC.getBuildingInfo(iBuilding).getDescription()
					if not self._matches(szName) or (self.ranks is not None and (iCity, iBuilding) not in self.ranks):
						continue
					rows.append((self._sortKey(iCity, iBuilding, szName, cd.name, bNew), (iCity, iBuilding)))
		else:
			ids = self.cityOrder
			if self.iView == VIEW_BUILDINGS and self.iBldCities == 1:
				ids = self._idleIds()
			self._ensureBuildings(ids)
			self._loadRanks(ids)
			iKind = WONDER_KIND_FILTER[self.iWonKind]
			for iCity in ids:
				cd = self.cities[iCity]
				for iBuilding in cd.buildings.keys():
					bWonder = EPD.isWonder(iBuilding)
					if self.iView == VIEW_BUILDINGS and bWonder:
						continue
					if self.iView == VIEW_WONDERS and (not bWonder or (iKind is not None and EPD.buildingKind(iBuilding) != iKind)):
						continue
					szName = GC.getBuildingInfo(iBuilding).getDescription()
					if not self._matches(szName) or (self.ranks is not None and (iCity, iBuilding) not in self.ranks):
						continue
					rows.append((self._sortKey(iCity, iBuilding, szName, cd.name, False), (iCity, iBuilding)))
		fStart = time.clock()
		rows.sort()
		if BUILDING_SORTS[self._filterSort()[1]][0] == SORT_YIELD and EPLog.isOn():
			EPLog.write(u"total yield change (%s) of %d pairs: %.3f s" % (self._yieldNames(), len(rows), time.clock() - fStart))
		if self._sortDir():
			rows.reverse()
		self.bestRank = {}
		if self.ranks is not None:
			for (key, (iCity, iBuilding)) in rows:
				iValue = self._rankValue((iCity, iBuilding))
				if iBuilding not in self.bestRank or iValue > self.bestRank[iBuilding]:
					self.bestRank[iBuilding] = iValue
		return [r[1] for r in rows]

	def _groupOf(self, row, iGrouping):
		(iCity, iBuilding) = row
		if iGrouping == GROUP_CITY:
			cd = self.cities[iCity]
			return ((cd.name, iCity), cd.name)
		if iGrouping == GROUP_BUILDING:
			szName = GC.getBuildingInfo(iBuilding).getDescription()
			iRank = 0
			if BUILDING_SORTS[self._filterSort()[1]][0] > 0:
				iRank = -self.bestRank.get(iBuilding, 0)	# a value sort: the best building first
			if self.iView == VIEW_WONDERS:
				return ((EPD.buildingKind(iBuilding), iRank, szName, iBuilding), szName)
			return ((iRank, szName, iBuilding), szName)
		return self.cities[iCity].region

	def _fillList(self):
		screen = self.getScreen()
		self._clearListTable("EPList")
		levels = self._levels()
		dataKey = (self.iView, tuple(levels), self._groupSettings()[2], GC.getGame().getGameTurn(), self.szSearch,
			self._filterSort()[0])
		if self.marksKey != dataKey:
			self.marks.clear()
			self.pickMarked = {}
			self.marksKey = dataKey
		self.marks.beginFill()
		self.entries = []
		self.entryByKey = {}
		self.headers = {}
		self.headerByKey = {}
		self.headerText = {}
		self.iHeaderData = HEADER_DATA
		self.iRow = 0
		self.iSelRow = 0
		self.queued = self._queuedBuildings()
		self.levelSet = levels
		self.bCityLevel = GROUP_CITY in levels
		self._tableAppend("EPList", GREY % u"- click a row to select it -", WidgetTypes.WIDGET_GENERAL, -1, 0)
		pairs = self._pairRows()
		self.iShown = len(pairs)
		if not pairs:
			self._tableAppend("EPList", GREY % self._emptyText(), WidgetTypes.WIDGET_GENERAL, -1, 0)
		def groupFn(iGrouping):
			def groups(items):
				bySize = None
				if iGrouping == GROUP_REGION:
					bySize = len
				return _groupBy(items, lambda row: self._groupOf(row, iGrouping), bySize)
			return groups
		levelFns = [(g, groupFn(g)) for g in levels]
		self._emitGroups(pairs, levelFns, self._header, None, (), 0, self._emitEntries)
		if self.iSelRow > 0:
			screen.selectRow("EPList", self.iSelRow, True)
		self._syncSelection()

	def _emptyText(self):
		if self.szSearch:
			return u"- nothing matches \"%s\" -" % self.szSearch
		if self.iView == VIEW_IDLE:
			if not self._idleIds():
				return u"- every city has something to build -"
			return u"- the idle cities have nothing new to build -"
		return u"- no city can build one now -"

	def _emitGroups(self, items, levels, emitHeader, emitItem, prefix=(), iDepth=0, emitLeaves=None):
		# As CvJobQueueScreen._emitGroups: a header's key is prefix + (grouping, sort key); open while in expanded.
		# emitLeaves(items, prefix, indent), if given, draws a group's items at once (the list views: one row per building).
		szIndent = INDENT * iDepth
		if iDepth >= len(levels):
			if emitLeaves is not None:
				emitLeaves(items, prefix, szIndent)
				return
			for item in items:
				emitItem(item, szIndent)
			return
		(iGrouping, groupFn) = levels[iDepth]
		for (sortKey, szLabel, members) in groupFn(items):
			key = prefix + (iGrouping, sortKey)
			bOpen = (self.iView, key) in self.expanded
			emitHeader(key, iGrouping, szLabel, members, bOpen, szIndent)
			if bOpen:
				self._emitGroups(members, levels, emitHeader, emitItem, key, iDepth + 1, emitLeaves)

	def _queuedBuildings(self):
		"""building -> [(city name, queue position, finish turn)] over every city."""
		queued = {}
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			finishes = cd.schedule()[0]
			for i in range(len(cd.orders)):
				if cd.orders[i][0] == EPD.ORDER_CONSTRUCT:
					queued.setdefault(cd.orders[i][1], []).append((cd.name, i, finishes[i]))
		return queued

	def _queuedText(self, iBuilding):
		entries = self.queued.get(iBuilding)
		if not entries:
			return u""
		parts = [u"%s #%d, %s" % (szCity, iPos + 1, EPD.turnsText(iTurn)) for (szCity, iPos, iTurn) in entries[:3]]
		if len(entries) > 3:
			parts.append(u"+%d" % (len(entries) - 3))
		return ORANGE % (u"queued: " + u"; ".join(parts))

	def _header(self, key, iGrouping, szLabel, members, bOpen, szIndent):
		iData = self.iHeaderData
		self.iHeaderData -= 1
		self.headers[iData] = (key, szLabel, members)
		self.headerByKey[key] = (szLabel, members)
		szSign = u"[+]"
		if bOpen:
			szSign = u"[-]"
		parts = []
		if iGrouping == GROUP_CITY:
			cd = self.cities[members[0][0]]
			parts.append(_nowText(cd))
			nNew = len([1 for (c, b) in members if b in self._newOf(c)])
			szCount = _plural(len(members), u"build", u"builds")
			if nNew:
				szCount += u", " + (YELLOW % (u"%d new" % nNew))
			parts.append(szCount)
			nStranded = len(cd.orders) - 1
			if cd.orders and cd.orders[0][0] == EPD.ORDER_MAINTAIN and nStranded > 0:
				parts.append(ORANGE % (u"%d queued behind the process (never starts)" % nStranded))
		else:
			nCities = len(dict([(c, 1) for (c, b) in members]))
			nBuildings = len(dict([(b, 1) for (c, b) in members]))
			parts.append(u"%s, %s" % (_plural(nCities, u"city", u"cities"), _plural(nBuildings, u"building", u"buildings")))
		self.iRow += 1
		self.headerText[key] = (self.iRow, iData, szIndent, szSign, szLabel, CELL.join(parts))
		self._tableAppend("EPList", self._headerString(key), WidgetTypes.WIDGET_GENERAL, iData, 0)
		if self._isSelectedHeader(key):
			self.iSelRow = self.iRow

	def _isSelectedHeader(self, key):
		return key == self.selKey and not self.marks.marked

	def _headerString(self, key):
		(iRow, iData, szIndent, szSign, szLabel, szRest) = self.headerText[key]
		szMark = u""
		if self.marks.isMarked(key):
			szMark = YELLOW % u"[x] "
		if self._isSelectedHeader(key):
			return u"%s%s%s <font=2b>%s</font>%s%s" % (szIndent, szMark, YELLOW % (szSign + u" >"), YELLOW % szLabel, CELL, szRest)
		return u"%s%s%s <font=2b>%s</font>%s%s" % (szIndent, szMark, szSign, szLabel, CELL, szRest)

	def _rewriteHeader(self, key):
		if key in self.headerText:
			(iRow, iData, szIndent, szSign, szLabel, szRest) = self.headerText[key]
			self._tableWrite("EPList", iRow, self._headerString(key), WidgetTypes.WIDGET_GENERAL, iData, 0)

	def _turnRange(self, turns):
		if not turns:
			return u""
		iMin = min(turns)
		iMax = max(turns)
		if iMin == iMax:
			return EPD.turnsText(iMin)
		return u"%d-%d turns" % (iMin, iMax)

	def _emitEntries(self, pairs, prefix, szIndent):
		"""A group's rows: one per building, its cities in the order of the view's sort."""
		order = []
		byBuilding = {}
		for row in pairs:
			if row[1] not in byBuilding:
				byBuilding[row[1]] = []
				order.append(row[1])
			byBuilding[row[1]].append(row)
		for iBuilding in order:
			self._appendEntry((prefix + ("b", iBuilding), iBuilding, byBuilding[iBuilding]), szIndent)

	def _appendEntry(self, entry, szIndent):
		(key, iBuilding, members) = entry
		self.iRow += 1
		iData = len(self.entries)
		szBody = self._entryText(entry)
		self.marks.add(key, members, (self.iRow, iData, szIndent, szBody))
		self._tableAppend("EPList", self._markedText(key, szIndent, szBody), WIDGET_EP_BUILDING, iData, iBuilding)
		self.entries.append(entry)
		self.entryByKey[key] = entry
		if key == self.selKey and not self.marks.marked:
			self.iSelRow = self.iRow

	def _entryText(self, entry):
		(key, iBuilding, members) = entry
		szWhat = _icon(EPD.ORDER_CONSTRUCT, iBuilding) + (u"<font=2b>%s</font>" % GC.getBuildingInfo(iBuilding).getDescription())
		if self.iView == VIEW_IDLE:
			nNew = len([1 for (c, b) in members if b in self._newOf(c)])
			if nNew == len(members):
				szWhat = (YELLOW % u"new ") + szWhat
			elif nNew:
				szWhat += u" " + (YELLOW % (u"(new in %d)" % nNew))
		if EPD.isWonder(iBuilding):
			szWhat += GREY % (u" (%s)" % EPD.KIND_NAMES[EPD.buildingKind(iBuilding)])
		szWhat += self._chainMark(members)
		turns = [self.cities[c].buildings[b] for (c, b) in members]
		if self.bCityLevel:
			szTurns = EPD.turnsText(turns[0])
		else:
			szTurns = u"%s, %s" % (_plural(len(members), u"city", u"cities"), self._turnRange(turns))
		base = self._baseParts(iBuilding)
		if self._propertyPreview() and members:
			approx = self._propertyParts(members[0])
			if approx is not None:	# the DLL tells the per-turn values: they replace the fixed ones
				base = self._baseParts(iBuilding, False)
				if approx:
					base = base + [GREY % u"~"] + approx
		szQueued = u""
		if not self.bCityLevel:
			szQueued = self._queuedText(iBuilding)
		# the table's cells: building, cities and turns, effects, value, queued
		return CELL.join([szWhat, szTurns, u" ".join(base), self._entryValueText(members), szQueued])

	def _markedText(self, key, szIndent, szBody):
		if self.marks.isMarked(key):
			return szIndent + (YELLOW % u"[x] ") + szBody
		if self._isSelectedHeader(key):		# the selected row: its first cell marked
			cells = szBody.split(CELL)
			cells[0] = _selectedName(cells[0])
			return szIndent + CELL.join(cells)
		return szIndent + szBody

	def _redrawMarks(self, keys):
		screen = self.getScreen()
		for key in keys:
			if key in self.marks.pos:
				(iRow, iData, szIndent, szBody) = self.marks.pos[key]
				self._tableWrite("EPList", iRow, self._markedText(key, szIndent, szBody), WIDGET_EP_BUILDING, iData,
					self.entries[iData][1])
			elif key in self.headerText:
				self._rewriteHeader(key)

	def _foldAll(self, bOpen):
		if self.iView == VIEW_UNITS:
			levels = _levelsOf(self.iUnitGroup, self.iUnitThen, UNIT_GROUP_NONE)
			fill = self._fillUnitList
		elif self.iView == VIEW_CITIES:
			levels = self._cityLevels()
			fill = self._fillCityList
		else:
			levels = self._levels()
			fill = self._fillList
		for k in list(self.expanded.keys()):
			if k[0] == self.iView:
				del self.expanded[k]
		if not bOpen:
			fill()
			return
		for iLevel in range(len(levels)):	# the inner headers exist once their outer group is open
			if self.iView == VIEW_UNITS:
				keys = list(self.unitHeaders.values())
			elif self.iView == VIEW_CITIES:
				keys = [h[0] for h in self.cityHeaders.values()]
			else:
				keys = [header[0] for header in self.headers.values()]
			for key in keys:
				self.expanded[(self.iView, key)] = True
			fill()

	# --- the selection: a row, a header or the marked rows; its target cities -----------------------------------

	def _syncSelection(self):
		"""self.groupSel = (label, [(city, building)]) of what is selected: the marked rows and groups, else the selected
		row or header (kept while it is not shown, e.g. inside a closed group). Target marks belong to one selection."""
		if self.marks.marked:
			seen = {}
			members = []
			for item in self.marks.markedItems():
				for row in item:
					if row not in seen:
						seen[row] = 1
						members.append(row)
			keys = list(self.marks.marked.keys())
			keys.sort()
			ident = ("marks", tuple(keys))
			sel = (u"%s marked" % _plural(len(keys), u"row", u"rows"), members)
		elif self.selKey in self.entryByKey:
			(key, iBuilding, members) = self.entryByKey[self.selKey]
			szLabel = GC.getBuildingInfo(iBuilding).getDescription()
			if len(members) == 1:
				szLabel = u"%s in %s" % (szLabel, self.cities[members[0][0]].name)
			ident = ("sel", self.selKey)
			sel = (szLabel, members)
		elif self.selKey in self.headerByKey:
			ident = ("sel", self.selKey)
			sel = self.headerByKey[self.selKey]
		elif self.selKey is not None and self.groupSel is not None:
			ident = self.selIdent
			sel = self.groupSel
		else:
			ident = None
			sel = None
		if sel is not None:	# rows sent meanwhile are gone from what the cities can build
			sel = (sel[0], [r for r in sel[1] if r[0] in self.cities and self.cities[r[0]].buildings is not None and
				r[1] in self.cities[r[0]].buildings])
		if ident != self.selIdent:
			self.pickMarked = {}
			self.pickAnchor = None
			if self.pickRow is not None and (sel is None or self.pickRow not in sel[1]):
				self.pickRow = None
		self.selIdent = ident
		self.groupSel = sel

	def _setSelKey(self, key):
		old = self.selKey
		self.selKey = key
		self._redrawMarks([k for k in (old, key) if k is not None])		# headers and rows

	def _clearSelection(self):
		self._redrawMarks(self.marks.clear())
		self._setSelKey(None)
		self.groupSel = None
		self.selIdent = None
		self.pickMarked = {}
		self.pickRow = None

	def _targets(self):
		"""(rows, description) the actions work on: the marked target cities, else the whole selection."""
		if self.groupSel is None:
			return ([], u"nothing - click a row or a group")
		(szLabel, rows) = self.groupSel
		marked = [r for r in rows if r in self.pickMarked]
		if marked:
			return (marked, u"%s of %s" % (_plural(len(marked), u"marked city", u"marked cities"), szLabel))
		return (rows, u"%s - %s" % (szLabel, _plural(len(rows), u"order", u"orders")))

	def _focusCity(self):
		"""The city the panel's city section shows: the clicked target, or the selection's only city."""
		if self.pickRow is not None and self.pickRow[0] in self.cities:
			return self.pickRow[0]
		if self.groupSel is not None:
			ids = list(dict([(c, 1) for (c, b) in self.groupSel[1]]).keys())
			if len(ids) == 1 and ids[0] in self.cities:
				return ids[0]
		return None

	# --- the right panel: actions and selection, target cities, the city, help ---------------------------

	def _drawActions(self):
		"""The whole right panel of the list views (and of the Cities view): the selection, its target cities, the
		order buttons under them, the process icons for
		these cities, then the clicked city."""
		if self.iView == VIEW_CITIES:
			self._drawCityPanel()
			return
		screen = self.getScreen()
		for szWidget in PANEL_WIDGETS:
			screen.deleteWidget(szWidget)
		for iProcess in _processIds():
			screen.deleteWidget("EPProc" + str(iProcess))
			screen.deleteWidget("EPTProc" + str(iProcess))
		self._deletePrereqs(screen)
		x = self.xR
		y = 80
		self._drawPanelLinks([("EPOpenCity", u"Open city"), ("EPClearMarks", u"Clear selection")], y)
		y = self._drawSelection(x, y)
		if self.groupSel is not None and self.groupSel[1]:
			y = self._drawTargets(x, y)
		iCity = self._focusCity()
		self.queueCity = iCity
		if iCity is not None:
			y = self._drawCity(x, y, iCity)
		self._drawHelp(x, y)

	def _drawPanelLinks(self, links, y):
		"""Links that only look or navigate, right-aligned in the panel's top line."""
		screen = self.getScreen()
		xLink = self.xR + self.rightW
		for (szName, szText) in links:
			szLink = u"<font=2>" + (LINK % szText) + u"</font>"
			screen.setText(szName, "Background", szLink, 1<<1, xLink, y + 4, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
			xLink -= CyInterface().determineWidth(szLink) + 20

	def _drawOrderButtons(self, x, y):
		"""What the buttons do ("Add Forge to 3 cities:"), then Front / End (/ Replace) and Remove from queues."""
		self._label("EPTargets", u"<font=2>%s</font>" % self._targetCaption(), x, y)
		y += 24
		buttons = [("EPFront", u"Front of the queue"), ("EPBack", u"End of the queue")]
		if self.iView == VIEW_WONDERS:
			buttons.append(("EPReplace", u"Replace the current order"))
		iQueued = self._queuedBuilding()
		if iQueued is not None and self.iView != VIEW_CITIES:
			buttons.append(("EPRemoveQueued", u"Remove from %s" % _plural(len(self.queued[iQueued]), u"queue", u"queues")))
		xButton = x
		for (szName, szText) in buttons:
			if self.armed is not None and self.armed[0] == szName:
				szText = u"Click again: %d orders" % self.armed[1]
				if szName == "EPRemoveQueued":
					szText = u"Click again: remove %d" % self.armed[1]
			xButton += self._button(szName, szText, xButton, y) + 10
		return y + BUTTON_H + PANEL_GAP

	def _targetCaption(self):
		"""What Front / End do, in words: "Add Forge to 3 cities:", "Add 2 buildings (5 orders) to the 2 marked cities:"."""
		(rows, szWhat) = self._targets()
		buildings = list(dict([(bld, 1) for (c, bld) in rows]).keys())
		cities = list(dict([(c, 1) for (c, bld) in rows]).keys())
		if len(buildings) == 1:
			szWhat = self._buildItemName(buildings[0])
		elif self.iView == VIEW_CITIES and self.iBuildKind == BUILD_KIND_UNITS:
			szWhat = u"%s (%s)" % (_plural(len(buildings), u"unit", u"units"), _plural(len(rows), u"order", u"orders"))
		else:
			szWhat = u"%s (%s)" % (_plural(len(buildings), u"building", u"buildings"), _plural(len(rows), u"order", u"orders"))
		marked = [r for r in rows if r in self.pickMarked]
		if self.iView == VIEW_CITIES and len(cities) > 1:	# the Build tab: the cities marked in the list
			marked = rows
		if len(cities) == 1 and not marked:
			szWhere = self.cities[cities[0]].name
		elif marked:
			szWhere = u"the " + _plural(len(cities), u"marked city", u"marked cities")
		else:
			szWhere = _plural(len(cities), u"city", u"cities")
		return u"Add %s to %s:" % (szWhat, szWhere)

	def _queuedBuilding(self):
		"""The selected building, if the selection is one building that some city has queued."""
		if self.groupSel is None:
			return None
		buildings = list(dict([(b, 1) for (c, b) in self.groupSel[1]]).keys())
		if len(buildings) == 1 and self.queued.get(buildings[0]):
			return buildings[0]
		return None

	def _removeQueued(self, szButton, eType, iData, ids, szScope):
		"""Removes every queued order of the type from the cities' queues (pops, the last first, so the places hold);
		above the ConfirmOrders option's orders the button asks for a second click."""
		plans = []
		nOrders = 0
		for iCity in ids:
			cd = self.cities.get(iCity)
			if cd is None:
				continue
			positions = cd.queuedPositions(eType, iData)
			if positions:
				positions.sort()
				positions.reverse()
				plans.append((cd, [("pop", i) for i in positions]))
				nOrders += len(positions)
		szItem = EPD.orderName(eType, iData)
		if not plans:
			self.message = u"No %s queued in %s." % (szItem, szScope)
			self.armed = None
			return
		if nOrders > _confirmAbove("ConfirmOrders", ARM_ABOVE) and self.armed != (szButton, nOrders):
			self.armed = (szButton, nOrders)
			self.message = u""
			return
		self.armed = None
		for (cd, steps) in plans:
			self._logSend(cd, steps, u"remove %s" % szItem)
			EPD.sendPlan(cd.id, steps)
			self.touched.append(cd.id)
		self.message = u"Removed %d x %s from %s." % (nOrders, szItem, _plural(len(plans), u"queue", u"queues"))
		EPLog.write(u"%s: %s" % (szButton, self.message))
		self.dirtyAt = time.clock() + REFRESH_DELAY

	def _button(self, szName, szText, x, y):
		"""A game button for an action that sends orders, its icon left of the text; returns its width."""
		screen = self.getScreen()
		szArt = None
		if szName in BUTTON_ART:
			szArt = CyArtFileMgr().getInterfaceArtInfo(BUTTON_ART[szName]).getPath()
		szLabel = u"<font=2>%s</font>" % szText
		w = CyInterface().determineWidth(szLabel) + 28
		if szArt:
			szLabel = u"<font=2>      %s</font>" % szText
			w += 22
		screen.setButtonGFC(szName, szLabel, "", x, y, w, BUTTON_H, WidgetTypes.WIDGET_GENERAL, -1, -1,
			ButtonStyles.BUTTON_STYLE_STANDARD)
		if szArt:
			screen.addDDSGFC(szName + "Art", szArt, x + 10, y + 7, 16, 16, WidgetTypes.WIDGET_GENERAL, -1, -1)
		return w

	def _label(self, szName, szText, x, y):
		self.getScreen().setLabel(szName, "Background", szText, 1<<0, x, y, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)

	def _drawSelection(self, x, y):
		"""Section 1: what is selected (name, cities, turns, base effects), where the orders go, the last message."""
		if self.groupSel is None:
			self._label("EPSelTitle", u"<font=3b>%s</font>" % VIEW_NAMES[self.iView], x, y)
			self._label("EPSelSub", u"<font=2>" + (GREY % VIEW_TEXTS[self.iView]) + u"</font>", x, y + 26)
		else:
			(szLabel, rows) = self.groupSel
			buildings = list(dict([(b, 1) for (c, b) in rows]).keys())
			if len(buildings) == 1:	# the name opens the Civilopedia
				szName = GC.getBuildingInfo(buildings[0]).getDescription()
				szTitle = _icon(EPD.ORDER_CONSTRUCT, buildings[0]) + (LINK % szName) + szLabel[len(szName):]
				self.getScreen().setText("EPSelTitle", "Background", u"<font=3b>%s</font>" % szTitle, 1<<0, x, y, 0,
					FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)
			else:
				self._label("EPSelTitle", u"<font=3b>%s</font>" % szLabel, x, y)
			nCities = len(dict([(c, 1) for (c, b) in rows]))
			turns = [self.cities[c].buildings[b] for (c, b) in rows]
			parts = [u"%s, %s" % (_plural(nCities, u"city", u"cities"), self._turnRange(turns))]
			if len(buildings) == 1:
				base = self._baseParts(buildings[0])
				if base:
					parts.append(GREY % u"- base:")
					parts.extend(base)
			else:
				parts.append(u"- " + _plural(len(buildings), u"building", u"buildings"))
			self._label("EPSelSub", u"<font=2>%s</font>" % u" ".join(parts), x, y + 26)
		y += 52
		y = self._drawPrereqs(x, y)
		if self.groupSel is not None and self.iView != VIEW_UNITS:
			skipped = self._exclusiveRows(self.groupSel[1])[1]
			if skipped:	# said before the orders go
				self._label("EPExclusive", u"<font=2>" + (ORANGE % (self._skippedText(skipped).replace(u"Skipped", u"Will skip", 1)
					+ u" The first in the list wins.")) + u"</font>", x, y)
				y += 22
		if self.message:
			self._label("EPMessage", u"<font=2>" + (YELLOW % self.message) + u"</font>", x, y)
			y += 22
		return y + 8

	def _selPrereqs(self):
		"""[(building, cities)] of the prerequisites End of
		the queue adds with the selection, in build order (first seen first); a city counts once per prerequisite."""
		if self.groupSel is None or self.iView not in (VIEW_BUILDINGS, VIEW_WONDERS):
			return []
		order = []
		cities = {}
		for (iCity, iBuilding) in self.groupSel[1]:
			for iLink in self._chainOf(iCity, iBuilding) or ():
				if iLink not in cities:
					order.append(iLink)
					cities[iLink] = {}
				cities[iLink][iCity] = 1
		return [(iLink, len(cities[iLink])) for iLink in order]

	def _deletePrereqs(self, screen):
		for iBuilding in self.prereqDrawn:
			screen.deleteWidget("EPPrereq" + str(iBuilding))
		self.prereqDrawn = []

	def _drawPrereqs(self, x, y):
		"""The selection's prerequisites, wrapped over the panel's width: each one a link (its tooltip the
		building's help; a click opens its Civilopedia page) with the number of cities it would be built in."""
		screen = self.getScreen()
		self._deletePrereqs(screen)
		prereqs = self._selPrereqs()
		if not prereqs:
			return y
		szLabel = u"<font=2>" + (GREY % u"Prerequisites queued with it:") + u"</font>"
		self._label("EPPrereqLabel", szLabel, x, y)
		xItem = x + CyInterface().determineWidth(szLabel) + 10
		for (iBuilding, nCities) in prereqs:
			szItem = u"<font=2>%s%s %s</font>" % (_icon(EPD.ORDER_CONSTRUCT, iBuilding),
				LINK % GC.getBuildingInfo(iBuilding).getDescription(), GREY % (u"(%s)" % _plural(nCities, u"city", u"cities")))
			w = CyInterface().determineWidth(szItem) + 14
			if xItem + w > x + self.rightW and xItem > x + 12:
				xItem = x + 12
				y += 22
			screen.setText("EPPrereq" + str(iBuilding), "Background", szItem, 1<<0, xItem, y, 0, FontTypes.GAME_FONT,
				WIDGET_EP_BUILDING, -1, iBuilding)
			self.prereqDrawn.append(iBuilding)
			xItem += w
		return y + 26

	def _drawTargets(self, x, y):
		"""Section 2: the selection's cities: turns, the actual effects there, the current order; a click
		marks a city, marked cities get the orders. Below: the process icons for these cities."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		(szLabel, members) = self.groupSel
		self._label("EPPickLabel", u"<font=2b>Target cities</font> <font=2>" + (GREY % u"click: mark, only marked cities get the orders") +
			u"</font>", x, y)
		szAll = u"<font=2>" + (LINK % u"Mark all") + u"</font>"
		szNone = u"<font=2>" + (LINK % u"Unmark all") + u"</font>"
		xLinks = x + self.rightW - CyInterface().determineWidth(szAll) - CyInterface().determineWidth(szNone) - 30
		screen.setText("EPPickAll", "Background", szAll, 1<<0, xLinks, y, 0, eFont, eWidGen, -1, -1)
		screen.setText("EPPickNone", "Background", szNone, 1<<0, xLinks + CyInterface().determineWidth(szAll) + 20, y, 0,
			eFont, eWidGen, -1, -1)
		self.pickRows = list(members)
		self.pickCities = len(dict([(c, 1) for (c, b) in members])) > 1
		self.pickBuildings = len(dict([(b, 1) for (c, b) in members])) > 1
		self.bPickEffects = True		# a page is short enough for the yield changes
		# A row per city, not per city and building: the game's table cannot ask for rows as it scrolls, so the list has
		# to stay short. The city's buildings are marked and ordered together
		self.pickCityOrder = []
		self.pickByCity = {}
		for row in self.pickRows:
			if row[0] not in self.pickByCity:
				self.pickByCity[row[0]] = []
				self.pickCityOrder.append(row[0])
			self.pickByCity[row[0]].append(row)
		# no paging: a row per city keeps the list short enough
		page = self.pickCityOrder
		y += 24
		hList = min(max(len(page), 1), PICK_ROWS_SHOWN) * PANEL_ROW_H + 8
		hList = min(hList, (self.H - y - 16) // 3)
		fStart = time.clock()
		# a table without a header
		cells = [self._pickCells(iCity) for iCity in page]
		data = []
		for iCity in page:
			rows = self.pickByCity[iCity]
			if len(rows) == 1:		# its building's tooltip
				data.append((iCity, rows[0][1], WIDGET_EP_CITY_BUILDING))
			else:
				data.append((iCity, -1, WidgetTypes.WIDGET_GENERAL))
		self._autoTable("EPPickList", x, y, self.rightW, hList, cells, data, WIDGET_EP_CITY_BUILDING)
		if self.pickRow is not None and self.pickRow[0] in page:
			screen.selectRow("EPPickList", page.index(self.pickRow[0]), True)
		if EPLog.isOn() and (szLabel, len(self.pickRows)) != self.pickLogged:
			self.pickLogged = (szLabel, len(self.pickRows))
			EPLog.write(u"target list %s: %s in %s, %d rows drawn in %.3f s" % (szLabel, _plural(len(self.pickRows), u"pair",
				u"pairs"), _plural(len(self.pickCityOrder), u"city", u"cities"), len(page), time.clock() - fStart))
		y += hList + 8
		y = self._drawOrderButtons(x, y)
		cities = list(dict([(c, 1) for (c, b) in self.pickRows]).keys())
		self._drawProcessRow("EPTProc", u"Process for these cities:", x, y, cities, None)
		return y + FILTER_SIZE + 2 * PANEL_GAP

	def _pickCells(self, iCity):
		"""A target city's cells: the city (or, for one city, the building), the building or "N buildings"
		when the selection has several, turns (a range for several), the yield changes of a single building, what the
		city does now. [x] when all its rows are marked, else the selection mark when it was clicked last."""
		rows = self.pickByCity[iCity]
		cd = self.cities[iCity]
		(kept, skipped) = self._keepExclusive(iCity, [b for (c, b) in rows])
		names = []
		if self.pickCities or not self.pickBuildings:
			names.append(u"<font=2b>%s</font>" % cd.name)
		if self.pickBuildings:
			if len(rows) == 1:
				names.append(_icon(EPD.ORDER_CONSTRUCT, rows[0][1]) + GC.getBuildingInfo(rows[0][1]).getDescription()
					+ self._chainMark(rows))
			else:
				szCount = _plural(len(kept), u"building", u"buildings")
				if skipped:
					szCount += ORANGE % (u" (%d exclusive left out)" % len(skipped))
				names.append(szCount)
		nMarked = len([r for r in rows if r in self.pickMarked])
		if nMarked == len(rows):
			names[0] = (YELLOW % u"[x] ") + names[0]
		elif nMarked:
			names[0] = (YELLOW % u"[%d] " % nMarked) + names[0]
		elif self.pickRow is not None and self.pickRow[0] == iCity:
			names[0] = _selectedName(names[0])
		cells = names
		turns = [cd.buildings[b] for (c, b) in rows if cd.buildings is not None and b in cd.buildings]
		szTurns = u""
		if len(turns) == 1:
			szTurns = EPD.turnsText(turns[0])
		elif turns:
			iTotal = self._totalTurns(iCity, kept)
			if iTotal is None:
				szTurns = self._turnRange(turns)
			else:
				szTurns = EPD.turnsText(iTotal) + u" for all"
		cells.append(szTurns)
		if self.bPickEffects:
			if len(rows) == 1:
				cells.append(u" ".join(self._effectParts(rows[0]) or []))
			else:
				cells.append(u"")
		cells.append(_nowText(cd, u"now: "))
		return cells

	def _totalTurns(self, iCity, buildings):
		"""The turns to build all these buildings: the buildings one after another from the front (the game's turn rule, EPD.advance, overflow
		carried), or None if the DLL cannot tell what they need."""
		if self.bNoNeeded:
			return None
		cd = self.cities[iCity]
		city = self._city(iCity)
		if city is None:
			return None
		needs = self.buildingNeeds.setdefault(iCity, {})
		state = cd.startState(True)
		for iBuilding in self._withChains(iCity, buildings, True):
			if iBuilding not in needs:
				try:
					needs[iBuilding] = max(0, city.getBuildingProductionNeeded(iBuilding) - city.getProgressOnBuilding(iBuilding))
				except AttributeError:
					self.bNoNeeded = True
					return None
			state = EPD.advance(state, needs[iBuilding], cd.perTurn)
		return state[0]

	def _keepExclusive(self, iCity, buildings):
		"""(kept, [(building, the one it clashes with)]): the buildings, in the given order, that can go into the
		city's queue together - one that a queued or an earlier kept building excludes (itself or a prerequisite of its
		chain) is left out, as the game would drop it once the other is built: the first one of the list wins."""
		cd = self.cities[iCity]
		taken = cd.queuedBuildings()
		kept = []
		skipped = []
		for iBuilding in buildings:
			links = self._chainOf(iCity, iBuilding) or ()
			iOther = None
			for b in links + (iBuilding,):
				iOther = EPD.exclusiveWith(b, taken)
				if iOther is not None:
					break
			if iOther is None:
				kept.append(iBuilding)
				taken.extend(links + (iBuilding,))
			else:
				skipped.append((iBuilding, iOther))
		return (kept, skipped)

	def _exclusiveRows(self, rows):
		"""(rows kept, [(city, building, the one it clashes with)]): _keepExclusive per city, the rows' order kept."""
		perCity = {}
		for (iCity, iBuilding) in rows:
			perCity.setdefault(iCity, []).append(iBuilding)
		keep = {}
		skipped = []
		for (iCity, buildings) in perCity.items():
			(kept, out) = self._keepExclusive(iCity, buildings)
			for b in kept:
				keep[(iCity, b)] = 1
			skipped.extend([(iCity, b, o) for (b, o) in out])
		return ([r for r in rows if r in keep], skipped)

	def _skippedText(self, skipped):
		"""What _exclusiveRows left out: "Skipped 9 orders: Aggressive excludes Industrious (in 9 cities)"."""
		pairs = {}
		order = []
		for (iCity, iBuilding, iOther) in skipped:
			if (iBuilding, iOther) not in pairs:
				order.append((iBuilding, iOther))
			pairs.setdefault((iBuilding, iOther), {})[iCity] = 1
		parts = [u"%s excludes %s (%s)" % (GC.getBuildingInfo(b).getDescription(), GC.getBuildingInfo(o).getDescription(),
			_plural(len(pairs[(b, o)]), u"city", u"cities")) for (b, o) in order[:2]]
		if len(order) > 2:
			parts.append(u"...")
		return u"Skipped %s, as they exclude another in the same city: %s." % (_plural(len(skipped), u"order", u"orders"),
			u"; ".join(parts))

	def _withChains(self, iCity, buildings, bFront=False):
		"""The buildings in the order they go into the queue: each one's missing prerequisites first, once; for
		the front its queued prerequisites too, which move there."""
		items = []
		for iBuilding in buildings:
			links = None
			if bFront:
				links = self._frontChainOf(iCity, iBuilding)
			if links is None:
				links = self._chainOf(iCity, iBuilding) or ()
			for b in links + (iBuilding,):
				if b not in items:
					items.append(b)
		return items

	def _autoTable(self, szTable, x, y, w, h, cells, data, eWidget):
		"""A table without a header: each column but the last as wide as its widest cell (at most a third of
		the table), the last takes the rest. A row of one cell (a note) is written into the last column. data: per row
		(data1, data2) for the row's widget and the click (self.tableRowData), or None."""
		screen = self.getScreen()
		nCols = max([len(c) for c in cells] + [1])
		widths = []
		for i in range(nCols - 1):		# measured: the 3 cells longest as plain text (few determineWidth calls)
			sample = [(_plainLength(c[i]), c[i]) for c in cells if len(c) == nCols]
			sample.sort()
			wMax = 0
			for (n, szCell) in sample[-3:]:
				wMax = max(wMax, CyInterface().determineWidth(u"<font=2>" + szCell + u"</font>"))
			widths.append(min(w // 3, wMax + 16))
		widths.append(max(80, w - 24 - sum(widths)))
		screen.deleteWidget(szTable)
		screen.addTableControlGFC(szTable, nCols, x, y, w, h, False, False, 24, 24, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect(szTable, True)		# the clicked / selected row lights up
		for i in range(nCols):
			screen.setTableColumnHeader(szTable, i, u"", widths[i])
		self.tableRowData[szTable] = []
		for r in range(len(cells)):
			row = cells[r]
			if len(row) < nCols:
				row = [u""] * (nCols - len(row)) + row
			if data[r] is None:
				(eRowWidget, iData1, iData2) = (WidgetTypes.WIDGET_GENERAL, -1, 0)
			elif len(data[r]) > 2:		# (data1, data2, its own widget)
				(iData1, iData2, eRowWidget) = data[r]
			else:
				(eRowWidget, iData1, iData2) = (eWidget, data[r][0], data[r][1])
			iRow = screen.appendTableRow(szTable)
			self.tableRowData[szTable].append(data[r])
			for i in range(nCols):
				if row[i]:
					screen.setTableText(szTable, i, iRow, u"<font=2>" + row[i] + u"</font>", "", eRowWidget, iData1, iData2, 1<<0)

	def _onPickClick(self, inputClass):
		"""A click on a target city: marks or unmarks all its rows; Shift+click: the cities from the last one."""
		data = self._tableRowData("EPPickList", inputClass)
		if data is None or data == -1 or data[0] not in self.pickByCity:
			return 1
		iCity = data[0]
		if _isAltDown() or inputClass.isAltKeyDown():
			city = self._city(iCity)
			if city is not None:
				self.hideScreen()
				CyInterface().selectCity(city, False)
			return 1
		if (_isShiftDown() or inputClass.isShiftKeyDown()) and self.pickAnchor in self.pickByCity:
			(a, z) = (self.pickCityOrder.index(self.pickAnchor), self.pickCityOrder.index(iCity))
			if a > z:
				(a, z) = (z, a)
			for c in self.pickCityOrder[a:z + 1]:
				for r in self.pickByCity[c]:
					self.pickMarked[r] = 1
		else:
			rows = self.pickByCity[iCity]
			if len([r for r in rows if r in self.pickMarked]) == len(rows):
				for r in rows:
					del self.pickMarked[r]
			else:
				for r in rows:
					self.pickMarked[r] = 1
			self.pickAnchor = iCity
		self.pickRow = self.pickByCity[iCity][0]		# the city section: the city, its first building
		self.armed = None
		self.message = u""
		self._drawActions()	# the city section follows the clicked city
		return 1

	def _markPick(self, bOn):
		if bOn:
			for r in self.pickRows:
				self.pickMarked[r] = 1
		else:
			self.pickMarked = {}
		self.armed = None
		self.message = u""
		self._drawActions()

	def _drawCity(self, x, y, iCity):
		"""Section 3: the city - production, its process (icons) and its queue (click twice: remove)."""
		screen = self.getScreen()
		cd = self.cities[iCity]
		self._label("EPCityTitle", u"<font=3b>%s</font> <font=2>%s</font>" % (cd.name, GREY % (u"%d%s a turn, region %s" %
			(cd.perTurn, _symbols()["yield"][1], cd.region[1]))), x, y)
		y += 30
		row = self.pickRow
		if row is not None and row[0] == iCity:
			szEffects = self._effectsText(row)
			if szEffects:
				self._label("EPCityEffects", u"<font=2>%s</font>" % szEffects, x, y)
				y += 26
		self._drawProcessRow("EPProc", u"Process:", x, y, [iCity], iCity)
		y += FILTER_SIZE + PANEL_GAP
		nOrders = max(len(cd.orders), 1)
		hList = nOrders * PANEL_ROW_H + 8
		hOptimizer = 56
		result = self._optCached(iCity)
		if result is not None and result[2] < result[1]:
			hOptimizer = 56 + BUTTON_H + min(len(cd.orders) + 2, 9) * 20
		hList = max(min(hList, self.H - y - hOptimizer - 60), PANEL_ROW_H * 2 + 8)
		screen.addListBoxGFC("EPQueueList", u"", x, y, self.rightW, hList, TableStyles.TABLE_STYLE_STANDARD)
		for i in range(len(cd.orders)):
			(eType, iData) = cd.orders[i][:2]
			eWidget = {EPD.ORDER_CONSTRUCT: WIDGET_EP_BUILDING, EPD.ORDER_TRAIN: WIDGET_EP_UNIT}.get(eType, WidgetTypes.WIDGET_GENERAL)
			screen.appendListBoxStringNoUpdate("EPQueueList", self._queueText(cd, i), eWidget, i, iData, 1<<0)
		if not cd.orders:
			screen.appendListBoxStringNoUpdate("EPQueueList", GREY % u"- empty queue -", WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		screen.updateListBox("EPQueueList")
		return self._drawOptimizer(x, y + hList + PANEL_GAP, iCity)

	def _queueText(self, cd, i):
		(eType, iData, iNeeded, iProgress, bFood) = cd.orders[i]
		szItem = u"%d. %s%s" % (i + 1, _icon(eType, iData), EPD.orderName(eType, iData))
		if self.armed is not None and self.armed[0] == "EPQueue" and tuple(self.armed[1:]) == (cd.id, i):
			return ORANGE % (szItem + u" - click again to remove it")
		finishes = cd.schedule()[0]
		if eType == EPD.ORDER_MAINTAIN:
			szWhen = GREY % u"process"
		elif i in EPD.strandedPositions(cd.orders):
			szWhen = ORANGE % u"never starts (behind the process)"
		elif finishes[i] is None:
			szWhen = GREY % u"?"
		else:
			szWhen = u"done in " + EPD.turnsText(finishes[i])
		return u"%s - %s" % (szItem, szWhen)

	def _onQueueClick(self, inputClass):
		iIndex = inputClass.getData1()
		cd = self.cities.get(self.queueCity)
		if cd is None or iIndex < 0 or iIndex >= len(cd.orders):
			return 1
		if self.armed != ("EPQueue", cd.id, iIndex):
			self.armed = ("EPQueue", cd.id, iIndex)
			self.message = u""
			self._drawActions()
			return 1
		self.armed = None
		(eType, iData) = cd.orders[iIndex][:2]
		szItem = EPD.orderName(eType, iData)
		steps = [("pop", iIndex)]
		EPLog.write(u"remove from the queue: %s #%d in %s" % (szItem, iIndex + 1, cd.name))
		self._logSend(cd, steps, u"remove %s" % szItem)
		EPD.sendPlan(cd.id, steps)
		self.touched.append(cd.id)
		self.message = u"Removed %s from %s's queue." % (szItem, cd.name)
		self.dirtyAt = time.clock() + REFRESH_DELAY
		self._drawActions()
		return 1

	def _drawProcessRow(self, szPrefix, szText, x, y, cities, iCurrentCity):
		"""Icons of the processes (Wealth, Research, ...) one of the cities can run; the current one of iCurrentCity is
		on. A click makes it the city's process (every target city's for EPTProc)."""
		screen = self.getScreen()
		szLabel = u"<font=2>%s</font>" % szText
		self._label(szPrefix + "Label", szLabel, x, y + 8)
		szPanel = szPrefix + "Panel"
		screen.addScrollPanel(szPanel, u"", x + CyInterface().determineWidth(szLabel) + 12, y - 1,
			len(_processIds()) * FILTER_SIZE + 24, 17, PanelStyles.PANEL_STYLE_EMPTY)
		screen.setStyle(szPanel, "ScrollPanel_CityTabFilter_Style")
		szHilite = CyArtFileMgr().getInterfaceArtInfo("BUTTON_HILITE_SQUARE").getPath()
		iCurrent = -1
		if iCurrentCity is not None:
			iCurrent = self._process(self.cities[iCurrentCity])
		objs = [self._city(c) for c in cities]
		xBtn = -1
		for iProcess in _processIds():
			bCan = False
			for city in objs:
				if city is not None and city.canMaintain(iProcess):
					bCan = True
					break
			if not bCan:
				continue
			szName = szPrefix + str(iProcess)
			screen.addCheckBoxGFCAt(szPanel, szName, GC.getProcessInfo(iProcess).getButton(), szHilite, xBtn, 1, FILTER_SIZE,
				FILTER_SIZE, WidgetTypes.WIDGET_GENERAL, 1, 2, ButtonStyles.BUTTON_STYLE_LABEL, False)
			screen.setState(szName, iProcess == iCurrent)
			xBtn += FILTER_SIZE

	def _process(self, cd):
		for order in cd.orders:
			if order[0] == EPD.ORDER_MAINTAIN:
				return order[1]
		return -1

	def _setProcess(self, szName, iProcess):
		"""A process icon: the city's (EPProc) or the target cities' (EPTProc; the marked ones if any) process becomes
		iProcess."""
		if szName == "EPProc":
			cities = [self.queueCity]
		elif self.iView == VIEW_CITIES:	# the process goes to all marked cities
			cities = [c for c in self.cityOrder if c in self.cityMarked]
		else:
			if self.groupSel is None:
				return
			cities = list(dict([(c, 1) for (c, b) in self.pickRows]).keys())
			marked = list(dict([(c, 1) for (c, b) in self.pickMarked.keys()]).keys())
			if marked:
				cities = marked
		cities = [c for c in cities if c in self.cities and self._city(c) is not None and self._city(c).canMaintain(iProcess)]
		szProcess = GC.getProcessInfo(iProcess).getDescription()
		if not cities:
			self.message = u"No city here can run %s." % szProcess
			return
		if len(cities) > _confirmAbove("ConfirmCities", PROCESS_ARM_ABOVE) and self.armed != ("EPTProc", iProcess, len(cities)):
			self.armed = ("EPTProc", iProcess, len(cities))
			self.message = u"%s for %s: click the icon again to confirm." % (szProcess, _plural(len(cities), u"city", u"cities"))
			return
		self.armed = None
		EPLog.write(u"process %s for %s" % (szProcess, _plural(len(cities), u"city", u"cities")))
		nChanged = 0
		for iCity in cities:
			cd = self.cities[iCity]
			steps = EPD.planProcess(cd, iProcess)
			if not steps:
				continue
			self._logSend(cd, steps, u"process %s" % szProcess)
			EPD.sendPlan(iCity, steps)
			self.touched.append(iCity)
			nChanged += 1
		self.message = u"%s: %s changed." % (szProcess, _plural(nChanged, u"city", u"cities"))
		self.dirtyAt = time.clock() + REFRESH_DELAY

	def _drawHelp(self, x, y):
		"""Section 4: a Help link that shows or hides the hints, and the timings."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		yBottom = self.H - 30
		szHelp = u"Help"
		if self.bHelp:
			szHelp = u"Hide the help"
		screen.setText("EPHelp", "Background", u"<font=2>" + (LINK % szHelp) + u"</font>", 1<<0, x, yBottom, 0, eFont, eWidGen, -1, -1)
		szStats = u"<font=2>" + (GREY % (u"%d rows; read the cities in %.2f s." % (self.iShown, self.loadSeconds))) + u"</font>"
		screen.setLabel("EPStats", "Background", szStats, 1<<1, x + self.rightW, yBottom, 0, eFont, eWidGen, -1, -1)
		lines = []
		if self.bNoRanks:
			lines.append(ORANGE % NO_RANKS_TEXT)
		if self.bHelp and self.iView == VIEW_CITIES:
			lines.extend([VIEW_TEXTS[self.iView], u"", u"Ctrl+click a city: mark it; Shift+click: the cities from the last clicked one. Alt+click: open it.",
				u"Queue tab: the city's queue, process and optimizer; with marked cities, their process and \"Optimize the marked cities\".",
				u"Optimizer: production buildings in the queue move forward where the whole queue is done sooner; nothing changes until you click Apply.",
				u"Build tab: what the clicked (or the marked) cities can build, with the Buildings view's filters and sort; click a building (Ctrl+click several), then Front / End.",
				u"\"also add production buildings\": buildings the city could add join where they pay for themselves inside the queue.",
				u"Queue: click an order, then click it again to remove it. Process icons: what the city does when its queue runs out."])
		elif self.bHelp:
			lines.extend([VIEW_TEXTS[self.iView], u"", MARKS_HINT,
				u"A row is one building in every city of its group; click it to see those cities on the right.",
				u"Target cities: a click marks one (only marked cities get the orders) and shows its queue; Alt+click opens it.",
				u"Queue: click an order, then click it again to remove it. Process icons: what the city does when its queue runs out.",
				u"Back: a process goes behind the new orders. Front: the city's current order waits.",
				u"Left: the building's base effects (its info; with the option, \"~\" the property changes per turn in the row's first city). Target cities: what it would change in each city."])
		if lines and yBottom - y > 40:
			screen.addMultilineText("EPInfo", u"<font=2>%s</font>" % u"\n".join([GREY % s for s in lines]), x, y,
				self.rightW, yBottom - y - 8, eWidGen, -1, -1, 1<<0)

	def _drawInfo(self):
		self._drawActions()

	def _effectsText(self, row):
		"""What the row's building would change in its city, as the city screen's sorts compute it."""
		parts = self._effectParts(row)
		if parts is None:
			return u""
		szBuilding = _icon(EPD.ORDER_CONSTRUCT, row[1]) + GC.getBuildingInfo(row[1]).getDescription()
		if not parts:
			return u"%s here: %s" % (szBuilding, GREY % u"no change to yields, commerce, happiness or health")
		return u"%s here: %s" % (szBuilding, u" ".join(parts))

	def _effectValues(self, row):
		"""CyCity.getBuildingEffects of the row (cached), or None if the DLL cannot tell."""
		if row in self.effectValues:
			return self.effectValues[row]
		(iCity, iBuilding) = row
		city = self._city(iCity)
		if self.bNoRanks or city is None:
			return None
		try:
			values = tuple(city.getBuildingEffects(iBuilding))
		except AttributeError:
			self.bNoRanks = True
			EPLog.exception("getBuildingEffects")
			return None
		self.effectValues[row] = values
		return values

	def _effectParts(self, row):
		"""[icon texts "+3<food>"] of what the row's building would change in its city, or None if the DLL cannot tell."""
		values = self._effectValues(row)
		if values is None:
			return None
		parts = []
		for i in range(min(len(EFFECTS), len(values))):
			szText = _amountText(EFFECTS[i][0], values[i], EFFECTS[i][1])
			if szText:
				parts.append(szText)
		for i in range(len(EFFECTS), len(values)):	# the properties per turn
			szText = _amountText(("property", i - len(EFFECTS)), values[i], 1)
			if szText:
				parts.append(szText)
		return parts

	def _propertyPreview(self):
		"""The option: the left rows show the per-turn property changes in the row's first city, marked "~"."""
		try:
			return EmpireProductionOpt.isPropertyPreview()
		except:
			return False

	def _propertyParts(self, row):
		"""[icon texts] of the property changes per turn the row's building brings to its city, or None if the
		DLL does not tell them."""
		values = self._effectValues(row)
		if values is None or len(values) <= len(EFFECTS):
			return None
		parts = []
		for i in range(len(EFFECTS), len(values)):
			szText = _amountText(("property", i - len(EFFECTS)), values[i], 1)
			if szText:
				parts.append(szText)
		return parts

	def _baseParts(self, iBuilding, bProperties=True):
		"""[icon texts] of the building's base effects from its info: yields, commerce, their modifiers,
		happiness, health and (bProperties) its property values."""
		cacheKey = (iBuilding, bProperties)
		if cacheKey in self.baseCache:
			return self.baseCache[cacheKey]
		info = GC.getBuildingInfo(iBuilding)
		parts = []
		try:
			for i in range(len(YIELD_WORDS)):
				parts.append(_amountText(("yield", i), info.getYieldChange(i), 1))
			for i in range(len(COMMERCE_WORDS)):
				parts.append(_amountText(("commerce", i), info.getCommerceChange(i), 1))
			for i in range(len(YIELD_WORDS)):
				parts.append(_amountText(("yield", i), info.getYieldModifier(i), 1, u"%"))
			for i in range(len(COMMERCE_WORDS)):
				parts.append(_amountText(("commerce", i), info.getCommerceModifier(i), 1, u"%"))
			parts.append(_amountText(("happy",), info.getHappiness(), 1))
			parts.append(_amountText(("health",), info.getHealth(), 1))
			if bProperties:
				properties = info.getProperties()
				for iProperty in range(len(_symbols()["property"])):
					parts.append(_amountText(("property", iProperty), properties.getValueByProperty(iProperty), 1))
		except:
			EPLog.exception("base effects of %s" % info.getDescription())
		parts = [s for s in parts if s]
		self.baseCache[cacheKey] = parts
		return parts

	def _sendRows(self, szAction):
		if self.iView == VIEW_CITIES and self.iBuildKind == BUILD_KIND_UNITS:
			self._sendBuildUnits(szAction)
			return
		(rows, szWhat) = self._targets()
		rows = [r for r in rows if r[0] in self.cities and self.cities[r[0]].buildings is not None and r[1] in self.cities[r[0]].buildings]
		if not rows:
			self.message = u"Nothing selected - click a row or a group, or mark rows."
			self.armed = None
			return
		(rows, skipped) = self._exclusiveRows(rows)
		if not rows:
			self.message = u"Nothing to send: " + self._skippedText(skipped)
			self.armed = None
			return
		iPlace = {"EPFront": EPD.PLACE_FRONT, "EPBack": EPD.PLACE_BACK, "EPReplace": EPD.PLACE_REPLACE}[szAction]
		# One wonder of a kind with a limit in two cities: only one of them could finish it
		perBuilding = {}
		for (iCity, iBuilding) in rows:
			perBuilding.setdefault(iBuilding, []).append(iCity)
		for (iBuilding, ids) in perBuilding.items():
			if len(ids) > 1 and EPD.isWonder(iBuilding):
				self.message = u"%s is a %s: mark it in one city only." % (GC.getBuildingInfo(iBuilding).getDescription(),
					EPD.KIND_NAMES[EPD.buildingKind(iBuilding)])
				self.armed = None
				return
		chained = [r for r in rows if self._chainOf(r[0], r[1]) is not None]
		if chained and iPlace == EPD.PLACE_REPLACE:
			self.message = u"Replace takes no building that needs others first: use Front or End of the queue."
			self.armed = None
			return
		noFront = [r for r in chained if self._frontChainOf(r[0], r[1]) is None]
		if noFront and iPlace == EPD.PLACE_FRONT:
			self.message = u"%s cannot go to the front (a queued prerequisite cannot move): use End of the queue." % (
				_plural(len(noFront), u"order", u"orders"))
			self.armed = None
			return
		perCity = {}
		for (iCity, iBuilding) in rows:
			perCity.setdefault(iCity, []).append(iBuilding)
		if iPlace == EPD.PLACE_REPLACE:
			for (iCity, buildings) in perCity.items():
				if len(buildings) > 1:
					self.message = u"Replace takes one building per city (%s has %d)." % (self.cities[iCity].name, len(buildings))
					self.armed = None
					return
		if len(rows) > _confirmAbove("ConfirmOrders", ARM_ABOVE) and self.armed != (szAction, len(rows)):
			self.armed = (szAction, len(rows))
			self.message = u"%d orders for %s: click the link again to send them." % (len(rows), _plural(len(perCity), u"city", u"cities"))
			return
		self.armed = None
		EPLog.write(u"send %s: %s to %s (%s)" % (EPD.PLACE_NAMES[iPlace], _plural(len(rows), u"building", u"buildings"),
			_plural(len(perCity), u"city", u"cities"), szWhat))
		nOrders = 0
		for (iCity, buildings) in perCity.items():
			cd = self.cities[iCity]
			buildings.sort(key=lambda b: (cd.buildings[b], b))	# quickest first
			# prerequisites in front of the buildings needing them; at the front with the queued ones
			bChains = len([b for b in buildings if self._chainOf(iCity, b) is not None]) > 0
			items = self._withChains(iCity, buildings, iPlace == EPD.PLACE_FRONT)
			if bChains and iPlace == EPD.PLACE_FRONT:
				steps = EPD.planFront(cd, [(EPD.ORDER_CONSTRUCT, b) for b in items])
			else:
				steps = EPD.planOrders(cd, [(EPD.ORDER_CONSTRUCT, b) for b in items], iPlace, bChains)
			szItems = u", ".join([u"%s (%d turns at the front)" % (GC.getBuildingInfo(b).getDescription(), cd.buildings[b])
				for b in buildings])
			if len(items) > len(buildings):
				szItems += u"; with prerequisites: " + u", ".join([GC.getBuildingInfo(b).getDescription() for b in items])
			self._logSend(cd, steps, szItems)
			EPD.sendPlan(iCity, steps)
			self.touched.append(iCity)
			nOrders += len(items)
		self.message = u"Sent %s to %s (%s)." % (_plural(nOrders, u"order", u"orders"), _plural(len(perCity), u"city", u"cities"),
			EPD.PLACE_NAMES[iPlace])
		if skipped:
			self.message += u" " + self._skippedText(skipped)
			EPLog.write(u"skipped (exclusive): " + u", ".join([u"%s in %s (%s)" % (GC.getBuildingInfo(b).getDescription(),
				self.cities[c].name, GC.getBuildingInfo(o).getDescription()) for (c, b, o) in skipped]))
		self._redrawMarks(self.marks.clear())
		self.pickMarked = {}
		self.dirtyAt = time.clock() + REFRESH_DELAY

	def _openCity(self):
		if self.iView == VIEW_UNITS:
			return
		iCity = self._focusCity()
		if self.iView == VIEW_CITIES:
			iCity = self.iCitySel
		if iCity is None and self.groupSel is not None and self.groupSel[1]:
			iCity = self.groupSel[1][0][0]
		city = None
		if iCity is not None:
			city = self._city(iCity)
		if city is None:
			self.message = u"Select a row first."
			return
		self.hideScreen()
		CyInterface().selectCity(city, False)

	# --- queue optimizer: in the city section of every view ------------------------------------------------

	def _drawOptimizer(self, x, y, iCity):
		"""The optimizer's verdict for the city, worked out at once: the proposal and "Apply this order" only if the queue can finish sooner;
		the "also add" switch."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		result = self._optCached(iCity)
		szBox = u"[ ]"
		if self.iOptAdd:
			szBox = u"[x]"
		szAdd = u"<font=2>" + (LINK % (szBox + u" also add production buildings")) + u"</font>"
		screen.setText("EPOptAdd", "Background", szAdd, 1<<1, x + self.rightW, y, 0, eFont, eWidGen, -1, -1)
		if result is None:
			return y + 26
		(orders, before, after, added, gains, iBarrier) = result
		lines = self._optimizerLines(self.cities[iCity], result)
		if not after < before:
			self._label("EPOpt", u"<font=2>%s</font>" % lines[0], x, y)
			y += 24
			if len(lines) > 1:
				self._label("EPOptText", u"<font=2>%s</font>" % lines[1], x, y)
				y += 24
			return y + 4
		self._label("EPOpt", u"<font=2b>Optimizer:</font> <font=2>%s</font>" % lines[0], x, y)
		y += 26
		self._button("EPOptApply", u"Apply this order", x, y)
		y += BUTTON_H + 6
		h = min(len(lines) - 1, 9) * 20 + 8
		h = min(h, self.H - y - 40)
		if h > 24:
			screen.addMultilineText("EPOptText", u"<font=2>%s</font>" % u"\n".join(lines[1:]), x, y, self.rightW, h, eWidGen, -1, -1, 1<<0)
			y += h
		return y + PANEL_GAP

	def _optimizerLines(self, cd, result):
		(orders, before, after, added, gains, iBarrier) = result
		if before == (0, 0):
			return [GREY % u"Nothing in the queue to put in order."]
		szBarrier = u""
		if iBarrier >= 0:	# a reorder pops the queue's end: what the game would not take back keeps its place
			(eType, iData) = cd.orders[iBarrier][:2]
			szBarrier = u"Orders 1-%d stay: %s cannot be queued again now (a prerequisite is missing)." % (iBarrier + 1,
				EPD.orderName(eType, iData))
		if not after < before:
			szText = u"Queue order: the quickest already (done in %s)." % EPD.turnsText(before[0])
			if self.iOptAdd and self.bNoNeeded:
				szText += u" (Adding buildings needs the Empire Production DLL of this version.)"
			elif self.iOptAdd:
				szText += u" No production building the city could add pays for itself in this queue."
			lines = [GREY % szText]
			if szBarrier:
				lines.append(ORANGE % szBarrier)
			return lines
		if after[0] < before[0]:
			lines = [GREEN % (u"Done in %s instead of %s." % (EPD.turnsText(after[0]), EPD.turnsText(before[0])))]
		else:
			lines = [GREEN % (u"Done in %s, as now; the orders finish %d turns earlier in total." % (EPD.turnsText(after[0]),
				before[1] - after[1]))]
		if szBarrier:
			lines.append(ORANGE % szBarrier)
		oldPos = {}
		for i in range(len(cd.orders)):
			oldPos[(cd.orders[i][0], cd.orders[i][1])] = i
		for i in range(len(orders)):
			(eType, iData) = orders[i][:2]
			szItem = u"%d. %s%s" % (i + 1, _icon(eType, iData), EPD.orderName(eType, iData))
			if eType == EPD.ORDER_CONSTRUCT and gains.get(iData, 0) > 0:
				szItem += u" " + _amountText(("yield", 1), gains[iData], 1)
			if eType == EPD.ORDER_CONSTRUCT and iData in added:
				szItem = YELLOW % (szItem + u" - new")
			elif oldPos.get((eType, iData), i) > i:
				szItem = YELLOW % (szItem + u" - up from %d." % (oldPos[(eType, iData)] + 1))
			lines.append(szItem)
		return lines

	def _optCached(self, iCity):
		key = (iCity, self.iOptAdd)
		if key not in self.optCache:
			try:
				self.optCache[key] = self._optimize(iCity)
			except:
				EPLog.exception("optimizer")
				self.optCache[key] = None
		return self.optCache[key]

	def _optimize(self, iCity):
		"""EPD.optimizeQueue for the city + (gains,): the production gains from CyCity.getBuildingEffects (the
		city screen's numbers); queued buildings the city cannot build yet (a queued building comes first) stay put;
		with "also add", the production buildings it can build now (the city screen's production sort) may join."""
		cd = self.cities.get(iCity)
		city = self._city(iCity)
		if cd is None or city is None:
			return None
		gains = {}
		fixed = {}		# orders the game would refuse once popped: CvCity::pushOrder checks canConstruct / canTrain
		for order in cd.orders:
			if order[0] == EPD.ORDER_CONSTRUCT and order[1] not in gains:
				values = self._effectValues((iCity, order[1]))
				iGain = 0
				if values is not None and len(values) > 1:
					iGain = values[1]
				gains[order[1]] = iGain
				# bContinue: all checks but "already queued" (the order is popped before it is pushed again)
				if not city.canConstruct(order[1], True, False, False):
					fixed[(order[0], order[1])] = 1
			elif order[0] == EPD.ORDER_TRAIN and not city.canTrain(order[1], False, False):
				fixed[(order[0], order[1])] = 1
		extras = []
		if self.iOptAdd and not self.bNoRanks and not self.bNoNeeded:
			self._ensureBuildings([iCity])
			ranks = {}
			try:
				ranks = cd.loadRanks(city, 0, 7)	# the city screen's production sort
			except AttributeError:
				self.bNoRanks = True
			for (iBuilding, iValue) in ranks.items():
				if iValue > 0 and iBuilding not in gains and self._chainOf(iCity, iBuilding) is None:
					try:
						iNeeded = city.getBuildingProductionNeeded(iBuilding)
					except AttributeError:
						self.bNoNeeded = True
						extras = []
						break
					extras.append((iBuilding, iNeeded, city.getProgressOnBuilding(iBuilding)))
					gains[iBuilding] = iValue
		if len(extras) > 1:		# of buildings that exclude each other, the one with the larger gain
			ranked = [(-gains[e[0]], e[0]) for e in extras]
			ranked.sort()
			taken = cd.queuedBuildings()
			allowed = {}
			for (iNeg, iBuilding) in ranked:
				if EPD.exclusiveWith(iBuilding, taken) is None:
					allowed[iBuilding] = 1
					taken.append(iBuilding)
			extras = [e for e in extras if e[0] in allowed]
		(orders, before, after, added, iBarrier) = EPD.optimizeQueue(cd, gains, fixed, extras)
		return (orders, before, after, added, gains, iBarrier)

	def _reorder(self, iCity, result):
		"""Sends the optimizer's order for one city; the number of messages."""
		cd = self.cities[iCity]
		steps = EPD.planReorder(cd.orders, result[0])
		if not steps:
			return 0
		self._logSend(cd, steps, u"reorder (optimizer: %s instead of %s)" % (EPD.turnsText(result[2][0]), EPD.turnsText(result[1][0])))
		EPD.sendPlan(iCity, steps)
		self.touched.append(iCity)
		return len(steps)

	def _applyOptimizer(self):
		iCity = self.queueCity		# the city whose proposal the panel shows
		if iCity is None or iCity not in self.cities:
			return
		result = self._optCached(iCity)
		if result is None or not result[2] < result[1]:
			return
		self._reorder(iCity, result)
		self.message = u"%s: queue reordered, done in %s instead of %s." % (self.cities[iCity].name,
			EPD.turnsText(result[2][0]), EPD.turnsText(result[1][0]))
		EPLog.write(u"EPOptApply: " + self.message)
		self.optShown = None
		self.dirtyAt = time.clock() + REFRESH_DELAY

	def _optimizeMarked(self):
		ids = [c for c in self.cityOrder if c in self.cityMarked]
		plans = []
		for iCity in ids:
			result = self._optCached(iCity)
			if result is not None and result[2] < result[1]:
				plans.append((iCity, result))
		if not plans:
			self.message = u"None of the %s can finish its queue sooner." % _plural(len(ids), u"marked city", u"marked cities")
			return
		if len(plans) > _confirmAbove("ConfirmCities", PROCESS_ARM_ABOVE) and self.armed != ("EPOptMarked", len(plans)):
			self.armed = ("EPOptMarked", len(plans))
			self.message = u""
			return
		self.armed = None
		iSaved = 0
		for (iCity, result) in plans:
			self._reorder(iCity, result)
			iSaved += result[1][0] - result[2][0]
		self.message = u"Reordered %s: %d turns sooner in total." % (_plural(len(plans), u"queue", u"queues"), iSaved)
		EPLog.write(u"EPOptMarked: " + self.message)
		self.cityMarked = {}
		self.optShown = None
		self.dirtyAt = time.clock() + REFRESH_DELAY

	# --- Cities view: one row per city; the right panel is the city section ------------------------------------

	def _cityLevels(self):
		levels = []
		for g in _levelsOf(self.iCityGroup, self.iCityThen, CITY_GROUP_NONE):
			if g == CITY_GROUP_REGION:
				levels.append((g, lambda items: _groupBy(items, lambda c: self.cities[c].region)))
			elif g == CITY_GROUP_STATE:
				levels.append((g, lambda items: _groupBy(items, self._cityStateOf)))
			elif g == CITY_GROUP_OPTIMIZE:
				levels.append((g, lambda items: _groupBy(items, self._cityOptimizeOf)))
		return levels

	def _cityOptimizeOf(self, iCity):
		iGroup = 1
		if self._canOptimize(iCity):
			iGroup = 0
		return (iGroup, CITY_OPTIMIZE_GROUPS[iGroup])

	def _cityState(self, cd):
		if cd.isIdle():
			return 0
		if EPD.strandedPositions(cd.orders):
			return 1
		return 2

	def _cityStateOf(self, iCity):
		iState = self._cityState(self.cities[iCity])
		return (iState, CITY_STATES[iState])

	def _drawCompact(self):
		"""The number format switch:
		right-aligned on the search row, "Numbers: exact" or "Numbers: rounded (1.2k)"; a click switches."""
		screen = self.getScreen()
		screen.deleteWidget("EPCCompact")
		szState = u"exact"
		if self.iCityCompact:
			szState = u"rounded (1.2k)"
		szText = u"<font=2>" + (GREY % u"Numbers: ") + (LINK % szState) + u"</font>"
		(x, y) = self.compactPos
		screen.setText("EPCCompact", "Background", szText, 1<<1, x, y, 0, FontTypes.GAME_FONT, WidgetTypes.WIDGET_GENERAL, -1, -1)

	def _drawCityShow(self, x=None, y=None, w=None):
		"""The stats the city table shows as columns: one toggle icon each, like the total yield's; a per-turn
		change has "/t" behind its icon; the hover says which. Returns the height it takes (it wraps)."""
		if x is None:
			(x, y, w) = self.cityShowRect
		self.cityShowRect = (x, y, w)
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		stats = _cityStats()
		for i in range(len(stats)):
			screen.deleteWidget("EPCStat" + str(i))
		for i in range(len(CITY_COL_LABELS)):
			screen.deleteWidget("EPCCol" + str(i))
		szLabel = u"<font=2>" + (GREY % u"Columns:") + u"</font>"
		self._label("EPCShowLabel", szLabel, x, y + 4)
		x0 = x + CyInterface().determineWidth(szLabel) + 10
		xIcon = x0
		yIcon = y
		for i in range(len(CITY_COL_LABELS)):		# Now, Queue and Notes can be switched off
			if self.iCityCols & (1 << i):
				szText = YELLOW % (u"[" + CITY_COL_LABELS[i] + u"]")
			else:
				szText = GREY % (u" " + CITY_COL_LABELS[i] + u" ")
			szText = u"<font=2>" + szText + u"</font>"
			screen.setText("EPCCol" + str(i), "Background", szText, 1<<0, xIcon, yIcon + 4, 0, eFont, eWidGen, -1, -1)
			xIcon += CyInterface().determineWidth(szText) + 8
		xIcon += 10
		for i in range(len(stats)):
			szIcon = stats[i][1]
			if stats[i][3] == "t":
				szIcon += u"<font=1>/t</font>"
			if self.iCityShow & (1 << i):
				szText = YELLOW % (u"[" + szIcon + u"]")
			else:
				szText = GREY % (u" " + szIcon + u" ")
			szText = u"<font=3>" + szText + u"</font>"
			wIcon = CyInterface().determineWidth(szText) + 8
			if xIcon + wIcon > x + w:
				xIcon = x0
				yIcon += 28
			screen.setText("EPCStat" + str(i), "Background", szText, 1<<0, xIcon, yIcon, 0, eFont, eWidGen, -1, -1)
			xIcon += wIcon
		return yIcon - y + 30

	def _drawCitiesView(self):
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		x0 = 12
		y = 80
		wBox = (self.leftW - 24) // 3
		screen.addDropDownBoxGFC("EPCGroup", x0, y, wBox, eWidGen, -1, -1, eFont)
		for i in range(len(CITY_GROUP_LABELS)):
			screen.addPullDownString("EPCGroup", CITY_GROUP_LABELS[i], i, i, i == self.iCityGroup)
		screen.addDropDownBoxGFC("EPCThen", x0 + wBox + 12, y, wBox, eWidGen, -1, -1, eFont)
		for i in range(len(CITY_THEN_LABELS)):
			screen.addPullDownString("EPCThen", CITY_THEN_LABELS[i], i, i, i == self.iCityThen)
		screen.addDropDownBoxGFC("EPCSort", x0 + 2 * (wBox + 12), y, self.leftW - 2 * (wBox + 12), eWidGen, -1, -1, eFont)
		for i in range(len(CITY_SORT_LABELS) + len(_cityStats())):
			screen.addPullDownString("EPCSort", self._citySortLabel(i), i, i, i == self.iCitySort)
		y += 36
		szDir = CITY_SORT_DIRECTIONS.get(self.iCitySort, (u"highest first", u"lowest first"))[self.iCityDir]
		screen.setText("EPCDir", "Background", u"<font=2>" + (LINK % szDir) + u"</font>", 1<<0, x0, y + 6, 0,
			eFont, eWidGen, -1, -1)
		self._drawSearch(x0 + 140, y, self.leftW // 2)
		self.compactPos = (x0 + self.leftW, y + 6)
		self._drawCompact()
		y += 36
		y += self._drawCityShow(x0, y, self.leftW)
		if self._cityLevels():
			szAll = u"<font=2>" + (LINK % u"Expand all") + u"</font>"
			screen.setText("EPExpandAll", "Background", szAll, 1<<0, x0, y, 0, eFont, eWidGen, -1, -1)
			screen.setText("EPCollapseAll", "Background", u"<font=2>" + (LINK % u"Collapse all") + u"</font>", 1<<0,
				x0 + CyInterface().determineWidth(szAll) + 20, y, 0, eFont, eWidGen, -1, -1)
		y += 24
		self.cityTableRect = (x0, y, self.leftW, self.H - y - 16)
		self._fillCityList()
		self._drawCityPanel()

	def _canOptimize(self, iCity):
		"""Can the optimizer make the city's queue finish sooner (its last order, or the orders in total)?"""
		result = self._optCached(iCity)
		return result is not None and result[2] < result[1]

	def _citySaving(self, iCity):
		result = self._optCached(iCity)
		if result is None or not result[2] < result[1]:
			return 0
		return result[1][0] - result[2][0]

	def _citySortKey(self, iCity):
		cd = self.cities[iCity]
		szName = cd.name.lower()
		if self.iCitySort == CITY_SORT_PRODUCTION:
			return (-cd.perTurn, szName)
		if self.iCitySort == CITY_SORT_ORDERS:
			return (-len([o for o in cd.orders if o[0] != EPD.ORDER_MAINTAIN]), szName)
		if self.iCitySort == CITY_SORT_DONE:
			return (cd.schedule()[1][0], szName)
		if self.iCitySort == CITY_SORT_SAVES:
			return (-self._citySaving(iCity), szName)
		if self.iCitySort == CITY_SORT_NOW:		# idle first, then the current order that finishes first
			if cd.isIdle():
				return (-1, szName)
			return (cd.schedule()[0][0], szName)
		if self.iCitySort >= len(CITY_SORT_LABELS):
			return (-self._cityStat(iCity, self.iCitySort - len(CITY_SORT_LABELS)), szName)
		return (szName,)

	def _cityStat(self, iCity, iStat):
		"""A stat of the city now (0 if the game cannot tell; the log says so once a stat)."""
		city = self._city(iCity)
		if city is None:
			return 0
		try:
			return int(_cityStats()[iStat][2](city))
		except:
			if iStat not in self.statErrors:
				self.statErrors[iStat] = 1
				EPLog.exception(u"city stat %s" % _cityStats()[iStat][0])
			return 0

	def _citySortLabel(self, iSort):
		if iSort < len(CITY_SORT_LABELS):
			return CITY_SORT_LABELS[iSort]
		return u"Sort: " + _cityStats()[iSort - len(CITY_SORT_LABELS)][0]

	def _cityColumns(self):
		"""[(header, width, justify, sort)] of the city table: City, production, the chosen text columns,
		the shown stats. Stats that do not fit are paged: self.cityPage = (first, shown, all) or None."""
		stats = _cityStats()
		shown = [i for i in range(len(stats)) if self._cityShowMask() & (1 << i)]
		wTable = self.cityTableRect[2] - 24		# the vertical scroll bar
		columns = [(u"City", 230, 1<<0, CITY_SORT_NAME), (_symbols()["yield"][1], 80, 1<<1, CITY_SORT_PRODUCTION)]
		text = []
		if self.iCityCols & (1 << CITY_COL_NOW):
			text.append([u"Now", 160, 1<<0, CITY_SORT_NOW])
		if self.iCityCols & (1 << CITY_COL_QUEUE):
			text.append([u"Queue", 170, 1<<0, CITY_SORT_DONE])
		if self.iCityCols & (1 << CITY_COL_NOTES):
			text.append([u"Notes", 170, 1<<0, CITY_SORT_SAVES])
		wFixed = 310 + sum([c[1] for c in text])
		widths = {}
		for i in shown:
			widths[i] = self._statColumnWidth(i)
		# the stat columns from the page's first one that fit; at least one
		self.cityPage = None
		if sum([widths[i] for i in shown]) > wTable - wFixed:
			self.iCityColOffset = max(0, min(self.iCityColOffset, len(shown) - 1))
			page = []
			wLeft = wTable - wFixed
			for i in shown[self.iCityColOffset:]:
				if page and widths[i] > wLeft:
					break
				page.append(i)
				wLeft -= widths[i]
			self.cityPage = (self.iCityColOffset, len(page), len(shown))
			shown = page
		wSpare = wTable - wFixed - sum([widths[i] for i in shown])
		if text and wSpare > 0:	# the first text column (Now, if on) takes what is left
			text[0][1] += wSpare
		columns.extend([tuple(c) for c in text])
		for i in shown:
			columns.append((self._statHeader(i), widths[i], 1<<1, len(CITY_SORT_LABELS) + i))
		return columns

	def _statHeader(self, iStat):
		stat = _cityStats()[iStat]
		if stat[3] == "t":
			return stat[1] + u"/t"
		return stat[1]

	def _statCellText(self, iCity, iStat):
		iValue = self._cityStat(iCity, iStat)
		szKind = _cityStats()[iStat][3]
		if self.iCityCompact:
			szText = _compactNumber(iValue, szKind in ("+", "t"))
			if szKind == "%":
				szText += u"%"
			return szText
		if szKind in ("+", "t"):
			return u"%+d" % iValue
		if szKind == "%":
			return u"%d%%" % iValue
		return u"%d" % iValue

	def _statColumnWidth(self, iStat):
		"""The width of a stat column: the widest of
		every city's value and the header with its sort mark. Measured as plain text: the cells' smaller font leaves a
		little room."""
		texts = {self._statHeader(iStat) + u" v": 1}
		for iCity in self.cities:
			texts[self._statCellText(iCity, iStat)] = 1
		wMax = 0
		for szText in texts:
			wMax = max(wMax, CyInterface().determineWidth(szText))
		return max(CITY_STAT_MIN_W, wMax + CITY_STAT_PAD)

	def _addListTable(self, szTable, x, y, w, h):
		self.tableRects[szTable] = (x, y, w, h)
		self._clearListTable(szTable)

	def _clearListTable(self, szTable):
		"""(Re)creates the table empty: the game has no call that empties a table."""
		screen = self.getScreen()
		(x, y, w, h) = self.tableRects[szTable]
		columns = LIST_COLUMNS[szTable]
		screen.deleteWidget(szTable)
		screen.addTableControlGFC(szTable, len(columns), x, y, w, h, True, False, 24, 24, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect(szTable, True)		# the clicked / selected row lights up
		wRest = w - 24 - sum([c[1] for c in columns])
		widths = []
		for i in range(len(columns)):
			wCol = columns[i][1]
			if not wCol:
				wCol = max(120, wRest)
			widths.append(wCol)
		self.tableWidths[szTable] = widths
		self.tableRowData[szTable] = []
		self._drawListHeads(szTable)

	def _tableAppend(self, szTable, szText, eWidget, iData1, iData2):
		iRow = self.getScreen().appendTableRow(szTable)
		self.tableRowData[szTable].append(iData1)
		self._tableWrite(szTable, iRow, szText, eWidget, iData1, iData2)
		return iRow

	def _tableWrite(self, szTable, iRow, szText, eWidget, iData1, iData2):
		"""A row's cells: szText split at CELL (a colour tag never spans a CELL)."""
		screen = self.getScreen()
		cells = szText.split(CELL)
		columns = LIST_COLUMNS[szTable]
		for i in range(len(columns)):
			szCell = u""
			if i < len(cells):
				szCell = cells[i]
			screen.setTableText(szTable, i, iRow, u"<font=2>" + szCell + u"</font>", "", eWidget, iData1, iData2, columns[i][2])

	def _tableRowData(self, szTable, inputClass):
		"""The clicked row's data (a table click names its row: getMouseY, as the Domestic Advisor reads it)."""
		iRow = inputClass.getMouseY()
		rows = self.tableRowData.get(szTable, [])
		if 0 <= iRow < len(rows):
			return rows[iRow]
		return -1

	def _drawHeads(self, szPrefix, szTable, rect, heads):
		"""The header of a table: the
		game draws it - label, and " v" / " ^" on the column sorted by - and over each cell that sorts lies an image
		button without art as large as the cell that takes the click (the game's header tells Python nothing).
		heads = [(label, width, justify, state)], state None = no sort, 0 = a sort, 1 / 2 = sorted by it, normal / reversed. Returns the x after
		the last column."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		for i in range(self.headCounts.get(szPrefix, 0)):
			screen.deleteWidget(szPrefix + str(i))
		(x, y, w, h) = rect
		xCol = x + 2
		for i in range(len(heads)):
			(szHead, wCol, iJustify, iState) = heads[i]
			if iState:
				szHead += (u" v", u" ^")[iState - 1]
			screen.setTableColumnHeader(szTable, i, u"<font=2>" + szHead + u"</font>", wCol)
			if iState is not None:		# an image button without art takes the click (no black dots)
				screen.setImageButton(szPrefix + str(i), "", xCol, y, wCol, CITY_HEAD_H, eWidGen, -1, -1)
			xCol += wCol
		self.headCounts[szPrefix] = len(heads)
		return xCol

	def _deleteHeads(self):
		screen = self.getScreen()
		for (szPrefix, n) in self.headCounts.items():
			for i in range(n):
				screen.deleteWidget(szPrefix + str(i))
		self.headCounts = {}

	def _listHeadStates(self, szTable):
		"""Per column of a list table: None (no sort), 0, or 1 / 2 (sorted by it, normal / reversed)."""
		states = [None] * len(LIST_COLUMNS[szTable])
		if szTable == "EPList":
			iSort = BUILDING_SORTS[self._filterSort()[1]][0]
			for i in LIST_SORT_COLUMNS:
				states[i] = 0
			iActive = 3
			if iSort == SORT_NAME:
				iActive = 0
			elif iSort == SORT_TURNS:
				iActive = 1
			states[iActive] = 1 + self._sortDir()
		else:
			iSort = UNIT_SORT_LIST[self.iUnitSort][0]
			states = [0] * len(states)
			iActive = 3
			for (iCol, sorts) in ((0, (SORT_NAME,)), (1, (UNIT_SORT_OWNED,)), (2, (UNIT_SORT_CITIES, UNIT_SORT_FASTEST)),
					(4, (UNIT_SORT_QUEUED,))):
				if iSort in sorts:
					iActive = iCol
			states[iActive] = 1 + self.iUnitDir
		return states

	def _drawListHeads(self, szTable):
		columns = LIST_COLUMNS[szTable]
		widths = self.tableWidths[szTable]
		states = self._listHeadStates(szTable)
		(x, y, w, h) = self.tableRects[szTable]
		heads = [(columns[i][0], widths[i], columns[i][2], states[i]) for i in range(len(columns))]
		self._drawHeads(LIST_HEAD_PREFIX[szTable], szTable, (x, y, w, CITY_HEAD_H), heads)

	def _sortListBy(self, szTable, iCol):
		"""A header click: sort by the column; the column sorted by already: the other direction."""
		if szTable == "EPList":
			(iMask, iSortPos) = self._filterSort()
			sorts = [s[0] for s in BUILDING_SORTS]
			iSort = sorts[iSortPos]
			if iCol == 0:
				iPos = sorts.index(SORT_NAME)
			elif iCol == 1:
				iPos = sorts.index(SORT_TURNS)
			elif iCol == 3:		# the value: the value sort on, else the total yield change
				iPos = iSortPos
				if iSort in (SORT_NAME, SORT_TURNS):
					iPos = sorts.index(SORT_YIELD)
			else:
				return
			if iPos == iSortPos:
				self._flipSortDir()
			else:
				szAttr = {VIEW_IDLE: "iIdleDir", VIEW_BUILDINGS: "iBldDir"}.get(self._settingsView(), "iWonDir")
				setattr(self, szAttr, 0)
			self.armed = None
			self.message = u""
			self._applyFilterSort(iMask, iPos)
			self._drawSortRow()
			return
		sorts = [s[0] for s in UNIT_SORT_LIST]
		iSort = sorts[self.iUnitSort]
		if iCol == 0:
			iPos = sorts.index(SORT_NAME)
		elif iCol == 1:
			iPos = sorts.index(UNIT_SORT_OWNED)
		elif iCol == 2:		# most cities stays most cities; else fastest
			iPos = sorts.index(UNIT_SORT_FASTEST)
			if iSort == UNIT_SORT_CITIES:
				iPos = self.iUnitSort
		elif iCol == 3:		# the value sort on, else strength
			iPos = self.iUnitSort
			if iSort <= 0:
				iPos = sorts.index(2)
		else:
			iPos = sorts.index(UNIT_SORT_QUEUED)
		if iPos == self.iUnitSort:
			self.iUnitDir = 1 - self.iUnitDir
		else:
			(self.iUnitSort, self.iUnitDir) = (iPos, 0)
		self.armed = None
		self.message = u""
		self._showView()		# the Sort pull-down follows

	def _drawCityHeads(self):
		"""The city table's header row: a click sorts by the column, again the other direction. Overflowing
		stat columns get "<" ">"."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		screen.deleteWidget("EPCPrev")
		screen.deleteWidget("EPCNext")
		(x, y, w, h) = self.cityTableRect
		heads = []
		for (szHead, wCol, iJustify, iSort) in self.cityColumns:
			iState = 0
			if iSort == self.iCitySort:
				iState = 1 + self.iCityDir
			heads.append((szHead, wCol, iJustify, iState))
		xCol = self._drawHeads("EPCHead", "EPCities", (x, y, w, CITY_HEAD_H), heads)
		if self.cityPage is not None:
			(iFirst, nShown, nAll) = self.cityPage
			if iFirst > 0:
				screen.setText("EPCPrev", "Background", u"<font=3>" + (LINK % u"<") + u"</font>", 1<<0, xCol + 2, y + 1, 0,
					eFont, eWidGen, -1, -1)
			if iFirst + nShown < nAll:
				screen.setText("EPCNext", "Background", u"<font=3>" + (LINK % u">") + u"</font>", 1<<0, xCol + 14, y + 1, 0,
					eFont, eWidGen, -1, -1)

	def _sortCityBy(self, iSort):
		if iSort == self.iCitySort:
			self.iCityDir = 1 - self.iCityDir
		else:
			(self.iCitySort, self.iCityDir) = (iSort, 0)
		self._showView()

	def _cityShowMask(self):
		"""The shown stat columns: the chosen ones and the one sorted by."""
		iShow = self.iCityShow
		if self.iCitySort >= len(CITY_SORT_LABELS):
			iShow = iShow | (1 << (self.iCitySort - len(CITY_SORT_LABELS)))
		return iShow

	def _fillCityList(self):
		screen = self.getScreen()
		(x, y, w, h) = self.cityTableRect
		columns = self._cityColumns()
		screen.deleteWidget("EPCities")
		screen.addTableControlGFC("EPCities", len(columns), x, y, w, h, True, False, 24, 24, TableStyles.TABLE_STYLE_STANDARD)
		screen.enableSelect("EPCities", True)		# the clicked / selected row lights up
		self.cityColumns = columns
		self._drawCityHeads()
		ids = [c for c in self.cityOrder if self._matches(self.cities[c].name)]
		fStart = time.clock()
		keys = [(self._citySortKey(c), c) for c in ids]
		if self.iCitySort == CITY_SORT_SAVES or CITY_GROUP_OPTIMIZE in (self.iCityGroup, self.iCityThen):
			EPLog.write(u"optimizer for %s (also add: %d): %.3f s" % (_plural(len(ids), u"city", u"cities"), self.iOptAdd,
				time.clock() - fStart))
		keys.sort()
		if self.iCityDir:
			keys.reverse()
		ids = [c for (k, c) in keys]
		self.cityRows = []
		self.cityHeaders = {}
		self.cityRowPos = {}
		self.cityRowData = []
		self.iCityHeaderData = HEADER_DATA
		self.iCitySelRow = -1
		if not ids:
			self._cityTableRow([GREY % u"- no city matches the search -"], -1)
		self._emitGroups(ids, self._cityLevels(), self._cityHeader, self._appendCityRow)
		self.iShown = len(self.cityRows)
		if self.iCitySelRow >= 0:
			screen.selectRow("EPCities", self.iCitySelRow, True)

	def _cityTableRow(self, cells, iData, iRow=None):
		"""Writes a table row (a new one if iRow is None): cells by column, missing ones empty."""
		screen = self.getScreen()
		if iRow is None:
			iRow = screen.appendTableRow("EPCities")
			self.cityRowData.append(iData)
		for i in range(len(self.cityColumns)):
			szText = u""
			if i < len(cells):
				szText = cells[i]
			screen.setTableText("EPCities", i, iRow, u"<font=2>" + szText + u"</font>", "", WidgetTypes.WIDGET_GENERAL,
				iData, 0, self.cityColumns[i][2])
		return iRow

	def _cityHeader(self, key, iGrouping, szLabel, members, bOpen, szIndent):
		iData = self.iCityHeaderData
		self.iCityHeaderData -= 1
		self.cityHeaders[iData] = (key, members)
		szSign = u"[+]"
		if bOpen:
			szSign = u"[-]"
		nIdle = len([c for c in members if self.cities[c].isIdle()])
		szCount = _plural(len(members), u"city", u"cities")
		if nIdle and iGrouping != CITY_GROUP_STATE:
			szCount += u" - " + (ORANGE % (u"%d idle" % nIdle))
		cells = [u"%s%s <font=2b>%s</font>" % (szIndent, szSign, szLabel), u""]
		if len(self.cityColumns) > 2 and self.cityColumns[2][3] in (CITY_SORT_NOW, CITY_SORT_DONE, CITY_SORT_SAVES):
			cells.append(szCount)
		else:
			cells[1] = szCount
		self._cityTableRow(cells, iData)

	def _appendCityRow(self, iCity, szIndent):
		iData = len(self.cityRows)
		self.cityRows.append(iCity)
		iRow = self._cityTableRow(self._cityCells(iCity, szIndent), iData)
		self.cityRowPos[iCity] = (iRow, iData, szIndent)
		if iCity == self.iCitySel:
			self.iCitySelRow = iRow

	def _cityCells(self, iCity, szIndent):
		"""The city's table cells, by self.cityColumns: name, production, the chosen text columns, the shown stats."""
		cd = self.cities[iCity]
		stats = _cityStats()
		cells = []
		for (szHead, wCol, iJustify, iSort) in self.cityColumns:
			if iSort == CITY_SORT_NAME:
				szName = u"<font=2b>%s</font>" % cd.name
				if iCity in self.cityMarked:
					szName = (YELLOW % u"[x] ") + szName
				elif iCity == self.iCitySel:
					szName = _selectedName(szName)
				cells.append(szIndent + szName)
			elif iSort == CITY_SORT_PRODUCTION:
				if self.iCityCompact:
					cells.append(_compactNumber(cd.perTurn) + _symbols()["yield"][1])
				else:
					cells.append(u"%d%s" % (cd.perTurn, _symbols()["yield"][1]))
			elif iSort == CITY_SORT_NOW:
				cells.append(_nowText(cd))
			elif iSort == CITY_SORT_DONE:
				nOrders = len([o for o in cd.orders if o[0] != EPD.ORDER_MAINTAIN])
				szQueue = u""
				if nOrders:
					szQueue = u"%s, done in %s" % (_plural(nOrders, u"order", u"orders"), EPD.turnsText(cd.schedule()[1][0]))
				cells.append(szQueue)
			elif iSort == CITY_SORT_SAVES:
				notes = []
				nStranded = len(EPD.strandedPositions(cd.orders))
				if nStranded:
					notes.append(ORANGE % (u"%d behind the process" % nStranded))
				if (iCity, self.iOptAdd) in self.optCache:
					iSaved = self._citySaving(iCity)
					if iSaved:
						notes.append(GREEN % (u"%s sooner" % _plural(iSaved, u"turn", u"turns")))
				cells.append(u", ".join(notes))
			else:
				cells.append(self._statCellText(iCity, iSort - len(CITY_SORT_LABELS)))
		return cells

	def _rewriteCityRow(self, iCity):
		if iCity in self.cityRowPos:
			(iRow, iData, szIndent) = self.cityRowPos[iCity]
			self._cityTableRow(self._cityCells(iCity, szIndent), iData, iRow)

	def _onCityListClick(self, inputClass):
		iRow = inputClass.getMouseY()		# a table click: the row (as the Domestic Advisor reads it)
		iData = -1
		if 0 <= iRow < len(self.cityRowData):
			iData = self.cityRowData[iRow]
		self.armed = None
		self.message = u""
		bCtrl = self._isCtrlClick(inputClass)
		bShift = _isShiftDown() or inputClass.isShiftKeyDown()
		if iData in self.cityHeaders:
			(key, members) = self.cityHeaders[iData]
			if bCtrl:	# the whole group is marked or unmarked
				bOn = len([c for c in members if c in self.cityMarked]) < len(members)
				for c in members:
					if bOn:
						self.cityMarked[c] = 1
					elif c in self.cityMarked:
						del self.cityMarked[c]
			else:
				k = (VIEW_CITIES, key)
				if k in self.expanded:
					del self.expanded[k]
				else:
					self.expanded[k] = True
			self._fillCityList()
			self._drawCityPanel()
			return 1
		if iData < 0 or iData >= len(self.cityRows):
			return 1
		iCity = self.cityRows[iData]
		if _isAltDown() or inputClass.isAltKeyDown():
			city = self._city(iCity)
			if city is not None:
				self.hideScreen()
				CyInterface().selectCity(city, False)
			return 1
		changed = [iCity]
		if bShift and self.cityAnchor in self.cityRows:
			iFrom = list(self.cityRows).index(self.cityAnchor)
			if iFrom > iData:
				(iFrom, iTo) = (iData, iFrom)
			else:
				iTo = iData
			for c in self.cityRows[iFrom:iTo + 1]:
				self.cityMarked[c] = 1
				changed.append(c)
		elif bCtrl:
			if iCity in self.cityMarked:
				del self.cityMarked[iCity]
			else:
				self.cityMarked[iCity] = 1
			self.cityAnchor = iCity
		else:
			changed.extend(list(self.cityMarked.keys()))
			self.cityMarked = {}
			self.cityAnchor = iCity
		if self.iCitySel != iCity:
			self.optShown = None
			changed.append(self.iCitySel)		# its selection mark goes
		self.iCitySel = iCity
		for c in changed:
			self._rewriteCityRow(c)
		self._drawCityPanel()
		return 1

	def _drawCityPanel(self):
		"""The right panel of the Cities view: tabs Queue (the city's queue, process, optimizer; process and
		optimizer for the marked cities) and Build (what the chosen cities can build, with the Buildings view's filters)."""
		screen = self.getScreen()
		for szWidget in PANEL_WIDGETS + BUILD_TAB_WIDGETS:
			screen.deleteWidget(szWidget)
		for iProcess in _processIds():
			screen.deleteWidget("EPProc" + str(iProcess))
			screen.deleteWidget("EPTProc" + str(iProcess))
		self._deletePrereqs(screen)
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		x = self.xR
		y = 80
		if self.iCitySel not in self.cities:
			self.iCitySel = None
		xTab = x
		for (i, szName, szText) in ((CITY_TAB_QUEUE, "EPTabQueue", u"Queue"), (CITY_TAB_BUILD, "EPTabBuild", u"Build")):
			if i == self.iCityTab:
				szTab = u"<font=3b>" + (YELLOW % szText) + u"</font>"
			else:
				szTab = u"<font=3>" + (LINK % szText) + u"</font>"
			screen.setText(szName, "Background", szTab, 1<<0, xTab, y, 0, eFont, eWidGen, -1, -1)
			xTab += CyInterface().determineWidth(szTab) + 30
		links = []
		if self.iCitySel is not None:
			links.append(("EPOpenCity", u"Open city"))
		if self.cityMarked:
			links.append(("EPCMarkNone", u"Unmark all"))
		self._drawPanelLinks(links, y)
		y += 34
		if self.message:
			self._label("EPMessage", u"<font=2>" + (YELLOW % self.message) + u"</font>", x, y)
			y += 24
		self.queueCity = self.iCitySel
		if self.iCityTab == CITY_TAB_BUILD:
			y = self._drawBuildTab(x, y)
		else:
			y = self._drawQueueTab(x, y)
		self._drawHelp(x, y)

	def _chosenCities(self):
		"""The cities the Build tab and the marked-cities rows work on: the marked ones, else the selected one."""
		marked = [c for c in self.cityOrder if c in self.cityMarked]
		if marked:
			return marked
		if self.iCitySel is not None:
			return [self.iCitySel]
		return []

	def _drawQueueTab(self, x, y):
		marked = [c for c in self.cityOrder if c in self.cityMarked]
		if marked:		# the marked cities: their process, the optimizer for all of them
			self._label("EPCMarkedLabel", u"<font=2b>%s marked</font>" % _plural(len(marked), u"city", u"cities"), x, y)
			y += 26
			self._drawProcessRow("EPTProc", u"Process for the marked cities:", x, y, marked, None)
			y += FILTER_SIZE + PANEL_GAP
			nCan = len([c for c in marked if self._canOptimize(c)])
			if nCan:
				szText = u"Optimize %d of the %s" % (nCan, _plural(len(marked), u"marked city", u"marked cities"))
				if nCan == len(marked):
					szText = u"Optimize the %s" % _plural(len(marked), u"marked city", u"marked cities")
				if self.armed is not None and self.armed[0] == "EPOptMarked":
					szText = u"Click again: reorder %d queues" % self.armed[1]
				self._button("EPOptMarked", szText, x, y)
				y += BUTTON_H + PANEL_GAP
			else:
				self._label("EPCNoOpt", u"<font=2>" + (GREY % u"No marked city's queue can finish sooner.") + u"</font>", x, y)
				y += 26 + PANEL_GAP
		if self.iCitySel is None:
			if not marked:
				self._label("EPSelSub", u"<font=2>" + (GREY % VIEW_TEXTS[VIEW_CITIES]) + u"</font>", x, y)
				y += 30
			return y
		return self._drawCity(x, y + 4, self.iCitySel)

	def _drawBuildTab(self, x, y):
		"""What the chosen cities can build, one row per building, with the Buildings view's filter icons and
		sort; chosen rows (click, Ctrl+click) go to those cities with Front / End."""
		screen = self.getScreen()
		ids = self._chosenCities()
		if not ids:
			self._label("EPBuildLabel", u"<font=2>" + (GREY % u"Click a city (or mark several) to see what they can build.") + u"</font>", x, y)
			self.groupSel = None
			return y + 30
		szWhere = self.cities[ids[0]].name
		if len(ids) > 1:
			szWhere = u"the " + _plural(len(ids), u"marked city", u"marked cities")
		self._label("EPBuildLabel", u"<font=2b>Build in %s:</font>" % szWhere, x, y)
		xKind = x + CyInterface().determineWidth(u"<font=2b>Build in %s:</font>" % szWhere) + 20
		for i in range(len(BUILD_KIND_LABELS)):		# buildings / wonders / units
			if i == self.iBuildKind:
				szKind = u"<font=2b>" + (YELLOW % BUILD_KIND_LABELS[i]) + u"</font>"
			else:
				szKind = u"<font=2>" + (LINK % BUILD_KIND_LABELS[i]) + u"</font>"
			screen.setText("EPBKind" + str(i), "Background", szKind, 1<<0, xKind, y, 0, FontTypes.GAME_FONT,
				WidgetTypes.WIDGET_GENERAL, -1, -1)
			xKind += CyInterface().determineWidth(szKind) + 20
		y += 30
		if self.iBuildKind == BUILD_KIND_UNITS:
			self.buildEntries = self._buildUnitEntries(ids)
		else:
			(iMask, iSortPos) = self._filterSort()
			self._drawFilterRow("EPBFlt", x, y + 8, self.rightW, BUILDING_FILTERS, iMask)
			self.filterY = y + 8
			(self.sortX, self.sortW) = (x, self.rightW)
			self._drawSortRow()
			y += 80
			self.buildEntries = self._buildEntries(ids)
		hButtons = 24 + BUTTON_H + PANEL_GAP
		hList = max(min(len(self.buildEntries) + 1, 20) * PANEL_ROW_H + 8, 60)
		hList = min(hList, self.H - y - hButtons - 50)
		screen.addListBoxGFC("EPBuildList", u"", x, y, self.rightW, hList, TableStyles.TABLE_STYLE_STANDARD)
		iSelRow = 0
		bUnits = self.iBuildKind == BUILD_KIND_UNITS
		for i in range(len(self.buildEntries)):
			(iBuilding, members) = self.buildEntries[i]
			if bUnits:
				szText = self._buildUnitText(iBuilding, members, len(ids))
				(eCity, eAll) = (WIDGET_EP_CITY_UNIT, WIDGET_EP_UNIT)
			else:
				szText = self._buildEntryText(iBuilding, members, len(ids))
				(eCity, eAll) = (WIDGET_EP_CITY_BUILDING, WIDGET_EP_BUILDING)
			if len(ids) == 1:
				(eWidget, iData1) = (eCity, ids[0])
			else:
				(eWidget, iData1) = (eAll, i)
			screen.appendListBoxStringNoUpdate("EPBuildList", szText, eWidget, iData1, iBuilding, 1<<0)
			if iBuilding in self.buildSel and not iSelRow:
				iSelRow = i
		if not self.buildEntries:
			screen.appendListBoxStringNoUpdate("EPBuildList", GREY % u"- nothing: check the filters -", WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		screen.updateListBox("EPBuildList")
		screen.setSelectedListBoxStringGFC("EPBuildList", iSelRow)
		y += hList + 8
		# the chosen buildings in the chosen cities are the selection the order buttons send
		chosen = [(iBuilding, members) for (iBuilding, members) in self.buildEntries if iBuilding in self.buildSel]
		rows = []
		for (iBuilding, members) in chosen:
			rows.extend(members)
		self.pickMarked = {}
		self.pickRow = None
		if rows:
			szLabel = self._buildItemName(chosen[0][0])
			if len(chosen) > 1:
				szLabel = u"%d %s" % (len(chosen), BUILD_KIND_LABELS[self.iBuildKind].lower())
			self.groupSel = (szLabel, rows)
			y = self._drawOrderButtons(x, y)
		else:
			self.groupSel = None
			szWhat = {BUILD_KIND_UNITS: u"a unit"}.get(self.iBuildKind, u"a building")
			self._label("EPTargets", u"<font=2>" + (GREY % (u"Click %s, Ctrl+click several; then add them at the front or the end of the queues." % szWhat)) + u"</font>", x, y)
			y += 30
		return y

	def _buildEntries(self, ids):
		"""[(building, [(city ID, building)])] the cities can build, through the Buildings view's filters, in its sort."""
		self._ensureBuildings(ids)
		self._loadRanks(ids)
		pairs = []
		for iCity in ids:
			cd = self.cities[iCity]
			for iBuilding in cd.buildings.keys():
				if EPD.isWonder(iBuilding) != (self.iBuildKind == BUILD_KIND_WONDERS):
					continue
				if self.ranks is not None and (iCity, iBuilding) not in self.ranks:
					continue
				szName = GC.getBuildingInfo(iBuilding).getDescription()
				pairs.append((self._sortKey(iCity, iBuilding, szName, cd.name, False), (iCity, iBuilding)))
		pairs.sort()
		if self._sortDir():
			pairs.reverse()
		order = []
		byBuilding = {}
		for (key, row) in pairs:
			if row[1] not in byBuilding:
				byBuilding[row[1]] = []
				order.append(row[1])
			byBuilding[row[1]].append(row)
		return [(iBuilding, byBuilding[iBuilding]) for iBuilding in order]

	def _buildItemName(self, iItem):
		if self.iView == VIEW_CITIES and self.iBuildKind == BUILD_KIND_UNITS:
			return GC.getUnitInfo(iItem).getDescription()
		return GC.getBuildingInfo(iItem).getDescription()

	def _buildUnitEntries(self, ids):
		"""[(unit, [(city ID, unit)])] the cities can train, the quickest first."""
		self.buildTurns = {}
		best = {}
		byUnit = {}
		for iCity in ids:
			cd = self.cities[iCity]
			if cd.units is None:
				cd.loadUnits(self._city(iCity))
			for iUnit in cd.units.keys():
				start = cd.unitStart(iUnit, True)
				iTurns = EPD.advance(start[0], start[1], start[3])[0]
				self.buildTurns[(iCity, iUnit)] = iTurns
				byUnit.setdefault(iUnit, []).append((iCity, iUnit))
				best[iUnit] = min(best.get(iUnit, EPD.NEVER), iTurns)
		units = [(best[u], GC.getUnitInfo(u).getDescription(), u) for u in byUnit.keys()]
		units.sort()
		return [(u, byUnit[u]) for (t, n, u) in units]

	def _buildUnitText(self, iUnit, members, nCities):
		szMark = u""
		if iUnit in self.buildSel:
			szMark = YELLOW % u"[x] "
		parts = [szMark + _icon(EPD.ORDER_TRAIN, iUnit) + (u"<font=2b>%s</font>" % self._buildItemName(iUnit)) + u" " +
			(GREY % (u"(%d owned)" % self._ownedUnits(iUnit)))]
		turns = [self.buildTurns[r] for r in members]
		if nCities == 1:
			parts.append(EPD.turnsText(turns[0]))
		else:
			parts.append(u"%d of %d cities, %s" % (len(members), nCities, self._turnRange(turns)))
		return u" - ".join(parts)

	def _sendBuildUnits(self, szAction):
		"""Front / End for the Build tab's units: one of each chosen unit in each chosen city that can train it."""
		rows = []
		if self.groupSel is not None:
			rows = self.groupSel[1]
		if not rows:
			self.message = u"Nothing selected - click a unit."
			self.armed = None
			return
		iPlace = {"EPFront": EPD.PLACE_FRONT, "EPBack": EPD.PLACE_BACK}[szAction]
		perCity = {}
		for (iCity, iUnit) in rows:
			perCity.setdefault(iCity, []).append(iUnit)
		if len(rows) > _confirmAbove("ConfirmOrders", ARM_ABOVE) and self.armed != (szAction, len(rows)):
			self.armed = (szAction, len(rows))
			self.message = u"%d orders for %s: click again to send them." % (len(rows), _plural(len(perCity), u"city", u"cities"))
			return
		self.armed = None
		for (iCity, units) in perCity.items():
			cd = self.cities[iCity]
			steps = EPD.planOrders(cd, [(EPD.ORDER_TRAIN, u) for u in units], iPlace)
			self._logSend(cd, steps, u", ".join([self._buildItemName(u) for u in units]))
			EPD.sendPlan(iCity, steps)
			self.touched.append(iCity)
		self.message = u"Sent %s to %s (%s)." % (_plural(len(rows), u"order", u"orders"), _plural(len(perCity), u"city", u"cities"),
			EPD.PLACE_NAMES[iPlace])
		self.dirtyAt = time.clock() + REFRESH_DELAY

	def _buildEntryText(self, iBuilding, members, nCities):
		szMark = u""
		if iBuilding in self.buildSel:
			szMark = YELLOW % u"[x] "
		szWhat = szMark + _icon(EPD.ORDER_CONSTRUCT, iBuilding) + (u"<font=2b>%s</font>" % GC.getBuildingInfo(iBuilding).getDescription())
		if EPD.isWonder(iBuilding):
			szWhat += GREY % (u" (%s)" % EPD.KIND_NAMES[EPD.buildingKind(iBuilding)])
		szWhat += self._chainMark(members)
		turns = [self.cities[c].buildings[b] for (c, b) in members]
		parts = [szWhat]
		if nCities == 1:
			parts.append(EPD.turnsText(turns[0]))
		else:
			parts.append(u"%d of %d cities, %s" % (len(members), nCities, self._turnRange(turns)))
		if nCities == 1:
			effects = self._effectParts(members[0])	# one city: what it would really change there
			if effects:
				parts.append(u" ".join(effects))
		else:
			base = self._baseParts(iBuilding)
			if base:
				parts.append(u" ".join(base))
		szValue = self._entryValueText(members)
		if szValue:
			parts.append(szValue)
		return u" - ".join(parts)

	def _onBuildListClick(self, inputClass):
		order = [e[0] for e in self.buildEntries]
		if inputClass.getData2() not in order:	# a row carries its building (its tooltip's)
			return 1
		iData = order.index(inputClass.getData2())
		iBuilding = self.buildEntries[iData][0]
		self.armed = None
		self.message = u""
		if _isAltDown() or inputClass.isAltKeyDown():
			self.hideScreen()
			import CvScreensInterface
			if self.iBuildKind == BUILD_KIND_UNITS:
				CvScreensInterface.pediaJumpToUnit([iBuilding])
			else:
				CvScreensInterface.pediaJumpToBuilding([iBuilding])
			return 1
		order = [e[0] for e in self.buildEntries]
		if (_isShiftDown() or inputClass.isShiftKeyDown()) and self.buildAnchor in order:
			iFrom = order.index(self.buildAnchor)
			(iLow, iHigh) = (min(iFrom, iData), max(iFrom, iData))
			for b in order[iLow:iHigh + 1]:
				self.buildSel[b] = 1
		elif self._isCtrlClick(inputClass):
			if iBuilding in self.buildSel:
				del self.buildSel[iBuilding]
			else:
				self.buildSel[iBuilding] = 1
			self.buildAnchor = iBuilding
		else:
			self.buildSel = {iBuilding: 1}
			self.buildAnchor = iBuilding
		self._drawCityPanel()
		return 1

	# --- Units view ---------------------------------------------------------------------------------------------
	# Left: Group / Then (C2C's unit list groupings: combat type, domain, hero), sort (incl. the city screen's), the
	# city screen's unit filters, search, and the unit types. Right: mode, count (typed, or -10/-1/+1/+10), queue
	# place, cities, region, per-city limit, the send link, the qualifying cities (a click marks one: marked cities
	# get the orders) and the preview.

	def _heroCombat(self):
		if self.iHeroCombat is None:
			self.iHeroCombat = GC.getInfoTypeForString("UNITCOMBAT_HERO")
		return self.iHeroCombat

	def _loadUnitRanks(self):
		"""self.unitRanks: (city, unit) -> sort value of the pairs the city screen's unit filters keep, or None while no
		filter and no value sort is on (or the DLL cannot tell)."""
		self.unitRanks = None
		iSort = UNIT_SORT_LIST[self.iUnitSort][0]
		if self.bNoRanks or (self.iUnitMask == 0 and iSort <= 0):
			return
		fStart = time.clock()
		ranks = {}
		try:
			for iCity in self.cityOrder:
				cd = self.cities[iCity]
				for (iUnit, iValue) in cd.loadUnitRanks(self._city(iCity), self.iUnitMask, max(iSort, 0)).items():
					ranks[(iCity, iUnit)] = iValue
		except AttributeError:
			self.bNoRanks = True
			EPLog.exception("unit ranks")
			return
		self.unitRanks = ranks
		fSeconds = time.clock() - fStart
		self.loadSeconds += fSeconds
		if EPLog.isOn():
			EPLog.write(u"city screen unit filters %s, sort %s: %d of the pairs kept, %.3f s" % (
				self._unitFilterNames() or u"off", UNIT_SORT_LIST[self.iUnitSort][1], len(ranks), fSeconds))

	def _unitOk(self, iCity, iUnit):
		return self.unitRanks is None or (iCity, iUnit) in self.unitRanks

	def _unitFilterNames(self):
		return u", ".join([f[3] for f in UNIT_FILTERS if self.iUnitMask & (1 << f[0])])

	def _unitSummary(self):
		"""unit -> [cities that can train it (and that the filters keep), fastest turns, queued count, first queued
		finish, best sort value]."""
		self._ensureUnits()
		self._loadUnitRanks()
		summary = {}
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			for iUnit in cd.units.keys():
				if not self._unitOk(iCity, iUnit):
					continue
				start = cd.unitStart(iUnit, True)
				iTurns = EPD.advance(start[0], start[1], start[3])[0]
				iRank = 0
				if self.unitRanks is not None:
					iRank = self.unitRanks[(iCity, iUnit)]
				entry = summary.get(iUnit)
				if entry is None:
					summary[iUnit] = [1, iTurns, 0, EPD.NEVER, iRank]
				else:
					entry[0] += 1
					entry[1] = min(entry[1], iTurns)
					entry[4] = max(entry[4], iRank)
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			finishes = cd.schedule()[0]
			for i in range(len(cd.orders)):
				if cd.orders[i][0] == EPD.ORDER_TRAIN:
					entry = summary.setdefault(cd.orders[i][1], [0, EPD.NEVER, 0, EPD.NEVER, 0])
					entry[2] += 1
					if finishes[i] is not None:
						entry[3] = min(entry[3], finishes[i])
		return summary

	def _unitGroupOf(self, iUnit, iGrouping):
		"""(sort key, label) of the unit's group, as C2C's unit list groupings (CvUnitGrouping.cpp)."""
		info = GC.getUnitInfo(iUnit)
		if iGrouping == UNIT_GROUP_COMBAT:
			iCombat = info.getUnitCombatType()
			if iCombat < 0:
				return ((1, u""), u"no combat type")
			szName = GC.getUnitCombatInfo(iCombat).getDescription()
			return ((0, szName), szName)
		if iGrouping == UNIT_GROUP_DOMAIN:
			iDomain = info.getDomainType()
			szName = GC.getDomainInfo(iDomain).getDescription()
			return ((iDomain, szName), szName)
		if info.getUnitCombatType() == self._heroCombat() and self._heroCombat() >= 0:
			return ((0,), u"heroes")
		return ((1,), u"not heroes")

	def _drawUnitsView(self):
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		x0 = 12
		y = 80
		wBox = (self.leftW - 24) // 3
		for (szName, labels, iCurrent, x) in (("EPUGroup", UNIT_GROUP_LABELS, self.iUnitGroup, x0),
				("EPUThen", UNIT_THEN_LABELS, self.iUnitThen, x0 + wBox + 12),
				("EPUSort", [u"Sort: " + s for (i, s) in UNIT_SORT_LIST], self.iUnitSort, x0 + 2 * (wBox + 12))):
			w = wBox
			if szName == "EPUSort":
				w = self.leftW - 2 * (wBox + 12)
			screen.addDropDownBoxGFC(szName, x, y, w, eWidGen, -1, -1, eFont)
			for i in range(len(labels)):
				screen.addPullDownString(szName, labels[i], i, i, i == iCurrent)
		y += 36
		self.unitFilterY = y
		self._drawUnitFilter()
		wFilters = len(UNIT_FILTERS) * FILTER_SIZE + 36
		self._drawSearch(x0 + wFilters, y, self.leftW - wFilters)
		y += 36
		if _levelsOf(self.iUnitGroup, self.iUnitThen, UNIT_GROUP_NONE):
			szAll = u"<font=2>" + (LINK % u"Expand all") + u"</font>"
			screen.setText("EPExpandAll", "Background", szAll, 1<<0, x0, y, 0, eFont, eWidGen, -1, -1)
			screen.setText("EPCollapseAll", "Background", u"<font=2>" + (LINK % u"Collapse all") + u"</font>", 1<<0,
				x0 + CyInterface().determineWidth(szAll) + 20, y, 0, eFont, eWidGen, -1, -1)
		y += 24
		self._addListTable("EPUnits", x0, y, self.leftW, self.H - y - 16)
		self._fillUnitList()
		self._drawUnitControls()

	def _drawUnitFilter(self):
		self._drawFilterRow("EPUFlt", 12, self.unitFilterY, len(UNIT_FILTERS) * FILTER_SIZE + 24, UNIT_FILTERS, self.iUnitMask)

	def _unitSortKey(self, iUnit, entry, szName):
		iSort = UNIT_SORT_LIST[self.iUnitSort][0]
		if iSort == UNIT_SORT_CITIES:
			return (-entry[0], szName)
		if iSort == UNIT_SORT_FASTEST:
			return (entry[1], szName)
		if iSort == UNIT_SORT_OWNED:
			return (-self._ownedUnits(iUnit), szName)
		if iSort == UNIT_SORT_QUEUED:
			return (-entry[2], szName)
		if iSort > 0:
			return (-entry[4], szName)
		return (szName,)

	def _fillUnitList(self):
		screen = self.getScreen()
		self._clearListTable("EPUnits")
		summary = self._unitSummary()
		names = {}
		units = []
		for iUnit in summary.keys():
			szName = GC.getUnitInfo(iUnit).getDescription()
			if summary[iUnit][0] > 0 and self._matches(szName):
				names[iUnit] = szName
				units.append(iUnit)
		keys = [(self._unitSortKey(iUnit, summary[iUnit], names[iUnit]), iUnit) for iUnit in units]
		keys.sort()
		if self.iUnitDir:
			keys.reverse()
		units = [iUnit for (key, iUnit) in keys]
		self.unitSummary = summary
		self.unitNames = names
		self.unitRows = []
		self.unitRowPos = {}		# unit -> (table row, row data, indent), to mark the selected one again
		self.unitHeaders = {}
		self.iUnitHeaderData = HEADER_DATA
		self.iUnitRow = 0
		self.iUnitSelRow = 0
		szFirst = u"- pick a unit type -"
		if self.szSearch:
			szFirst = u"- unit types matching \"%s\" -" % self.szSearch
		if not units:
			szFirst = u"- no unit type: check the filters and the search -"
		self._tableAppend("EPUnits", GREY % szFirst, WidgetTypes.WIDGET_GENERAL, -1, 0)
		def groupFn(iGrouping):
			def groups(items):
				return _groupBy(items, lambda u: self._unitGroupOf(u, iGrouping))
			return groups
		levelFns = [(g, groupFn(g)) for g in _levelsOf(self.iUnitGroup, self.iUnitThen, UNIT_GROUP_NONE)]
		self._emitGroups(units, levelFns, self._unitHeader, self._appendUnitRow)
		if self.iUnit not in summary or summary[self.iUnit][0] == 0:
			self.iUnit = -1
		if self.iUnitSelRow > 0:
			screen.selectRow("EPUnits", self.iUnitSelRow, True)

	def _unitHeader(self, key, iGrouping, szLabel, members, bOpen, szIndent):
		iData = self.iUnitHeaderData
		self.iUnitHeaderData -= 1
		self.unitHeaders[iData] = key
		szSign = u"[+]"
		if bOpen:
			szSign = u"[-]"
		szText = u"%s%s <font=2b>%s</font>" % (szIndent, szSign, szLabel)
		nQueued = 0
		for iUnit in members:
			nQueued += self.unitSummary[iUnit][2]
		szQueued = u""
		if nQueued:
			szQueued = ORANGE % (u"%d queued" % nQueued)
		szText = CELL.join([szText, u"", _plural(len(members), u"unit type", u"unit types"), u"", szQueued])
		self._tableAppend("EPUnits", szText, WidgetTypes.WIDGET_GENERAL, iData, 0)
		self.iUnitRow += 1

	def _ownedUnits(self, iUnit):
		"""How many units of the type the player has."""
		try:
			return _player().getUnitCount(iUnit)
		except:
			return 0

	def _appendUnitRow(self, iUnit, szIndent):
		iData = len(self.unitRows)
		iRow = self._tableAppend("EPUnits", self._unitRowText(iUnit, szIndent), WIDGET_EP_UNIT, iData, iUnit)
		self.unitRowPos[iUnit] = (iRow, iData, szIndent)
		self.unitRows.append(iUnit)
		self.iUnitRow += 1
		if iUnit == self.iUnit:
			self.iUnitSelRow = self.iUnitRow

	def _rewriteUnitRow(self, iUnit):
		if iUnit in self.unitRowPos:
			(iRow, iData, szIndent) = self.unitRowPos[iUnit]
			self._tableWrite("EPUnits", iRow, self._unitRowText(iUnit, szIndent), WIDGET_EP_UNIT, iData, iUnit)

	def _unitRowText(self, iUnit, szIndent):
		(nCities, iFastest, nQueued, iFirst, iRank) = self.unitSummary[iUnit]
		szValue = u""
		iSort = UNIT_SORT_LIST[self.iUnitSort][0]
		if iSort > 0 and self.unitRanks is not None and _unitValueText(iSort, iRank):
			szValue = GREEN % _unitValueText(iSort, iRank)
		szQueued = u""
		if nQueued:
			szQueued = ORANGE % (u"%d queued, the first in %s" % (nQueued, EPD.turnsText(iFirst)))
		szName = u"<font=2b>%s</font>" % self.unitNames[iUnit]
		if iUnit == self.iUnit:
			szName = _selectedName(szName)
		# the table's cells: unit, owned, cities and the fastest, value, queued
		return CELL.join([szIndent + _icon(EPD.ORDER_TRAIN, iUnit) + szName, u"%d" % self._ownedUnits(iUnit),
			u"%s, fastest %s" % (_plural(nCities, u"city", u"cities"), EPD.turnsText(iFastest)), szValue, szQueued])

	def _unitCandidates(self, iUnit, bAll=False):
		"""[(tie, city ID, state, needed first, needed further, rate)] of the cities the filters keep; only the marked
		ones while cities are marked (bAll: every qualifying city, for the city list)."""
		bFront = UNIT_PLACE_VALUES[self.iUnitPlace] == EPD.PLACE_FRONT
		regionKey = None
		if 0 <= self.iUnitRegion < len(self.unitRegions):
			regionKey = self.unitRegions[self.iUnitRegion][0]
		bMarked = not bAll and self.unitMarks.marked
		candidates = []
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			if self.iUnitCities == 1 and not cd.isIdle():
				continue
			if regionKey is not None and cd.region[0] != regionKey:
				continue
			if bMarked and not self.unitMarks.isMarked(iCity):
				continue
			if not self._unitOk(iCity, iUnit):
				continue
			start = cd.unitStart(iUnit, bFront)
			if start is None:
				continue
			(state, iFirst, iNeeded, iRate) = start
			candidates.append(((cd.name, iCity), iCity, state, iFirst, iNeeded, iRate))
		return candidates

	def _unitPlan(self):
		"""({city ID: [finish turns]}, last turn, placed, candidates) for the current settings, or None."""
		if self.iUnit < 0:
			return None
		candidates = self._unitCandidates(self.iUnit)
		if self.iUnitMode == UNIT_MODE_PER_CITY:
			(result, iLast, iPlaced) = EPD.splitPerCity(self.iUnitN, candidates)
		else:
			(result, iLast, iPlaced) = EPD.splitTotal(self.iUnitN, candidates, UNIT_MAX[self.iUnitMax])
		return (result, iLast, iPlaced, len(candidates))

	def _redrawUnitControls(self):
		screen = self.getScreen()
		for szWidget in UNIT_RIGHT_WIDGETS:
			screen.deleteWidget(szWidget)
		self._drawUnitControls()

	def _drawUnitControls(self):
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		x = self.xR
		wBox = (self.rightW - 12) // 2
		y = 80
		# Regions of the cities that can train the picked unit (all cities without one)
		regions = {}
		for iCity in self.cityOrder:
			cd = self.cities[iCity]
			if self.iUnit < 0 or (cd.units is not None and self.iUnit in cd.units):
				regions[cd.region[0]] = cd.region
		keys = list(regions.keys())
		keys.sort()
		previous = None
		if 0 <= self.iUnitRegion < len(self.unitRegions):
			previous = self.unitRegions[self.iUnitRegion][0]
		self.unitRegions = [regions[k] for k in keys]
		self.iUnitRegion = -1
		for i in range(len(self.unitRegions)):
			if self.unitRegions[i][0] == previous:
				self.iUnitRegion = i
		# The marks belong to one unit and one set of qualifying cities
		marksKey = (self.iUnit, self.iUnitCities, self.iUnitRegion, self.iUnitMask, GC.getGame().getGameTurn())
		if marksKey != self.unitMarksKey:
			self.unitMarks.clear()
			self.unitMarksKey = marksKey
		rows = (
			(("EPUMode", UNIT_MODES, self.iUnitMode), None),
			(("EPUPlace", UNIT_PLACES, self.iUnitPlace), ("EPUCities", UNIT_CITIES, self.iUnitCities)),
			(("EPURegion", [u"Region: all"] + [u"Region: " + r[1] for r in self.unitRegions], self.iUnitRegion + 1),
				("EPUMax", [u"Per city: no limit"] + [u"Per city: at most %d" % n for n in UNIT_MAX[1:]], self.iUnitMax)),
		)
		for row in rows:
			xBox = x
			for box in row:
				if box is not None:
					(szName, labels, iCurrent) = box
					screen.addDropDownBoxGFC(szName, xBox, y, wBox, eWidGen, -1, -1, eFont)
					for i in range(len(labels)):
						screen.addPullDownString(szName, labels[i], i, i, i == iCurrent)
				xBox += wBox + 12
			y += 36
		self._drawUnitCount(x + wBox + 12, 80)
		self.unitSendY = y
		self._drawUnitPlan()

	def _drawUnitCount(self, x, y):
		"""Count: an edit box (read in update()) and -10/-1/+1/+10 links."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		szLabel = u"<font=2>Count:</font>"
		screen.setLabel("EPUCountLabel", "Background", szLabel, 1<<0, x, y + 6, 0, eFont, eWidGen, -1, -1)
		x += CyInterface().determineWidth(szLabel) + 8
		try:
			screen.addEditBoxGFC("EPUCountBox", x, y, 64, 28, eWidGen, -1, -1, eFont)
			screen.setActivation("EPUCountBox", ActivationTypes.ACTIVATE_NORMAL)
			screen.setEditBoxMaxCharCount("EPUCountBox", 3, 32)
			screen.setEditBoxString("EPUCountBox", u"%d" % self.iUnitN)
			self.bCountBox = True
		except:
			self.bCountBox = False
			EPLog.exception("count box")
		self.szCountSeen = u"%d" % self.iUnitN
		self.fCountAt = None
		x += 72
		for (szName, iStep, szText) in UNIT_COUNT_LINKS:
			szLink = u"<font=2>" + (LINK % szText) + u"</font>"
			screen.setText(szName, "Background", szLink, 1<<0, x, y + 6, 0, eFont, eWidGen, -1, -1)
			x += CyInterface().determineWidth(szLink) + 12

	def _pollCount(self):
		if self.iView != VIEW_UNITS or not self.bCountBox:
			return
		szText = _unicode(self.getScreen().getEditBoxString("EPUCountBox"))
		fNow = time.clock()
		if szText != self.szCountSeen:
			self.szCountSeen = szText
			self.fCountAt = fNow + SEARCH_DELAY
			return
		if self.fCountAt is None or fNow < self.fCountAt:
			return
		self.fCountAt = None
		try:
			iCount = int(szText.strip())
		except ValueError:
			return		# not a number (yet): the count stays
		self._setUnitCount(iCount, False)

	def _setUnitCount(self, iCount, bBox):
		iCount = max(1, min(UNIT_COUNT_MAX, iCount))
		if bBox and self.bCountBox:
			self.getScreen().setEditBoxString("EPUCountBox", u"%d" % iCount)
			self.szCountSeen = u"%d" % iCount
		if iCount == self.iUnitN:
			return
		self.iUnitN = iCount
		self.armed = None
		self.message = u""
		self._refreshUnitPlan()
		self._saveViewPrefs()
		EPLog.write(u"unit count: %d" % iCount)

	def _drawUnitPlan(self):
		"""Send link, the city list and the preview below the unit controls."""
		screen = self.getScreen()
		eWidGen = WidgetTypes.WIDGET_GENERAL
		eFont = FontTypes.GAME_FONT
		for szWidget in ("EPUSend", "EPUCityLabel", "EPUMarkAll", "EPUClearMarks", "EPUCityList", "EPUPreview"):
			screen.deleteWidget(szWidget)
		x = self.xR
		y = self.unitSendY
		plan = self._unitPlan()
		self._drawUnitSend(plan)
		y += 32
		self.unitCityRows = []
		if self.iUnit >= 0:
			screen.setLabel("EPUCityLabel", "Background", u"<font=2>" + (GREY % u"Cities that qualify (click: mark; only marked cities get the orders):") +
				u"</font>", 1<<0, x, y, 0, eFont, eWidGen, -1, -1)
			y += 22
			szAll = u"<font=2>" + (LINK % u"Mark all") + u"</font>"
			screen.setText("EPUMarkAll", "Background", szAll, 1<<0, x, y, 0, eFont, eWidGen, -1, -1)
			screen.setText("EPUClearMarks", "Background", u"<font=2>" + (LINK % u"Clear the marks") + u"</font>", 1<<0,
				x + CyInterface().determineWidth(szAll) + 20, y, 0, eFont, eWidGen, -1, -1)
			y += 24
			hList = ((self.H - y - 16) * 55) // 100
			screen.addListBoxGFC("EPUCityList", u"", x, y, self.rightW, hList, TableStyles.TABLE_STYLE_STANDARD)
			self._fillUnitCities(plan)
			y += hList + 8
		self.unitPreviewY = y
		self._drawUnitPreview(plan)

	def _unitRemoveCities(self):
		"""Where "Remove queued" works: the marked cities of the city list, else every city."""
		marked = [c for c in self.cityOrder if self.unitMarks.isMarked(c)]
		if marked:
			return marked
		return list(self.cityOrder)

	def _drawUnitSend(self, plan):
		screen = self.getScreen()
		szSend = u"Send the orders"
		if plan is not None and plan[2] > 0:
			szSend = u"Send %s" % _plural(plan[2], u"order", u"orders")
		if self.armed is not None and self.armed[0] == "EPUSend":
			szSend = u"Click again: %s" % szSend.lower()
		screen.deleteWidget("EPUSend")
		screen.deleteWidget("EPURemove")
		w = self._button("EPUSend", szSend, self.xR, self.unitSendY - 6)
		if self.iUnit < 0:
			return
		nQueued = 0
		ids = self._unitRemoveCities()
		for iCity in ids:
			nQueued += len(self.cities[iCity].queuedPositions(EPD.ORDER_TRAIN, self.iUnit))
		if not nQueued:
			return
		szRemove = u"Remove %d queued" % nQueued
		if len(ids) < len(self.cityOrder):
			szRemove += u" (marked cities)"
		if self.armed is not None and self.armed[0] == "EPURemove":
			szRemove = u"Click again: remove %d" % self.armed[1]
		self._button("EPURemove", szRemove, self.xR + w + 10, self.unitSendY - 6)

	def _drawUnitPreview(self, plan):
		screen = self.getScreen()
		screen.deleteWidget("EPUPreview")
		screen.addMultilineText("EPUPreview", u"<font=2>%s</font>" % u"\n".join(self._unitPreviewLines(plan)), self.xR,
			self.unitPreviewY, self.rightW, self.H - self.unitPreviewY - 16, WidgetTypes.WIDGET_GENERAL, -1, -1, 1<<0)

	def _fillUnitCities(self, plan):
		"""The qualifying cities, quickest first (a stable order: marking and the count rewrite the rows in place)."""
		screen = self.getScreen()
		screen.clearListBoxGFC("EPUCityList")
		self.unitMarks.beginFill()
		entries = []
		for (tie, iCity, state, iFirst, iNeeded, iRate) in self._unitCandidates(self.iUnit, True):
			entries.append((EPD.advance(state, iFirst, iRate)[0], tie, iCity))
		entries.sort()
		self.unitCityRows = []
		self.unitNext = {}
		for (iTurns, tie, iCity) in entries:
			self.unitNext[iCity] = iTurns
			iData = len(self.unitCityRows)
			self.unitMarks.add(iCity, iCity, (iData, iData))
			screen.appendListBoxStringNoUpdate("EPUCityList", self._unitCityText(iCity, plan), WIDGET_EP_CITY_UNIT, iCity, self.iUnit, 1<<0)
			self.unitCityRows.append(iCity)
		if not entries:
			screen.appendListBoxStringNoUpdate("EPUCityList", GREY % u"- no city qualifies -", WidgetTypes.WIDGET_GENERAL, -1, 0, 1<<0)
		screen.updateListBox("EPUCityList")

	def _unitCityText(self, iCity, plan):
		cd = self.cities[iCity]
		szText = u""
		if self.unitMarks.isMarked(iCity):
			szText = YELLOW % u"[x] "
		szText += u"%s - next one in %s" % (cd.name, EPD.turnsText(self.unitNext[iCity]))
		if plan is not None and iCity in plan[0]:
			turns = plan[0][iCity]
			szText += u" - " + (GREEN % (u"gets %d (done in turns %s)" % (len(turns), EPD.turnsListText(turns))))
		szText += u" - " + _nowText(cd, u"now: ")
		return szText

	def _rewriteUnitCities(self, plan):
		screen = self.getScreen()
		for i in range(len(self.unitCityRows)):
			screen.setListBoxStringGFC("EPUCityList", i, self._unitCityText(self.unitCityRows[i], plan), WIDGET_EP_CITY_UNIT,
				self.unitCityRows[i], self.iUnit, 1<<0)

	def _refreshUnitPlan(self):
		"""After the count or the marks changed: the send link, the city rows (in place) and the preview."""
		plan = self._unitPlan()
		self._drawUnitSend(plan)
		self._rewriteUnitCities(plan)
		self._drawUnitPreview(plan)

	def _onUnitCityClick(self, inputClass):
		iCity = inputClass.getData1()		# the row's city (its tooltip's)
		if iCity < 0 or iCity not in self.unitCityRows:
			return 1
		iData = self.unitCityRows.index(iCity)
		iCity = self.unitCityRows[iData]
		if _isAltDown() or inputClass.isAltKeyDown():
			city = self._city(iCity)
			if city is not None:
				self.hideScreen()
				CyInterface().selectCity(city, False)
			return 1
		bShift = _isShiftDown() or inputClass.isShiftKeyDown()
		self.unitMarks.click(iCity, True, bShift, None)	# a plain click marks or unmarks
		self.armed = None
		self.message = u""
		self._refreshUnitPlan()
		return 1

	def _unitPreviewLines(self, plan):
		lines = []
		if self.message:
			lines.append(YELLOW % self.message)
			lines.append(u"")
		if plan is None:
			lines.append(u"Pick a unit type on the left.")
			lines.append(u"")
			lines.append(u"N total: each unit goes to the city that would finish it first, counting the city's production, "
				u"its queue and the units already given to it - the last one lands as early as possible.")
			lines.append(u"N per city: N units in every city the filters keep.")
			lines.append(u"Mark cities in the list (it appears once a unit is picked) to send the orders to those only.")
			lines.append(GREY % (u"Read the cities in %.2f s." % self.loadSeconds))
			if self.bNoRanks:
				lines.append(ORANGE % NO_RANKS_TEXT)
			return lines
		(result, iLast, iPlaced, nCandidates) = plan
		szUnit = GC.getUnitInfo(self.iUnit).getDescription()
		if self.iUnitMode == UNIT_MODE_PER_CITY:
			iWanted = self.iUnitN * nCandidates
		else:
			iWanted = self.iUnitN
		szWhere = _plural(nCandidates, u"city qualifies", u"cities qualify")
		if self.unitMarks.marked:
			szWhere = u"only the %s" % _plural(nCandidates, u"marked city", u"marked cities")
		if iPlaced == 0:
			lines.append(u"No city the filters keep can make a %s." % szUnit)
			return lines
		lines.append(u"<font=3>%d x %s in %s; the last one is done in %s.</font>" % (iPlaced, szUnit,
			_plural(len(result), u"city", u"cities"), EPD.turnsText(iLast)))
		if iPlaced < iWanted:
			lines.append(ORANGE % (u"Only %d of %d could be placed (per-city limit or no production)." % (iPlaced, iWanted)))
		lines.append(GREY % (u"%s of the queue; %s." % (EPD.PLACE_NAMES[UNIT_PLACE_VALUES[self.iUnitPlace]], szWhere)))
		if self.bNoRanks:
			lines.append(ORANGE % NO_RANKS_TEXT)
		return lines

	def _sendUnits(self):
		plan = self._unitPlan()
		if plan is None or plan[2] == 0:
			self.message = u"Nothing to send - pick a unit type and check the filters."
			self.armed = None
			return
		(result, iLast, iPlaced, nCandidates) = plan
		if iPlaced > _confirmAbove("ConfirmOrders", ARM_ABOVE) and self.armed != ("EPUSend", iPlaced):
			self.armed = ("EPUSend", iPlaced)
			self.message = u""
			return
		self.armed = None
		iPlace = UNIT_PLACE_VALUES[self.iUnitPlace]
		szUnit = GC.getUnitInfo(self.iUnit).getDescription()
		szRegion = u"all"
		if 0 <= self.iUnitRegion < len(self.unitRegions):
			szRegion = self.unitRegions[self.iUnitRegion][1]
		EPLog.write(u"send units: %d x %s, %s, count %d, %s, %s, region %s, per city max %d, marked cities %d, filters %s; %d cities qualify, %d placed in %d cities, last one in turn %s" % (
			iPlaced, szUnit, UNIT_MODES[self.iUnitMode], self.iUnitN, UNIT_PLACES[self.iUnitPlace], UNIT_CITIES[self.iUnitCities],
			szRegion, UNIT_MAX[self.iUnitMax], len(self.unitMarks.marked), self._unitFilterNames() or u"off", nCandidates,
			iPlaced, len(result), iLast))
		for (iCity, turns) in result.items():
			cd = self.cities[iCity]
			steps = EPD.planOrders(cd, [(EPD.ORDER_TRAIN, self.iUnit)] * len(turns), iPlace)
			self._logSend(cd, steps, u"%d x %s, predicted done in turns %s" % (len(turns), szUnit, EPD.turnsListText(turns)),
				(self.iUnit, list(turns), iPlace == EPD.PLACE_FRONT))
			EPD.sendPlan(iCity, steps)
			self.touched.append(iCity)
		self.message = u"Sent %s for %s to %s." % (_plural(iPlaced, u"order", u"orders"), szUnit, _plural(len(result), u"city", u"cities"))
		self.unitMarks.clear()
		self.dirtyAt = time.clock() + REFRESH_DELAY

	# --- input --------------------------------------------------------------------------------------------------------

	def handleInput(self, inputClass):
		try:
			szMessage = self.message
			iResult = self._handleInput(inputClass)
			if inputClass.getNotifyCode() in (NotifyCode.NOTIFY_CLICKED, NotifyCode.NOTIFY_LISTBOX_ITEM_SELECTED):
				self._saveViewPrefs()
				if self.message and self.message != szMessage:
					EPLog.write(u"%s: %s" % (inputClass.getFunctionName(), self.message))
			return iResult
		except:
			EPLog.exception("handleInput %s" % inputClass.getFunctionName())
			raise

	def _isCtrlClick(self, inputClass):
		return _isCtrlDown() or inputClass.isCtrlKeyDown()

	def _handleInput(self, inputClass):
		if not self.bActive:
			return 0
		screen = self.getScreen()
		iCode = inputClass.getNotifyCode()
		szName = inputClass.getFunctionName()

		if iCode == NOTIFY_KEY_UP:
			if inputClass.getData() == int(InputTypes.KB_P):
				self.bKeyReleased = True
			return 0

		if iCode == NotifyCode.NOTIFY_CHARACTER:
			# The open screen gets the keys, so BUG's Ctrl+P shortcut cannot close it: Ctrl+P (key down) does it here.
			# The press that opened the screen arrives here as well: it must not close it again.
			if inputClass.getData() == int(InputTypes.KB_P) and self._isCtrlClick(inputClass):
				if not self.bKeyReleased and time.clock() - self.fOpened < KEY_CLOSE_GUARD:
					EPLog.write(u"Ctrl+P ignored: the press that opened the screen")
					return 1
				self.fKeyClosed = time.clock()
				self.hideScreen()
				return 1
			return 0

		if iCode == NotifyCode.NOTIFY_CLICKED and szName[-3:] == "Art" and szName[:-3] in BUTTON_ART:
			szName = szName[:-3]
		if iCode == NotifyCode.NOTIFY_CLICKED:
			if szName not in ("EPUSend", "EPFront", "EPBack", "EPReplace", "EPTProc", "EPOptMarked", "EPRemoveQueued", "EPURemove"):
				self.armed = None
			if szName == "EPClose":
				self.hideScreen()
				return 1
			if szName == "EPSearchClear":
				if self.bSearchBox:
					screen.setEditBoxString("EPSearch", u"")
				self.szSearchSeen = u""
				self.fSearchAt = None
				self._setSearch(u"")
				return 1
			if szName in VIEW_LINKS:
				iView = list(VIEW_LINKS).index(szName)
				if iView != self.iView:
					# the search text does not carry over to another view
					(self.szSearch, self.szSearchSeen, self.fSearchAt) = (u"", u"", None)
				self.iView = iView
				self.message = u""
				self._dropSelection()
				self._showView()
				return 1
			if szName in ("EPExpandAll", "EPCollapseAll"):
				self._foldAll(szName == "EPExpandAll")
				if self.iView != VIEW_UNITS:
					self._drawInfo()
				return 1
			if szName in ("EPBFlt", "EPUFlt"):
				self._toggleFilter(szName, inputClass.getID())
				return 1
			if szName in ("EPPickAll", "EPPickNone"):
				self._markPick(szName == "EPPickAll")
				return 1
			if szName in ("EPProc", "EPTProc"):
				self._setProcess(szName, inputClass.getID())
				self._drawActions()
				return 1
			if szName == "EPHelp":
				self.bHelp = not self.bHelp
				self._drawActions()
				return 1
			if szName == "EPOptAdd":
				self.iOptAdd = 1 - self.iOptAdd
				if self.iView == VIEW_CITIES and self.iCitySort == CITY_SORT_SAVES:
					self._fillCityList()
				self._drawActions()
				return 1
			if szName == "EPOptApply":
				self._applyOptimizer()
				self._drawActions()
				return 1
			if szName == "EPOptMarked":
				self._optimizeMarked()
				self._drawActions()
				return 1
			if szName == "EPRemoveQueued":
				iBuilding = self._queuedBuilding()
				if iBuilding is not None:
					ids = [c for c in self.cityOrder if self.cities[c].queuedPositions(EPD.ORDER_CONSTRUCT, iBuilding)]
					self._removeQueued(szName, EPD.ORDER_CONSTRUCT, iBuilding, ids, u"any city")
				self._drawActions()
				return 1
			if szName == "EPURemove":
				if self.iUnit >= 0:
					ids = self._unitRemoveCities()
					self._removeQueued(szName, EPD.ORDER_TRAIN, self.iUnit, ids, u"these cities")
				self._redrawUnitControls()
				return 1
			if szName == "EPCMarkNone":
				self.cityMarked = {}
				self._fillCityList()
				self._drawActions()
				return 1
			if szName == "EPCDir":
				self.iCityDir = 1 - self.iCityDir
				self._showView()
				return 1
			if szName == "EPBKind":
				iKind = inputClass.getID()
				if 0 <= iKind < len(BUILD_KIND_LABELS) and iKind != self.iBuildKind:
					self.iBuildKind = iKind
					self.buildSel = {}		# building and unit numbers differ
					self.armed = None
					self.message = u""
					self._drawCityPanel()
				return 1
			if szName == "EPCStat":
				iStat = inputClass.getID()
				if 0 <= iStat < len(_cityStats()):
					self.iCityShow = self.iCityShow ^ (1 << iStat)
					self._drawCityShow()
					self._fillCityList()
				return 1
			if szName == "EPCCol":
				iCol = inputClass.getID()
				if 0 <= iCol < len(CITY_COL_LABELS):
					self.iCityCols = self.iCityCols ^ (1 << iCol)
					self._drawCityShow()
					self._fillCityList()
				return 1
			if szName == "EPChains":
				if not self.bNoChains:
					self._toggleChains()
				return 1
			if szName == "EPCCompact":
				self.iCityCompact = 1 - self.iCityCompact
				self._drawCompact()
				self._fillCityList()
				return 1
			if szName == "EPCHead":
				iCol = inputClass.getID()
				if 0 <= iCol < len(self.cityColumns):
					self._sortCityBy(self.cityColumns[iCol][3])
				return 1
			if szName in ("EPLHead", "EPUHead"):
				szTable = {"EPLHead": "EPList", "EPUHead": "EPUnits"}[szName]
				iCol = inputClass.getID()
				if 0 <= iCol < len(LIST_COLUMNS[szTable]):
					self._sortListBy(szTable, iCol)
				return 1
			if szName in ("EPCPrev", "EPCNext"):
				if self.cityPage is not None:
					iStep = max(1, self.cityPage[1] - 1)
					if szName == "EPCPrev":
						iStep = -iStep
					self.iCityColOffset = max(0, self.iCityColOffset + iStep)
					self._fillCityList()
				return 1
			if szName in ("EPTabQueue", "EPTabBuild"):
				self.iCityTab = list(("EPTabQueue", "EPTabBuild")).index(szName)
				self.message = u""
				self._drawCityPanel()
				return 1
			if szName == "EPSelTitle":
				buildings = []
				if self.groupSel is not None:
					buildings = list(dict([(b, 1) for (c, b) in self.groupSel[1]]).keys())
				if len(buildings) == 1:
					self.hideScreen()
					import CvScreensInterface
					CvScreensInterface.pediaJumpToBuilding([buildings[0]])
				return 1
			if szName == "EPPrereq":		# a prerequisite of the selection: its Civilopedia page
				self.hideScreen()
				import CvScreensInterface
				CvScreensInterface.pediaJumpToBuilding([inputClass.getID()])
				return 1
			if szName == "EPSortDir":
				self._flipSortDir()
				(iMask, iSortPos) = self._filterSort()
				self._applyFilterSort(iMask, iSortPos)
				self._drawSortRow()
				return 1
			if szName == "EPYld":
				iBit = inputClass.getID()
				if 0 <= iBit < len(EFFECTS):
					self.iYieldMask = self.iYieldMask ^ (1 << iBit)
					(iMask, iSortPos) = self._filterSort()
					self._applyFilterSort(iMask, iSortPos)
					self._drawSortRow()
				return 1
			for (szLink, iStep, szText) in UNIT_COUNT_LINKS:
				if szName == szLink:
					self._setUnitCount(self.iUnitN + iStep, True)
					return 1
			if szName in ("EPUMarkAll", "EPUClearMarks"):
				if szName == "EPUMarkAll":
					self.unitMarks.setMany([(c, c) for c in self.unitCityRows], True)
				else:
					self.unitMarks.clear()
				self.armed = None
				self.message = u""
				self._refreshUnitPlan()
				return 1
			if szName in ("EPFront", "EPBack", "EPReplace"):
				if self.armed is not None and self.armed[0] != szName:
					self.armed = None
				self._sendRows(szName)
				if self.iView == VIEW_CITIES and self.armed is None:
					self.buildSel = {}
				self._drawActions()
				return 1
			if szName == "EPClearMarks":
				self._clearSelection()
				self.message = u""
				self._drawActions()
				return 1
			if szName == "EPOpenCity":
				self._openCity()
				if self.bActive:
					self._drawInfo()
				return 1
			if szName == "EPUSend":
				self._sendUnits()
				self._showView()
				return 1
			return 0

		if iCode in (NotifyCode.NOTIFY_CURSOR_MOVE_ON, NotifyCode.NOTIFY_CURSOR_MOVE_OFF):
			if szName in ("EPBFlt", "EPUFlt"):
				tooltip = self._tooltip()
				if tooltip:
					if iCode == NotifyCode.NOTIFY_CURSOR_MOVE_ON:
						tooltip.handle(screen, self._filterTooltip(szName, inputClass.getID()))
					else:
						tooltip.reset(screen)
				return 0
			if szName in ("EPProc", "EPTProc", "EPYld", "EPCStat", "EPCCol", "EPCHead", "EPCCompact", "EPLHead", "EPUHead"):
				tooltip = self._tooltip()
				if tooltip:
					if iCode == NotifyCode.NOTIFY_CURSOR_MOVE_ON:
						iID = inputClass.getID()
						if szName == "EPCStat":
							szTip = u"Column: %s" % _cityStats()[iID][0]
						elif szName == "EPCCol":
							szTip = u"Column: %s" % CITY_COL_TIPS[iID]
						elif szName == "EPCCompact":
							szTip = u"Numbers rounded: 1.2k, 35M, 4.1G (sorting still uses the exact values)"
						elif szName == "EPChains":
							szTip = (u"Also list buildings a city lacks prerequisite buildings for: End of the queue adds those "
								+ u"first, then the building; Front puts them all at the front, queued prerequisites moved "
								+ u"along (the turns count the whole chain)")
						elif szName in ("EPCHead", "EPUHead") or (szName == "EPLHead" and iID in LIST_SORT_COLUMNS):
							szTip = u"Sort by this column; click again: the other direction"
						elif szName == "EPLHead":
							szTip = u"(no sort for this column)"
						elif szName == "EPYld":
							szTip = u"Count %s in the total yield change" % EFFECTS[iID][2]
						else:
							szTip = GC.getProcessInfo(iID).getDescription()
						tooltip.handle(screen, szTip)
					else:
						tooltip.reset(screen)
				return 0
			return 0

		if iCode == NotifyCode.NOTIFY_LISTBOX_ITEM_SELECTED:
			if szName == "EPSort":
				(iMask, iSortPos) = self._filterSort()
				self._applyFilterSort(iMask, screen.getPullDownData(szName, screen.getSelectedPullDownID(szName)))
				self._drawSortRow()
				return 1
			if szName in ("EPGroup", "EPThen", "EPFilter"):
				fStart = time.clock()
				self._setGroupSetting(szName, screen.getPullDownData(szName, screen.getSelectedPullDownID(szName)))
				self._dropSelection()
				self.armed = None
				self.message = u""
				self._fillList()
				self._drawActions()
				if EPLog.isOn():
					self._logView(time.clock() - fStart)
				return 1
			if szName in ("EPCGroup", "EPCThen", "EPCSort"):
				fStart = time.clock()
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				setattr(self, {"EPCGroup": "iCityGroup", "EPCThen": "iCityThen", "EPCSort": "iCitySort"}[szName], iValue)
				self.armed = None
				self.message = u""
				self._showView()
				return 1
			if szName == "EPCities":
				return self._onCityListClick(inputClass)
			if szName == "EPBuildList":
				return self._onBuildListClick(inputClass)
			if szName in ("EPUGroup", "EPUThen", "EPUSort"):
				fStart = time.clock()
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				setattr(self, {"EPUGroup": "iUnitGroup", "EPUThen": "iUnitThen", "EPUSort": "iUnitSort"}[szName], iValue)
				self.armed = None
				self.message = u""
				if szName == "EPUSort":
					self.iUnitDir = 0
					self._fillUnitList()
				else:
					self._showView()	# the groupings bring the fold links
				if EPLog.isOn():
					self._logView(time.clock() - fStart)
				return 1
			if szName in ("EPUMode", "EPUPlace", "EPURegion", "EPUCities", "EPUMax"):
				iValue = screen.getPullDownData(szName, screen.getSelectedPullDownID(szName))
				if szName == "EPURegion":
					self.iUnitRegion = iValue - 1
				else:
					attr = {"EPUMode": "iUnitMode", "EPUPlace": "iUnitPlace", "EPUCities": "iUnitCities", "EPUMax": "iUnitMax"}[szName]
					setattr(self, attr, iValue)
				self.armed = None
				self.message = u""
				self._redrawUnitControls()
				return 1
			if szName == "EPUCityList":
				return self._onUnitCityClick(inputClass)
			if szName == "EPPickList":
				return self._onPickClick(inputClass)
			if szName == "EPQueueList":
				return self._onQueueClick(inputClass)
			if szName == "EPUnits":
				iData = self._tableRowData("EPUnits", inputClass)
				if iData in self.unitHeaders:	# a header opens or closes its group
					k = (VIEW_UNITS, self.unitHeaders[iData])
					if k in self.expanded:
						del self.expanded[k]
					else:
						self.expanded[k] = True
					self._fillUnitList()
					return 1
				if 0 <= iData < len(self.unitRows):
					iOld = self.iUnit
					self.iUnit = self.unitRows[iData]
					self._rewriteUnitRow(iOld)
					self._rewriteUnitRow(self.iUnit)
					if _isAltDown() or inputClass.isAltKeyDown():
						self.hideScreen()
						import CvScreensInterface
						CvScreensInterface.pediaJumpToUnit([self.iUnit])
						return 1
					self.armed = None
					self.message = u""
					self._redrawUnitControls()
				return 1
			if szName == "EPList":
				return self._onListClick(inputClass)
		return 0

	def _applyFilterSort(self, iMask, iSortPos):
		fStart = time.clock()
		self._setFilterSort(iMask, iSortPos)
		self.armed = None
		self.message = u""
		if self.iView != VIEW_CITIES:	# there the Build tab is in the right panel
			self._fillList()
		self._drawActions()
		if EPLog.isOn():
			self._logView(time.clock() - fStart)

	def _toggleFilter(self, szName, iBit):
		"""A click on a filter toggle of the icon row."""
		if szName == "EPBFlt":
			if self.iView == VIEW_UNITS or iBit not in [f[0] for f in BUILDING_FILTERS]:
				return
			(iMask, iSortPos) = self._filterSort()
			iMask = iMask ^ (1 << iBit)
			self.getScreen().setState(szName + str(iBit), (iMask & (1 << iBit)) != 0)
			self._applyFilterSort(iMask, iSortPos)
		else:
			if self.iView != VIEW_UNITS or iBit not in [f[0] for f in UNIT_FILTERS]:
				return
			fStart = time.clock()
			self.iUnitMask = self.iUnitMask ^ (1 << iBit)
			self.getScreen().setState(szName + str(iBit), (self.iUnitMask & (1 << iBit)) != 0)
			self.armed = None
			self.message = u""
			self._fillUnitList()
			self._redrawUnitControls()	# the filters change the qualifying cities
			if EPLog.isOn():
				self._logView(time.clock() - fStart)

	def _dropSelection(self):
		"""Before the list is refilled with other rows (view, grouping): nothing selected or marked."""
		self.marks.clear()
		self.selKey = None
		self.selIdent = None
		self.groupSel = None
		self.pickMarked = {}
		self.pickRow = None

	def _onListClick(self, inputClass):
		iData = self._tableRowData("EPList", inputClass)
		self.armed = None
		self.message = u""
		bCtrl = self._isCtrlClick(inputClass)
		bShift = _isShiftDown() or inputClass.isShiftKeyDown()
		if iData in self.headers:
			(key, szLabel, members) = self.headers[iData]
			if bCtrl:	# the whole group is marked or unmarked
				self._redrawMarks(self.marks.setMany([(key, members)], not self.marks.isMarked(key)))
				self._rewriteHeader(self.selKey)
				self._syncSelection()
				self._drawActions()
				return 1
			# A header opens or closes its group and selects it
			k = (self.iView, key)
			if k in self.expanded:
				del self.expanded[k]
			else:
				self.expanded[k] = True
			self.marks.clear()
			self.selKey = key
			self._fillList()
			self._drawActions()
			return 1
		if iData < 0 or iData >= len(self.entries):
			return 1	# the placeholder row
		(key, iBuilding, members) = self.entries[iData]
		if _isAltDown() or inputClass.isAltKeyDown():
			self.hideScreen()
			import CvScreensInterface
			CvScreensInterface.pediaJumpToBuilding([iBuilding])
			return 1
		if bCtrl or bShift:
			selected = None
			if self.selKey in self.entryByKey:
				selected = self.selKey
			self._redrawMarks(self.marks.click(key, bCtrl, bShift, selected) + [k for k in (self.selKey,) if k is not None])
			self._rewriteHeader(self.selKey)	# a selected header gives way to the marks
			if not self.marks.marked:
				self._setSelKey(key)
		else:	# a plain click selects the row and starts a Shift range there
			self._redrawMarks(self.marks.click(key, False, False, None))
			self._setSelKey(key)
		self._syncSelection()
		self._drawActions()
		return 1
