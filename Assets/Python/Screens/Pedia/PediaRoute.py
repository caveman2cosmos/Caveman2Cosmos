# Pedia overhaul by Toffer for Caveman2Cosmos.

from CvPythonExtensions import *

class PediaRoute:

	def __init__(self, parent, H_BOT_ROW):
		self.main = parent

		self.H_PEDIA_PAGE = H_PEDIA_PAGE = parent.H_PEDIA_PAGE
		self.W_PEDIA_PAGE = parent.W_PEDIA_PAGE

		self.Y_ROW_1 = parent.Y_PEDIA_PAGE

		self.H_TOP_ROW = H_TOP_ROW = (H_PEDIA_PAGE - H_BOT_ROW * 3) / 4
		self.H_BOT_ROW = H_BOT_ROW

		self.X_COL_1 = parent.X_PEDIA_PAGE

		self.S_ICON = H_TOP_ROW - 10


	def interfaceScreen(self, iTheRoute):
		GC = CyGlobalContext()
		TRNSLTR = CyTranslator()
		CvTheRouteInfo = GC.getRouteInfo(iTheRoute)
		aName = self.main.getNextWidgetName

		eWidGen			= WidgetTypes.WIDGET_GENERAL
		eWidJuToTech	= WidgetTypes.WIDGET_PEDIA_JUMP_TO_TECH
		eWidJuToBonus	= WidgetTypes.WIDGET_PEDIA_JUMP_TO_BONUS
		eWidJuToImprove	= WidgetTypes.WIDGET_PEDIA_JUMP_TO_IMPROVEMENT
		ePnlBlue50		= PanelStyles.PANEL_STYLE_BLUE50
		ePnlEmpty		= PanelStyles.PANEL_STYLE_EMPTY
		enumGBS			= self.main.enumGBS

		szfontEdge, szfont4b, szfont4, szfont3b, szfont3, szfont2b, szfont2 = self.main.aFontList

		H_ROW_1 = self.H_TOP_ROW
		H_ROW_2 = self.H_BOT_ROW
		S_ICON = self.S_ICON
		X_COL_1 = self.X_COL_1
		Y_ROW_1 = self.Y_ROW_1
		Y_ROW_3 = Y_ROW_2 = Y_ROW_1 + H_ROW_1
		H_ROW_3 = self.H_PEDIA_PAGE - H_ROW_1
		W_PEDIA_PAGE = self.W_PEDIA_PAGE

		screen = self.main.screen()

		# Main Panel
		szTxt1 = szfontEdge + CvTheRouteInfo.getDescription()
		screen.setText(aName(), "", szTxt1, 1<<0, X_COL_1, 0, 0, FontTypes.TITLE_FONT, eWidGen, 1, 1)
		Pnl = aName()
		screen.addPanel(Pnl, "", "", False, False, X_COL_1 - 3, Y_ROW_1 + 2, H_ROW_1 + 2, H_ROW_1 + 2, PanelStyles.PANEL_STYLE_MAIN)
		Img = "ToolTip|ROUTE%d" % iTheRoute
		screen.setImageButtonAt(Img, Pnl, CvTheRouteInfo.getButton(), 4, 6, S_ICON, S_ICON, eWidGen, 1, 1)

		x = X_COL_1 + H_ROW_1 + 4
		w = W_PEDIA_PAGE - H_ROW_1 - 4
		W_STATS = w / 2 - 4
		X_REQUIRES = x + W_STATS + 8
		W_REQUIRES = w - W_STATS - 8

		# Stats: this route's own yield changes.
		szYield = u""
		for k in range(YieldTypes.NUM_YIELD_TYPES):
			iYieldChange = CvTheRouteInfo.getYieldChange(k)
			if iYieldChange:
				if iYieldChange > 0:
					szYield += u" <color=0,230,0,255>+"
				else:
					szYield += u" <color=255,0,0,255>"
				szYield += u"%d%c</color>" % (iYieldChange, GC.getYieldInfo(k).getChar())
		if not szYield:
			szYield = TRNSLTR.getText("TXT_KEY_PEDIA_NO_PLOT_YIELD_CHANGE", ())
		screen.addPanel(aName(), "", "", True, True, x, Y_ROW_1, W_STATS, H_ROW_1, ePnlBlue50)
		screen.addMultilineText(aName(), szfont3 + szYield, x + 4, Y_ROW_1 + 8, W_STATS - 8, H_ROW_1 - 16, eWidGen, 1, 1, 1<<0)

		# Requires: tech & bonus prereqs, derived from the builds that create this route.
		aTechList = []
		for iBuild in range(GC.getNumBuildInfos()):
			CvBuildInfo = GC.getBuildInfo(iBuild)
			if CvBuildInfo.getRoute() == iTheRoute:
				iTech = CvBuildInfo.getTechPrereq()
				if iTech != -1 and iTech not in aTechList:
					aTechList.append(iTech)

		iPrereqBonus = CvTheRouteInfo.getPrereqBonus()
		aOrBonusList = CvTheRouteInfo.getPrereqOrBonuses()
		if aTechList or iPrereqBonus != -1 or aOrBonusList:
			Pnl = aName()
			screen.addPanel(Pnl, TRNSLTR.getText("TXT_KEY_PEDIA_REQUIRES", ()), "", True, True, X_REQUIRES, Y_ROW_1, W_REQUIRES, H_ROW_1, ePnlBlue50)
			for iTech in aTechList:
				screen.attachImageButton(Pnl, "", GC.getTechInfo(iTech).getButton(), enumGBS, eWidJuToTech, iTech, 2, False)
			if iPrereqBonus != -1 or aOrBonusList:
				if aTechList:
					screen.attachLabel(Pnl, "", "   ")
				bFirst = True
				if iPrereqBonus != -1:
					screen.attachImageButton(Pnl, "", GC.getBonusInfo(iPrereqBonus).getButton(), enumGBS, eWidJuToBonus, iPrereqBonus, 2, False)
					bFirst = False
				for iBonus in aOrBonusList:
					if not bFirst:
						screen.attachLabel(Pnl, "", "<font=4b>||")
					bFirst = False
					screen.attachImageButton(Pnl, "", GC.getBonusInfo(iBonus).getButton(), enumGBS, eWidJuToBonus, iBonus, 2, False)

		# Improvement yield changes granted by having this route on the plot.
		aImpList = []
		for iImprove in range(GC.getNumImprovementInfos()):
			szImpYield = u""
			for k in range(YieldTypes.NUM_YIELD_TYPES):
				iYieldChange = GC.getImprovementInfo(iImprove).getRouteYieldChanges(iTheRoute, k)
				if iYieldChange:
					if iYieldChange > 0:
						szImpYield += u" <color=0,230,0,255>+"
					else:
						szImpYield += u" <color=255,0,0,255>"
					szImpYield += u"%d%c</color>" % (iYieldChange, GC.getYieldInfo(k).getChar())
			if szImpYield:
				aImpList.append((iImprove, szImpYield))

		if aImpList:
			panelName = aName()
			screen.addPanel(panelName, TRNSLTR.getText("TXT_KEY_PEDIA_ROUTE_IMPROVEMENT_YIELD_CHANGE", ()), "", False, True, X_COL_1, Y_ROW_2, W_PEDIA_PAGE, H_ROW_2, ePnlBlue50)
			for iImprove, szImpYield in aImpList:
				childPanelName = aName()
				screen.attachPanel(panelName, childPanelName, "", "", True, True, ePnlEmpty)
				screen.attachImageButton(childPanelName, "", GC.getImprovementInfo(iImprove).getButton(), enumGBS, eWidJuToImprove, iImprove, 2, False)
				screen.attachLabel(childPanelName, "", szfont3b + " " + szImpYield)
				screen.attachLabel(panelName, "", "   ")
			Y_ROW_3 += H_ROW_2
			H_ROW_3 -= H_ROW_2

		# Special abilities & History
		szTxt1 = CyGameTextMgr().getRouteHelp(iTheRoute, True)
		szTxt2 = TRNSLTR.getText("TXT_KEY_CONCEPT_MOVEMENT_PEDIA", ())
		if szTxt1 or szTxt2:
			if szTxt1 and szTxt2:
				W_ROW_3 = W_PEDIA_PAGE/2 - 4
				X_COL_3 = X_COL_1 + W_ROW_3 + 8
			else:
				W_ROW_3 = W_PEDIA_PAGE
				X_COL_3 = X_COL_1
			if szTxt1:
				screen.addPanel(aName(), TRNSLTR.getText("TXT_KEY_PEDIA_SPECIAL_ABILITIES", ()), "", True, False, X_COL_1, Y_ROW_3, W_ROW_3, H_ROW_3, ePnlBlue50)
				screen.addMultilineText(aName(), szfont3 + szTxt1, X_COL_1 + 4, Y_ROW_3 + 30, W_ROW_3 - 8, H_ROW_3 - 38, eWidGen, 1, 1, 1<<0)
			if szTxt2:
				screen.addPanel(aName(), TRNSLTR.getText("TXT_KEY_PEDIA_CATEGORY_CONCEPT", ()), "", True, True, X_COL_3, Y_ROW_3, W_ROW_3, H_ROW_3, ePnlBlue50)
				screen.addMultilineText(aName(), szfont2 + szTxt2, X_COL_3 + 4, Y_ROW_3 + 30, W_ROW_3 - 8, H_ROW_3 - 38, eWidGen, 1, 1, 1<<0)
