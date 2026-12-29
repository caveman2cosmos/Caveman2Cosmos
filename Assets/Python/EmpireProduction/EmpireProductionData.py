# Empire Production - the data behind the screen: one batch read per city from the DLL (CyCity.getProductionQueueInfo,
# getConstructableBuildings, getTrainableUnits) and the projections built on it. No drawing here.
#
# Projections use the game's own turns-left math (CvCity::getProductionTurnsLeft): an item needs at least one turn,
# the first turn of the queue's front item gets the city's overflow, food-production units (settlers, workers in
# C2C) add the city's food surplus. Along a queue the production left over when an item finishes carries into the
# next turn. The game caps that carry in some cases; the projection does not, so turns further down a long queue can
# come out a little early.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

from CvPythonExtensions import *
import heapq

GC = CyGlobalContext()

NEVER = 9999		# turns: the city makes no production (disorder) or the item sits behind a process

ORDER_TRAIN = int(OrderTypes.ORDER_TRAIN)
ORDER_CONSTRUCT = int(OrderTypes.ORDER_CONSTRUCT)
ORDER_CREATE = int(OrderTypes.ORDER_CREATE)
ORDER_MAINTAIN = int(OrderTypes.ORDER_MAINTAIN)

# Buildings by kind; the Wonders view shows every kind but KIND_BUILDING
KIND_BUILDING, KIND_WORLD, KIND_TEAM, KIND_NATIONAL, KIND_LIMITED = range(5)
KIND_NAMES = (u"building", u"world wonder", u"team wonder", u"national wonder", u"limited wonder")

_kindCache = {}

def buildingKind(iBuilding):
	iKind = _kindCache.get(iBuilding)
	if iKind is None:
		if isWorldWonder(iBuilding):
			iKind = KIND_WORLD
		elif isTeamWonder(iBuilding):
			iKind = KIND_TEAM
		elif isNationalWonder(iBuilding):
			iKind = KIND_NATIONAL
		elif isLimitedWonder(iBuilding):
			iKind = KIND_LIMITED
		else:
			iKind = KIND_BUILDING
		_kindCache[iBuilding] = iKind
	return iKind

def isWonder(iBuilding):
	return buildingKind(iBuilding) != KIND_BUILDING


# --- turns -----------------------------------------------------------------------------------------------------

def advance(state, iNeeded, iRate):
	"""(turn, carry[, cap]) after one more item: state = (turn the item before it finishes in, production it carries
	over to this one[, the most a finished item carries over: CvCity::getMaxProductionOverflow]); iNeeded = production
	still needed for it, iRate = production per turn. For the queue's front item state is (0, overflow[, cap]), and the
	result equals CvCity::getProductionTurnsLeft.
	As CvCity::doProduction, an item that the carry of the one finished before it covers finishes in the same turn,
	and the carry of each finished item is capped (the rest becomes gold)."""
	iTurn = state[0]
	iCarry = state[1]
	iCap = None
	if len(state) > 2:
		iCap = state[2]
	if iTurn >= NEVER or iRate <= 0:
		return (NEVER, 0, iCap)
	iLeft = iNeeded - iCarry
	if iTurn > 0 and iLeft <= 0:
		iTurns = 0		# finished in the turn the item before it finished in
	elif iLeft > iRate:
		iTurns = (iLeft + iRate - 1) // iRate
	else:
		iTurns = 1
	iTurn += iTurns
	if iTurn >= NEVER:
		return (NEVER, 0, iCap)
	iCarry = iTurns * iRate - iLeft
	if iCap is not None and iCarry > iCap:
		iCarry = iCap
	return (iTurn, iCarry, iCap)

def turnsListText(turns):
	"""Finish turns [1, 1, 1, 2, 3, 3] as "1 (3x), 2, 3 (2x)" (several items can finish in one turn)."""
	parts = []
	i = 0
	while i < len(turns):
		j = i
		while j + 1 < len(turns) and turns[j + 1] == turns[i]:
			j += 1
		if j > i:
			parts.append(u"%d (%dx)" % (turns[i], j - i + 1))
		else:
			parts.append(u"%d" % turns[i])
		i = j + 1
	return u", ".join(parts)

