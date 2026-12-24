#include "CvGameCoreDLL.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvJobQueue.h"
#include "CvMessageControl.h"
#include "CyMessageControl.h"

void CyMessageControl::sendPushOrder(int iCityID, int eOrder, int iData, bool bAlt, bool bShift, bool bCtrl)
{
	CvMessageControl::getInstance().sendPushOrder(iCityID, (OrderTypes) eOrder, iData, bAlt, bShift, bCtrl);
}

void CyMessageControl::sendPopOrder(int iCityID, int iNum)
{
	CvMessageControl::getInstance().sendPopOrder(iCityID, iNum);
}

void CyMessageControl::sendDoTask(int iCity, int eTask, int iData1, int iData2, bool bOption, bool bAlt, bool bShift, bool bCtrl)
{
	CvMessageControl::getInstance().sendDoTask(iCity, (TaskTypes) eTask, iData1, iData2, bOption, bAlt, bShift, bCtrl);
}

void CyMessageControl::sendUpdateCivics(const python::list& lCivics)
{
	std::vector<CivicTypes> v;
	python::container_utils::extend_container(v, lCivics);
	CvMessageControl::getInstance().sendUpdateCivics(v);
}

void CyMessageControl::sendEmpireSplit(int /*PlayerTypes*/ ePlayer, int iAreaId)
{
	CvMessageControl::getInstance().sendEmpireSplit((PlayerTypes) ePlayer, iAreaId);
}

void CyMessageControl::sendResearch(int eTech, bool bShift)
{
	CvMessageControl::getInstance().sendResearch((TechTypes)eTech, -1, bShift);
}

void CyMessageControl::sendPlayerOption(int /*PlayerOptionTypes*/ eOption, bool bValue)
{
	gDLL->sendPlayerOption((PlayerOptionTypes) eOption, bValue);
}

void CyMessageControl::sendEspionageSpendingWeightChange(int /*TeamTypes*/ eTargetTeam, int iChange)
{
	CvMessageControl::getInstance().sendEspionageSpendingWeightChange((TeamTypes) eTargetTeam, iChange);
}

void CyMessageControl::sendAdvancedStartAction(int /*AdvancedStartActionTypes*/ eAction, int /*PlayerTypes*/ ePlayer, int iX, int iY, int iData, bool bAdd)
{
	CvMessageControl::getInstance().sendAdvancedStartAction((AdvancedStartActionTypes) eAction, (PlayerTypes) ePlayer, iX, iY, iData, bAdd);
}

void CyMessageControl::sendModNetMessage(int iData1, int iData2, int iData3, int iData4, int iData5)
{
	CvMessageControl::getInstance().sendModNetMessage(iData1, iData2, iData3, iData4, iData5);
}

// Job Queue mod
void CyMessageControl::sendJobAdd(int iX, int iY, int eBuild, int iPriority)
{
	CvJobQueue::sendAdd(GC.getGame().getActivePlayer(), iX, iY, (BuildTypes)eBuild, (JobPriorityTypes)iPriority);
}

void CyMessageControl::sendJobRemove(int iX, int iY, int iSlot)
{
	CvJobQueue::sendRemove(GC.getGame().getActivePlayer(), iX, iY, (JobSlotTypes)iSlot);
}

void CyMessageControl::sendJobClear()
{
	CvJobQueue::sendClear(GC.getGame().getActivePlayer());
}

void CyMessageControl::sendJobFill(int iMode, int iX, int iY, int eBuild, int iPriority)
{
	CvJobQueue::sendFill(GC.getGame().getActivePlayer(), (JobFillModes)(iMode & 0xF), iX, iY, (BuildTypes)eBuild, (JobPriorityTypes)iPriority, iMode >> 4);
}

void CyMessageControl::sendJobAutomate(int iUnitID)
{
	CvJobQueue::sendAutomate(GC.getGame().getActivePlayer(), iUnitID);
}

void CyMessageControl::sendJobDispatchIdle()
{
	CvJobQueue::sendDispatchIdle(GC.getGame().getActivePlayer());
}

void CyMessageControl::sendJobSetting(int iSetting, int iValue)
{
	CvJobQueue::sendSetting(GC.getGame().getActivePlayer(), (JobSettingTypes)iSetting, iValue);
}

//
// return true if succeeded
//
int CyMessageControl::GetFirstBadConnection() const
{
	return gDLL->getFirstBadConnection();
}

int CyMessageControl::GetConnState(int iPlayer) const
{
	return gDLL->getConnState((PlayerTypes)iPlayer);
}
