#include "CvGameCoreDLL.h"
#include "CyMessageControl.h"

//
// published python interface for CyMessageControl
//

void CyMessageControlInterface()
{
	python::class_<CyMessageControl>("CyMessageControl")
		.def("sendPushOrder", &CyMessageControl::sendPushOrder, "void (int iCityID, int eOrder, int iData, bool bAlt, bool bShift, bool bCtrl)")
		.def("sendPopOrder", &CyMessageControl::sendPopOrder, "void (int iCityID, int iNum) - removes the order at queue position iNum (Empire Production, MP-safe)")
		.def("sendDoTask", &CyMessageControl::sendDoTask, "void (int iCity, int eTask, int iData1, int iData2, bool bOption, bool bAlt, bool bShift, bool bCtrl)")
		.def("sendUpdateCivics", &CyMessageControl::sendUpdateCivics, "void (list iCivics)")
		.def("sendResearch", &CyMessageControl::sendResearch, "void (int eTech, bool bShift)")
		.def("sendPlayerOption", &CyMessageControl::sendPlayerOption, "void (int /*PlayerOptionTypes*/ eOption, bool bValue)")
		.def("sendEspionageSpendingWeightChange", &CyMessageControl::sendEspionageSpendingWeightChange, "void (int /*TeamTypes*/ eTargetTeam, int iChange)")
		.def("sendAdvancedStartAction", &CyMessageControl::sendAdvancedStartAction, "void (int /*AdvancedStartActionTypes*/ eAction, int /*PlayerTypes*/ ePlayer, int iX, int iY, int iData, bool bAdd)")
		// Job Queue mod
		.def("sendJobAdd", &CyMessageControl::sendJobAdd, "void (int iX, int iY, BuildTypes eBuild, int iPriority) - queue a job for the active player (MP-safe)")
		.def("sendJobRemove", &CyMessageControl::sendJobRemove, "void (int iX, int iY, int iSlot) - iSlot 3 = all slots (MP-safe)")
		.def("sendJobClear", &CyMessageControl::sendJobClear, "void () - remove all jobs of the active player (MP-safe)")
		.def("sendJobAutomate", &CyMessageControl::sendJobAutomate, "void (int iUnitID) - put the unit's group on Work the Job Queue (MP-safe)")
		.def("sendJobDispatchIdle", &CyMessageControl::sendJobDispatchIdle, "void () - every idle job queue worker of the active player asks for a job now (MP-safe)")
		.def("sendJobSetting", &CyMessageControl::sendJobSetting, "void (int iSetting, int iValue) - per-player job queue setting, 0 = workers per job 1-8 (MP-safe)")
		.def("sendJobFill", &CyMessageControl::sendJobFill, "void (int iMode, int iX, int iY, BuildTypes eBuild, int iPriority) - flood fill: 0 connected, 1 within borders, 2 full, 3 city radius (+ radius << 4, 0 = current) (MP-safe)")
		.def("sendModNetMessage", &CyMessageControl::sendModNetMessage, "void (int iData1, int iData2, int iData3, int iData4, int iData5) - This is a NetMessage designed specifically for modders to use to make their mods Multiplayer friendly, eliminating Out-of-Sync errors. Check out 'onModNetMessage()' in CvEventManager for the callback")
		.def("sendEmpireSplit", &CyMessageControl::sendEmpireSplit, "void (int /*PlayerTypes*/ ePlayer, int iAreaId)")
		.def("GetFirstBadConnection", &CyMessageControl::GetFirstBadConnection, "int ()")
		.def("GetConnState", &CyMessageControl::GetConnState, "int (int iPlayer)")
	;
}