def turnsText(iTurns):
	if iTurns is None or iTurns >= NEVER:
		return u"never"
	if iTurns == 1:
		return u"1 turn"
	return u"%d turns" % iTurns


# --- buildings that exclude each other in a city ------------------------------------------------------

_notInCity = {}		# building -> {building: 1} of its PrereqNotInCityBuildings

def notInCity(iBuilding):
	"""The buildings that may not be in the city for this one to be built (CvBuildingInfo PrereqNotInCityBuildings)."""
	if iBuilding not in _notInCity:
		found = {}
		info = GC.getBuildingInfo(iBuilding)
		try:
			for i in range(info.getNumPrereqNotInCityBuildings()):
				found[info.getPrereqNotInCityBuilding(i)] = 1
		except AttributeError:
			pass
		_notInCity[iBuilding] = found
	return _notInCity[iBuilding]

def excludes(iBuilding, iOther):
	"""Mutually exclusive in the same city: either one bars the other (both ways: whichever finishes first, the other is dropped)."""
	return iBuilding != iOther and (iOther in notInCity(iBuilding) or iBuilding in notInCity(iOther))

def exclusiveWith(iBuilding, taken):
	"""The first building of taken that excludes this one, or None."""
	for iOther in taken:
		if excludes(iBuilding, iOther):
			return iOther
	return None


# --- one city ----------------------------------------------------------------------------------------------------

