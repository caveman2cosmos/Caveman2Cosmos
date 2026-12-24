# Empire Production mod - BUG options tab "Empire Production" (registered in Assets/Config/init.xml).
# The options live in "Empire Production.ini"; labels and tooltips are TXT_KEY_BUG_OPT_EMPIREPRODUCTION__* game texts.
#
# Layout as the Job Queue's tab: the feature toggle across the top, then the other options, greyed out while the
# feature is off (refreshEnabled follows a switch live). Unlike the Job Queue the toggle is a local setting, not a
# game option: the screen only sends the game's own queue orders, so it can be switched any time, also in multiplayer.
# BUG puts an option's tooltip on its control only; this tab adds it to the label too, so hovering the text works.
#
# Python 2.4: no conditional expressions, no any()/all(), no "with".

import BugOptionsTab
import EmpireProduction

g_controls = []		# controls the feature toggle greys out, from the last create()


def refreshEnabled():
	"Greys out or enables the tab's controls after a switch of the feature (if the options screen is open)."
	try:
		import BugOptionsScreen
		tabControl = BugOptionsScreen.g_screen.pTabControl
	except:
		return
	if tabControl is None:
		return
	bEnabled = EmpireProduction.isOn()
	for control in g_controls:
		tabControl.setEnabled(control, bEnabled)


class EmpireProductionOptionsTab(BugOptionsTab.BugOptionsTab):
	"Empire Production Options Screen Tab"

	def __init__(self, screen):
		BugOptionsTab.BugOptionsTab.__init__(self, "EmpireProduction", "Empire Production")

	def create(self, screen):
		global g_controls
		g_controls = []
		self.screen = screen
		tab = self.createTab(screen)
		panel = self.createMainPanel(screen)
		column = self.addOneColumnLayout(screen, panel)

		# The feature toggle
		self.addCheckbox(screen, column, "EmpireProduction__Enabled")
		self.addLabel(screen, column, "EmpireProductionEnabledNote",
			"One screen for the production of every city (Ctrl+P, or the button beside the build lists). "
			"A local setting: it changes no game rules and is not saved with the game.")
		self.addSpacer(screen, column, "EmpireProductionTopSpace")

		left, right = self.addTwoColumnLayout(screen, column, "EmpireProductionColumns", True)

		self.addLabel(screen, left, "EmpireProductionTurnStart", "Turn start:")
		self._add(self.addCheckbox(screen, left, "EmpireProduction__TurnMessage"), "EmpireProduction__TurnMessage")
		self.addLabel(screen, left, "EmpireProductionScreenOptions", "Screen:")
		self._add(self.addCheckbox(screen, left, "EmpireProduction__PropertyPreview"), "EmpireProduction__PropertyPreview")
		self.addLabel(screen, left, "EmpireProductionConfirm", "Second click needed:")
		for szName in ("EmpireProduction__ConfirmOrders", "EmpireProduction__ConfirmCities"):
			self._add(self.addIntDropdown(screen, left, left, szName), szName)

		self.addLabel(screen, right, "EmpireProductionDebug", "Debugging:")
		self._add(self.addCheckbox(screen, right, "EmpireProduction__DetailedLog"), "EmpireProduction__DetailedLog")

		refreshEnabled()

	def _add(self, control, name=None):
		"Registers a control for greying out; with a name, its label gets the option's tooltip too."
		if control is None:
			return
		g_controls.append(control)
		if name is not None:
			option = self.getOption(name)
			if option is not None and option.getTooltip():
				self.screen.setToolTip(name + "Label", option.getTooltip())
