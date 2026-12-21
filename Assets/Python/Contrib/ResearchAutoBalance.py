## ResearchAutoBalance
##
## Optional QoL helper, toggled via the "Keep Research Balanced" checkbox next
## to the Research commerce slider in CvMainInterface. When enabled, each turn
## it pushes the Research percent as high as it will go without letting the
## player's projected Gold rate drop below zero, so the slider doesn't need
## constant manual re-tuning as income changes.

from CvPythonExtensions import *
import BugCore

GC = CyGlobalContext()


def isEnabledForPlayer(pPlayer):
	return (
		pPlayer.isHuman()
		and BugCore.game.ResearchAutoBalance.isEnabled()
		and pPlayer.isCommerceFlexible(CommerceTypes.COMMERCE_RESEARCH)
	)


def doTurn(iPlayer):
	pPlayer = GC.getPlayer(iPlayer)
	if not isEnabledForPlayer(pPlayer):
		return

	iIncrement = max(1, GC.getDefineINT("COMMERCE_PERCENT_CHANGE_INCREMENTS"))

	# Phase 1: already running a deficit - pull commerce out of Research
	# (which raises Gold, since Gold is the residual of the other sliders)
	# until the projected rate is non-negative or Research hits 0%.
	iGuard = 0
	while (
		pPlayer.calculateGoldRate() < 0
		and pPlayer.getCommercePercent(CommerceTypes.COMMERCE_RESEARCH) > 0
		and iGuard < 25
	):
		pPlayer.changeCommercePercent(CommerceTypes.COMMERCE_RESEARCH, -iIncrement)
		iGuard += 1

	# Phase 2: push Research back up one step at a time, backing off the
	# moment it would tip the projected Gold rate negative.
	iGuard = 0
	while pPlayer.getCommercePercent(CommerceTypes.COMMERCE_RESEARCH) < 100 and iGuard < 25:
		iPrevResearch = pPlayer.getCommercePercent(CommerceTypes.COMMERCE_RESEARCH)
		pPlayer.changeCommercePercent(CommerceTypes.COMMERCE_RESEARCH, iIncrement)
		if pPlayer.getCommercePercent(CommerceTypes.COMMERCE_RESEARCH) == iPrevResearch:
			break # already at the ceiling, nothing moved
		if pPlayer.calculateGoldRate() < 0:
			pPlayer.changeCommercePercent(CommerceTypes.COMMERCE_RESEARCH, -iIncrement)
			break
		iGuard += 1