class CityData:
	"""What the screen knows about one city: its queue (read at once) and, read on demand, what it can construct and
	train. orders = [(order type, data, needed, progress, food)] as CyCity.getProductionQueueInfo gives them."""

	def __init__(self, city, region):
		self.id = city.getID()
		self.name = city.getName()
		self.x = city.getX()
		self.y = city.getY()
		self.region = region		# (sort key, label), the Job Queue's "Group: region"
		info = city.getProductionQueueInfo()
		(self.perTurn, self.foodExtra, self.overflow, orders) = info[:4]
		self.maxOverflow = 2 * self.perTurn		# the game's default when the DLL does not report it
		if len(info) > 4:
			self.maxOverflow = info[4]
		self.orders = [tuple(o) for o in orders]
		self.buildings = None		# {building: turns at the front of the queue}, see loadBuildings
		self.excluded = {}			# {building: the queued building it may not share the city with}
		self.chains = None			# {building: (prerequisite buildings queued first)}, see loadChains
		self.frontChains = {}		# {building: (prerequisites put in front of it at the front) or None}
		self.units = None			# {unit: (needed, progress, food)}, see loadUnits
		self.rankCache = {}			# (filter bits, sort) -> {building: sort value} of the buildings the filters keep
		self.unitRankCache = {}		# (filter bits, sort) -> {unit: sort value} of the units the filters keep
		self._schedule = None

	def loadBuildings(self, city):
		if self.buildings is None:
			self.buildings = {}
			for (iBuilding, iTurns) in city.getConstructableBuildings():
				self.buildings[iBuilding] = iTurns
			# one a queued building excludes would be dropped when that one is built: not on offer
			queued = self.queuedBuildings()
			self.excluded = {}
			for iBuilding in list(self.buildings.keys()):
				iOther = exclusiveWith(iBuilding, queued)
				if iOther is not None:
					self.excluded[iBuilding] = iOther
					del self.buildings[iBuilding]
		return self.buildings

	def queuedBuildings(self):
		"""The buildings of the city's construct orders, in queue order."""
		return [o[1] for o in self.orders if o[0] == ORDER_CONSTRUCT]

	def loadChains(self, city):
		"""{building: (prerequisite buildings to queue first, in order)} of the buildings the city can only queue behind
		prerequisite buildings it lacks (CyCity.getBuildingChains; the DLL accepts and keeps such orders)."""
		if self.chains is None:
			self.chains = {}
			self.frontChains = {}
			for entry in city.getBuildingChains():
				self.chains[entry[0]] = tuple(entry[1])
				if len(entry) > 2 and entry[2] is not None:		# queued prerequisites included
					self.frontChains[entry[0]] = tuple(entry[2])
		return self.chains

	def chainTurns(self, city, iBuilding):
		"""Turns to build the building with its chain, from the front of the queue (as the other buildings' turns): with
		the prerequisites the front puts before it, queued ones included, else the ones it lacks."""
		links = self.frontChains.get(iBuilding)
		if links is None:
			links = self.chains.get(iBuilding, ())
		state = self.startState(True)
		for b in links + (iBuilding,):
			state = advance(state, max(0, city.getBuildingProductionNeeded(b) - city.getProgressOnBuilding(b)), self.perTurn)
		return state[0]

	def loadRanks(self, city, iMask, iSort):
		"""{building: sort value} of the buildings the city screen's filters (bits of iMask) keep, with the value of the
		city screen's sort iSort (higher first). CyCity.getBuildingListRanks, once per city and setting."""
		key = (iMask, iSort)
		if key not in self.rankCache:
			buildings = list(self.buildings.keys())
			ranks = city.getBuildingListRanks(buildings, iMask, iSort)
			found = {}
			for i in range(len(buildings)):
				if ranks[i] is not None:
					found[buildings[i]] = ranks[i]
			self.rankCache[key] = found
		return self.rankCache[key]

	def loadUnitRanks(self, city, iMask, iSort):
		"""As loadRanks, for the units the city can train (CyCity.getUnitListRanks)."""
		key = (iMask, iSort)
		if key not in self.unitRankCache:
			units = list(self.units.keys())
			ranks = city.getUnitListRanks(units, iMask, iSort)
			found = {}
			for i in range(len(units)):
				if ranks[i] is not None:
					found[units[i]] = ranks[i]
			self.unitRankCache[key] = found
		return self.unitRankCache[key]

	def loadUnits(self, city):
		if self.units is None:
			self.units = {}
			for (iUnit, iNeeded, iProgress, bFood) in city.getTrainableUnits():
				self.units[iUnit] = (iNeeded, iProgress, bFood)
		return self.units

	def rate(self, bFood):
		if bFood:
			return self.perTurn + self.foodExtra
		return self.perTurn

	def isIdle(self):
		"""On a process (wealth, research, culture, ...) or with nothing at all queued."""
		return not self.orders or self.orders[0][0] == ORDER_MAINTAIN

	def schedule(self):
		"""([finish turn per order (None for a process)], state after the last order that is not a process)."""
		if self._schedule is None:
			state = (0, self.overflow, self.maxOverflow)
			finishes = []
			for (eType, iData, iNeeded, iProgress, bFood) in self.orders:
				if eType == ORDER_MAINTAIN or iNeeded < 0:
					finishes.append(None)
					continue
				state = advance(state, max(0, iNeeded - iProgress), self.rate(bFood))
				finishes.append(state[0])
			self._schedule = (finishes, state)
		return self._schedule

	def queuedPositions(self, eType, iData):
		"""Queue positions (0 = current) of orders of that type and data."""
		return [i for i in range(len(self.orders)) if self.orders[i][0] == eType and self.orders[i][1] == iData]

	def startState(self, bFront):
		"""Where new items start: at the front (the overflow comes with it) or behind every order that is not a process
		(the game puts an appended order in front of a process)."""
		if bFront:
			return (0, self.overflow, self.maxOverflow)
		return self.schedule()[1]

	def unitStart(self, iUnit, bFront):
		"""(state, needed for the first new unit, needed for each further one, rate) for new units of the type, or None
		if the city cannot train it. The progress already made on the type counts for the first one when it becomes
		the type's first order (the game's rule): at the front, or at the back when none is queued yet."""
		if self.units is None or iUnit not in self.units:
			return None
		(iNeeded, iProgress, bFood) = self.units[iUnit]
		iFirst = iNeeded
		if bFront or not self.queuedPositions(ORDER_TRAIN, iUnit):
			iFirst = max(0, iNeeded - iProgress)
		return (self.startState(bFront), iFirst, iNeeded, self.rate(bFood))


def orderName(eType, iData):
	if eType == ORDER_TRAIN:
		return GC.getUnitInfo(iData).getDescription()
	if eType == ORDER_CONSTRUCT:
		return GC.getBuildingInfo(iData).getDescription()
	if eType == ORDER_CREATE:
		return GC.getProjectInfo(iData).getDescription()
	if eType == ORDER_MAINTAIN and iData >= 0:
		return GC.getProcessInfo(iData).getDescription()
	return u"?"

