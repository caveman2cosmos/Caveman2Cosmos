#pragma once

#ifndef _CYMESSAGECONTROL_H
#define _CYMESSAGECONTROL_H

class CyMessageControl
{
public:
	void sendPushOrder(int iCityID, int eOrder, int iData, bool bAlt, bool bShift, bool bCtrl);
	void sendPopOrder(int iCityID, int iNum); // Empire Production: removes the city's order at that queue position (MP-safe)
	void sendDoTask(int iCity, int eTask, int iData1, int iData2, bool bOption, bool bAlt, bool bShift, bool bCtrl);
	void sendUpdateCivics(const python::list& lCivics);
	void sendResearch(int eTech, bool bShift);
	void sendPlayerOption(int /*PlayerOptionTypes*/ eOption, bool bValue);
	void sendEspionageSpendingWeightChange(int /*TeamTypes*/ eTargetTeam, int iChange);
	void sendAdvancedStartAction(int /*AdvancedStartActionTypes*/ eAction, int /*PlayerTypes*/ ePlayer, int iX, int iY, int iData, bool bAdd);
	void sendModNetMessage(int iData1, int iData2, int iData3, int iData4, int iData5);
	void sendEmpireSplit(int /*PlayerTypes*/ ePlayer, int iAreaId);

	// Job Queue mod: multiplayer-safe job queue changes for the active player (see CvJobQueue::sendAdd etc.)
	void sendJobAdd(int iX, int iY, int /*BuildTypes*/ eBuild, int iPriority);
	void sendJobRemove(int iX, int iY, int iSlot); // iSlot 3 = all slots
	void sendJobClear();
	void sendJobFill(int iMode, int iX, int iY, int /*BuildTypes*/ eBuild, int iPriority); // mode 0 connected, 1 borders, 2 full
	void sendJobSetting(int iSetting, int iValue);
	void sendJobAutomate(int iUnitID);
	void sendJobDispatchIdle(); // Every idle queue worker of the active player asks for a job now (MP-safe) // The unit's group -> Work the Job Queue (MP-safe) // Per-player game setting, 0 = workers per job (1-8)

	//	Helper function to determine the first bad connection...
	int GetFirstBadConnection() const;
	int GetConnState(int iPlayer) const;
};

#endif // _CYMESSAGECONTROL_H
