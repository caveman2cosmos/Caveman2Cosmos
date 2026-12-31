# ChangePlayer Mod
#
# by jdog5000
# Version 0.71

from CvPythonExtensions import *
# --------- Revolution mod -------------
import RevDefs
import RevUtils
import BugCore

# globals
GC = CyGlobalContext()
GAME = GC.getGame()

RevOpt = BugCore.game.Revolution

class ChangePlayer:

	def __init__(self, customEM, RevOpt):
		print "Initializing ChangePlayer Mod"

		self.RevOpt = RevOpt
		self.customEM = customEM

		self.customEM.setPopupHandler(RevDefs.changeCivPopup, ["changeCivPopup",changeCivHandler,self.blankHandler])
		self.customEM.setPopupHandler(RevDefs.changeHumanPopup, ["changeHumanPopup",changeHumanHandler,self.blankHandler])
		self.customEM.setPopupHandler(RevDefs.updateGraphicsPopup, ["updateGraphicsPopup",updateGraphicsHandler,self.blankHandler])

	def removeEventHandlers(self):
		print "Removing event handlers from ChangePlayer"

		self.customEM.setPopupHandler(RevDefs.changeCivPopup, ["changeCivPopup",self.blankHandler,self.blankHandler])
		self.customEM.setPopupHandler(RevDefs.changeHumanPopup, ["changeHumanPopup",self.blankHandler,self.blankHandler])
		self.customEM.setPopupHandler(RevDefs.updateGraphicsPopup, ["updateGraphicsPopup",self.blankHandler,self.blankHandler])

	# Dummy handler to take the second event for popup
	def blankHandler(self, playerID, netUserData, popupReturn): return

# Chooser window for switching a players civ
def changeCivPopup():
	iNumCivs = GC.getMAX_PC_PLAYERS()
	popup = CyPopup(RevDefs.changeCivPopup, EventContextTypes.EVENTCONTEXT_ALL, True)
	popup.setHeaderString('Change a civ?', 1<<2)
	popup.setBodyString('Which civ to change, to which civ and which leader?', 1<<0)
	popup.addSeparator()

	popup.createPythonPullDown('Switch this civ ...', 1)
	for iPlayerX in xrange(iNumCivs):
		CyPlayerX = GC.getPlayer(iPlayerX)
		if CyPlayerX.isAlive():
			popup.addPullDownString(CyPlayerX.getName() + " - " + CyPlayerX.getCivilizationShortDescription(0), iPlayerX, 1)

	CyPlayer = GC.getActivePlayer()
	popup.setSelectedPulldownID(CyPlayer.getID(), 1)

	popup.createPythonPullDown(' ... to this civ', 2)
	for i in range(GC.getNumCivilizationInfos()):
		popup.addPullDownString("%s Empire" %(GC.getCivilizationInfo(i).getAdjective(0)), i, 2)

	popup.setSelectedPulldownID(CyPlayer.getCivilizationType(), 2)

	popup.createPythonPullDown(' ... with this leader', 3)
	for i in xrange(GC.getNumLeaderHeadInfos()):
		popup.addPullDownString(GC.getLeaderHeadInfo(i).getDescription(), i, 3)

	popup.setSelectedPulldownID(CyPlayer.getLeaderType(), 3)

	# No team-reassignment dropdown: CvPlayer::setTeam is not exposed to Python, so changeCiv could never
	# honour it - the old 4th "... on this team" dropdown was built and read but had zero effect.
	popup.addSeparator()
	popup.addButton('Cancel')
	popup.launch(True, PopupStates.POPUPSTATE_IMMEDIATE)