def orderButton(eType, iData):
	"""The button art of an order's item, or u"" (a process without data)."""
	if eType == ORDER_TRAIN:
		return GC.getUnitInfo(iData).getButton()
	if eType == ORDER_CONSTRUCT:
		return GC.getBuildingInfo(iData).getButton()
	if eType == ORDER_CREATE:
		return GC.getProjectInfo(iData).getButton()
	if eType == ORDER_MAINTAIN and iData >= 0:
		return GC.getProcessInfo(iData).getButton()
	return u""

def currentText(cd):
	"""What the city is doing: its process, nothing, or the current order with turns."""
	if not cd.orders:
		return u"empty queue"
	(eType, iData, iNeeded, iProgress, bFood) = cd.orders[0]
	if eType == ORDER_MAINTAIN:
		return u"on %s" % orderName(eType, iData)
	return u"%s (%s)" % (orderName(eType, iData), turnsText(cd.schedule()[0][0]))

def queueText(cd, iMax):
	"""The first iMax orders with the turn each one finishes in: "Granary 3, Forge 9, Wealth"."""
	finishes = cd.schedule()[0]
	parts = []
	for i in range(min(iMax, len(cd.orders))):
		(eType, iData, iNeeded, iProgress, bFood) = cd.orders[i]
		if finishes[i] is None:
			parts.append(orderName(eType, iData))
		else:
			parts.append(u"%s %d" % (orderName(eType, iData), finishes[i]))
	if len(cd.orders) > iMax:
		parts.append(u"+%d more" % (len(cd.orders) - iMax))
	return u", ".join(parts)


# --- units: spreading N orders ---------------------------------------------------------------------------------

def splitTotal(iCount, candidates, iMaxPerCity):
	"""Spreads iCount units over the candidate cities, each to the city that would finish it first (greedy by earliest
	finish). That also gives the earliest turn for the last of them, for identical units on cities with different
	production. candidates: [(tie key, city key, state, needed first, needed further, rate)] as CityData.unitStart
	gives them; iMaxPerCity <= 0 = no limit.
	Returns ({city key: [finish turn per unit]}, the turn the last one lands in, number placed)."""
	heap = []
	for (tie, key, state, iFirst, iNeeded, iRate) in candidates:
		nxt = advance(state, iFirst, iRate)
		if nxt[0] < NEVER:
			heap.append((nxt[0], tie, key, nxt, iNeeded, iRate))
	heapq.heapify(heap)
	result = {}
	iLast = 0
	iPlaced = 0
	while iPlaced < iCount and heap:
		(iTurn, tie, key, state, iNeeded, iRate) = heapq.heappop(heap)
		turns = result.setdefault(key, [])
		turns.append(iTurn)
		iPlaced += 1
		if iTurn > iLast:
			iLast = iTurn
		if iMaxPerCity <= 0 or len(turns) < iMaxPerCity:
			nxt = advance(state, iNeeded, iRate)
			if nxt[0] < NEVER:
				heapq.heappush(heap, (nxt[0], tie, key, nxt, iNeeded, iRate))
	return (result, iLast, iPlaced)

def splitPerCity(iCount, candidates):
	"""iCount units in every candidate city (same candidates as splitTotal). Returns the same triple; cities that make
	no production are left out."""
	result = {}
	iLast = 0
	iPlaced = 0
	for (tie, key, state, iFirst, iNeeded, iRate) in candidates:
		turns = []
		for i in range(iCount):
			if i == 0:
				state = advance(state, iFirst, iRate)
			else:
				state = advance(state, iNeeded, iRate)
			if state[0] >= NEVER:
				break
			turns.append(state[0])
		if turns:
			result[key] = turns
			iPlaced += len(turns)
			if turns[-1] > iLast:
				iLast = turns[-1]
	return (result, iLast, iPlaced)


# --- queue edits -------------------------------------------------------------------------------------------------

