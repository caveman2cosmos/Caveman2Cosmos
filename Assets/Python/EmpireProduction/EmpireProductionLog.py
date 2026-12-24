# Empire Production - the detailed log (BUG option EmpireProduction__DetailedLog, tab "Empire Production").
#
# Writes EmpireProduction.log in the mod folder (SystemPaths.modDir, beside JobQueue.log): every turn-start scan,
# every opening of the screen and change of view with its timings, every order sent (queue before, the net messages,
# the queue the projection expects) and, once the screen reads the queues again, the queue the game reports, with
# MISMATCH / STRANDED lines where they differ. Python exceptions in the mod go there too, with their traceback.
# The first line written after a new game or a load starts a new file; the previous one is kept as
# EmpireProduction.prev.log.
#
# Only the active player's own data, nothing is sent anywhere: multiplayer-safe. The file is opened, appended to and
# closed for every batch of lines, so a crash loses nothing.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

import BugCore
import time

EmpireProductionOpt = BugCore.game.EmpireProduction

LOG_NAME = "EmpireProduction.log"
PREV_NAME = "EmpireProduction.prev.log"

_bNewFile = True		# the next write starts a new file (after a load, a new game, or a Python reload)
_szGame = u""			# how the current game came about, for the file's first line


def isOn():
	return EmpireProductionOpt.isEnabled() and EmpireProductionOpt.isDetailedLog()

def _paths():
	import SystemPaths
	return (SystemPaths.modDir + "\\" + LOG_NAME, SystemPaths.modDir + "\\" + PREV_NAME)

def newGame(szHow):
	"""A game was loaded or started: the next line written starts a new file."""
	global _bNewFile, _szGame
	_bNewFile = True
	_szGame = szHow

def _encode(line):
	if isinstance(line, unicode):
		return line.encode("utf-8", "replace")
	return str(line)

def _turn():
	try:
		from CvPythonExtensions import CyGlobalContext
		return CyGlobalContext().getGame().getGameTurn()
	except:
		return -1

def write(lines):
	"""Appends a line or a list of lines (unicode or str), each with the time and the game turn. No-op when off."""
	global _bNewFile
	if not isOn():
		return
	if not isinstance(lines, (list, tuple)):
		lines = [lines]
	try:
		(szPath, szPrev) = _paths()
		szMode = "a"
		if _bNewFile:
			import os
			if os.path.isfile(szPath):
				if os.path.isfile(szPrev):
					os.remove(szPrev)
				os.rename(szPath, szPrev)
			szMode = "w"
		f = open(szPath, szMode)
		try:
			szStamp = "%s T%d " % (time.strftime("%H:%M:%S"), _turn())
			if _bNewFile:
				f.write(szStamp + "=== Empire Production log: " + _encode(_szGame or u"logging switched on") + "\n")
				_bNewFile = False
			for line in lines:
				f.write(szStamp + _encode(line) + "\n")
		finally:
			f.close()
	except:
		pass	# a log must never break the game

def exception(szWhere):
	"""Logs the exception being handled, with its traceback (call from an except block, then re-raise)."""
	if not isOn():
		return
	import sys
	import traceback
	(eType, value, tb) = sys.exc_info()
	lines = [u"EXCEPTION in %s: %s" % (szWhere, eType)]
	for szLine in traceback.format_exception(eType, value, tb):
		for szPart in szLine.rstrip().split("\n"):
			lines.append("    " + szPart)
	write(lines)


# --- formatting helpers ------------------------------------------------------------------------------------------

def ordersText(orders):
	"""[(order type, data, ...)] -> "Granary, Forge, Wealth" (or "empty")."""
	import EmpireProductionData as EPD
	if not orders:
		return u"empty"
	return u", ".join([EPD.orderName(o[0], o[1]) for o in orders])

def stepsText(steps):
	"""planOrders steps -> "pop 1; Shift Granary; Ctrl Forge; Replace Temple"."""
	import EmpireProductionData as EPD
	parts = []
	for step in steps:
		if step[0] == "pop":
			parts.append(u"pop %d" % step[1])
			continue
		(szKind, eType, iData, bShift, bCtrl) = step
		szHow = u"Replace"
		if bShift:
			szHow = u"Shift"
		elif bCtrl:
			szHow = u"Ctrl"
		parts.append(u"%s %s" % (szHow, EPD.orderName(eType, iData)))
	return u"; ".join(parts)

def scheduleText(cd):
	"""The city's whole queue with finish turns: "Granary 3, Forge 9, Wealth"."""
	import EmpireProductionData as EPD
	return EPD.queueText(cd, len(cd.orders)) or u"empty"