# Handles changeCiv popup
def changeCivHandler(playerID, netUserData, popupReturn):

	if not popupReturn.getButtonClicked():
		return # pressed 'cancel' button

	iPlayer = popupReturn.getSelectedPullDownValue(1)
	newCivType = popupReturn.getSelectedPullDownValue(2)
	newLeaderType = popupReturn.getSelectedPullDownValue(3)

	if RevUtils.changeCiv(iPlayer, newCivType, newLeaderType):
		CyInterface().addImmediateMessage("Player %d has been changed"%(iPlayer),"")
		print "	CP: Player change completed"
	else:
		CyInterface().addImmediateMessage("An error occured in changeCiv.","")
		print "	CP: Error on changeCiv"


def updateGraphicsHandler( playerID, netUserData, popupReturn ):

	if( popupReturn.getButtonClicked() == 0 ):  # if you pressed update now
		updateGraphics( )

def updateGraphics():
	# Switch human player around to force a redraw of unit flags
	iHuman = GAME.getActivePlayer()

	iSwitchTo = -1
	for iPlayerX in xrange(GC.getMAX_PC_PLAYERS()):
		CyPlayer = GC.getPlayer(iPlayerX)
		if not CyPlayer.isAlive():
			iSwitchTo = iPlayerX
			break

	if iSwitchTo < 0:
		iSwitchTo = 1 + GAME.getSorenRandNum(GC.getMAX_PC_PLAYERS() - 1, 'ChangePlayer')

	# Just swap human control away and straight back to force the unit-flag redraw. No AI auto-play here:
	# the old setForcedAIAutoPlay(iHuman, 3, True) put the dev's own civ on forced AI control for 3 turns
	# and was never cleared (its reset was commented out, and even that used the wrong call), so pressing
	# this cosmetic hotkey cost 3 turns of control. changeHuman only calls changeHumanPlayer, which
	# doesn't need auto-play.
	RevUtils.changeHuman(iSwitchTo, iHuman)
	RevUtils.changeHuman(iHuman, iSwitchTo)

# Chooser window for switching human player
def changeHumanPopup(bDied=False):
	popup = CyPopup(RevDefs.changeHumanPopup, EventContextTypes.EVENTCONTEXT_ALL, True)
	popup.setHeaderString('Pick a new civ', 1<<2)
	if bDied:
		popup.setBodyString('Your civ has been eliminated. Would you like to continue as another leader?', 1<<0)
	else:
		popup.setBodyString('Which civ would you like to lead?', 1<<0)
	popup.addSeparator()

	popup.createPythonPullDown('Take control of this civ ...', 1)
	for iPlayerX in range(GC.getMAX_PC_PLAYERS()):
		CyPlayerX = GC.getPlayer(iPlayerX)
		if CyPlayerX.isAlive():
			popup.addPullDownString(CyPlayerX.getName() + " - " + CyPlayerX.getCivilizationShortDescription(0), iPlayerX, 1)

	popup.setSelectedPulldownID(GC.getActivePlayer().getID(), 1)
	popup.addSeparator()
	popup.addButton('Cancel')
	popup.launch(True, PopupStates.POPUPSTATE_IMMEDIATE)

# Handles changeHuman popup
def changeHumanHandler(playerID, netUserData, popupReturn):

	if not popupReturn.getButtonClicked():  # if you pressed cancel
		return

	newHumanIdx = popupReturn.getSelectedPullDownValue( 1 )
	newPlayer = GC.getPlayer(newHumanIdx)
	oldHumanIdx = playerID
	oldPlayer = GC.getPlayer(oldHumanIdx)

	if newHumanIdx == oldHumanIdx:
		print "	CP: You have selected the same civ, no change"
		CyInterface().addImmediateMessage("You retain control of the %s"%(oldPlayer.getCivilizationDescription(0)),"")
		return

	print "	CP: You have selected player %d, the %s" %(newHumanIdx, newPlayer.getCivilizationDescription(0))

	RevUtils.changeHuman(newHumanIdx, oldHumanIdx)
	print "	CP: Active player is now %d" % GAME.getActivePlayer()
	CyInterface().addImmediateMessage("You now control the %s"%(newPlayer.getCivilizationDescription(0)),"")