PLACE_FRONT, PLACE_BACK, PLACE_REPLACE = range(3)
PLACE_NAMES = (u"front", u"back", u"replace")

def planOrders(cd, items, iPlace, bChain=False):
	"""The net messages that put items [(order type, data), ...] into the city's queue, in their order:
	[("push", order type, data, bShift, bCtrl)] for CyMessageControl.sendPushOrder (Ctrl = insert at the front,
	Shift = append, neither = replace the current order) and [("pop", queue position)] for sendPopOrder.
	- front: inserted at the front, so pushed last item first.
	- back: CvCity::pushOrder appends behind everything unless the head order is a process, and an order behind a
	  process never starts. A queue that is only a process gets the items inserted at the front in reverse (no pop);
	  with bChain (an item waits for prerequisites queued before it: those must be appended) the first item goes
	  in at the front, the process is taken out, the rest appended and the process appended again.
	  Any other queue with a process (one further back, or one with orders stranded behind it) has its processes
	  taken out first (sendPopOrder), the items appended, and the first process appended again at the end.
	- replace: the current order gives way to the first item; only one item per city. A city on a process keeps the
	  process behind it (as "front" would)."""
	steps = []
	if not items:
		return steps
	if iPlace == PLACE_REPLACE:
		if cd.isIdle():
			iPlace = PLACE_FRONT
		else:
			(eType, iData) = items[0]
			return [("push", eType, iData, False, False)]
	if iPlace == PLACE_FRONT:
		for i in range(len(items) - 1, -1, -1):
			(eType, iData) = items[i]
			steps.append(("push", eType, iData, False, True))
		return steps
	processes = [i for i in range(len(cd.orders)) if cd.orders[i][0] == ORDER_MAINTAIN]
	if processes == [0] and len(cd.orders) == 1 and bChain and len(items) > 1:
		# CvCity::pushOrder counts the queue for a chained building only when it is really appended. The queue
		# never runs empty: the first item is in before the process leaves.
		(eType, iData) = items[0]
		steps.append(("push", eType, iData, False, True))
		steps.append(("pop", 1))
		for (eType, iData) in items[1:]:
			steps.append(("push", eType, iData, True, False))
		steps.append(("push", ORDER_MAINTAIN, cd.orders[0][1], True, False))
		return steps
	if processes == [0] and len(cd.orders) == 1:
		# Only a process: Shift would put the first item before it, but the next ones behind it. Inserting at
		# the front in reverse keeps the items in order before the process, without popping it.
		for i in range(len(items) - 1, -1, -1):
			(eType, iData) = items[i]
			steps.append(("push", eType, iData, False, True))
		return steps
	for i in range(len(processes) - 1, -1, -1):
		steps.append(("pop", processes[i]))
	for (eType, iData) in items:
		steps.append(("push", eType, iData, True, False))
	if processes:
		steps.append(("push", ORDER_MAINTAIN, cd.orders[processes[0]][1], True, False))
	return steps

def planFront(cd, items):
	"""items [(order type, data)] at the front of the queue, in this order, when some wait for prerequisites in
	front of them. The DLL takes such a building at the front only provisionally and keeps it if its prerequisites
	stand in front of it by the turn's check; a building cannot be queued twice. So: the last item (one the city can
	add, never queued) goes in first, the queue never runs empty; the queued items are taken out; then the rest goes in
	at the front in reverse (Ctrl), each in front of the one after it."""
	if not items:
		return []
	steps = [("push", items[-1][0], items[-1][1], False, True)]
	queued = [i for i in range(len(cd.orders)) if (cd.orders[i][0], cd.orders[i][1]) in items]
	for i in range(len(queued) - 1, -1, -1):
		steps.append(("pop", queued[i] + 1))		# the first push moved the queue one place on
	for k in range(len(items) - 2, -1, -1):
		steps.append(("push", items[k][0], items[k][1], False, True))
	return steps

