#include "CvGameCoreDLL.h"
#include "CvGameAI.h"
#include "CvCity.h"
#include "CvGlobals.h"
#include "CvInfos.h"
#include "CvJobQueue.h"
#include "CvMap.h"
#include "CvPlayerAI.h"
#include "CvPlot.h"
#include "CvSelectionGroup.h"
#include "CvUnitAI.h"

// ----------------------------------------------------------------------------------------------------------------
// Job Queue mod: behaviour of a worker automated with AUTOMATE_JOBQUEUE.
//
// The unit works off its owner's job queue (CvJobQueue) and does nothing else. Which job it takes is decided by the
// dispatcher (CvJobQueue::getAssignment / dispatch): one run per turn or queue change assigns all free workers
// at once - priority first, then path turns, with helpers on a job up to the "workers per job" setting.
//   - builds that consume the unit (isKill) are taken like any other job - the player queued them on purpose;
//   - never AI_construct / AI_heritage / scrapping (unlike AUTOMATE_BUILD), so special units are safe;
//   - with nothing assigned it skips the turn and asks again next turn.
// One line per worker goes to JobQueue.log; the per-candidate lines only with the detailed log option.
// ----------------------------------------------------------------------------------------------------------------

// A land unit that ended its turn on a water tile (a tunnel) may find no path from there, while a step to a
// neighbour works. Steps onto an enterable neighbour without a visible enemy; true if the move started.
// When the group's last move had a target (CvJobQueue::getMoveTarget), it takes the neighbour nearest to that -
// a land tile, or the tunnel's next water tile if that one is nearer than this tile - so it gets through instead of
// going back to the land tile it came from (two androids did that three times a turn for 16 turns). Without a
// target: the first land neighbour, as before.
static bool jobQueueStepOntoLand(CvUnit* pUnit, const char* szUnit, const char* szWhy)
{
	if (pUnit->getDomainType() != DOMAIN_LAND || !pUnit->plot()->isWater() || pUnit->movesLeft() <= 0)
	{
		return false;
	}
	int iTargetX = -1;
	int iTargetY = -1;
	const bool bTarget = GET_PLAYER(pUnit->getOwner()).getJobQueue().getMoveTarget(pUnit->getGroupID(), iTargetX, iTargetY);
	const int iFromX = pUnit->getX();
	const int iFromY = pUnit->getY();
	const int iHere = bTarget ? stepDistance(iFromX, iFromY, iTargetX, iTargetY) : 0;
	std::vector<std::pair<int, int> > steps;	// (distance to the target * 2 + 1 for water, direction): nearest first, land first

	for (int iDir = 0; iDir < NUM_DIRECTION_TYPES; iDir++)
	{
		const CvPlot* pStep = plotDirection(iFromX, iFromY, (DirectionTypes)iDir);

		if (pStep == NULL || pStep->isVisibleEnemyUnit(pUnit) || !pUnit->canEnterPlot(pStep))
		{
			continue;
		}
		const int iDistance = bTarget ? stepDistance(pStep->getX(), pStep->getY(), iTargetX, iTargetY) : 0;

		if (pStep->isWater() && (!bTarget || iDistance >= iHere))
		{
			continue;	// water only when it leads on
		}
		steps.push_back(std::make_pair(iDistance * 2 + (pStep->isWater() ? 1 : 0), iDir));
	}
	std::sort(steps.begin(), steps.end());

	for (size_t i = 0; i < steps.size(); i++)
	{
		CvPlot* pStep = plotDirection(iFromX, iFromY, (DirectionTypes)steps[i].second);

		if (pUnit->getGroup()->pushMissionInternal(MISSION_MOVE_TO, pStep->getX(), pStep->getY(), MOVE_NO_ENEMY_TERRITORY, false, false,
			MISSIONAI_JOBQUEUE_PARK, pStep))
		{
			jobQueueLog("%s #%d at (%d,%d): %s on a water tile - stepping onto %s at (%d,%d)%s", szUnit, pUnit->getID(), iFromX, iFromY,
				szWhy, pStep->isWater() ? "the next water tile" : "land", pStep->getX(), pStep->getY(),
				!bTarget ? "" : CvString::format(steps[i].first / 2 < iHere ? ", towards (%d,%d)" : ", not nearer to (%d,%d): no neighbour leads on",
					iTargetX, iTargetY).c_str());
			return true;
		}
	}
	return false;
}

