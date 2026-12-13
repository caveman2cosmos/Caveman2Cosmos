# Job Queue mod - BUG options tab "Job Queue" (registered in Assets/Config/Job Queue.xml).
# The options live in "Job Queue.ini"; labels and tooltips are TXT_KEY_BUG_OPT_JOBQUEUE__* game texts.

import BugOptionsTab


class JobQueueOptionsTab(BugOptionsTab.BugOptionsTab):
	"Job Queue Options Screen Tab"

	def __init__(self, screen):
		BugOptionsTab.BugOptionsTab.__init__(self, "JobQueue", "Job Queue")

	def create(self, screen):
		tab = self.createTab(screen)
		panel = self.createMainPanel(screen)
		column = self.addOneColumnLayout(screen, panel)
		left, right = self.addTwoColumnLayout(screen, column, "JobQueueColumns", True)

		self.addLabel(screen, left, "JobQueueOverlay", "Map overlay:")
		self.addCheckbox(screen, left, "JobQueue__OverlayVisible")
		L, R = self.addTwoColumnLayout(screen, left, "JobQueueBrightness")
		self.addSlider(screen, L, R, "JobQueue__OverlayBrightness", False, False, False, "up", 10, 100)

		self.addLabel(screen, right, "JobQueuePainter", "Painter (Ctrl+J):")
		self.addIntDropdown(screen, right, right, "JobQueue__DefaultPriority")
		self.addIntDropdown(screen, right, right, "JobQueue__FillConfirm")
		self.addTextDropdown(screen, right, right, "JobQueue__NoUnitBuilds")

		self.addLabel(screen, left, "JobQueueWorkers", "Workers (saved with the game):")
		self.addIntDropdown(screen, left, left, "JobQueue__WorkersPerJob")
		self.addTextDropdown(screen, left, left, "JobQueue__DispatchMode")
		self.addTextDropdown(screen, left, left, "JobQueue__HelperTarget")
		self.addTextDropdown(screen, left, left, "JobQueue__HelperMaxTurns")
		self.addTextDropdown(screen, left, left, "JobQueue__PullHelpers")
		self.addTextDropdown(screen, left, left, "JobQueue__PullLastWorker")
		self.addTextDropdown(screen, left, left, "JobQueue__OverflowWorkers")
		self.addLabel(screen, left, "JobQueueTieBreaks", "Same priority - who goes first (saved with the game):")
		for i in range(1, 9):
			self.addTextDropdown(screen, left, left, "JobQueue__TieBreak%d" % i)
		self.addLabel(screen, left, "JobQueueDebug", "Debugging:")
		self.addCheckbox(screen, left, "JobQueue__DetailedLog")
		self.addCheckbox(screen, left, "JobQueue__DebugTab")