def planProcess(cd, iProcess):
	"""The net messages that make iProcess the city's process: every process taken out of the queue, iProcess
	appended at the back (Shift), so the city runs it once the rest is done. Orders that sat behind the old process
	start. Nothing when iProcess is already the only process, at the end."""
	processes = [i for i in range(len(cd.orders)) if cd.orders[i][0] == ORDER_MAINTAIN]
	if processes == [len(cd.orders) - 1] and cd.orders[processes[0]][1] == iProcess:
		return []
	steps = []
	for i in range(len(processes) - 1, -1, -1):
		steps.append(("pop", processes[i]))
	steps.append(("push", ORDER_MAINTAIN, iProcess, True, False))
	return steps

def simulatePlan(orders, steps):
	"""The queue [(order type, data)] the steps of planOrders should leave, by the rules of CvNetPushOrder and
	CvCity::pushOrder: neither Shift nor Ctrl pops the current order first; Shift appends at the back unless the
	current order is a process (then, like Ctrl, it inserts at the front); a process at the front gives way when
	something else arrives. orders: [(order type, data, ...)] as CityData.orders. The detailed log compares this with
	the queue the game reports after the orders went out."""
	queue = [(o[0], o[1]) for o in orders]
	for step in steps:
		if step[0] == "pop":
			if 0 <= step[1] < len(queue):
				del queue[step[1]]
			continue
		(szKind, eType, iData, bShift, bCtrl) = step
		if not (bShift or bCtrl) and queue:
			del queue[0]
		if bShift and queue and queue[0][0] != ORDER_MAINTAIN:
			queue.append((eType, iData))
		else:
			queue.insert(0, (eType, iData))
		if eType != ORDER_MAINTAIN and len(queue) > 1 and queue[0][0] == ORDER_MAINTAIN:
			del queue[0]
	return queue

# --- queue optimizer ----------------------------------------------------------------------------------

OPTIMIZE_ROUNDS = 20		# rounds of moves; each round tries every production building at every earlier place

def queueTurns(cd, orders, gains):
	"""(turn the last order finishes, sum of the finish turns) of the orders in this order, by the game's turn
	rule (advance); every finished building of gains adds its production per turn from the next order on. A process
	and what stands behind it count no turns."""
	state = (0, cd.overflow, cd.maxOverflow)
	iRate = cd.perTurn
	iLast = 0
	iSum = 0
	for order in orders:
		(eType, iData, iNeeded, iProgress, bFood) = order[:5]
		if eType == ORDER_MAINTAIN or iNeeded < 0:
			break
		iOrderRate = iRate
		if bFood:
			iOrderRate = iRate + cd.foodExtra
		state = advance(state, max(0, iNeeded - iProgress), iOrderRate)
		if state[0] >= NEVER:
			return (NEVER, NEVER)
		iLast = state[0]
		iSum += iLast
		if eType == ORDER_CONSTRUCT:
			iRate += gains.get(iData, 0)
	return (iLast, iSum)

def _bestMove(cd, orders, iPos, gains, score, iFirst):
	"""(orders, score) with orders[iPos] moved to its best earlier place from iFirst on, or None if none beats score."""
	best = None
	for j in range(iFirst, iPos):
		candidate = orders[:j] + [orders[iPos]] + orders[j:iPos] + orders[iPos + 1:]
		s = queueTurns(cd, candidate, gains)
		if s < score:
			best = (candidate, s)
			score = s
	return best

def _moveAll(cd, orders, score, gains, movable, iFirst):
	for iRound in range(OPTIMIZE_ROUNDS):
		bBetter = False
		for iBuilding in movable:
			iPos = [i for i in range(len(orders)) if orders[i][0] == ORDER_CONSTRUCT and orders[i][1] == iBuilding][0]
			moved = _bestMove(cd, orders, iPos, gains, score, iFirst)
			if moved is not None:
				(orders, score) = moved
				bBetter = True
		if not bBetter:
			break
	return (orders, score)