// Adds the time since iMark to one step of AI_jobQueueMove and moves the mark on.
static void jobQueueMovePart(JobPerfTypes eType, __int64& iMark)
{
	const __int64 iNow = CvJobQueuePerf::now();

	CvJobQueuePerf::add(eType, iNow - iMark);
	iMark = iNow;
}

// The same for a block with several ways out.
class JobQueueMovePartScope
{
public:
	JobQueueMovePartScope(JobPerfTypes eType, __int64& iMark) : m_eType(eType), m_iMark(iMark) {}
	~JobQueueMovePartScope() { jobQueueMovePart(m_eType, m_iMark); }
private:
	JobQueueMovePartScope(const JobQueueMovePartScope&);
	JobQueueMovePartScope& operator=(const JobQueueMovePartScope&);
	const JobPerfTypes m_eType;
	__int64& m_iMark;
};

void CvUnitAI::AI_jobQueueMove()
{
	PROFILE_FUNC();
	CvJobQueueTimer kTimer(JOB_PERF_UNIT_MOVE);
	__int64 iMark = CvJobQueuePerf::now();	// The steps below add up to the unitMove total

	CvPlayerAI& kOwner = GET_PLAYER(getOwner());
	CvJobQueue& kQueue = kOwner.getJobQueue();
	const char* szUnit = GC.getUnitInfo(getUnitType()).getType();

	// Same danger rule as AI_workerMove: flee unless defended or already invested in a build here.
	const bool bAbroad = IsAbroad();
	const bool bDanger = bAbroad && kOwner.AI_isPlotThreatened(plot(), 2) || !bAbroad && exposedToDanger(plot(), 80, false);

	if (bDanger && (!canDefend() || GetNumberOfUnitsInGroup() == 1) && getBuildType() == NO_BUILD)
	{
		if (AI_safety() || AI_retreatToCity())
		{
			jobQueueLog("%s #%d at (%d,%d): DANGER - retreating, jobs wait", szUnit, getID(), getX(), getY());
			jobQueueMovePart(JOB_PERF_MV_DANGER, iMark);
			return;
		}
	}
	jobQueueMovePart(JOB_PERF_MV_DANGER, iMark);

	// On a water tile (a tunnel) no path leads anywhere but to a neighbour - step onto land before asking, so
	// no run searches from here; the next call (this turn, if moves are left) asks from the land tile.
	if (kQueue.shouldStepOntoLand(this) && jobQueueStepOntoLand(this, szUnit, "starts"))
	{
		jobQueueMovePart(JOB_PERF_MV_STEP, iMark);
		return;
	}
	jobQueueMovePart(JOB_PERF_MV_STEP, iMark);

	const CvJobAssignment* pAssignment = kQueue.getAssignment(this);

	jobQueueMovePart(JOB_PERF_MV_ORDER, iMark);

	if (pAssignment == NULL)
	{
		const JobQueueMovePartScope kWait(JOB_PERF_MV_WAIT, iMark);

		if (kQueue.isStuckThisTurn(getGroupID()) && jobQueueStepOntoLand(this, szUnit, "stuck"))
		{
			return;
		}
		// Nothing to do: wait in the nearest own city of its reach region; already in one,
		// or none found: wait here. The automation asks again next turn; a job stops the walk (CvJobQueue::wakeAssigned).
		const CvCity* pHereCity = plot()->getPlotCity();
		const bool bInOwnCity = pHereCity != NULL && pHereCity->getOwner() == getOwner();
		// Reserved for a waiting job - wait in the own city nearest to it, even if already in another city
		int iJobX = -1;
		int iJobY = -1;
		const bool bReserved = kQueue.getParkTarget(getGroupID(), iJobX, iJobY);

		if (!bInOwnCity || bReserved)
		{
			CvPlot* pCityPlot = kQueue.findParkingCity(getGroup());
			const int iFromX = getX();	// The move below runs at once - log where it started
			const int iFromY = getY();

			// In a city already: only to one nearer the job (no back and forth between equal ones)
			if (pCityPlot != NULL && bInOwnCity
			&& (atPlot(pCityPlot) || stepDistance(pCityPlot->getX(), pCityPlot->getY(), iJobX, iJobY) >= stepDistance(getX(), getY(), iJobX, iJobY)))
			{
				pCityPlot = NULL;
			}
			if (pCityPlot != NULL)
			{
				kQueue.noteMoveTarget(getGroup(), pCityPlot);
				if (getGroup()->pushMissionInternal(MISSION_MOVE_TO, pCityPlot->getX(), pCityPlot->getY(), MOVE_NO_ENEMY_TERRITORY, false, false,
					MISSIONAI_JOBQUEUE_PARK, pCityPlot))
				{
					jobQueueLog("%s #%d at (%d,%d): nothing assigned, going to wait in the city at (%d,%d)%s%s", szUnit, getID(), iFromX, iFromY,
						pCityPlot->getX(), pCityPlot->getY(), atPlot(pCityPlot) ? ", arrived" : "",
						bReserved ? CvString::format(" (near the waiting job at (%d,%d))", iJobX, iJobY).c_str() : "");
					return;
				}
				kQueue.noteParkFailed(getGroup(), pCityPlot);	// Chosen without a path search
			}
		}
		jobQueueLog("%s #%d at (%d,%d): nothing assigned, waiting (skip turn)", szUnit, getID(), getX(), getY());
		kQueue.noteMoveTarget(getGroup(), NULL);	// Heading nowhere
		getGroup()->pushMission(MISSION_SKIP);
		return;
	}
	// Copy: pushing missions can end in a build that changes the queue and with it the assignment map.
	const CvJobAssignment kJob = *pAssignment;
	CvPlot* pPlot = GC.getMap().plot(kJob.iX, kJob.iY);
	const bool bCanBuild = pPlot != NULL && canBuild(pPlot, kJob.eBuild);

	jobQueueMovePart(JOB_PERF_MV_CHECK, iMark);

	if (!bCanBuild)
	{
		const JobQueueMovePartScope kWait(JOB_PERF_MV_WAIT, iMark);

		jobQueueLog("%s #%d at (%d,%d): assigned (%d,%d) %s, but cannot build it now - skipping turn", szUnit, getID(), getX(), getY(),
			kJob.iX, kJob.iY, jobQueueBuildName(kJob.eBuild));
		getGroup()->pushMission(MISSION_SKIP);
		return;
	}
	const bool bHere = atPlot(pPlot);
	bool bMoving = true;

	kQueue.noteMoveTarget(getGroup(), bHere ? NULL : pPlot);	// Where a stop on a water tile should step on to
	if (!bHere)
	{
		bMoving = getGroup()->pushMissionInternal(MISSION_MOVE_TO, kJob.iX, kJob.iY, MOVE_NO_ENEMY_TERRITORY, false, false, MISSIONAI_BUILD, pPlot);
		jobQueueMovePart(JOB_PERF_MV_MOVE, iMark);
	}
	if (!bMoving)
	{
		const JobQueueMovePartScope kWait(JOB_PERF_MV_WAIT, iMark);

		jobQueueLog("%s #%d at (%d,%d): assigned (%d,%d) %s, but the move mission failed - skipping turn", szUnit, getID(), getX(), getY(),
			kJob.iX, kJob.iY, jobQueueBuildName(kJob.eBuild));
		kQueue.noteMoveFailed(getGroup());	// An unsearched helper target gets searched next time
		if (jobQueueStepOntoLand(this, szUnit, "move failed"))
		{
			return;
		}
		getGroup()->pushMission(MISSION_SKIP);
		return;
	}
	jobQueueLog("%s #%d at (%d,%d): -> (%d,%d) %s p%d%s, %s: %s", szUnit, getID(), getX(), getY(),
		kJob.iX, kJob.iY, jobQueueBuildName(kJob.eBuild), (int)kJob.ePriority, kJob.bHelper ? " (helper)" : "",
		kJob.iTurns < 0 ? "no path search" : CvString::format("%d turn(s) away", kJob.iTurns).c_str(),
		bHere ? "building here" : "moving, then building");
	getGroup()->pushMission(MISSION_BUILD, kJob.eBuild, -1, 0, getGroup()->getLengthMissionQueue() > 0, false, MISSIONAI_BUILD, pPlot);

	// A build that consumes the unit may have deleted it by now: only the queue and the plot from here on.
	const CvJob* pJob = kQueue.getJob(kJob.iX, kJob.iY, CvJobQueue::getSlotForBuild(kJob.eBuild));

	jobQueueMovePart(pJob == NULL || CvJobQueue::isJobDone(*pJob, pPlot) ? JOB_PERF_MV_BUILD_DONE : JOB_PERF_MV_BUILD, iMark);
}
