# Job Queue mod - BUG options tab "Job Queue" (registered in Assets/Config/init.xml).
# The options live in "Job Queue.ini"; labels and tooltips are TXT_KEY_BUG_OPT_JOBQUEUE__* game texts.
#
# Layout: the feature toggle across the top (a mirror of the game option GAMEOPTION_JOB_QUEUE), then three columns:
# the dispatcher settings, the tie-breakers (both saved with the game) and the display options. While the feature is
# off in a running game every control but the toggle is greyed out (refreshEnabled follows a switch live).
# BUG puts an option's tooltip on its control only; this tab adds it to the label too, so hovering the text works.

import BugOptionsTab
import JobQueueOverlay
from CvPythonExtensions import CyGlobalContext

WORKER_OPTIONS = ("WorkersPerJob", "DispatchMode", "HelperTarget", "HelperMaxTurns", "PullHelpers", "PullLastWorker",
	"OverflowWorkers")
INT_DROPDOWNS = ("WorkersPerJob", "DefaultPriority", "FillConfirm")

g_controls = []		# controls the feature toggle greys out, from the last create()


def _controlsEnabled():
	# In the main menu the settings are for the next game, so they stay editable there.
	return not CyGlobalContext().getGame().isFinalInitialized() or JobQueueOverlay.isFeatureOn()

def refreshEnabled():
	"Greys out or enables the tab's controls after a switch of the feature (if the options screen is open)."
	import BugOptionsScreen
	tabControl = BugOptionsScreen.g_screen.pTabControl
	if tabControl is None:
		return
	bEnabled = _controlsEnabled()
	for control in g_controls:
		tabControl.setEnabled(control, bEnabled)


class JobQueueOptionsTab(BugOptionsTab.BugOptionsTab):
	"Job Queue Options Screen Tab"

	def __init__(self, screen):
		BugOptionsTab.BugOptionsTab.__init__(self, "JobQueue", "Job Queue")

	def create(self, screen):
		global g_controls
		g_controls = []
		self.screen = screen	# the options window's tab control, for the label tooltips
		tab = self.createTab(screen)
		panel = self.createMainPanel(screen)
		column = self.addOneColumnLayout(screen, panel)

		# The feature toggle
		JobQueueOverlay.syncFeatureOption()
		screen.setEnabled(self.addCheckbox(screen, column, "JobQueue__Enabled"), JobQueueOverlay.canChangeFeature())
		game = CyGlobalContext().getGame()
		if not game.isFinalInitialized():
			szNote = "Saved with the game: choose it in the game setup options. A running single-player game can switch it here."
		elif game.isGameMultiPlayer():
			szNote = "Saved with the game; in multiplayer it is fixed at game setup."
		else:
			szNote = "Saved with the game. Off keeps the painted jobs for a later switch-on."
		self.addLabel(screen, column, "JobQueueEnabledNote", szNote)
		self.addSpacer(screen, column, "JobQueueTopSpace")

		workers, ties, display = self.addThreeColumnLayout(screen, column, "JobQueueColumns", True)

		self.addLabel(screen, workers, "JobQueueWorkers", "Workers (saved with the game):")
		for szName in WORKER_OPTIONS:
			self._addDropdown(screen, workers, szName)

		self.addLabel(screen, ties, "JobQueueTieBreaks", "Same priority - who goes first (saved with the game):")
		for i in range(1, 9):
			self._addDropdown(screen, ties, "TieBreak%d" % i)

		self.addLabel(screen, display, "JobQueueOverlay", "Map overlay (Ctrl+Shift+J):")
		self._add(self.addCheckbox(screen, display, "JobQueue__OverlayVisible"))
		L, R = self.addTwoColumnLayout(screen, display, "JobQueueBrightness")
		self._add(self.addSlider(screen, L, R, "JobQueue__OverlayBrightness", False, False, False, "up", 10, 100), "JobQueue__OverlayBrightness")
		self.addLabel(screen, display, "JobQueuePainter", "Painter (Ctrl+J):")
		for szName in ("DefaultPriority", "FillConfirm", "NoUnitBuilds"):
			self._addDropdown(screen, display, szName)
		self.addLabel(screen, display, "JobQueueDebug", "Debugging:")
		self._add(self.addCheckbox(screen, display, "JobQueue__DetailedLog"))
		self._add(self.addCheckbox(screen, display, "JobQueue__DebugTab"))

		refreshEnabled()

	def _addDropdown(self, screen, panel, szName):
		name = "JobQueue__" + szName
		if szName in INT_DROPDOWNS:
			control = self.addIntDropdown(screen, panel, panel, name)
		else:
			control = self.addTextDropdown(screen, panel, panel, name)
		self._add(control, name)

	def _add(self, control, name=None):
		"Registers a control for greying out; with a name, its label gets the option's tooltip too."
		if control is None:
			return
		g_controls.append(control)
		if name is not None:
			option = self.getOption(name)
			if option is not None and option.getTooltip():
				self.screen.setToolTip(name + "Label", option.getTooltip())