def optimizeQueue(cd, gains, fixed=None, extras=()):
	"""The quickest order of the city's queue: (orders, (turns, sum) before, (turns, sum) after, [added
	buildings], barrier). Only buildings with a production gain move, and only forward; the rest keeps its order, a
	process and what stands behind it stay at the end. fixed: {(order type, data): 1} of orders the game would not take
	back once popped (a building whose prerequisite is not built yet, ...). A reorder pops everything from the first
	change on, so nothing up to the last fixed order (the barrier, its position or -1) may change. extras: [(building,
	production needed, progress)] the city could add; one is added only where the whole queue, its own build time
	included, is done earlier. gains: {building: production a turn it adds}."""
	n = 0
	while n < len(cd.orders) and cd.orders[n][0] != ORDER_MAINTAIN:
		n += 1
	orders = list(cd.orders[:n])
	tail = list(cd.orders[n:])
	before = queueTurns(cd, orders, gains)
	if fixed is None:
		fixed = {}
	iBarrier = -1
	for i in range(len(cd.orders)):
		if (cd.orders[i][0], cd.orders[i][1]) in fixed:
			iBarrier = i
	if iBarrier >= n:	# behind the process: the game never gets there, but the tail is popped too
		return (orders + tail, before, before, [], iBarrier)
	iFirst = iBarrier + 1
	movable = []
	for i in range(iFirst, len(orders)):
		order = orders[i]
		if order[0] == ORDER_CONSTRUCT and gains.get(order[1], 0) > 0 and order[1] not in movable:
			movable.append(order[1])
	(orders, score) = _moveAll(cd, orders, before, gains, movable, iFirst)
	added = []
	ranked = [(-gains.get(e[0], 0), e) for e in extras if gains.get(e[0], 0) > 0]
	ranked.sort()
	for (iMinus, (iBuilding, iNeeded, iProgress)) in ranked:
		new = (ORDER_CONSTRUCT, iBuilding, iNeeded, iProgress, 0)
		best = None
		for j in range(iFirst, len(orders) + 1):
			candidate = orders[:j] + [new] + orders[j:]
			s = queueTurns(cd, candidate, gains)
			if s[0] < score[0] and (best is None or s < best[1]):
				best = (candidate, s)
		if best is not None:
			(orders, score) = best
			added.append(iBuilding)
			movable.append(iBuilding)
			(orders, score) = _moveAll(cd, orders, score, gains, movable, iFirst)
	return (orders + tail, before, score, added, iBarrier)

def planReorder(current, target):
	"""Net messages that turn the queue current into target (both [(order type, data, ...)]). The DLL has no "move"
	message: pop from the first changed place to the end, push the rest back with Shift. The queue never runs empty
	(an empty queue marks the city idle; an automated one would choose itself): when the first order changes, the new
	first one goes in at the front (Ctrl) before the old one leaves. A building cannot be queued twice, so it is
	pushed only after its old order is gone. The production already made stays with the city."""
	cur = [(o[0], o[1]) for o in current]
	tgt = [(o[0], o[1]) for o in target]
	k = 0
	while k < len(cur) and k < len(tgt) and cur[k] == tgt[k]:
		k += 1
	if k == len(cur) and k == len(tgt):
		return []
	steps = []
	if k == 0 and cur and tgt:
		for i in range(len(cur) - 1, 0, -1):
			steps.append(("pop", i))
		steps.append(("push", tgt[0][0], tgt[0][1], False, True))
		steps.append(("pop", 1))
		rest = tgt[1:]
	else:
		for i in range(len(cur) - 1, k - 1, -1):
			steps.append(("pop", i))
		rest = tgt[k:]
	for (eType, iData) in rest:
		steps.append(("push", eType, iData, True, False))
	return steps

def strandedPositions(orders):
	"""Queue positions of orders that sit behind a process: the game never gets to them."""
	stranded = []
	bProcess = False
	for i in range(len(orders)):
		if orders[i][0] == ORDER_MAINTAIN:
			bProcess = True
		elif bProcess:
			stranded.append(i)
	return stranded

def sendPlan(iCity, steps):
	control = CyMessageControl()
	for step in steps:
		if step[0] == "pop":
			control.sendPopOrder(iCity, step[1])
		else:
			(szKind, eType, iData, bShift, bCtrl) = step
			control.sendPushOrder(iCity, eType, iData, False, bShift, bCtrl)


# --- what is new since the last turn ------------------------------------------------------------------------------

def newBuildings(previous, current):
	"""Buildings in current but not in previous (both sets); nothing when there is no previous scan of the city."""
	if previous is None:
		return set()
	return set(current) - set(previous)
