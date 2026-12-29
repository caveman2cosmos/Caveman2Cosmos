#include "CvGameCoreDLL.h"
#include "CvGameAI.h"
#include "CvGameCoreUtils.h"
#include "CvGlobals.h"
#include "CvBonusInfo.h"
#include "CvBuildingInfo.h"
#include "CvCity.h"
#include "CvInfos.h"
#include "CvImprovementInfo.h"
#include "CvInitCore.h"
#include "CvMap.h"
#include "CvMessageControl.h"
#include "CvPlayerAI.h"
#include "CvPlot.h"
#include "CvSelectionGroup.h"
#include "CvTaggedSaveFormatWrapper.h"
#include "CvTeamAI.h"
#include "CvUnit.h"
#include "CvJobQueue.h"
#include <stdarg.h>
#include <stdio.h>
#include <time.h>

// ----------------------------------------------------------------------------------------------------------------
// Job Queue mod - see CvJobQueue.h
// ----------------------------------------------------------------------------------------------------------------

void jobQueueLog(const char* format, ...)
{
	static std::ofstream* s_pLog = NULL;

	if (!CvJobQueue::isDetailedLog())
	{
		return;	// the BUG option "Log to JobQueue.log" is off (default): no file is created or written
	}
	if (s_pLog == NULL)
	{
		// getModDir() is "...\Mods\<name>\Assets\" - the log goes into the mod folder itself.
		const std::string path = getModDir() + "..\\JobQueue.log";
		// The previous game start's log becomes JobQueue.prev.log, so a short launch does not wipe a long session.
		// A log under 4 KB (a launch without a played turn) is dropped instead, so it cannot push out a real one.
		{
			std::ifstream old(path.c_str(), std::ios::in | std::ios::binary | std::ios::ate);
			const bool bKeep = old.good() && (long)old.tellg() >= 4096;
			old.close();
			if (bKeep)
			{
				const std::string prev = getModDir() + "..\\JobQueue.prev.log";
				::remove(prev.c_str());
				::rename(path.c_str(), prev.c_str());
			}
		}
		s_pLog = new std::ofstream(path.c_str(), std::ios::out | std::ios::trunc);
	}
	if (!s_pLog->good())
	{
		return;
	}
	char buf[2048];
	va_list args;
	va_start(args, format);
	_vsnprintf(buf, sizeof(buf) - 1, format, args);
	va_end(args);
	buf[sizeof(buf) - 1] = '\0';

	*s_pLog << "[T" << GC.getGame().getGameTurn() << "] " << buf << std::endl;
}

const char* jobQueueBuildName(BuildTypes eBuild)
{
	return (eBuild > NO_BUILD && eBuild < GC.getNumBuildInfos()) ? GC.getBuildInfo(eBuild).getType() : "NO_BUILD";
}

JobSlotTypes CvJob::getSlot() const
{
	return CvJobQueue::getSlotForBuild(eBuild);
}

ImprovementTypes CvJobQueue::getBuildImprovement(BuildTypes eBuild)
{
	if (eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return NO_IMPROVEMENT;
	}
	const CvBuildInfo& kBuild = GC.getBuildInfo(eBuild);
	const ImprovementTypes eImprovement = (ImprovementTypes)kBuild.getImprovement();

	// As CvPlot places it - a build that changes the vegetation or the terrain only shows a placeholder while it
	// runs (IMPROVEMENT_TERRAFORM_*, IMPROVEMENT_YOUNG_FOREST: bPlacesTerrain / bPlacesFeature, bGraphicalOnly) and leaves
	// the tile's improvement as it is.
	if (eImprovement == NO_IMPROVEMENT || kBuild.getFeatureChange() != NO_FEATURE || kBuild.getTerrainChange() != NO_TERRAIN
	|| GC.getImprovementInfo(eImprovement).isPlacesFeature() || GC.getImprovementInfo(eImprovement).isPlacesTerrain())
	{
		return NO_IMPROVEMENT;
	}
	return eImprovement;
}

JobSlotTypes CvJobQueue::getSlotForBuild(BuildTypes eBuild)
{
	const CvBuildInfo& kBuild = GC.getBuildInfo(eBuild);

	// Only a build that leaves an improvement competes for the improvement slot (not a terraform or planting).
	if (CvJobQueue::getBuildImprovement(eBuild) != NO_IMPROVEMENT)
	{
		return JOB_SLOT_IMPROVEMENT;
	}
	if (kBuild.getRoute() != NO_ROUTE)
	{
		return JOB_SLOT_ROUTE;
	}
	return JOB_SLOT_OTHER;
}

namespace {
	int s_iJobQueueRevision = 0;
	int s_iJobQueueWorkRevision = 0;	// Bumped by everything but jobs going away
	bool s_bDetailedLog = false;

	// per-turn totals
	__int64 s_iPerfFrequency = 0;
	int s_iPerfTurn = -1;
	__int64 s_aiPerfTicks[NUM_JOB_PERF];
	__int64 s_aiPerfMaxTicks[NUM_JOB_PERF];
	int s_aiPerfCalls[NUM_JOB_PERF];

	const char* const s_aszPerfNames[NUM_JOB_PERF] =
	{
		"unitMove", "dispatch", "path", "prune", "fillPlots", "query", "plotHelp", "pyOverlay", "pyScreen", "regions", "order", "idleWhy", "park", "recommend",
		"danger", "waterStep", "getOrder", "wait", "canBuild", "move", "build", "buildDone",
		"autoUnits", "endMoves"
	};

	// Wall clock of the active human's turn (performance counter ticks, 0 = not seen yet). Local, never saved.
	__int64 s_iClockPressed = 0;	// End Turn pressed
	__int64 s_iClockOff = 0;		// their turn switched off (the moves of units with orders are done)
	__int64 s_iClockOn = 0;			// their turn switched on again (their empire's doTurn is done)
	__int64 s_iClockAutoFirst = 0;	// start of the turn's first AI_unitUpdate that took 20 ms or more
	__int64 s_iClockAutoLast = 0;	// end of its last one

	double perfMs(__int64 iTicks)
	{
		return s_iPerfFrequency > 0 ? (double)iTicks * 1000.0 / (double)s_iPerfFrequency : 0.0;
	}

	// Where one recommend call spends its time. Counted only while collectRecommendations runs (s_bRecPhases),
	// reset per call and written in its log line. The per-tile phases (keep .. other) follow each other; the helper
	// phases (findLoss .. yields) run inside them, so they overlap the tile phases and each other.
	enum RecPhases
	{
		REC_PHASE_SETUP, REC_PHASE_GUARD, REC_PHASE_KEEP, REC_PHASE_IMPROVEMENT, REC_PHASE_PAIRS, REC_PHASE_ROUTE, REC_PHASE_OTHER,
		REC_PHASE_FIND_LOSS, REC_PHASE_COMMIT, REC_PHASE_PICK, REC_PHASE_CAN_START, REC_PHASE_PATH, REC_PHASE_GROWTH, REC_PHASE_YIELDS,
		NUM_REC_PHASES
	};
	const int REC_PHASE_FIRST_HELPER = REC_PHASE_FIND_LOSS;
	const char* const s_aszRecPhaseNames[NUM_REC_PHASES] =
	{
		"setup", "guard", "keep", "improvement", "pairs", "route", "other",
		"findLoss", "commit", "pickOption", "canStartBuild", "terraformPath", "growth", "yields"
	};
	bool s_bRecPhases = false;
	__int64 s_aiRecPhaseTicks[NUM_REC_PHASES];
	int s_aiRecPhaseCalls[NUM_REC_PHASES];
	int s_iRecPathMisses = 0;	// getTerraformPath searches that were not in its cache
	int s_iRecPairFirsts = 0;	// Terrain or vegetation builds pickPair looked at, and the ones that could not start
	int s_iRecPairFirstsSkipped = 0;

	// Adds the time since iMark to ePhase and moves iMark on (for phases that follow each other).
	void recPhaseAdd(int ePhase, __int64& iMark)
	{
		if (!s_bRecPhases)
		{
			return;	// Only with the detailed log
		}
		const __int64 iNow = CvJobQueuePerf::now();
		s_aiRecPhaseTicks[ePhase] += iNow - iMark;
		s_aiRecPhaseCalls[ePhase]++;
		iMark = iNow;
	}

	// Times one call of a helper (a scope).
	class RecPhaseTimer
	{
	public:
		explicit RecPhaseTimer(int ePhase) : m_ePhase(ePhase), m_bOn(s_bRecPhases), m_iStart(m_bOn ? CvJobQueuePerf::now() : 0) {}
		~RecPhaseTimer()
		{
			if (m_bOn)
			{
				s_aiRecPhaseTicks[m_ePhase] += CvJobQueuePerf::now() - m_iStart;
				s_aiRecPhaseCalls[m_ePhase]++;
			}
		}
	private:
		int m_ePhase;
		bool m_bOn;
		__int64 m_iStart;
	};

	// Writes the totals of the finished turn and starts the current one.
	void perfRollTurn()
	{
		const int iTurn = GC.getGame().getGameTurn();
		if (iTurn == s_iPerfTurn)
		{
			return;
		}
		if (s_iPerfTurn >= 0)
		{
			// Three lines - the job queue's own work, the steps of unitMove, and the active human's turn around it
			static const int aiFirst[] = { 0, JOB_PERF_FIRST_MOVE_PART, JOB_PERF_FIRST_CLOCK_PART, NUM_JOB_PERF };
			static const char* const aszLine[] = { "", " unit moves", " turn" };

			for (int iLine = 0; iLine < 3; iLine++)
			{
				CvString szLine;
				for (int i = aiFirst[iLine]; i < aiFirst[iLine + 1]; i++)
				{
					if (s_aiPerfCalls[i] > 0)
					{
						szLine += CvString::format(" %s %dx %.2f ms (max %.2f);", s_aszPerfNames[i], s_aiPerfCalls[i],
							perfMs(s_aiPerfTicks[i]), perfMs(s_aiPerfMaxTicks[i]));
					}
				}
				if (!szLine.empty())
				{
					jobQueueLog("perf T%d%s:%s", s_iPerfTurn, aszLine[iLine], szLine.c_str());
				}
			}
		}
		s_iPerfTurn = iTurn;
		for (int i = 0; i < NUM_JOB_PERF; i++)
		{
			s_aiPerfTicks[i] = 0;
			s_aiPerfMaxTicks[i] = 0;
			s_aiPerfCalls[i] = 0;
		}
	}
}

__int64 CvJobQueuePerf::now()
{
	LARGE_INTEGER li;
	::QueryPerformanceCounter(&li);
	return li.QuadPart;
}

void CvJobQueuePerf::add(JobPerfTypes eType, __int64 iTicks)
{
	if (s_iPerfFrequency == 0)
	{
		LARGE_INTEGER li;
		::QueryPerformanceFrequency(&li);
		s_iPerfFrequency = li.QuadPart;
	}
	perfRollTurn();
	s_aiPerfTicks[eType] += iTicks;
	s_aiPerfCalls[eType]++;
	if (iTicks > s_aiPerfMaxTicks[eType])
	{
		s_aiPerfMaxTicks[eType] = iTicks;
	}
	if (eType == JOB_PERF_AUTO_UNITS && iTicks * 50 >= s_iPerfFrequency)
	{
		// A pass that moved units (20 ms or more) - the span of them is the wait after the turn began
		const __int64 iNow = now();

		if (s_iClockAutoFirst == 0)
		{
			s_iClockAutoFirst = iNow - iTicks;
		}
		s_iClockAutoLast = iNow;
	}
}

namespace {
	// Only the active human's turn is clocked, and only with the detailed log.
	bool clockPlayer(PlayerTypes ePlayer)
	{
		if (!s_bDetailedLog || ePlayer == NO_PLAYER || ePlayer != GC.getGame().getActivePlayer() || !CvJobQueue::isEnabled())
		{
			return false;
		}
		if (s_iPerfFrequency == 0)
		{
			LARGE_INTEGER li;
			::QueryPerformanceFrequency(&li);
			s_iPerfFrequency = li.QuadPart;
		}
		return true;
	}

	CvString clockTime()
	{
		char sz[16] = "";
		const time_t iTime = ::time(NULL);
		const struct tm* pTime = ::localtime(&iTime);

		if (pTime != NULL)
		{
			::strftime(sz, sizeof(sz), "%H:%M:%S", pTime);
		}
		return CvString(sz);
	}

	double clockSeconds(__int64 iFrom, __int64 iTo)
	{
		return perfMs(iTo - iFrom) / 1000.0;
	}
}

void CvJobQueuePerf::noteEndTurnPressed(PlayerTypes ePlayer)
{
	if (!clockPlayer(ePlayer))
	{
		return;
	}
	const __int64 iNow = now();
	CvString szTurn;

	if (s_iClockOn > 0)
	{
		szTurn = CvString::format(" %.1f s after the turn began", clockSeconds(s_iClockOn, iNow));
		if (s_iClockAutoFirst > 0)
		{
			szTurn += CvString::format("; automated units moved from %.1f s to %.1f s after it began",
				clockSeconds(s_iClockOn, s_iClockAutoFirst), clockSeconds(s_iClockOn, s_iClockAutoLast));
		}
	}
	jobQueueLog("turn clock %s: End Turn pressed%s", clockTime().c_str(), szTurn.c_str());
	s_iClockPressed = iNow;
}

void CvJobQueuePerf::noteTurnOff(PlayerTypes ePlayer)
{
	if (!clockPlayer(ePlayer))
	{
		return;
	}
	s_iClockOff = now();
	jobQueueLog("turn clock %s: your turn is over%s", clockTime().c_str(), s_iClockPressed == 0 ? ""
		: CvString::format(" - %.1f s after End Turn (units with orders moved, running builds advanced)", clockSeconds(s_iClockPressed, s_iClockOff)).c_str());
}

void CvJobQueuePerf::noteTurnOn(PlayerTypes ePlayer, __int64 iEntryTicks)
{
	if (!clockPlayer(ePlayer))
	{
		return;
	}
	perfRollTurn();	// the finished turn's totals first

	const __int64 iNow = now();
	CvString szSince;

	if (s_iClockOff > 0)
	{
		if (s_iClockPressed > 0)
		{
			szSince = CvString::format("%.1f s after End Turn: %.1f s your units, ", clockSeconds(s_iClockPressed, iNow),
				clockSeconds(s_iClockPressed, s_iClockOff));
		}
		szSince += CvString::format("%.1f s other players and the game's turn, ", clockSeconds(s_iClockOff, iEntryTicks));
	}
	jobQueueLog("turn clock %s: turn %d began - %s%.1f s your empire's turn", clockTime().c_str(), GC.getGame().getGameTurn(),
		szSince.c_str(), clockSeconds(iEntryTicks, iNow));
	s_iClockOn = iNow;
	s_iClockPressed = 0;
	s_iClockOff = 0;
	s_iClockAutoFirst = 0;
	s_iClockAutoLast = 0;
}

void CvJobQueuePerf::addMicroseconds(int eType, int iMicroseconds)
{
	if (eType < 0 || eType >= NUM_JOB_PERF || iMicroseconds < 0)
	{
		return;
	}
	if (s_iPerfFrequency == 0)
	{
		LARGE_INTEGER li;
		::QueryPerformanceFrequency(&li);
		s_iPerfFrequency = li.QuadPart;
	}
	add((JobPerfTypes)eType, (__int64)iMicroseconds * s_iPerfFrequency / 1000000);
}

namespace {
	// Default order ("Near a city" before the yield gain, so the work spreads over the cities).
	const int s_aiDefaultTieBreaks[NUM_JOB_TIEBREAK_SLOTS] =
	{
		JOB_TIEBREAK_NEW_RESOURCE, JOB_TIEBREAK_CONNECT_RESOURCE, JOB_TIEBREAK_CONNECT_IMPROVEMENT, JOB_TIEBREAK_WORKED,
		JOB_TIEBREAK_CITY_RADIUS, JOB_TIEBREAK_NEAR_CITY, JOB_TIEBREAK_YIELD, JOB_TIEBREAK_AGE
	};
	// Overflow fills a job up to this many times "workers per job" at most; the rest stays idle.
	static const int JOB_OVERFLOW_CAP_FACTOR = 3;
	// The default of the 7-slot saves (before the 8th tie-break slot): such a save gets the new default order.
	static const int JOB_OLD_TIEBREAK_SLOTS = 7;
	const int s_aiOldDefaultTieBreaks[JOB_OLD_TIEBREAK_SLOTS] =
	{
		JOB_TIEBREAK_NEW_RESOURCE, JOB_TIEBREAK_CONNECT_RESOURCE, JOB_TIEBREAK_CONNECT_IMPROVEMENT, JOB_TIEBREAK_WORKED,
		JOB_TIEBREAK_CITY_RADIUS, JOB_TIEBREAK_YIELD, JOB_TIEBREAK_AGE
	};

	void setDefaultSettings(int* aiSettings)
	{
		aiSettings[JOB_SETTING_WORKERS_PER_JOB] = JOB_WORKERS_PER_JOB_DEFAULT;
		for (int i = 0; i < NUM_JOB_TIEBREAK_SLOTS; i++)
		{
			aiSettings[JOB_SETTING_TIEBREAK_1 + i] = s_aiDefaultTieBreaks[i];
		}
		aiSettings[JOB_SETTING_DISPATCH_MODE] = JOB_DISPATCH_BREADTH_FIRST;
		aiSettings[JOB_SETTING_HELPER_TARGET] = JOB_HELPERS_NEAREST;
		aiSettings[JOB_SETTING_HELPER_MAX_TURNS] = 0;
		aiSettings[JOB_SETTING_PULL_HELPERS] = 1;
		aiSettings[JOB_SETTING_PULL_LAST] = 0;
		aiSettings[JOB_SETTING_OVERFLOW] = 0;
	}
}

CvJobQueue::CvJobQueue()
{
	setDefaultSettings(m_aiSettings);
}

void CvJobQueue::setDetailedLog(bool bDetailed)
{
	if (s_bDetailedLog != bDetailed)
	{
		s_bDetailedLog = bDetailed;
		jobQueueLog("detailed decision log %s", bDetailed ? "on" : "off");
	}
}

bool CvJobQueue::isDetailedLog()
{
	return s_bDetailedLog;
}

int CvJobQueue::getRevision()
{
	return s_iJobQueueRevision;
}

int CvJobQueue::getWorkRevision()
{
	return s_iJobQueueWorkRevision;
}

// bRemovalOnly: jobs only went away (done, removed) - the dispatcher may keep the rest of its plan.
void CvJobQueue::bumpRevision(bool bRemovalOnly)
{
	s_iJobQueueRevision++;
	if (!bRemovalOnly)
	{
		s_iJobQueueWorkRevision++;
	}
}

bool CvJobQueue::isEnabled()
{
	return GC.getGame().isOption(GAMEOPTION_JOB_QUEUE);
}

void CvJobQueue::onOptionChanged(bool bEnabled)
{
	for (int iPlayer = 0; iPlayer < MAX_PLAYERS; iPlayer++)
	{
		CvPlayer& kPlayer = GET_PLAYER((PlayerTypes)iPlayer);

		if (!kPlayer.isAlive())
		{
			continue;
		}
		CvJobQueue& kQueue = kPlayer.getJobQueue();

		if (bEnabled)
		{
			// The jobs slept: drop the ones finished meanwhile (current map; other maps prune when visited).
			kQueue.pruneFinished();
			continue;
		}
		// Off: queue workers become ordinary units where they stand; the jobs stay for a later switch-on.
		int iGroups = 0;
		foreach_(CvSelectionGroup* pGroup, kPlayer.groups())
		{
			if (pGroup->getAutomateType() == AUTOMATE_JOBQUEUE || pGroup->getAutomateType() == AUTOMATE_JOBQUEUE_SPLIT)
			{
				pGroup->clearMissionQueue();
				pGroup->setAutomateType(NO_AUTOMATE);
				// Drop the queue's mission AI too (e.g. MISSIONAI_JOBQUEUE_PARK), or the AI's mission counts see it.
				pGroup->AI_setMissionAI(NO_MISSIONAI, NULL, NULL);
				iGroups++;
			}
		}
		kQueue.m_dispatch.clear();
		if (iGroups > 0 || kQueue.getNumJobs() > 0)
		{
			jobQueueLog("game option off: player %d, %d worker group(s) released, %d job(s) kept", iPlayer, iGroups, kQueue.getNumJobs());
		}
	}
	bumpRevision();
}

void CvJobQueue::clear()
{
	if (!m_jobs.empty())
	{
		jobQueueLog("clear: %d job(s) removed", (int)m_jobs.size());
	}
	m_jobs.clear();
	bumpRevision();
}

void CvJobQueue::reset()
{
	m_jobs.clear();
	setDefaultSettings(m_aiSettings);
	m_dispatch.clear();
	bumpRevision();
}

int CvJobQueue::getSetting(JobSettingTypes eSetting) const
{
	FASSERT_BOUNDS(0, NUM_JOB_SETTINGS, eSetting);
	return m_aiSettings[eSetting];
}

bool CvJobQueue::setSetting(JobSettingTypes eSetting, int iValue)
{
	if (eSetting < 0 || eSetting >= NUM_JOB_SETTINGS)
	{
		return false;
	}
	switch (eSetting)
	{
		case JOB_SETTING_WORKERS_PER_JOB:
			if (iValue < 1 || iValue > JOB_WORKERS_PER_JOB_MAX)
			{
				jobQueueLog("setting workers per job = %d: REJECTED (1-%d)", iValue, JOB_WORKERS_PER_JOB_MAX);
				return false;
			}
			break;
		case JOB_SETTING_DISPATCH_MODE:
			if (iValue < 0 || iValue >= NUM_JOB_DISPATCH_MODES)
			{
				jobQueueLog("setting dispatch mode = %d: REJECTED (0-%d)", iValue, NUM_JOB_DISPATCH_MODES - 1);
				return false;
			}
			break;
		case JOB_SETTING_HELPER_TARGET:
			if (iValue < 0 || iValue >= NUM_JOB_HELPER_TARGETS)
			{
				jobQueueLog("setting helper target = %d: REJECTED (0-%d)", iValue, NUM_JOB_HELPER_TARGETS - 1);
				return false;
			}
			break;
		case JOB_SETTING_HELPER_MAX_TURNS:
			if (iValue < 0 || iValue > JOB_HELPER_MAX_TURNS_MAX)
			{
				jobQueueLog("setting helper travel limit = %d: REJECTED (0-%d)", iValue, JOB_HELPER_MAX_TURNS_MAX);
				return false;
			}
			break;
		case JOB_SETTING_PULL_HELPERS:
		case JOB_SETTING_PULL_LAST:
		case JOB_SETTING_OVERFLOW:
			if (iValue < 0 || iValue > 1)
			{
				jobQueueLog("setting %d = %d: REJECTED (0-1)", (int)eSetting, iValue);
				return false;
			}
			break;
		default:
			if (eSetting >= JOB_SETTING_TIEBREAK_1 && eSetting <= JOB_SETTING_TIEBREAK_LAST && (iValue < 0 || iValue >= NUM_JOB_TIEBREAKS))
			{
				jobQueueLog("setting tie-breaker %d = %d: REJECTED (0-%d)", eSetting - JOB_SETTING_TIEBREAK_1 + 1, iValue, NUM_JOB_TIEBREAKS - 1);
				return false;
			}
			break;
	}
	if (m_aiSettings[eSetting] != iValue)
	{
		jobQueueLog("setting %d: %d -> %d", (int)eSetting, m_aiSettings[eSetting], iValue);
		m_aiSettings[eSetting] = iValue;
		bumpRevision();	// the dispatcher runs again with the new value
	}
	return true;
}

bool CvJobQueue::addJob(int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, PlayerTypes ePlayer)
{
	if (eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos()
	|| !isValidJobPriority(ePriority)
	|| GC.getMap().plot(iX, iY) == NULL)
	{
		jobQueueLog("addJob (%d,%d) build %d prio %d: REJECTED - invalid plot, build or priority", iX, iY, (int)eBuild, (int)ePriority);
		return false;
	}
	CvJob job;
	job.eMap = GC.getMap().getType();
	job.iX = iX;
	job.iY = iY;
	job.eBuild = eBuild;
	job.ePriority = ePriority;
	job.iCreatedTurn = GC.getGame().getGameTurn();

	// Nothing to do if the plot already has it (would be pruned before any worker looks at it).
	if (isJobDone(job, GC.getMap().plot(iX, iY)))
	{
		jobQueueLog("addJob (%d,%d) %s prio %d: REJECTED - plot already has it", iX, iY, jobQueueBuildName(eBuild), (int)ePriority);
		return false;
	}
	// A terraform the tile cannot take now, but a row of terraforms leads there - queue its first step.
	const CvPlot* pJobPlot = GC.getMap().plot(iX, iY);
	const TerrainTypes eGoal = (TerrainTypes)GC.getBuildInfo(eBuild).getTerrainChange();

	if (ePlayer > NO_PLAYER && eGoal != NO_TERRAIN && !GET_PLAYER(ePlayer).canBuild(pJobPlot, eBuild, false, false))
	{
		std::vector<BuildTypes> path;

		if (getTerraformPath(ePlayer, pJobPlot->getTerrainType(), eGoal, path) && path.size() > 1)
		{
			job.eBuild = path[0];
			job.eFinalBuild = eBuild;
			jobQueueLog("addJob (%d,%d) %s: a chain of %d terraform(s), first %s", iX, iY, jobQueueBuildName(eBuild), (int)path.size(),
				jobQueueBuildName(path[0]));
		}
	}
	const Key key(job.eMap, iX, iY, job.getSlot());
	const JobMap::iterator itrOld = m_jobs.find(key);

	if (itrOld != m_jobs.end() && itrOld->second.getEffectBuild() == eBuild)
	{
		// Same job again - only its priority can change; it keeps its age and dispatch state (backoff).
		if (itrOld->second.ePriority == ePriority)
		{
			return false;
		}
		jobQueueLog("addJob (%d,%d) %s: priority %d -> %d", iX, iY, jobQueueBuildName(eBuild), (int)itrOld->second.ePriority, (int)ePriority);
		itrOld->second.ePriority = ePriority;
		bumpRevision();
		return true;
	}
	bool bPlanned = false;
	const CvPlot* pConflict = getSpacingConflict(GC.getMap().plot(iX, iY), eBuild, NULL, bPlanned);

	if (pConflict != NULL)
	{
		// Spacing rule: what is built or queued first stays; a new job never displaces it.
		jobQueueLog("addJob (%d,%d) %s prio %d: REJECTED - too close to the %s improvement of its family at (%d,%d)", iX, iY,
			jobQueueBuildName(eBuild), (int)ePriority, bPlanned ? "queued" : "built", pConflict->getX(), pConflict->getY());
		return false;
	}
	if (itrOld != m_jobs.end())
	{
		jobQueueLog("addJob (%d,%d) %s prio %d: REPLACES %s (same slot %d)", iX, iY, jobQueueBuildName(eBuild), (int)ePriority,
			jobQueueBuildName(itrOld->second.eBuild), (int)key.eSlot);
	}
	else
	{
		jobQueueLog("addJob (%d,%d) %s prio %d: added (slot %d), %d job(s) total", iX, iY, jobQueueBuildName(eBuild), (int)ePriority,
			(int)key.eSlot, (int)m_jobs.size() + 1);
	}
	m_jobs[key] = job;
	forgetDispatchInfo(iX, iY, key.eSlot);
	bumpRevision();
	return true;
}

int CvJobQueue::removeJob(int iX, int iY, JobSlotTypes eSlot)
{
	const MapTypes eMap = GC.getMap().getType();
	int iRemoved = 0;

	for (int iSlot = 0; iSlot < NUM_JOB_SLOTS; iSlot++)
	{
		if (eSlot == NUM_JOB_SLOTS || eSlot == iSlot)
		{
			iRemoved += (int)m_jobs.erase(Key(eMap, iX, iY, (JobSlotTypes)iSlot));
		}
	}
	jobQueueLog("removeJob (%d,%d) slot %d: %d removed", iX, iY, (int)eSlot, iRemoved);
	if (iRemoved > 0)
	{
		bumpRevision(!freesWaitingJob(iX, iY));
	}
	return iRemoved;
}

const CvJob* CvJobQueue::getJob(int iX, int iY, JobSlotTypes eSlot) const
{
	const JobMap::const_iterator itr = m_jobs.find(Key(GC.getMap().getType(), iX, iY, eSlot));
	return itr == m_jobs.end() ? NULL : &itr->second;
}

namespace
{
	// The largest iUniqueRange of any improvement: how far a queued job of another family member can reach.
	int maxSpacingRange()
	{
		static int iMax = -1;

		if (iMax < 0)
		{
			iMax = 0;
			for (int i = 0; i < GC.getNumImprovementInfos(); i++)
			{
				iMax = std::max(iMax, GC.getImprovementInfo((ImprovementTypes)i).getUniqueRange());
			}
		}
		return iMax;
	}

	// Of two queued jobs too close to each other, the one the dispatcher may work: higher priority, then older,
	// then plot order (deterministic on every machine).
	bool winsSpacing(const CvJob& a, const CvJob& b)
	{
		if (a.ePriority != b.ePriority) return a.ePriority < b.ePriority;
		if (a.iCreatedTurn != b.iCreatedTurn) return a.iCreatedTurn < b.iCreatedTurn;
		if (a.iX != b.iX) return a.iX < b.iX;
		return a.iY < b.iY;
	}
}

int CvJobQueue::getSpacingRange(BuildTypes eBuild)
{
	if (eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return 0;
	}
	const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(eBuild);
	return eImprovement == NO_IMPROVEMENT ? 0 : std::max(0, GC.getImprovementInfo(eImprovement).getUniqueRange());
}

ImprovementTypes CvJobQueue::getSpacingFamily(BuildTypes eBuild)
{
	if (getSpacingRange(eBuild) <= 0)
	{
		return NO_IMPROVEMENT;
	}
	return finalImprovementUpgrade(CvJobQueue::getBuildImprovement(eBuild));
}

const CvPlot* CvJobQueue::getSpacingConflict(const CvPlot* pPlot, BuildTypes eBuild, const CvJob* pSelf, bool& bPlanned) const
{
	bPlanned = false;
	const int iRange = getSpacingRange(eBuild);

	if (pPlot == NULL || iRange <= 0)
	{
		return NULL;
	}
	const ImprovementTypes eFamily = getSpacingFamily(eBuild);

	foreach_(const CvPlot* pLoop, pPlot->rect(iRange, iRange))
	{
		const ImprovementTypes eThere = pLoop->getImprovementType();

		if (eThere != NO_IMPROVEMENT && finalImprovementUpgrade(eThere) == eFamily)
		{
			return pLoop;
		}
	}
	const int iReach = std::max(iRange, maxSpacingRange());

	foreach_(const CvPlot* pLoop, pPlot->rect(iReach, iReach))
	{
		if (pLoop == pPlot)
		{
			continue;	// a job in the same slot is replaced, never a neighbour
		}
		for (int iSlot = 0; iSlot < NUM_JOB_SLOTS; iSlot++)
		{
			const CvJob* pOther = getJob(pLoop->getX(), pLoop->getY(), (JobSlotTypes)iSlot);

			if (pOther == NULL || getSpacingFamily(pOther->eBuild) != eFamily
			|| stepDistance(pPlot->getX(), pPlot->getY(), pLoop->getX(), pLoop->getY()) > std::max(iRange, getSpacingRange(pOther->eBuild))
			|| (pSelf != NULL && !winsSpacing(*pOther, *pSelf)))
			{
				continue;
			}
			bPlanned = true;
			return pLoop;
		}
	}
	return NULL;
}

int CvJobQueue::getNumJobs() const
{
	return (int)m_jobs.size();
}

int CvJobQueue::getNumJobsOnCurrentMap() const
{
	return (int)getJobsOnCurrentMap().size();
}

std::vector<const CvJob*> CvJobQueue::getJobsOnCurrentMap() const
{
	const MapTypes eMap = GC.getMap().getType();
	std::vector<const CvJob*> result;

	for (JobMap::const_iterator itr = m_jobs.begin(); itr != m_jobs.end(); ++itr)
	{
		if (itr->first.eMap == eMap)
		{
			result.push_back(&itr->second);
		}
	}
	return result;
}

void CvJobQueue::onBuildFinished(int iX, int iY, BuildTypes eBuild)
{
	if (eBuild <= NO_BUILD)
	{
		return;
	}
	const JobMap::iterator itr = m_jobs.find(Key(GC.getMap().getType(), iX, iY, getSlotForBuild(eBuild)));

	if (itr != m_jobs.end() && itr->second.eBuild == eBuild)
	{
		jobQueueLog("build finished (%d,%d) %s: job checked off", iX, iY, jobQueueBuildName(eBuild));
		const CvJob done = itr->second;
		m_jobs.erase(itr);
		const bool bNext = continueChain(done);
		bumpRevision(!bNext && !freesWaitingJob(iX, iY));
	}
}

bool CvJobQueue::continueChain(const CvJob& done)
{
	if (done.eFinalBuild == NO_BUILD || done.eMap != GC.getMap().getType())
	{
		return false;
	}
	const CvPlot* pPlot = GC.getMap().plot(done.iX, done.iY);
	const TerrainTypes eGoal = (TerrainTypes)GC.getBuildInfo(done.eFinalBuild).getTerrainChange();

	if (pPlot == NULL || eGoal == NO_TERRAIN || pPlot->getTerrainType() == eGoal)
	{
		return false;	// the chain has arrived (or there is nothing left to do)
	}
	PlayerTypes eOwner = NO_PLAYER;	// the player this queue belongs to
	for (int iP = 0; iP < MAX_PLAYERS && eOwner == NO_PLAYER; iP++)
	{
		if (&GET_PLAYER((PlayerTypes)iP).getJobQueue() == this)
		{
			eOwner = (PlayerTypes)iP;
		}
	}
	std::vector<BuildTypes> path;

	if (eOwner == NO_PLAYER || !getTerraformPath(eOwner, pPlot->getTerrainType(), eGoal, path))
	{
		jobQueueLog("chain (%d,%d) to %s: no way on from here - stopped", done.iX, done.iY, jobQueueBuildName(done.eFinalBuild));
		return false;
	}
	CvJob next = done;	// same priority and age
	next.eBuild = path[0];
	next.eFinalBuild = (path.size() > 1) ? done.eFinalBuild : NO_BUILD;
	const Key key(next.eMap, next.iX, next.iY, next.getSlot());

	if (m_jobs.find(key) != m_jobs.end())
	{
		return false;	// the slot holds another job meanwhile
	}
	m_jobs[key] = next;
	forgetDispatchInfo(next.iX, next.iY, key.eSlot);
	jobQueueLog("chain (%d,%d) to %s: next step %s, %d left", done.iX, done.iY, jobQueueBuildName(done.eFinalBuild),
		jobQueueBuildName(next.eBuild), (int)path.size());
	return true;
}

bool CvJobQueue::getTerraformPath(PlayerTypes ePlayer, TerrainTypes eFrom, TerrainTypes eTo, std::vector<BuildTypes>& path)
{
	RecPhaseTimer kPhase(REC_PHASE_PATH);
	path.clear();
	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || eFrom <= NO_TERRAIN || eTo <= NO_TERRAIN || eFrom == eTo)
	{
		return false;
	}
	// The terraform builds and the terrains each one starts from (its placeholder's TerrainMakesValid; none: any).
	static std::vector<BuildTypes> s_builds;
	static bool s_bDone = false;
	if (!s_bDone)
	{
		s_bDone = true;
		for (int iB = 0; iB < GC.getNumBuildInfos(); iB++)
		{
			if (GC.getBuildInfo((BuildTypes)iB).getTerrainChange() != NO_TERRAIN)
			{
				s_builds.push_back((BuildTypes)iB);
			}
		}
	}
	// Per player and turn: the reachable terrains from eFrom (breadth first, fewest steps; the lower build index on ties)
	static std::map<std::pair<int, int>, std::pair<std::vector<int>, std::vector<int> > > s_cache;	// (player, from) -> (prev terrain, via build)
	static int s_iCacheTurn = -1;
	if (s_iCacheTurn != GC.getGame().getGameTurn())
	{
		s_cache.clear();
		s_iCacheTurn = GC.getGame().getGameTurn();
	}
	const std::pair<int, int> key((int)ePlayer, (int)eFrom);
	std::map<std::pair<int, int>, std::pair<std::vector<int>, std::vector<int> > >::iterator itr = s_cache.find(key);

	if (itr == s_cache.end())
	{
		s_iRecPathMisses++;
		const int iNumTerrains = GC.getNumTerrainInfos();
		std::vector<int> prev(iNumTerrains, -2);	// -2 unreached, -1 the start
		std::vector<int> via(iNumTerrains, NO_BUILD);
		std::vector<BuildTypes> usable;
		for (int i = 0; i < (int)s_builds.size(); i++)
		{
			if (isBuildUnlocked(ePlayer, s_builds[i]))
			{
				usable.push_back(s_builds[i]);
			}
		}
		std::vector<int> open(1, (int)eFrom);
		prev[eFrom] = -1;

		for (int iHead = 0; iHead < (int)open.size(); iHead++)
		{
			const int iAt = open[iHead];

			for (int i = 0; i < (int)usable.size(); i++)
			{
				const CvBuildInfo& kBuild = GC.getBuildInfo(usable[i]);
				const int iTo = kBuild.getTerrainChange();
				const ImprovementTypes ePlaceholder = (ImprovementTypes)kBuild.getImprovement();

				if (iTo < 0 || iTo >= iNumTerrains || prev[iTo] != -2
				|| (ePlaceholder != NO_IMPROVEMENT && !GC.getImprovementInfo(ePlaceholder).getTerrainMakesValid(iAt)))
				{
					continue;
				}
				prev[iTo] = iAt;
				via[iTo] = usable[i];
				open.push_back(iTo);
			}
		}
		itr = s_cache.insert(std::make_pair(key, std::make_pair(prev, via))).first;
	}
	const std::vector<int>& prev = itr->second.first;
	const std::vector<int>& via = itr->second.second;

	if (eTo >= (int)prev.size() || prev[eTo] == -2)
	{
		return false;
	}
	for (int iAt = eTo; iAt != (int)eFrom; iAt = prev[iAt])
	{
		path.insert(path.begin(), (BuildTypes)via[iAt]);
	}
	return !path.empty();
}

bool CvJobQueue::canStartBuild(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, bool bChains)
{
	RecPhaseTimer kPhase(REC_PHASE_CAN_START);
	const CvPlayer& kPlayer = GET_PLAYER(ePlayer);

	if (kPlayer.canBuild(pPlot, eBuild, false, false))
	{
		return true;
	}
	if (!bChains || GC.getBuildInfo(eBuild).getTerrainChange() == NO_TERRAIN)
	{
		return false;
	}
	std::vector<BuildTypes> path;
	return getTerraformPath(ePlayer, pPlot->getTerrainType(), (TerrainTypes)GC.getBuildInfo(eBuild).getTerrainChange(), path)
		&& path.size() > 1 && kPlayer.canBuild(pPlot, path[0], false, false);
}

// After a job on the tile went away - is there an improvement job that a terrain or vegetation job held back?
// Then the removal is new work (a full dispatch run): idle groups, the ones waiting near it among them, may
// take it in this turn instead of the next.
bool CvJobQueue::freesWaitingJob(int iX, int iY) const
{
	return getJob(iX, iY, JOB_SLOT_IMPROVEMENT) != NULL && getJob(iX, iY, JOB_SLOT_OTHER) == NULL;
}

int CvJobQueue::pruneFinished()
{
	CvJobQueueTimer kTimer(JOB_PERF_PRUNE);
	const MapTypes eMap = GC.getMap().getType();
	int iRemoved = 0;
	std::vector<std::pair<int, int> > removedAt;
	std::vector<CvJob> chainsDone;

	for (JobMap::iterator itr = m_jobs.begin(); itr != m_jobs.end(); )
	{
		if (itr->first.eMap == eMap && isJobDone(itr->second, GC.getMap().plot(itr->second.iX, itr->second.iY)))
		{
			jobQueueLog("prune (%d,%d) %s: already done on the map, removed", itr->second.iX, itr->second.iY, jobQueueBuildName(itr->second.eBuild));
			removedAt.push_back(std::make_pair(itr->second.iX, itr->second.iY));
			if (itr->second.eFinalBuild != NO_BUILD)
			{
				chainsDone.push_back(itr->second);	// Continued once the loop is through
			}
			m_jobs.erase(itr++);
			iRemoved++;
		}
		else
		{
			++itr;
		}
	}
	bool bChained = false;
	for (int i = 0; i < (int)chainsDone.size(); i++)
	{
		bChained = continueChain(chainsDone[i]) || bChained;
	}
	if (iRemoved > 0)
	{
		bool bFrees = bChained;	// A next chain step is new work

		for (int i = 0; i < (int)removedAt.size() && !bFrees; i++)
		{
			bFrees = freesWaitingJob(removedAt[i].first, removedAt[i].second);
		}
		bumpRevision(!bFrees);
	}
	return iRemoved;
}

namespace {
	// True if eHave is eWant or something eWant upgrades into (cottage -> hamlet -> ..., incl. alternative upgrades).
	bool isImprovementOrUpgradeOf(ImprovementTypes eHave, ImprovementTypes eWant)
	{
		std::vector<ImprovementTypes> open(1, eWant);
		std::set<ImprovementTypes> seen;

		while (!open.empty())
		{
			const ImprovementTypes eCurrent = open.back();
			open.pop_back();

			if (eCurrent == NO_IMPROVEMENT || !seen.insert(eCurrent).second)
			{
				continue;
			}
			if (eCurrent == eHave)
			{
				return true;
			}
			const CvImprovementInfo& kInfo = GC.getImprovementInfo(eCurrent);
			open.push_back(kInfo.getImprovementUpgrade());

			for (int i = 0; i < kInfo.getNumAlternativeImprovementUpgradeTypes(); i++)
			{
				open.push_back((ImprovementTypes)kInfo.getAlternativeImprovementUpgradeType(i));
			}
		}
		return false;
	}
}

bool CvJobQueue::isJobDone(const CvJob& job, const CvPlot* pPlot)
{
	if (pPlot == NULL)
	{
		return true; // plot vanished (map changed) - nothing left to do
	}
	const CvBuildInfo& kBuild = GC.getBuildInfo(job.eBuild);

	switch (job.getSlot())
	{
	case JOB_SLOT_IMPROVEMENT:
	{
		const ImprovementTypes eHave = pPlot->getImprovementType();
		return eHave != NO_IMPROVEMENT && isImprovementOrUpgradeOf(eHave, CvJobQueue::getBuildImprovement(job.eBuild));
	}
	case JOB_SLOT_ROUTE:
	{
		// The layer the route belongs to (road or railway): a road job is not done by the railway above it.
		const RouteTypes eHave = pPlot->getRouteTypeForBuild((RouteTypes)kBuild.getRoute());
		return eHave != NO_ROUTE
			&& (eHave == kBuild.getRoute()
			|| GC.getRouteInfo(eHave).getValue() >= GC.getRouteInfo((RouteTypes)kBuild.getRoute()).getValue());
	}
	default:
	{
		const FeatureTypes eFeature = pPlot->getFeatureType();

		// Terraforming - done once the plot has that terrain (and the vegetation the build plants, if any).
		if (kBuild.getTerrainChange() != NO_TERRAIN)
		{
			return pPlot->getTerrainType() == (TerrainTypes)kBuild.getTerrainChange()
				&& (kBuild.getFeatureChange() == NO_FEATURE || eFeature == (FeatureTypes)kBuild.getFeatureChange());
		}
		// Feature-placing builds (plant forest/bamboo/...): done once the plot has that feature.
		if (kBuild.getFeatureChange() != NO_FEATURE)
		{
			return eFeature == (FeatureTypes)kBuild.getFeatureChange();
		}
		// Feature removal: done once no feature this build removes is left.
		// Other builds (no visible result) are only checked off by onBuildFinished.
		bool bRemovesAnyFeature = false;

		for (int i = 0; i < GC.getNumFeatureInfos(); i++)
		{
			if (kBuild.isFeatureRemove((FeatureTypes)i))
			{
				bRemovesAnyFeature = true;
				break;
			}
		}
		return bRemovesAnyFeature && (eFeature == NO_FEATURE || !kBuild.isFeatureRemove(eFeature));
	}
	}
}

// ----------------------------------------------------------------------------------------------------------------
// Network
// ----------------------------------------------------------------------------------------------------------------

namespace {
	// High 16 bits mark our messages ("JQ"); other mods use small ids (e.g. BUG's dot map uses 500/501).
	const int JOB_NET_MAGIC = 0x4A510000;
	const int JOB_NET_MAGIC_MASK = 0xFFFF0000;

	enum JobNetOps
	{
		JOB_NET_ADD = 1,
		JOB_NET_REMOVE = 2,
		JOB_NET_CLEAR = 3,
		JOB_NET_FILL = 4,
		JOB_NET_SETTING = 5,
		JOB_NET_AUTOMATE = 6,
		JOB_NET_DISPATCH_IDLE = 7,
	};

	int packXY(int iX, int iY)	{ return (iX << 16) | (iY & 0xFFFF); }
	int unpackX(int iXY)		{ return iXY >> 16; }
	int unpackY(int iXY)		{ return iXY & 0xFFFF; }
}

void CvJobQueue::sendAdd(PlayerTypes ePlayer, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_ADD, ePlayer, packXY(iX, iY), eBuild, ePriority);
}

void CvJobQueue::sendRemove(PlayerTypes ePlayer, int iX, int iY, JobSlotTypes eSlot)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_REMOVE, ePlayer, packXY(iX, iY), eSlot, 0);
}

void CvJobQueue::sendClear(PlayerTypes ePlayer)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_CLEAR, ePlayer, 0, 0, 0);
}

void CvJobQueue::sendFill(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, int iRadius)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_FILL, ePlayer, packXY(iX, iY), eBuild,
		(packJobFillMode(eMode, iRadius) << 8) | (int)ePriority);
}

void CvJobQueue::sendAutomate(PlayerTypes ePlayer, int iUnitID)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_AUTOMATE, ePlayer, iUnitID, 0, 0);
}

void CvJobQueue::sendDispatchIdle(PlayerTypes ePlayer)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_DISPATCH_IDLE, ePlayer, 0, 0, 0);
}

void CvJobQueue::sendSetting(PlayerTypes ePlayer, JobSettingTypes eSetting, int iValue)
{
	CvMessageControl::getInstance().sendModNetMessage(JOB_NET_MAGIC | JOB_NET_SETTING, ePlayer, eSetting, iValue, 0);
}

bool CvJobQueue::executeNetMessage(int iData1, int iData2, int iData3, int iData4, int iData5)
{
	if ((iData1 & JOB_NET_MAGIC_MASK) != JOB_NET_MAGIC)
	{
		return false;
	}
	const int iOp = iData1 & ~JOB_NET_MAGIC_MASK;

	if (!isEnabled())
	{
		// Consumed, not passed on to Python: with the option off no message changes jobs, settings or units.
		jobQueueLog("net message op %d: IGNORED - Job Queue game option is off", iOp);
		return true;
	}
	const PlayerTypes ePlayer = (PlayerTypes)iData2;

	if (ePlayer < 0 || ePlayer >= MAX_PLAYERS || !GET_PLAYER(ePlayer).isAlive())
	{
		jobQueueLog("net message op %d: IGNORED - invalid player %d", iOp, iData2);
		return true;
	}
	CvJobQueue& kQueue = GET_PLAYER(ePlayer).getJobQueue();
	const int iX = unpackX(iData3);
	const int iY = unpackY(iData3);

	switch (iOp)
	{
	case JOB_NET_ADD:
		kQueue.addJob(iX, iY, (BuildTypes)iData4, (JobPriorityTypes)iData5, ePlayer);
		break;
	case JOB_NET_REMOVE:
		if (iData4 >= 0 && iData4 <= NUM_JOB_SLOTS)
		{
			kQueue.removeJob(iX, iY, (JobSlotTypes)iData4);
		}
		break;
	case JOB_NET_CLEAR:
		kQueue.clear();
		break;
	case JOB_NET_AUTOMATE:
	{
		// Same as the game's COMMAND_AUTOMATE: CvUnit::automate checks canAutomate itself and sets the whole group.
		CvUnit* pUnit = GET_PLAYER(ePlayer).getUnit(iData3);

		if (pUnit != NULL && pUnit->canAutomate(AUTOMATE_JOBQUEUE))
		{
			jobQueueLog("automate: %s #%d at (%d,%d) (group of %d) -> Work the Job Queue", GC.getUnitInfo(pUnit->getUnitType()).getType(),
				pUnit->getID(), pUnit->getX(), pUnit->getY(), pUnit->getGroup()->getNumUnits());
			pUnit->automate(AUTOMATE_JOBQUEUE);
			if (ePlayer == GC.getGame().getActivePlayer())
			{
				GC.getGame().updateSelectionListInternal();
			}
		}
		else
		{
			jobQueueLog("automate: unit #%d of player %d - REFUSED (gone or cannot work the job queue)", iData3, (int)ePlayer);
		}
		break;
	}
	case JOB_NET_DISPATCH_IDLE:
	{
		const int iMarked = kQueue.markIdlePending(ePlayer);
		jobQueueLog("dispatch idle workers now: %d idle queue worker group(s) will ask for a job", iMarked);
		break;
	}
	case JOB_NET_SETTING:
		if (iData3 >= 0 && iData3 < NUM_JOB_SETTINGS)
		{
			kQueue.setSetting((JobSettingTypes)iData3, iData4);
		}
		break;
	case JOB_NET_FILL:
	{
		const int iMode = (iData5 >> 8) & 0xF;
		const int iRadius = iData5 >> 12;
		const int iPriority = iData5 & 0xFF;

		if (iMode >= 0 && iMode < NUM_JOB_FILL_MODES && iRadius >= 0 && iRadius <= JOB_FILL_MAX_RADIUS && isValidJobPriority(iPriority)
		&& iData4 > NO_BUILD && iData4 < GC.getNumBuildInfos())
		{
			kQueue.fill(ePlayer, (JobFillModes)iMode, iX, iY, (BuildTypes)iData4, (JobPriorityTypes)iPriority, iRadius);
		}
		else
		{
			jobQueueLog("fill: IGNORED - invalid mode %d, priority %d or build %d", iMode, iPriority, iData4);
		}
		break;
	}
	default:
		jobQueueLog("net message: IGNORED - unknown op %d", iOp);
		break;
	}
	return true;
}

// Save format (all tags under "CvJobQueue::"; a save without them loads as an empty queue):
//   uint JobQueueSize, then per job: short JobMap, short JobX, short JobY, build (remapped class enum) JobBuild,
//   int JobPriority, int JobTurn; then the settings: int JobWorkersPerJob (P4c).
void CvJobQueue::write(CvTaggedSaveFormatWrapper& wrapper) const
{
	const uint iSize = m_jobs.size();
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", iSize, "JobQueueSize");

	for (JobMap::const_iterator itr = m_jobs.begin(); itr != m_jobs.end(); ++itr)
	{
		const CvJob& job = itr->second;
		WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.eMap, "JobMap");
		WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.iX, "JobX");
		WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.iY, "JobY");
		WRAPPER_WRITE_CLASS_ENUM_DECORATED(wrapper, "CvJobQueue", REMAPPED_CLASS_TYPE_BUILDS, (int)job.eBuild, "JobBuild");
		WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (int)job.ePriority, "JobPriority");
		WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", job.iCreatedTurn, "JobTurn");
	}
	// The chains, after the jobs (older saves have none): count, then per chain map, x, y and the final build
	uint iChains = 0;
	for (JobMap::const_iterator itr = m_jobs.begin(); itr != m_jobs.end(); ++itr)
	{
		iChains += (itr->second.eFinalBuild != NO_BUILD) ? 1 : 0;
	}
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", iChains, "JobChainCount");
	for (JobMap::const_iterator itr = m_jobs.begin(); itr != m_jobs.end(); ++itr)
	{
		const CvJob& job = itr->second;
		if (job.eFinalBuild != NO_BUILD)
		{
			WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.eMap, "JobChainMap");
			WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.iX, "JobChainX");
			WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", (short)job.iY, "JobChainY");
			WRAPPER_WRITE_CLASS_ENUM_DECORATED(wrapper, "CvJobQueue", REMAPPED_CLASS_TYPE_BUILDS, (int)job.eFinalBuild, "JobChainBuild");
		}
	}
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_WORKERS_PER_JOB], "JobWorkersPerJob");
	// 8 slots under a tag of their own; "JobTieBreaks" (7 slots) is only read, from older saves
	WRAPPER_WRITE_ARRAY_DECORATED(wrapper, "CvJobQueue", NUM_JOB_TIEBREAK_SLOTS, &m_aiSettings[JOB_SETTING_TIEBREAK_1], "JobTieBreaks8");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_DISPATCH_MODE], "JobDispatchMode");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_HELPER_TARGET], "JobHelperTarget");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_HELPER_MAX_TURNS], "JobHelperMaxTurns");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_PULL_HELPERS], "JobPullHelpers");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_PULL_LAST], "JobPullLast");
	WRAPPER_WRITE_DECORATED(wrapper, "CvJobQueue", m_aiSettings[JOB_SETTING_OVERFLOW], "JobOverflow");
}

void CvJobQueue::read(CvTaggedSaveFormatWrapper& wrapper)
{
	m_jobs.clear();
	bumpRevision();

	// Missing in saves of builds without the Job Queue; the sentinel tells that apart from an empty queue.
	const uint NO_SAVED_QUEUE = (uint)-1;
	uint iSize = NO_SAVED_QUEUE;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iSize, "JobQueueSize");

	if (iSize == NO_SAVED_QUEUE)
	{
		iSize = 0;
	}
	else if (GC.getInitCore().isJobQueueOptionMissingFromSave() && !GC.getInitCore().getOption(GAMEOPTION_JOB_QUEUE))
	{
		// A save from before GAMEOPTION_JOB_QUEUE, written by a Job Queue build: the feature was on there.
		GC.getInitCore().setOption(GAMEOPTION_JOB_QUEUE, true);
		jobQueueLog("load: save predates the Job Queue game option and holds Job Queue data - option turned on");
	}

	for (uint i = 0; i < iSize; i++)
	{
		short iMap = -1;
		short iX = -1;
		short iY = -1;
		int iBuild = -1;
		int iPriority = JOB_PRIORITY_DEFAULT;
		int iTurn = -1;
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iMap, "JobMap");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iX, "JobX");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iY, "JobY");
		WRAPPER_READ_CLASS_ENUM_DECORATED_ALLOW_MISSING(wrapper, "CvJobQueue", REMAPPED_CLASS_TYPE_BUILDS, &iBuild, "JobBuild");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iPriority, "JobPriority");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iTurn, "JobTurn");

		// Drop jobs whose build no longer exists in the XML, or with garbage values.
		if (iBuild <= NO_BUILD || iBuild >= GC.getNumBuildInfos()
		|| iMap <= NO_MAP || iMap >= NUM_MAPS || iX < 0 || iY < 0
		|| iPriority < 0 || iPriority > JOB_PRIORITY_LOWEST)
		{
			continue;
		}
		// Before the 1-9 scale: 0 = normal, 1 = high. 1 keeps its meaning (highest), 0 becomes the default.
		if (iPriority == 0)
		{
			iPriority = JOB_PRIORITY_DEFAULT;
		}
		CvJob job;
		job.eMap = (MapTypes)iMap;
		job.iX = iX;
		job.iY = iY;
		job.eBuild = (BuildTypes)iBuild;
		job.ePriority = (JobPriorityTypes)iPriority;
		job.iCreatedTurn = iTurn;
		m_jobs[Key(job.eMap, iX, iY, job.getSlot())] = job;
	}
	uint iChains = 0;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iChains, "JobChainCount");
	for (uint i = 0; i < iChains; i++)
	{
		short iMap = -1;
		short iX = -1;
		short iY = -1;
		int iFinal = -1;
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iMap, "JobChainMap");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iX, "JobChainX");
		WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iY, "JobChainY");
		WRAPPER_READ_CLASS_ENUM_DECORATED_ALLOW_MISSING(wrapper, "CvJobQueue", REMAPPED_CLASS_TYPE_BUILDS, &iFinal, "JobChainBuild");
		if (iMap <= NO_MAP || iMap >= NUM_MAPS || iFinal <= NO_BUILD || iFinal >= GC.getNumBuildInfos())
		{
			continue;
		}
		const JobMap::iterator itr = m_jobs.find(Key((MapTypes)iMap, iX, iY, JOB_SLOT_OTHER));
		if (itr != m_jobs.end())
		{
			itr->second.eFinalBuild = (BuildTypes)iFinal;
		}
	}
	// Settings; saves from before P4c have none and keep the defaults.
	int iWorkersPerJob = JOB_WORKERS_PER_JOB_DEFAULT;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iWorkersPerJob, "JobWorkersPerJob");
	m_aiSettings[JOB_SETTING_WORKERS_PER_JOB] = (iWorkersPerJob >= 1 && iWorkersPerJob <= JOB_WORKERS_PER_JOB_MAX) ? iWorkersPerJob : JOB_WORKERS_PER_JOB_DEFAULT;
	// Saves from before have no tie-breakers and get the default order. A 7-slot save ("JobTieBreaks") with the
	// old default order gets the new one; any other 7-slot order is kept, with "Near a city" in slot 8.
	int aiTieBreaks[NUM_JOB_TIEBREAK_SLOTS];
	int aiOldTieBreaks[JOB_OLD_TIEBREAK_SLOTS];
	for (int i = 0; i < NUM_JOB_TIEBREAK_SLOTS; i++)
	{
		aiTieBreaks[i] = -2;	// -2: not in the save
	}
	for (int i = 0; i < JOB_OLD_TIEBREAK_SLOTS; i++)
	{
		aiOldTieBreaks[i] = -2;
	}
	WRAPPER_READ_ARRAY_DECORATED(wrapper, "CvJobQueue", JOB_OLD_TIEBREAK_SLOTS, aiOldTieBreaks, "JobTieBreaks");
	WRAPPER_READ_ARRAY_DECORATED(wrapper, "CvJobQueue", NUM_JOB_TIEBREAK_SLOTS, aiTieBreaks, "JobTieBreaks8");

	if (aiTieBreaks[0] == -2)
	{
		bool bOldDefault = aiOldTieBreaks[0] == -2;
		if (!bOldDefault)
		{
			bOldDefault = true;
			for (int i = 0; i < JOB_OLD_TIEBREAK_SLOTS; i++)
			{
				bOldDefault = bOldDefault && aiOldTieBreaks[i] == s_aiOldDefaultTieBreaks[i];
			}
		}
		for (int i = 0; i < NUM_JOB_TIEBREAK_SLOTS; i++)
		{
			aiTieBreaks[i] = bOldDefault ? s_aiDefaultTieBreaks[i]
				: (i < JOB_OLD_TIEBREAK_SLOTS ? aiOldTieBreaks[i] : (int)JOB_TIEBREAK_NEAR_CITY);
		}
	}
	for (int i = 0; i < NUM_JOB_TIEBREAK_SLOTS; i++)
	{
		m_aiSettings[JOB_SETTING_TIEBREAK_1 + i] = (aiTieBreaks[i] >= 0 && aiTieBreaks[i] < NUM_JOB_TIEBREAKS) ? aiTieBreaks[i] : JOB_TIEBREAK_NONE;
	}
	// Saves from before have none and keep today's behaviour (breadth first, nearest job, no limit).
	int iDispatchMode = JOB_DISPATCH_BREADTH_FIRST;
	int iHelperTarget = JOB_HELPERS_NEAREST;
	int iHelperMaxTurns = 0;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iDispatchMode, "JobDispatchMode");
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iHelperTarget, "JobHelperTarget");
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iHelperMaxTurns, "JobHelperMaxTurns");
	m_aiSettings[JOB_SETTING_DISPATCH_MODE] = (iDispatchMode >= 0 && iDispatchMode < NUM_JOB_DISPATCH_MODES) ? iDispatchMode : JOB_DISPATCH_BREADTH_FIRST;
	m_aiSettings[JOB_SETTING_HELPER_TARGET] = (iHelperTarget >= 0 && iHelperTarget < NUM_JOB_HELPER_TARGETS) ? iHelperTarget : JOB_HELPERS_NEAREST;
	m_aiSettings[JOB_SETTING_HELPER_MAX_TURNS] = (iHelperMaxTurns >= 0 && iHelperMaxTurns <= JOB_HELPER_MAX_TURNS_MAX) ? iHelperMaxTurns : 0;
	// Saves from before get the defaults (pull helpers on, never a job's last group).
	int iPullHelpers = 1;
	int iPullLast = 0;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iPullHelpers, "JobPullHelpers");
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iPullLast, "JobPullLast");
	m_aiSettings[JOB_SETTING_PULL_HELPERS] = (iPullHelpers == 0) ? 0 : 1;
	m_aiSettings[JOB_SETTING_PULL_LAST] = (iPullLast == 1) ? 1 : 0;
	// Saves from before have none: off, as before.
	int iOverflow = 0;
	WRAPPER_READ_DECORATED(wrapper, "CvJobQueue", &iOverflow, "JobOverflow");
	m_aiSettings[JOB_SETTING_OVERFLOW] = (iOverflow == 1) ? 1 : 0;
	m_dispatch.clear();
}

// --- Yield preview ----------------------------------------------------------------------------------------------
// Mirrors the parts of CvPlot::calculateYield that a build changes (feature, improvement, route) and compares the
// plot now with the plot after the build. Everything else (terrain, owner bonuses, city tile changes) cancels out.
namespace {
	int featureYield(const CvPlot* pPlot, FeatureTypes eFeature, YieldTypes eYield)
	{
		if (eFeature == NO_FEATURE)
		{
			return 0;
		}
		const CvFeatureInfo& kFeature = GC.getFeatureInfo(eFeature);
		return kFeature.getYieldChange(eYield) + (pPlot->isRiver() ? kFeature.getRiverYieldChange(eYield) : 0);
	}

	// Improvement yield on this plot with eRoute instead of the plot's current route.
	int improvementYield(const CvPlot* pPlot, ImprovementTypes eImprovement, RouteTypes eRoute, YieldTypes eYield, PlayerTypes ePlayer)
	{
		if (eImprovement == NO_IMPROVEMENT)
		{
			return 0;
		}
		const CvImprovementInfo& kImprovement = GC.getImprovementInfo(eImprovement);
		int iYield = pPlot->calculateImprovementYieldChange(eImprovement, eYield, ePlayer);

		if (pPlot->getRouteType() != NO_ROUTE)
		{
			iYield -= kImprovement.getRouteYieldChanges(pPlot->getRouteType(), eYield);
		}
		if (eRoute != NO_ROUTE)
		{
			iYield += kImprovement.getRouteYieldChanges(eRoute, eYield);
		}
		return iYield;
	}

	int routeYield(RouteTypes eRoute, YieldTypes eYield)
	{
		return eRoute == NO_ROUTE ? 0 : GC.getRouteInfo(eRoute).getYieldChange(eYield);
	}
}

namespace {
	// What a build leaves of the vegetation and the terrain; applied twice for a pair.
	void applyBuildToState(const CvBuildInfo& kBuild, TerrainTypes& eTerrain, FeatureTypes& eFeature)
	{
		if (eFeature != NO_FEATURE && kBuild.isFeatureRemove(eFeature))
		{
			eFeature = NO_FEATURE;
		}
		if (kBuild.getFeatureChange() != NO_FEATURE)
		{
			eFeature = (FeatureTypes)kBuild.getFeatureChange();
		}
		if (kBuild.getTerrainChange() != NO_TERRAIN)
		{
			eTerrain = (TerrainTypes)kBuild.getTerrainChange();
		}
	}

	// Nature yield of the plot with eTerrain and eFeature: base yield (terrain, hills, river, feature) plus the bonus,
	// not yet floored at 0. Terraforming changes the terrain's own yield only; hills and river stay.
	int natureYieldAs(const CvPlot* pPlot, TeamTypes eTeam, TerrainTypes eTerrain, FeatureTypes eFeature, YieldTypes eYield)
	{
		int iNature = pPlot->getBaseYield(eYield);
		const BonusTypes eBonus = (eTeam != NO_TEAM) ? pPlot->getBonusType(eTeam) : NO_BONUS;
		if (eBonus != NO_BONUS)
		{
			iNature += GC.getBonusInfo(eBonus).getYieldChange(eYield);
		}
		iNature += featureYield(pPlot, eFeature, eYield) - featureYield(pPlot, pPlot->getFeatureType(), eYield);

		if (eTerrain != NO_TERRAIN && eTerrain != pPlot->getTerrainType())
		{
			iNature += GC.getTerrainInfo(eTerrain).getYield(eYield) - GC.getTerrainInfo(pPlot->getTerrainType()).getYield(eYield);
		}
		return iNature;
	}

	// The yield change from the plot as it is to the plot with eTerrain, eFeature, eImprovement and eRoute.
	int plotYieldChange(const CvPlot* pPlot, YieldTypes eYield, PlayerTypes ePlayer, TerrainTypes eTerrain, FeatureTypes eFeature,
		ImprovementTypes eImprovement, RouteTypes eRoute)
	{
		const TeamTypes eTeam = (ePlayer != NO_PLAYER) ? GET_PLAYER(ePlayer).getTeam() : NO_TEAM;
		const int iNature = natureYieldAs(pPlot, eTeam, pPlot->getTerrainType(), pPlot->getFeatureType(), eYield);
		const int iNatureAfter = natureYieldAs(pPlot, eTeam, eTerrain, eFeature, eYield);
		int iChange = std::max(0, iNatureAfter) - std::max(0, iNature);

		// On a city tile improvements and routes add nothing (CvPlot::calculateYield).
		if (pPlot->getPlotCity() != NULL)
		{
			return iChange;
		}
		const ImprovementTypes eOldImprovement = pPlot->getImprovementType();
		const RouteTypes eOldRoute = pPlot->getRouteType();
		iChange += improvementYield(pPlot, eImprovement, eRoute, eYield, ePlayer) - improvementYield(pPlot, eOldImprovement, eOldRoute, eYield, ePlayer);
		iChange += routeYield(eRoute, eYield) - routeYield(eOldRoute, eYield);
		return iChange;
	}
}

int CvJobQueue::getBuildYieldChange(const CvPlot* pPlot, BuildTypes eBuild, YieldTypes eYield, PlayerTypes ePlayer,
	ImprovementTypes eAs)
{
	if (pPlot == NULL || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos() || eYield < 0 || eYield >= NUM_YIELD_TYPES)
	{
		return 0;
	}
	const CvBuildInfo& kBuild = GC.getBuildInfo(eBuild);

	// The plot after the build.
	TerrainTypes eTerrain = pPlot->getTerrainType();
	FeatureTypes eFeature = pPlot->getFeatureType();
	applyBuildToState(kBuild, eTerrain, eFeature);

	ImprovementTypes eImprovement = pPlot->getImprovementType();
	if (getSlotForBuild(eBuild) == JOB_SLOT_IMPROVEMENT)
	{
		eImprovement = (eAs != NO_IMPROVEMENT) ? eAs : CvJobQueue::getBuildImprovement(eBuild);
	}
	const RouteTypes eRoute = (kBuild.getRoute() != NO_ROUTE) ? (RouteTypes)kBuild.getRoute() : pPlot->getRouteType();
	return plotYieldChange(pPlot, eYield, ePlayer, eTerrain, eFeature, eImprovement, eRoute);
}

namespace {
	// The yield change of eFirst (terrain or vegetation) and then eThen (an improvement, counted as eAs if given).
	int pairYieldChange(const CvPlot* pPlot, BuildTypes eFirst, BuildTypes eThen, YieldTypes eYield, PlayerTypes ePlayer,
		ImprovementTypes eAs)
	{
		const CvBuildInfo& kFirst = GC.getBuildInfo(eFirst);
		const CvBuildInfo& kThen = GC.getBuildInfo(eThen);
		TerrainTypes eTerrain = pPlot->getTerrainType();
		FeatureTypes eFeature = pPlot->getFeatureType();
		applyBuildToState(kFirst, eTerrain, eFeature);
		applyBuildToState(kThen, eTerrain, eFeature);
		const ImprovementTypes eImprovement = (eAs != NO_IMPROVEMENT) ? eAs : CvJobQueue::getBuildImprovement(eThen);
		RouteTypes eRoute = pPlot->getRouteType();
		if (kFirst.getRoute() != NO_ROUTE)
		{
			eRoute = (RouteTypes)kFirst.getRoute();
		}
		if (kThen.getRoute() != NO_ROUTE)
		{
			eRoute = (RouteTypes)kThen.getRoute();
		}
		return plotYieldChange(pPlot, eYield, ePlayer, eTerrain, eFeature, eImprovement, eRoute);
	}
}

// --- Painter support: palette filter, unit check, flood fill ------------------------------------------------------

bool CvJobQueue::isBuildUnlocked(PlayerTypes ePlayer, BuildTypes eBuild)
{
	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return false;
	}
	const CvPlayer& kPlayer = GET_PLAYER(ePlayer);
	const TechTypes eTech = GC.getBuildInfo(eBuild).getTechPrereq();

	// canBuild without a plot checks "disabled" and "obsolete" but not the tech prerequisite.
	return kPlayer.canBuild(NULL, eBuild, false, false)
		&& (eTech == NO_TECH || GET_TEAM(kPlayer.getTeam()).isHasTech(eTech));
}

bool CvJobQueue::hasUnitForBuild(PlayerTypes ePlayer, BuildTypes eBuild)
{
	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return false;
	}
	foreach_(const CvUnit* pUnit, GET_PLAYER(ePlayer).units())
	{
		if (pUnit->hasBuild(eBuild))
		{
			return true;
		}
	}
	return false;
}

namespace {
	// Unit types per build (from CvUnitInfo::getBuilds), built on first use. XML does not change during a game.
	const std::vector<UnitTypes>& unitTypesWithBuild(BuildTypes eBuild)
	{
		static std::vector<std::vector<UnitTypes> > s_cache;

		if ((int)s_cache.size() != GC.getNumBuildInfos())
		{
			s_cache.assign(GC.getNumBuildInfos(), std::vector<UnitTypes>());

			for (int iUnit = 0; iUnit < GC.getNumUnitInfos(); iUnit++)
			{
				foreach_(const BuildTypes eUnitBuild, GC.getUnitInfo((UnitTypes)iUnit).getBuilds())
				{
					if (eUnitBuild > NO_BUILD && eUnitBuild < GC.getNumBuildInfos())
					{
						s_cache[eUnitBuild].push_back((UnitTypes)iUnit);
					}
				}
			}
		}
		return s_cache[eBuild];
	}

	// CvPlot::isValidDomainForAction for a unit type (canFliesToMove needs promotions and is left out).
	bool isValidDomainForUnitType(const CvPlot* pPlot, const CvUnitInfo& kUnit)
	{
		switch (kUnit.getDomainType())
		{
			case DOMAIN_SEA:		return pPlot->isWater() || kUnit.isCanMoveAllTerrain() || pPlot->isCanMoveSeaUnits();
			case DOMAIN_LAND:		return !pPlot->isWater() || kUnit.isCanMoveAllTerrain() || pPlot->isSeaTunnel();
			case DOMAIN_IMMOBILE:	return !pPlot->isWater() || kUnit.isCanMoveAllTerrain();
			default:				return false;
		}
	}

	// May units of this type (of eTeam) stand on the plot, by the rules of CvUnit::canEnterPlot that depend
	// only on the type and the team? Never stricter than canEnterPlot: what is unclear counts as passable.
	// NULL if it may, else why not (for the region dump).
	const char* typeStandBlock(const CvPlot* pPlot, const CvUnitInfo& kUnit, TeamTypes eTeam)
	{
		if (!isMapCategory(*pPlot, kUnit))
		{
			return "map category";
		}
		if (pPlot->isCity())
		{
			return NULL;	// canals, coastal cities for ships: left to the path search
		}
		if (!isValidDomainForUnitType(pPlot, kUnit))
		{
			return kUnit.getDomainType() == DOMAIN_LAND ? "domain: water without sea tunnel" : "domain";
		}
		// Ships may enter impassable terrain/features inside their own borders.
		if (kUnit.getDomainType() != DOMAIN_SEA || pPlot->getTeam() != eTeam)
		{
			if (pPlot->getFeatureType() != NO_FEATURE && algo::any_of_equal(kUnit.getImpassableFeatures(), pPlot->getFeatureType()))
			{
				const TechTypes eTech = (TechTypes)kUnit.getFeaturePassableTech(pPlot->getFeatureType());
				if (eTech == NO_TECH || !GET_TEAM(eTeam).isHasTech(eTech))
				{
					return "impassable feature for the unit type";
				}
			}
			if (algo::any_of_equal(kUnit.getImpassableTerrains(), pPlot->getTerrainType()))
			{
				const TechTypes eTech = (TechTypes)kUnit.getTerrainPassableTech(pPlot->getTerrainType());
				if (eTech == NO_TECH || !GET_TEAM(eTeam).isHasTech(eTech))
				{
					return "impassable terrain for the unit type";
				}
			}
		}
		// Impassable plots (e.g. TERRAIN_ORBIT); peaks count as passable (tech, mountain leader).
		if (!pPlot->isAsPeak() && pPlot->isImpassable() && !kUnit.isCanMoveImpassable())
		{
			return "impassable plot (terrain/feature)";
		}
		return NULL;
	}

	bool canTypeStandOn(const CvPlot* pPlot, const CvUnitInfo& kUnit, TeamTypes eTeam)
	{
		return typeStandBlock(pPlot, kUnit, eTeam) == NULL;
	}

	// "x,y terrain/feature/route[/city]" for the region dump.
	CvString plotDumpText(const CvPlot* pPlot)
	{
		return CvString::format("(%d,%d) %s/%s/%s%s", pPlot->getX(), pPlot->getY(),
			pPlot->getTerrainType() != NO_TERRAIN ? GC.getTerrainInfo(pPlot->getTerrainType()).getType() : "-",
			pPlot->getFeatureType() != NO_FEATURE ? GC.getFeatureInfo(pPlot->getFeatureType()).getType() : "-",
			pPlot->getRouteType() != NO_ROUTE ? GC.getRouteInfo(pPlot->getRouteType()).getType() : "-",
			pPlot->isCity() ? "/city" : "");
	}

	// The region layout of a unit type, for the detailed log - per region its size, bounding box and a sample
	// plot (largest first); small regions (<= 20 plots) plot by plot with the blocked plots around them and why; and
	// the blocked plots that touch two or more regions (what separates them). Written only when the type's layout
	// changed since its last dump, so a stable map logs it once per session.
	void dumpRegions(UnitTypes eType, const std::vector<int>& region, int iRegions, TeamTypes eTeam)
	{
		static std::map<UnitTypes, std::vector<int> > s_lastSizes;

		if (iRegions <= 1)
		{
			s_lastSizes.erase(eType);
			return;
		}
		const CvMap& kMap = GC.getMap();
		const CvUnitInfo& kUnit = GC.getUnitInfo(eType);
		const int iNumPlots = (int)region.size();
		std::vector<int> sizes(iRegions, 0);
		std::vector<int> minX(iRegions, MAX_INT), maxX(iRegions, -1), minY(iRegions, MAX_INT), maxY(iRegions, -1), sample(iRegions, -1);

		for (int i = 0; i < iNumPlots; i++)
		{
			const int r = region[i];
			if (r < 0)
			{
				continue;
			}
			const CvPlot* pPlot = kMap.plotByIndex(i);
			sizes[r]++;
			minX[r] = std::min(minX[r], pPlot->getX());
			maxX[r] = std::max(maxX[r], pPlot->getX());
			minY[r] = std::min(minY[r], pPlot->getY());
			maxY[r] = std::max(maxY[r], pPlot->getY());
			if (sample[r] < 0)
			{
				sample[r] = i;
			}
		}
		std::map<UnitTypes, std::vector<int> >::const_iterator itrLast = s_lastSizes.find(eType);
		if (itrLast != s_lastSizes.end() && itrLast->second == sizes)
		{
			return;
		}
		s_lastSizes[eType] = sizes;

		std::vector<std::pair<int, int> > order;	// (-size, region): largest first, ties by region number
		for (int r = 0; r < iRegions; r++)
		{
			order.push_back(std::make_pair(-sizes[r], r));
		}
		std::sort(order.begin(), order.end());

		jobQueueLog("    region dump for %s, largest first:", kUnit.getType());
		for (int n = 0; n < (int)order.size(); n++)
		{
			const int r = order[n].second;
			jobQueueLog("      region %d: %d plot(s), x %d-%d, y %d-%d, e.g. %s", r, sizes[r], minX[r], maxX[r], minY[r], maxY[r],
				plotDumpText(kMap.plotByIndex(sample[r])).c_str());

			if (sizes[r] > 20)
			{
				continue;
			}
			CvString szPlots;
			std::set<int> blocked;	// plot indices around the region its type may not stand on

			for (int i = 0; i < iNumPlots; i++)
			{
				if (region[i] != r)
				{
					continue;
				}
				const CvPlot* pPlot = kMap.plotByIndex(i);
				szPlots += " " + plotDumpText(pPlot);

				foreach_(const CvPlot* pAdj, pPlot->adjacent())
				{
					const int j = kMap.plotNum(pAdj->getX(), pAdj->getY());
					if (region[j] < 0)
					{
						blocked.insert(j);
					}
				}
			}
			jobQueueLog("        plots:%s", szPlots.c_str());

			CvString szBlocked;
			int iShown = 0;
			for (std::set<int>::const_iterator itr = blocked.begin(); itr != blocked.end() && iShown < 12; ++itr, iShown++)
			{
				const CvPlot* pPlot = kMap.plotByIndex(*itr);
				const char* szWhy = typeStandBlock(pPlot, kUnit, eTeam);
				szBlocked += CvString::format(" %s: %s;", plotDumpText(pPlot).c_str(), szWhy != NULL ? szWhy : "?");
			}
			jobQueueLog("        blocked around it (%d, first 12):%s", (int)blocked.size(), szBlocked.c_str());
		}

		// Blocked plots next to two or more regions: closing one of them would join those regions.
		CvString szSeparators;
		int iSeparators = 0;
		for (int i = 0; i < iNumPlots; i++)
		{
			if (region[i] >= 0)
			{
				continue;
			}
			const CvPlot* pPlot = kMap.plotByIndex(i);
			std::set<int> touching;

			foreach_(const CvPlot* pAdj, pPlot->adjacent())
			{
				const int r = region[kMap.plotNum(pAdj->getX(), pAdj->getY())];
				if (r >= 0)
				{
					touching.insert(r);
				}
			}
			if ((int)touching.size() < 2)
			{
				continue;
			}
			iSeparators++;
			if (iSeparators <= 30)
			{
				CvString szRegions;
				for (std::set<int>::const_iterator itr = touching.begin(); itr != touching.end(); ++itr)
				{
					szRegions += CvString::format("%s%d", szRegions.empty() ? "" : "+", *itr);
				}
				const char* szWhy = typeStandBlock(pPlot, kUnit, eTeam);
				szSeparators += CvString::format(" %s [%s]: %s;", plotDumpText(pPlot).c_str(), szRegions.c_str(), szWhy != NULL ? szWhy : "?");
			}
		}
		jobQueueLog("      separators (blocked plots touching 2+ regions): %d, first 30:%s", iSeparators, szSeparators.c_str());
	}
}

bool CvJobQueue::isBuildReachable(const CvPlot* pPlot, BuildTypes eBuild)
{
	if (pPlot == NULL || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return false;
	}
	foreach_(const UnitTypes eUnit, unitTypesWithBuild(eBuild))
	{
		const CvUnitInfo& kUnit = GC.getUnitInfo(eUnit);

		if (!isMapCategory(*pPlot, kUnit) || !isValidDomainForUnitType(pPlot, kUnit))
		{
			continue;
		}
		// An impassable tile (e.g. TERRAIN_ORBIT) needs a unit type that may enter it. Peaks are left out: teams
		// pass them with a tech or a mountain leader (CvUnit::canEnterPlot). Flying promotions are ignored here.
		if (!pPlot->isAsPeak() && pPlot->isImpassable() && !kUnit.isCanMoveImpassable())
		{
			continue;
		}
		return true;
	}
	return false;
}

bool CvJobQueue::isFillEligible(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, int iPriority) const
{
	if (pPlot == NULL || !pPlot->isRevealed(GET_PLAYER(ePlayer).getTeam(), false))
	{
		return false;
	}
	const CvJob* pOld = getJob(pPlot->getX(), pPlot->getY(), getSlotForBuild(eBuild));

	if (pOld != NULL && (pOld->getEffectBuild() != eBuild || pOld->ePriority == iPriority || !isValidJobPriority(iPriority)))
	{
		return false; // A fill never overwrites another job; the same build at another priority is re-prioritised
	}
	CvJob job;
	job.eMap = GC.getMap().getType();
	job.iX = pPlot->getX();
	job.iY = pPlot->getY();
	job.eBuild = eBuild;

	bool bPlanned = false;
	return !isJobDone(job, pPlot) && isBuildReachable(pPlot, eBuild) && canStartBuild(ePlayer, pPlot, eBuild, true)	// Chains too
		&& getSpacingConflict(pPlot, eBuild, pOld, bPlanned) == NULL;	// pOld: the same build, only re-prioritised
}

namespace
{
	// dx^2 + dy^2 <= r^2 + r: the shape of the DLL's city plot tables.
	bool isInCityShape(int iDX, int iDY, int iRadius)
	{
		return iRadius > 0 && iDX * iDX + iDY * iDY <= iRadius * iRadius + iRadius;
	}
}

const CvCity* CvJobQueue::getFillCity(PlayerTypes ePlayer, const CvPlot* pPlot, int iRadius)
{
	if (pPlot == NULL || ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS)
	{
		return NULL;
	}
	const CvCity* pCity = pPlot->getPlotCity();

	if (pCity != NULL && pCity->getOwner() == ePlayer)
	{
		return pCity;
	}
	// A click on any tile of a city's radius fills that city's radius.
	pCity = pPlot->getWorkingCity();

	if (pCity != NULL && pCity->getOwner() == ePlayer
	&& isInCityShape(dxWrap(pPlot->getX() - pCity->getX()), dyWrap(pPlot->getY() - pCity->getY()), getFillCityRadius(pCity, iRadius)))
	{
		return pCity;
	}
	const CvCity* pBest = NULL;
	int iBestDistance = MAX_INT;

	foreach_(const CvCity* pLoopCity, GET_PLAYER(ePlayer).cities())
	{
		const int iDX = dxWrap(pPlot->getX() - pLoopCity->getX());
		const int iDY = dyWrap(pPlot->getY() - pLoopCity->getY());

		if (isInCityShape(iDX, iDY, getFillCityRadius(pLoopCity, iRadius)))
		{
			const int iDistance = plotDistance(pPlot->getX(), pPlot->getY(), pLoopCity->getX(), pLoopCity->getY());

			if (iDistance < iBestDistance)
			{
				iBestDistance = iDistance;
				pBest = pLoopCity;
			}
		}
	}
	return pBest;
}

int CvJobQueue::getFillCityRadius(const CvCity* pCity, int iRadius)
{
	if (pCity == NULL)
	{
		return 0;
	}
	if (iRadius > 0)
	{
		return std::min(iRadius, JOB_FILL_MAX_RADIUS);
	}
	switch (pCity->getNumCityPlots())
	{
		case NUM_CITY_PLOTS_1:	return 1;
		case NUM_CITY_PLOTS_2:	return 2;
		default:				return 3;
	}
}

std::vector<CvPlot*> CvJobQueue::collectFillPlots(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, int iRadius,
	int iPriority, bool bSpaced) const
{
	CvJobQueueTimer kTimer(JOB_PERF_FILL);
	const std::vector<CvPlot*> candidates = collectFillCandidates(ePlayer, eMode, iX, iY, eBuild, iRadius, iPriority);
	const int iRange = getSpacingRange(eBuild);

	if (!bSpaced || iRange <= 0)
	{
		return candidates;
	}
	// In the fill's order (outwards from the click, or row by row) each kept plot blocks its range for the rest.
	// The connected fill floods through the candidates, so thinning never cuts the flood short.
	std::vector<CvPlot*> result;

	foreach_(CvPlot* pPlot, candidates)
	{
		bool bFree = true;

		foreach_(const CvPlot* pKept, result)
		{
			if (stepDistance(pPlot->getX(), pPlot->getY(), pKept->getX(), pKept->getY()) <= iRange)
			{
				bFree = false;
				break;
			}
		}
		if (bFree)
		{
			result.push_back(pPlot);
		}
	}
	return result;
}

std::vector<CvPlot*> CvJobQueue::collectFillCandidates(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, int iRadius,
	int iPriority) const
{
	std::vector<CvPlot*> result;

	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return result;
	}
	const CvMap& kMap = GC.getMap();

	if (eMode == JOB_FILL_CONNECTED)
	{
		// Breadth-first from the origin; the origin itself must be eligible.
		CvPlot* pOrigin = kMap.plot(iX, iY);

		if (!isFillEligible(ePlayer, pOrigin, eBuild, iPriority))
		{
			return result;
		}
		std::vector<bool> seen(kMap.numPlots(), false);
		seen[kMap.plotNum(iX, iY)] = true;
		result.push_back(pOrigin);

		for (size_t iNext = 0; iNext < result.size() && (int)result.size() < JOB_FILL_MAX_PLOTS; iNext++)
		{
			const CvPlot* pCurrent = result[iNext];

			for (int iDir = 0; iDir < NUM_DIRECTION_TYPES && (int)result.size() < JOB_FILL_MAX_PLOTS; iDir++)
			{
				CvPlot* pNeighbour = plotDirection(pCurrent->getX(), pCurrent->getY(), (DirectionTypes)iDir);

				if (pNeighbour == NULL)
				{
					continue;
				}
				const int iIndex = kMap.plotNum(pNeighbour->getX(), pNeighbour->getY());

				if (seen[iIndex])
				{
					continue;
				}
				seen[iIndex] = true;

				if (isFillEligible(ePlayer, pNeighbour, eBuild, iPriority))
				{
					result.push_back(pNeighbour);
				}
			}
		}
		return result;
	}

	if (eMode == JOB_FILL_CITY)
	{
		// The city's work area, same shape as the DLL's city plot tables (dx^2 + dy^2 <= r^2 + r), row by row.
		// The city the clicked tile belongs to, not only a city on the clicked tile.
		const CvCity* pCity = getFillCity(ePlayer, kMap.plot(iX, iY), iRadius);
		const int iCityRadius = getFillCityRadius(pCity, iRadius);

		for (int iDY = -iCityRadius; iDY <= iCityRadius; iDY++)
		{
			for (int iDX = -iCityRadius; iDX <= iCityRadius; iDX++)
			{
				if (!isInCityShape(iDX, iDY, iCityRadius))
				{
					continue;
				}
				CvPlot* pPlot = plotXY(pCity->getX(), pCity->getY(), iDX, iDY);

				if (pPlot != NULL && isFillEligible(ePlayer, pPlot, eBuild, iPriority))
				{
					result.push_back(pPlot);
				}
			}
		}
		return result;
	}

	// JOB_FILL_BORDERS / JOB_FILL_FULL: scan the map in index order.
	for (int i = 0; i < kMap.numPlots() && (int)result.size() < JOB_FILL_MAX_PLOTS; i++)
	{
		CvPlot* pPlot = kMap.plotByIndex(i);

		if (pPlot != NULL
		&& (eMode != JOB_FILL_BORDERS || pPlot->getOwner() == ePlayer)
		&& isFillEligible(ePlayer, pPlot, eBuild, iPriority))
		{
			result.push_back(pPlot);
		}
	}
	return result;
}

namespace
{
	CvString fillCityLogText(PlayerTypes ePlayer, const CvPlot* pPlot, int iRadius)
	{
		const CvCity* pCity = CvJobQueue::getFillCity(ePlayer, pPlot, iRadius);

		if (pCity == NULL)
		{
			return CvString(", no own city covers the tile");
		}
		return CvString::format(", city %S at (%d,%d), radius %d", pCity->getName().GetCString(), pCity->getX(), pCity->getY(),
			CvJobQueue::getFillCityRadius(pCity, iRadius));
	}
}

int CvJobQueue::fill(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, int iRadius)
{
	const std::vector<CvPlot*> plots = collectFillPlots(ePlayer, eMode, iX, iY, eBuild, iRadius, ePriority);
	static const char* const szModes[NUM_JOB_FILL_MODES] = { "connected", "within borders", "full", "city radius" };

	jobQueueLog("fill %s from (%d,%d) %s prio %d%s: %d plot(s)%s", szModes[eMode], iX, iY, jobQueueBuildName(eBuild), (int)ePriority,
		eMode == JOB_FILL_CITY ? fillCityLogText(ePlayer, GC.getMap().plot(iX, iY), iRadius).c_str() : "",
		(int)plots.size(), (int)plots.size() >= JOB_FILL_MAX_PLOTS ? " (cap reached)" : "");

	int iAdded = 0;
	foreach_(const CvPlot* pPlot, plots)
	{
		if (addJob(pPlot->getX(), pPlot->getY(), eBuild, ePriority, ePlayer))
		{
			iAdded++;
		}
	}
	return iAdded;
}

// --- Dispatcher ----------------------------------------------------------------------------------------
//
// Instead of every worker scanning (and path-searching) every job, one run assigns the jobs on the current map to
// the owner's free AUTOMATE_JOBQUEUE groups:
//   1. Count units already on each plot's work: every group of the owner that is building there or on its way to
//      build there (MISSIONAI_BUILD with missions queued) - manual workers and other automations included.
//   2. Free jobs (nobody on them) in priority order (1 first, stable): the nearest free groups by step distance
//      are tried; those that can build it (CvUnit::canBuild) get a path search, at most
//      JOB_DISPATCH_PATH_CANDIDATES per job; the one with the fewest path turns gets the job.
//      Fill first: jobs in progress take part too, and each job is filled up to "workers per job" before the
//      next one gets a worker.
//   3. Helpers: groups still free join the nearest (or most urgent) job that has 1..(workers per job - 1)
//      units, within the travel limit (same candidate limit, seen from the group).
//   4. A free job still without a worker may pull a busy job-queue group from a job of lower priority
//      (not a job's last group unless allowed; within the travel limit).
// Other busy groups keep their work. The order of everything is deterministic, so all machines agree (MP).

namespace {
	bool isPriorityBefore(const CvJob* pA, const CvJob* pB)
	{
		return pA->ePriority < pB->ePriority;
	}

	const char* groupName(const CvSelectionGroup* pGroup)
	{
		const CvUnit* pHead = pGroup->getHeadUnit();
		return pHead ? GC.getUnitInfo(pHead->getUnitType()).getType() : "?";
	}

	// A job nobody reached in step 2; its backoff waits until the run knows which groups are stuck.
	struct JobPendingBackoff
	{
		int iKey;
		const CvJob* pJob;
		int iTried;
		std::vector<int> failed;	// free group indices whose search found no path
	};
}

const CvJobAssignment* CvJobQueue::getAssignment(const CvUnit* pUnit)
{
	const int iGroup = pUnit->getGroupID();

	DispatchState& kState = m_dispatch[GC.getMap().getType()];

	if (kState.iAskedTurn != GC.getGame().getGameTurn())
	{
		kState.asked.clear();
		kState.iAskedTurn = GC.getGame().getGameTurn();
	}
	kState.asked.insert(iGroup);

	const int iTurn = GC.getGame().getGameTurn();

	if (kState.iTurn != iTurn
	|| kState.iRevision != getRevision()
	|| kState.bForceRun
	|| kState.groups.find(iGroup) == kState.groups.end())
	{
		// Within the turn, when work only went away since the last run (jobs done or removed), the plan stands
		// for the groups in it: a group with a job that still exists keeps it, a group that got nothing gets nothing now
		// either. Only a group new to the plan (e.g. its build just finished) or one whose job is gone needs a run, and
		// that run is partial. Anything else (a new turn, a job added or changed, a setting) is a full run as before.
		const bool bOnlyRemovals = kState.iTurn == iTurn && !kState.bForceRun && kState.iWorkRevision == getWorkRevision();
		bool bRun = true;

		if (bOnlyRemovals)
		{
			const std::map<int, CvJobAssignment>::const_iterator itrOwn = kState.assignments.find(iGroup);

			if (itrOwn != kState.assignments.end())
			{
				const CvJob* pOwn = getJob(itrOwn->second.iX, itrOwn->second.iY, getSlotForBuild(itrOwn->second.eBuild));
				bRun = pOwn == NULL || pOwn->eBuild != itrOwn->second.eBuild;
			}
			else if (kState.idle.find(iGroup) != kState.idle.end())
			{
				bRun = false;
			}
		}
		if (bRun)
		{
			kState.bForceRun = false;
			dispatch(pUnit->getOwner(), bOnlyRemovals);
		}
		// A group that was not free at this run (e.g. still had a build running) gets nothing until the next change,
		// instead of triggering a new run on every call.
		kState.groups.insert(iGroup);
	}
	const std::map<int, CvJobAssignment>::const_iterator itr = kState.assignments.find(iGroup);
	return (itr == kState.assignments.end()) ? NULL : &itr->second;
}

void CvJobQueue::dispatch(PlayerTypes ePlayer, bool bPartial)
{
	PROFILE_FUNC();
	CvJobQueueTimer kTimer(JOB_PERF_DISPATCH);

	const CvPlayer& kOwner = GET_PLAYER(ePlayer);
	const CvMap& kMap = GC.getMap();

	pruneFinished();	// may bump the revision - read it afterwards

	DispatchState& kState = m_dispatch[kMap.getType()];
	const int iTurn = GC.getGame().getGameTurn();
	// A partial run keeps every assignment whose job still exists and leaves the groups that got nothing idle;
	// it plans the groups that are new to the plan or lost their job.
	std::set<int> stayIdle;

	if (bPartial)
	{
		stayIdle.swap(kState.idle);
		for (std::map<int, CvJobAssignment>::iterator itr = kState.assignments.begin(); itr != kState.assignments.end(); )
		{
			const CvJob* pAssigned = getJob(itr->second.iX, itr->second.iY, getSlotForBuild(itr->second.eBuild));

			if (pAssigned != NULL && pAssigned->eBuild == itr->second.eBuild)
			{
				++itr;
			}
			else
			{
				kState.assignments.erase(itr++);
			}
		}
		kState.idle = stayIdle;	// they stay idle; this run adds its own idle groups
	}
	else
	{
		kState.assignments.clear();
		kState.groups.clear();
		kState.idle.clear();
	}
	kState.iTurn = iTurn;
	kState.iRevision = getRevision();
	kState.iWorkRevision = getWorkRevision();

	if (kState.iPathTurn != iTurn)
	{
		kState.paths.clear();	// Units moved, borders and techs may have changed
		kState.iPathTurn = iTurn;
	}

	const int iMaxWorkers = getSetting(JOB_SETTING_WORKERS_PER_JOB);

	// 1. Busy units per plot, free job-queue groups.
	std::map<int, int> workersAt;	// plot index -> units working there
	std::vector<CvSelectionGroup*> freeGroups;
	int iBusyGroups = 0;
	std::map<UnitTypes, int> workforce;	// Queue worker units per type, free and busy
	std::map<int, int> groupsAt;		// Plot index -> groups working there (any automation, manual too)
	std::vector<CvSelectionGroup*> busyQueueGroups;	// Job-queue groups at work - the ones a pull may take
	int iOnWater = 0;	// Free groups on a water tile, left to step onto land first

	foreach_(CvSelectionGroup* pGroup, kOwner.groups())
	{
		const CvUnit* pHead = pGroup->getHeadUnit();
		const CvPlot* pGroupPlot = pGroup->plot();

		if (pHead == NULL || pGroupPlot == NULL)
		{
			continue;
		}
		const CvPlot* pWorkPlot = NULL;

		if (pHead->getBuildType() != NO_BUILD)
		{
			pWorkPlot = pGroupPlot;
		}
		else if (pGroup->getLengthMissionQueue() > 0 && pGroup->AI_getMissionAIType() == MISSIONAI_BUILD)
		{
			pWorkPlot = pGroup->AI_getMissionAIPlot();
		}
		if (pWorkPlot != NULL)
		{
			workersAt[kMap.plotNum(pWorkPlot->getX(), pWorkPlot->getY())] += pGroup->getNumUnits();
			groupsAt[kMap.plotNum(pWorkPlot->getX(), pWorkPlot->getY())]++;
			if (pGroup->getAutomateType() == AUTOMATE_JOBQUEUE)
			{
				busyQueueGroups.push_back(pGroup);
				iBusyGroups++;
				foreach_(const CvUnit* pUnit, pGroup->units())
				{
					workforce[pUnit->getUnitType()]++;
				}
			}
			continue;
		}
		// Free: a queue group without missions, or one on its way to a city to wait in - a job stops that walk.
		if (pGroup->getAutomateType() == AUTOMATE_JOBQUEUE
		&& (pGroup->getLengthMissionQueue() == 0 || pGroup->AI_getMissionAIType() == MISSIONAI_JOBQUEUE_PARK))
		{
			foreach_(const CvUnit* pUnit, pGroup->units())
			{
				workforce[pUnit->getUnitType()]++;
			}
			const std::map<int, int>::const_iterator itrStuck = kState.stuckTurn.find(pGroup->getID());

			if (itrStuck != kState.stuckTurn.end() && itrStuck->second == iTurn)
			{
				kState.groups.insert(pGroup->getID());	// Stuck this turn - no job, no run for it
				continue;
			}
			if (shouldStepOntoLand(pHead))
			{
				iOnWater++;	// Steps onto land first, then asks (and a run plans it from there)
				continue;
			}
			if (bPartial)
			{
				// A kept assignment counts at its job like a busy group; an idle group stays out of the run
				const std::map<int, CvJobAssignment>::const_iterator itrKept = kState.assignments.find(pGroup->getID());

				if (itrKept != kState.assignments.end())
				{
					workersAt[kMap.plotNum(itrKept->second.iX, itrKept->second.iY)] += pGroup->getNumUnits();
					continue;
				}
				if (stayIdle.find(pGroup->getID()) != stayIdle.end())
				{
					continue;
				}
			}
			freeGroups.push_back(pGroup);
			kState.groups.insert(pGroup->getID());
		}
	}

	std::vector<const CvJob*> jobs = getOrderedJobs(ePlayer);	// Priority, then the tie-breakers

	// Per-job info is rebuilt for the jobs that exist now; only the backoff carries over. A job's backoff ends
	// when the queue has more units of a type that has its build than at the last run (new or switched units may
	// reach what the others could not). Per type, so a new asteroid does not restart the maglev searches;
	// counted in units, so a stack that splits into more groups brings no new reach.
	std::map<int, CvJobDispatchInfo> oldInfo;
	oldInfo.swap(kState.jobs);
	std::set<UnitTypes> grown;	// types with more queue units than at the last run

	for (std::map<UnitTypes, int>::const_iterator itr = workforce.begin(); itr != workforce.end(); ++itr)
	{
		const std::map<UnitTypes, int>::const_iterator itrOld = kState.workforce.find(itr->first);

		if (itrOld == kState.workforce.end() || itr->second > itrOld->second)
		{
			grown.insert(itr->first);
		}
	}
	kState.workforce.swap(workforce);
	int iBackoffsEnded = 0;

	foreach_(const CvJob* pJob, jobs)
	{
		const int iKey = dispatchKey(pJob->iX, pJob->iY, pJob->getSlot());
		CvJobDispatchInfo kInfo;
		const std::map<int, CvJobDispatchInfo>::const_iterator itrOld = oldInfo.find(iKey);

		if (bPartial && itrOld != oldInfo.end())
		{
			kInfo = itrOld->second;	// The last full run's verdict stands; this run only adds assignments
		}
		else if (itrOld != oldInfo.end() && itrOld->second.iFails > 0)
		{
			bool bNewReach = false;

			foreach_(const UnitTypes eType, unitTypesWithBuild(pJob->eBuild))
			{
				if (grown.find(eType) != grown.end())
				{
					bNewReach = true;
					break;
				}
			}
			if (bNewReach)
			{
				iBackoffsEnded++;
			}
			else
			{
				kInfo.iFails = itrOld->second.iFails;
				kInfo.iRetryTurn = itrOld->second.iRetryTurn;
			}
		}
		kState.jobs[iKey] = kInfo;
	}
	if (iBackoffsEnded > 0)
	{
		jobQueueLog("  %d job(s) retried now: more queue units of a type that has their build", iBackoffsEnded);
	}
	// A job too close to an improvement of its family (built, or a queued job that wins) is not worked - the
	// game would refuse the build, or the winner's completion would make it fail. The Jobs view shows it as an error.
	int iSpacing = 0;
	{
		std::vector<const CvJob*> open;

		foreach_(const CvJob* pJob, jobs)
		{
			bool bPlanned = false;
			const CvPlot* pConflict = NULL;

			// Jobs only went away since the last run, which ends conflicts but starts none - a partial run checks
			// just the jobs that were too close then (their winner may be the job that is gone).
			JobDispatchResultTypes& eWas = kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())].eResult;

			if (!bPartial || eWas == JOB_RESULT_SPACING)
			{
				pConflict = getSpacingConflict(kMap.plot(pJob->iX, pJob->iY), pJob->eBuild, pJob, bPlanned);

				if (pConflict == NULL && bPartial)
				{
					eWas = JOB_RESULT_NONE;
				}
			}
			if (pConflict != NULL)
			{
				kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())].eResult = JOB_RESULT_SPACING;
				iSpacing++;
				jobQueueLog("  (%d,%d) %s: too close to the %s one at (%d,%d) - not dispatched", pJob->iX, pJob->iY,
					jobQueueBuildName(pJob->eBuild), bPlanned ? "queued" : "built", pConflict->getX(), pConflict->getY());
				continue;
			}
			open.push_back(pJob);
		}
		jobs.swap(open);
	}
	// An improvement job queued after a terrain or vegetation job on its tile waits for it - not dispatched, not a
	// failure. Once that job is gone it is an ordinary job again ("no free worker can build it" if it still cannot).
	int iWaiting = 0;
	std::vector<const CvJob*> waitingJobs;	// In dispatch order
	{
		std::vector<const CvJob*> open;

		foreach_(const CvJob* pJob, jobs)
		{
			// A partial run checks just the jobs that were waiting (the terrain job may be the one that is done)
			JobDispatchResultTypes& eWas = kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())].eResult;

			if ((!bPartial || eWas == JOB_RESULT_WAITING) && isWaitingForTile(ePlayer, *pJob))
			{
				eWas = JOB_RESULT_WAITING;
				iWaiting++;
				waitingJobs.push_back(pJob);
				continue;
			}
			if (eWas == JOB_RESULT_WAITING)
			{
				eWas = JOB_RESULT_NONE;	// partial run: no longer waiting
			}
			open.push_back(pJob);
		}
		jobs.swap(open);
	}
	int iNoPath = 0;
	int iNoWorker = 0;
	int iBackoff = 0;
	int iUnreachable = 0;
	int iOtherRegion = 0;	// Candidates skipped without a path search

	std::vector<bool> taken(freeGroups.size(), false);
	int iFree = (int)freeGroups.size();
	int iAssigned = 0;
	int iHelpers = 0;
	int iPaths = 0;
	int iPathsSaved = 0;	// Searches answered from this turn's earlier results
	int iFreeJobs = 0;

	// Tries a group on a job plot: canBuild, enemy, path. Returns the path turns, or -1.
	#define JQ_TRY_GROUP(pGroup, pPlot, eBuild, iTurnsOut) \
		{ \
			iTurnsOut = -1; \
			const CvUnit* pTryHead = (pGroup)->getHeadUnit(); \
			if (pTryHead->atPlot(pPlot)) \
			{ \
				iTurnsOut = 0; \
			} \
			else if (!(pPlot)->isVisibleEnemyUnit(pTryHead)) \
			{ \
				const DispatchState::PathKey kPathKey(std::make_pair( \
					(pGroup)->getNumUnits() == 1 ? -1 - (int)pTryHead->getUnitType() : (pGroup)->getID(), \
					pTryHead->movesLeft() * 8192 + pTryHead->maxMoves()), \
					std::make_pair(kMap.plotNum((pGroup)->getX(), (pGroup)->getY()), kMap.plotNum((pPlot)->getX(), (pPlot)->getY()))); \
				const std::map<DispatchState::PathKey, int>::const_iterator itrPath = kState.paths.find(kPathKey); \
				if (itrPath != kState.paths.end()) \
				{ \
					iTurnsOut = itrPath->second; \
					iPathsSaved++; \
				} \
				else \
				{ \
					int iPathTurns = 0; \
					iPaths++; \
					CvJobQueueTimer kPathTimer(JOB_PERF_PATH); \
					if (pTryHead->generatePath((pPlot), MOVE_NO_ENEMY_TERRITORY, false, &iPathTurns)) \
					{ \
						iTurnsOut = iPathTurns; \
					} \
					kState.paths[kPathKey] = iTurnsOut; \
				} \
			} \
		}

	// Helpers and overflow pick their target without a path search - the reach region already holds it,
	// and in the logs (T2697-T2704, ~6700 such searches) none found no path and 9 were beyond the travel limit. The
	// group's own move checks the path; if it fails (noteMoveFailed) the group is searched as before from then on.
	// iTurnsOut: 0 = here or presumed reachable, -1 = enemy on the plot; bEstimatedOut: no search was done.
	int iUnsearched = 0;
	#define JQ_REACH_GROUP(pGroup, pPlot, eBuild, iTurnsOut, bEstimatedOut) \
		{ \
			bEstimatedOut = false; \
			if (kState.verifyPaths.find((pGroup)->getID()) != kState.verifyPaths.end()) \
			{ \
				JQ_TRY_GROUP(pGroup, pPlot, eBuild, iTurnsOut); \
			} \
			else if ((pGroup)->getHeadUnit()->atPlot(pPlot)) \
			{ \
				iTurnsOut = 0; \
			} \
			else \
			{ \
				iTurnsOut = (pPlot)->isVisibleEnemyUnit((pGroup)->getHeadUnit()) ? -1 : 0; \
				bEstimatedOut = true; \
			} \
		}

	// Units at work per plot before this run assigns anyone: which busy groups are beyond "workers per job".
	std::map<int, int> busyWorkersAt(workersAt);
	const bool bOverflow = getSetting(JOB_SETTING_OVERFLOW) != 0;

	// 2. Jobs in dispatch order. Breadth first: each free job gets its first worker. Fill first: jobs in progress
	//    take part too, and each job gets workers up to iMaxWorkers before the next one gets any.
	const bool bFillFirst = getSetting(JOB_SETTING_DISPATCH_MODE) == JOB_DISPATCH_FILL_FIRST;
	const bool bMostUrgent = getSetting(JOB_SETTING_HELPER_TARGET) == JOB_HELPERS_MOST_URGENT;
	const int iHelperMaxTurns = getSetting(JOB_SETTING_HELPER_MAX_TURNS);
	int iTooFar = 0;	// Extra workers that had a path, but a longer one than the travel limit
	// (group ID, (build, the group type's reach region at the job)) whose path search failed in this run: that
	// group is presumed to fail for the other jobs of the build in that region too - for this run only, no backoff.
	// Presumed only after the second failure in the run - one odd job (or start plot) no longer strands a group.
	std::map<std::pair<int, std::pair<int, int> >, int> presumedNoPath;	// key -> failed searches in this run
	int iPresumed = 0;		// candidates skipped that way
	int iPresumedJobs = 0;	// jobs left without a worker only because of it
	// Per free group, searches in step 2 that found a path / found none (cached answers included), and per unit
	// type how often one was found. A group whose every search failed (2+) while groups of its type found paths is stuck
	// where it stands: its failures put no job on backoff, and it gets no job this turn.
	std::vector<int> groupPathOK(freeGroups.size(), 0);
	std::vector<int> groupPathFail(freeGroups.size(), 0);
	std::vector<int> groupFirstFail(freeGroups.size(), -1);	// plot index of its first failed target
	std::map<UnitTypes, int> typePathOK;
	std::vector<JobPendingBackoff> pendingBackoffs;
	int iStuck = 0;
	int iStuckJobs = 0;		// jobs that only stuck groups had tried - no backoff
	// Per build, the free groups whose head unit has it at all (CvUnit::hasBuild - canBuild's first test, so a
	// group without it was skipped before its path search anyway). Filled when the first job of the build comes up.
	// A job that no free group has the build for no longer builds and sorts a candidate list of every free group and
	// calls canBuild on each; the candidates, their order and every result stay the same.
	std::vector<std::vector<int> > freeWithBuild(GC.getNumBuildInfos());
	std::vector<bool> freeWithBuildKnown(GC.getNumBuildInfos(), false);
	// Per free group, its type's reach regions and the region it stands in, read once per run; NULL = no
	// filter (flying, or standing where its type may not - see isInReachRegion). Checked before a group becomes a
	// candidate, so a group on another body or island costs no distance, sort or canBuild (T2543: idle lunar and Venus
	// workers made 12,191 such pairs in one run). Same groups are skipped as before, only earlier.
	std::vector<const std::vector<int>*> groupRegionMap(freeGroups.size(), (const std::vector<int>*)NULL);
	std::vector<int> groupRegion(freeGroups.size(), -1);

	for (int i = 0; i < (int)freeGroups.size(); i++)
	{
		const CvUnit* pHead = freeGroups[i]->getHeadUnit();

		if (!pHead->canFliesToMove())
		{
			const int iFrom = getReachRegion(ePlayer, pHead->getUnitType(), freeGroups[i]->plot());

			if (iFrom >= 0)
			{
				groupRegion[i] = iFrom;
				groupRegionMap[i] = &kState.regions[pHead->getUnitType()];	// std::map: stays valid while others are added
			}
		}
	}

	foreach_(const CvJob* pJob, jobs)
	{
		if (iFree == 0)
		{
			break;
		}
		CvPlot* pPlot = kMap.plot(pJob->iX, pJob->iY);

		if (pPlot == NULL)
		{
			continue;
		}
		const int iPlotIndex = kMap.plotNum(pJob->iX, pJob->iY);
		const bool bInProgress = workersAt[iPlotIndex] > 0;

		if (bInProgress && (!bFillFirst || workersAt[iPlotIndex] >= iMaxWorkers))
		{
			continue;
		}
		CvJobDispatchInfo& kInfo = kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())];

		if (!bInProgress)
		{
			if (!isBuildReachable(pPlot, pJob->eBuild))
			{
				kInfo.eResult = JOB_RESULT_UNREACHABLE;	// No unit type can ever work it - not worth a path search
				iUnreachable++;
				continue;
			}
			if (kInfo.iRetryTurn > iTurn)
			{
				kInfo.eResult = JOB_RESULT_BACKOFF;
				iBackoff++;
				continue;
			}
			iFreeJobs++;
		}
		// bFirst: the job's first worker (no travel limit, result and backoff bookkeeping); else an extra worker.
		bool bFirst = !bInProgress;

		if (!freeWithBuildKnown[pJob->eBuild])
		{
			freeWithBuildKnown[pJob->eBuild] = true;
			for (int i = 0; i < (int)freeGroups.size(); i++)
			{
				if (freeGroups[i]->getHeadUnit()->hasBuild(pJob->eBuild))
				{
					freeWithBuild[pJob->eBuild].push_back(i);	// ascending index, like the full scan
				}
			}
		}
		const std::vector<int>& kWithBuild = freeWithBuild[pJob->eBuild];

		while (iFree > 0 && workersAt[iPlotIndex] < (bFirst ? 1 : iMaxWorkers))
		{
			std::vector<std::pair<int, int> > candidates;	// (step distance, free group index) - sorts deterministically
			for (int n = 0; n < (int)kWithBuild.size(); n++)
			{
				const int i = kWithBuild[n];

				if (!taken[i])
				{
					if (groupRegionMap[i] != NULL && (*groupRegionMap[i])[iPlotIndex] != groupRegion[i])
					{
						iOtherRegion++;	// On another body or island for its type
						continue;
					}
					const CvPlot* pFrom = freeGroups[i]->plot();
					candidates.push_back(std::make_pair(stepDistance(pFrom->getX(), pFrom->getY(), pJob->iX, pJob->iY), i));
				}
			}
			std::sort(candidates.begin(), candidates.end());

			int iBest = -1;
			int iBestTurns = MAX_INT;
			bool bBestEstimated = false;
			int iTried = 0;
			int iPresumedHere = 0;
			std::vector<int> failedHere;

			for (int c = 0; c < (int)candidates.size() && iTried < JOB_DISPATCH_PATH_CANDIDATES; c++)
			{
				CvSelectionGroup* pGroup = freeGroups[candidates[c].second];

				if (!pGroup->getHeadUnit()->canBuild(pPlot, pJob->eBuild))
				{
					continue;	// does not count against the path limit (the region was checked above)
				}
				const std::pair<int, std::pair<int, int> > kPresumeKey(pGroup->getID(),
					std::make_pair((int)pJob->eBuild, getReachRegion(pGroup->getOwner(), pGroup->getHeadUnit()->getUnitType(), pPlot)));

				const std::map<std::pair<int, std::pair<int, int> >, int>::const_iterator itrPresumed = presumedNoPath.find(kPresumeKey);

				if (itrPresumed != presumedNoPath.end() && itrPresumed->second >= 2)
				{
					iPresumed++;	// Failed for this build in this region already this run - no search, not a try
					iPresumedHere++;
					continue;
				}
				iTried++;
				int iTurns;
				bool bEstimated = false;

				if (bFirst)
				{
					JQ_TRY_GROUP(pGroup, pPlot, pJob->eBuild, iTurns);
				}
				else
				{
					// A job's extra workers (fill first) are picked like helpers - the nearest that can build it, no search
					JQ_REACH_GROUP(pGroup, pPlot, pJob->eBuild, iTurns, bEstimated);
				}
				if (iTurns < 0 && !pPlot->isVisibleEnemyUnit(pGroup->getHeadUnit()))
				{
					presumedNoPath[kPresumeKey]++;	// (an enemy on the job plot is the job's problem, not the region's)
				}
				if (!bEstimated)
				{
					const int iCand = candidates[c].second;

					if (iTurns >= 0)
					{
						groupPathOK[iCand]++;
						typePathOK[pGroup->getHeadUnit()->getUnitType()]++;
					}
					else if (!pPlot->isVisibleEnemyUnit(pGroup->getHeadUnit()))
					{
						groupPathFail[iCand]++;
						failedHere.push_back(iCand);
						if (groupFirstFail[iCand] < 0)
						{
							groupFirstFail[iCand] = iPlotIndex;
						}
					}
				}
				if (s_bDetailedLog)
				{
					jobQueueLog("    (%d,%d) %s p%d%s: %s #%d at (%d,%d), %d step(s) away -> %s", pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild),
						(int)pJob->ePriority, bFirst ? "" : " (extra)", groupName(pGroup), pGroup->getHeadUnit()->getID(), pGroup->getX(), pGroup->getY(),
						candidates[c].first, iTurns < 0 ? "no path / enemy" : bEstimated ? "no path search"
						: CvString::format("%d turn(s)", iTurns).c_str());
				}
				if (!bFirst && iHelperMaxTurns > 0 && iTurns > iHelperMaxTurns)
				{
					iTooFar++;
					continue;
				}
				if (iTurns >= 0 && iTurns < iBestTurns)
				{
					iBest = candidates[c].second;
					iBestTurns = iTurns;
					bBestEstimated = bEstimated;
					if (bEstimated)
					{
						break;	// The nearest one, not the quickest of three
					}
				}
			}
			if (bFirst && !bPartial)
			{
				kInfo.iTried = iTried;
			}
			if (iBest < 0)
			{
				if (!bFirst || bPartial)
				{
					break;	// no further worker for this job; the job keeps the ones it has (partial: and its verdict)
				}
				if (iTried == 0 && iPresumedHere > 0)
				{
					// Only presumed failures - no backoff, the next run tries it again.
					kInfo.eResult = JOB_RESULT_NO_PATH;
					iPresumedJobs++;
				}
				else if (iTried == 0)
				{
					kInfo.eResult = JOB_RESULT_NO_WORKER;
					iNoWorker++;
				}
				else
				{
					// Skipped for 1, 2, 4, then 8 turns - decided after this step (not if only stuck groups failed)
					kInfo.eResult = JOB_RESULT_NO_PATH;
					iNoPath++;
					JobPendingBackoff kPending;
					kPending.iKey = dispatchKey(pJob->iX, pJob->iY, pJob->getSlot());
					kPending.pJob = pJob;
					kPending.iTried = iTried;
					kPending.failed = failedHere;
					pendingBackoffs.push_back(kPending);
				}
				break;
			}
			if (bFirst)
			{
				kInfo.eResult = JOB_RESULT_ASSIGNED;
				kInfo.iFails = 0;
				kInfo.iRetryTurn = -1;
			}
			CvSelectionGroup* pBest = freeGroups[iBest];
			CvJobAssignment kAssignment;
			kAssignment.iX = pJob->iX;
			kAssignment.iY = pJob->iY;
			kAssignment.eBuild = pJob->eBuild;
			kAssignment.ePriority = pJob->ePriority;
			kAssignment.iTurns = bBestEstimated ? -1 : iBestTurns;
			kAssignment.bHelper = !bFirst;
			kState.assignments[pBest->getID()] = kAssignment;
			taken[iBest] = true;
			iFree--;
			wakeAssigned(pBest);
			workersAt[iPlotIndex] += pBest->getNumUnits();

			if (bFirst)
			{
				iAssigned++;
			}
			else
			{
				iHelpers++;
				if (bBestEstimated)
				{
					iUnsearched++;
				}
				if (s_bDetailedLog)
				{
					jobQueueLog("    fill: %s #%d -> (%d,%d) %s, %s", groupName(pBest), pBest->getHeadUnit()->getID(),
						pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild),
						bBestEstimated ? "no path search" : CvString::format("%d turn(s)", iBestTurns).c_str());
				}
			}
			if (!bFillFirst)
			{
				break;
			}
			bFirst = false;
		}
	}

	// Groups whose every search failed while their type found paths are stuck; then the backoffs of step 2.
	std::vector<bool> stuck(freeGroups.size(), false);

	for (int i = 0; i < (int)freeGroups.size(); i++)
	{
		if (groupPathOK[i] > 0 || groupPathFail[i] < 2 || typePathOK[freeGroups[i]->getHeadUnit()->getUnitType()] == 0)
		{
			continue;
		}
		CvSelectionGroup* pGroup = freeGroups[i];
		stuck[i] = true;
		iStuck++;
		kState.stuckTurn[pGroup->getID()] = iTurn;
		jobQueueLog("  %s #%d at (%d,%d): stuck - %d path search(es) failed and none found one, while other %s did; no job this turn",
			groupName(pGroup), pGroup->getHeadUnit()->getID(), pGroup->getX(), pGroup->getY(), groupPathFail[i], groupName(pGroup));
		logGroupDiagnosis(pGroup, groupFirstFail[i] >= 0 ? kMap.plotByIndex(groupFirstFail[i]) : NULL, "stuck");
		if (!taken[i])
		{
			taken[i] = true;	// out of the helpers, overflow and pulls of this run
			iFree--;
			kState.idle.insert(pGroup->getID());
		}
	}
	for (int p = 0; p < (int)pendingBackoffs.size(); p++)
	{
		const JobPendingBackoff& kPending = pendingBackoffs[p];
		const CvJob* pJob = kPending.pJob;
		CvJobDispatchInfo& kInfo = kState.jobs[kPending.iKey];
		int iRealFails = 0;

		for (int f = 0; f < (int)kPending.failed.size(); f++)
		{
			iRealFails += stuck[kPending.failed[f]] ? 0 : 1;
		}
		if (!kPending.failed.empty() && iRealFails == 0)
		{
			iNoPath--;
			iStuckJobs++;
			jobQueueLog("  (%d,%d) %s p%d: only stuck worker(s) tried it - no backoff, tried again next run",
				pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild), (int)pJob->ePriority);
			continue;
		}
		kInfo.iFails++;
		const int iSkip = std::min(JOB_BACKOFF_MAX_TURNS, 1 << std::min(kInfo.iFails - 1, 4));
		kInfo.iRetryTurn = iTurn + 1 + iSkip;
		jobQueueLog("  (%d,%d) %s p%d: none of %d tried worker(s) reached it (%d time(s) in a row) - skipped until T%d",
			pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild), (int)pJob->ePriority, kPending.iTried, kInfo.iFails, kInfo.iRetryTurn);
	}

	// 3. Helpers: groups still free join a job that has room - the nearest one, or the first one in
	//    dispatch order that the group reaches; never one further away than the travel limit. Fill first has
	//    offered every job already, so this only finds work for groups that could not build those.
	if (iMaxWorkers > 1)
	{
		for (int i = 0; i < (int)freeGroups.size() && iFree > 0; i++)
		{
			if (taken[i])
			{
				continue;
			}
			CvSelectionGroup* pGroup = freeGroups[i];
			const CvPlot* pFrom = pGroup->plot();

			std::vector<std::pair<int, int> > candidates;	// (step distance or dispatch rank, job index)
			for (int j = 0; j < (int)jobs.size(); j++)
			{
				const int iJobPlot = kMap.plotNum(jobs[j]->iX, jobs[j]->iY);

				if (groupRegionMap[i] != NULL && (*groupRegionMap[i])[iJobPlot] != groupRegion[i])
				{
					continue;	// Another body or island for its type
				}
				const int iWorkers = workersAt[iJobPlot];

				if (iWorkers >= 1 && iWorkers < iMaxWorkers && pGroup->getHeadUnit()->hasBuild(jobs[j]->eBuild))
				{
					candidates.push_back(std::make_pair(bMostUrgent ? j : stepDistance(pFrom->getX(), pFrom->getY(), jobs[j]->iX, jobs[j]->iY), j));
				}
			}
			std::sort(candidates.begin(), candidates.end());

			int iBest = -1;
			int iBestTurns = MAX_INT;
			bool bBestEstimated = false;
			int iTried = 0;

			for (int c = 0; c < (int)candidates.size() && iTried < JOB_DISPATCH_PATH_CANDIDATES; c++)
			{
				const CvJob* pJob = jobs[candidates[c].second];
				CvPlot* pPlot = kMap.plot(pJob->iX, pJob->iY);

				if (pPlot == NULL || !pGroup->getHeadUnit()->canBuild(pPlot, pJob->eBuild))
				{
					continue;
				}
				iTried++;
				int iTurns;
				bool bEstimated;
				JQ_REACH_GROUP(pGroup, pPlot, pJob->eBuild, iTurns, bEstimated);

				if (iTurns >= 0 && iHelperMaxTurns > 0 && iTurns > iHelperMaxTurns)
				{
					iTooFar++;
					continue;
				}
				if (iTurns >= 0 && iTurns < iBestTurns)
				{
					iBest = candidates[c].second;
					iBestTurns = iTurns;
					bBestEstimated = bEstimated;
					if (bMostUrgent || bEstimated)
					{
						break;	// The most urgent job it reaches, not the quickest of the three (or the first unsearched)
					}
				}
			}
			if (iBest < 0)
			{
				continue;
			}
			const CvJob* pJob = jobs[iBest];
			CvJobAssignment kAssignment;
			kAssignment.iX = pJob->iX;
			kAssignment.iY = pJob->iY;
			kAssignment.eBuild = pJob->eBuild;
			kAssignment.ePriority = pJob->ePriority;
			kAssignment.iTurns = bBestEstimated ? -1 : iBestTurns;
			kAssignment.bHelper = true;
			kState.assignments[pGroup->getID()] = kAssignment;
			taken[i] = true;
			iFree--;
			iHelpers++;
			if (bBestEstimated)
			{
				iUnsearched++;
			}
			wakeAssigned(pGroup);
			workersAt[kMap.plotNum(pJob->iX, pJob->iY)] += pGroup->getNumUnits();

			if (s_bDetailedLog)
			{
				jobQueueLog("    helper: %s #%d -> (%d,%d) %s, %s", groupName(pGroup), pGroup->getHeadUnit()->getID(),
					pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild),
					bBestEstimated ? "no path search" : CvString::format("%d turn(s)", iBestTurns).c_str());
			}
		}
	}

	// A full run lets each waiting job (dispatch order) reserve up to "workers per job" of the groups still
	// idle after the helpers - the nearest by step distance that have the build, in the job's reach region, no path
	// search. Such a group waits in the own city nearest to that job (findParkingCity), so it is close by once the job is
	// free. Before the overflow step, which leaves reserved groups alone.
	int iReserved = 0;
	int iReservedJobs = 0;

	std::vector<bool> reserved(freeGroups.size(), false);

	if (!bPartial)
	{
		kState.parkNear.clear();

		for (int w = 0; w < (int)waitingJobs.size() && iReserved < iFree; w++)
		{
			const CvJob* pJob = waitingJobs[w];
			const int iPlotIndex = kMap.plotNum(pJob->iX, pJob->iY);

			if (!freeWithBuildKnown[pJob->eBuild])
			{
				freeWithBuildKnown[pJob->eBuild] = true;
				for (int i = 0; i < (int)freeGroups.size(); i++)
				{
					if (freeGroups[i]->getHeadUnit()->hasBuild(pJob->eBuild))
					{
						freeWithBuild[pJob->eBuild].push_back(i);
					}
				}
			}
			std::vector<std::pair<int, int> > candidates;	// (step distance, free group index)

			foreach_(const int i, freeWithBuild[pJob->eBuild])
			{
				if (taken[i] || reserved[i]
				|| (groupRegionMap[i] != NULL && (*groupRegionMap[i])[iPlotIndex] != groupRegion[i]))
				{
					continue;
				}
				candidates.push_back(std::make_pair(stepDistance(freeGroups[i]->getX(), freeGroups[i]->getY(), pJob->iX, pJob->iY), i));
			}
			if (candidates.empty())
			{
				continue;
			}
			std::sort(candidates.begin(), candidates.end());
			iReservedJobs++;

			for (int c = 0; c < (int)candidates.size() && c < iMaxWorkers; c++)
			{
				reserved[candidates[c].second] = true;
				kState.parkNear[freeGroups[candidates[c].second]->getID()] = iPlotIndex;
				iReserved++;
			}
			if (s_bDetailedLog)
			{
				jobQueueLog("    waiting (%d,%d) %s: %d idle group(s) reserved, nearest %s at %d step(s)", pJob->iX, pJob->iY,
					jobQueueBuildName(pJob->eBuild), std::min((int)candidates.size(), iMaxWorkers), groupName(freeGroups[candidates[0].second]),
					candidates[0].first);
			}
		}
	}

	// 3b. Overflow (off by default): groups still free once every job they can work has "workers per job"
	//     join a job in progress anyway, so no queue worker idles while there is work. The job with the fewest
	//     workers first, so the extra workers spread out; among those the helper target's order (nearest / most
	//     urgent). The first of them the group reaches within the travel limit. Both dispatch modes, after the helpers.
	int iOverflow = 0;

	if (bOverflow)
	{
		for (int i = 0; i < (int)freeGroups.size() && iFree > 0; i++)
		{
			if (taken[i] || reserved[i])	// A group reserved for a waiting job keeps waiting near it
			{
				continue;
			}
			CvSelectionGroup* pGroup = freeGroups[i];
			const CvPlot* pFrom = pGroup->plot();

			std::vector<std::pair<std::pair<int, int>, int> > candidates;	// ((units there, distance or rank), job index)
			for (int j = 0; j < (int)jobs.size(); j++)
			{
				const int iJobPlot = kMap.plotNum(jobs[j]->iX, jobs[j]->iY);

				if (groupRegionMap[i] != NULL && (*groupRegionMap[i])[iJobPlot] != groupRegion[i])
				{
					continue;	// Another body or island for its type
				}
				const int iWorkers = workersAt[iJobPlot];

				if (iWorkers >= 1 && iWorkers < JOB_OVERFLOW_CAP_FACTOR * iMaxWorkers && pGroup->getHeadUnit()->hasBuild(jobs[j]->eBuild))
				{
					candidates.push_back(std::make_pair(std::make_pair(iWorkers,
						bMostUrgent ? j : stepDistance(pFrom->getX(), pFrom->getY(), jobs[j]->iX, jobs[j]->iY)), j));
				}
			}
			std::sort(candidates.begin(), candidates.end());

			int iBest = -1;
			int iBestTurns = MAX_INT;
			bool bBestEstimated = false;
			int iTried = 0;

			for (int c = 0; c < (int)candidates.size() && iTried < JOB_DISPATCH_PATH_CANDIDATES; c++)
			{
				const CvJob* pJob = jobs[candidates[c].second];
				CvPlot* pPlot = kMap.plot(pJob->iX, pJob->iY);

				if (pPlot == NULL || !pGroup->getHeadUnit()->canBuild(pPlot, pJob->eBuild))
				{
					continue;
				}
				iTried++;
				int iTurns;
				bool bEstimated;
				JQ_REACH_GROUP(pGroup, pPlot, pJob->eBuild, iTurns, bEstimated);

				if (iTurns < 0)
				{
					continue;
				}
				if (iHelperMaxTurns > 0 && iTurns > iHelperMaxTurns)
				{
					iTooFar++;
					continue;
				}
				iBest = candidates[c].second;	// the first reachable one in the order above
				iBestTurns = iTurns;
				bBestEstimated = bEstimated;
				break;
			}
			if (iBest < 0)
			{
				continue;
			}
			const CvJob* pJob = jobs[iBest];
			CvJobAssignment kAssignment;
			kAssignment.iX = pJob->iX;
			kAssignment.iY = pJob->iY;
			kAssignment.eBuild = pJob->eBuild;
			kAssignment.ePriority = pJob->ePriority;
			kAssignment.iTurns = bBestEstimated ? -1 : iBestTurns;
			kAssignment.bHelper = true;
			kState.assignments[pGroup->getID()] = kAssignment;
			taken[i] = true;
			iFree--;
			iHelpers++;
			iOverflow++;
			if (bBestEstimated)
			{
				iUnsearched++;
			}
			wakeAssigned(pGroup);
			workersAt[kMap.plotNum(pJob->iX, pJob->iY)] += pGroup->getNumUnits();

			if (s_bDetailedLog)
			{
				jobQueueLog("    overflow: %s #%d -> (%d,%d) %s, %s, %d unit(s) there now", groupName(pGroup),
					pGroup->getHeadUnit()->getID(), pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild),
					bBestEstimated ? "no path search" : CvString::format("%d turn(s)", iBestTurns).c_str(),
					workersAt[kMap.plotNum(pJob->iX, pJob->iY)]);
			}
		}
	}

	// 4. A free job that nobody took may pull a job-queue group from a job of strictly lower priority (higher
	//    number; tie-breakers never pull, so equal jobs cannot trade workers back and forth). Never a job's last
	//    group unless the setting allows it (that job then waits; Civ4 keeps build progress on the plot). Within
	//    the helper travel limit. The pulled group's missions are cleared and it gets the job; it is marked pending
	//   , so it moves as soon as nothing is busy. Deterministic like the rest: same pulls on every machine.
	int iPulled = 0;

	//    With overflow on, a busy group beyond its job's "workers per job" is spare: any free job may take it,
	//    whatever the priorities, even with pulling off.
	const bool bPullHelpers = getSetting(JOB_SETTING_PULL_HELPERS) != 0;

	// Not in a partial run - jobs going away free no job that the full run could not pull for.
	if ((bPullHelpers || bOverflow) && !busyQueueGroups.empty() && !bPartial)
	{
		const bool bPullLast = getSetting(JOB_SETTING_PULL_LAST) != 0;
		const int iNumBusy = (int)busyQueueGroups.size();
		std::vector<int> busyPriority(iNumBusy, -1);	// priority of the queued job the group works on; -1 = none (not pullable)
		std::vector<int> busyPlot(iNumBusy, -1);		// plot index of that job
		std::vector<bool> busyPulled(iNumBusy, false);

		for (int b = 0; b < iNumBusy; b++)
		{
			CvSelectionGroup* pGroup = busyQueueGroups[b];
			const CvPlot* pWorkPlot = (pGroup->getHeadUnit()->getBuildType() != NO_BUILD) ? pGroup->plot() : pGroup->AI_getMissionAIPlot();
			BuildTypes eBuild = pGroup->getHeadUnit()->getBuildType();

			for (int m = 0; eBuild == NO_BUILD && m < pGroup->getLengthMissionQueue(); m++)
			{
				const MissionData* pMission = pGroup->getMissionFromQueue(m);
				if (pMission != NULL && pMission->eMissionType == MISSION_BUILD)
				{
					eBuild = (BuildTypes)pMission->iData1;
				}
			}
			if (pWorkPlot == NULL || eBuild == NO_BUILD)
			{
				continue;
			}
			const CvJob* pWorkJob = getJob(pWorkPlot->getX(), pWorkPlot->getY(), getSlotForBuild(eBuild));

			if (pWorkJob != NULL && pWorkJob->eBuild == eBuild)
			{
				busyPriority[b] = (int)pWorkJob->ePriority;
				busyPlot[b] = kMap.plotNum(pWorkPlot->getX(), pWorkPlot->getY());
			}
		}

		foreach_(const CvJob* pJob, jobs)
		{
			CvPlot* pPlot = kMap.plot(pJob->iX, pJob->iY);

			if (pPlot == NULL)
			{
				continue;
			}
			const int iPlotIndex = kMap.plotNum(pJob->iX, pJob->iY);

			if (workersAt[iPlotIndex] > 0 || !isBuildReachable(pPlot, pJob->eBuild))
			{
				continue;
			}
			CvJobDispatchInfo& kInfo = kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())];

			if (kInfo.iRetryTurn > iTurn)
			{
				continue;	// Nobody reached it lately (this run's failures included)
			}
			std::vector<std::pair<int, int> > candidates;	// (step distance, busy group index)
			for (int b = 0; b < iNumBusy; b++)
			{
				if (busyPulled[b] || busyPriority[b] < 0 || !busyQueueGroups[b]->getHeadUnit()->hasBuild(pJob->eBuild))
				{
					continue;
				}
				const bool bLower = bPullHelpers && busyPriority[b] > (int)pJob->ePriority && (bPullLast || groupsAt[busyPlot[b]] >= 2);
				const bool bSpare = bOverflow && busyWorkersAt[busyPlot[b]] - busyQueueGroups[b]->getNumUnits() >= iMaxWorkers;

				if (bLower || bSpare)
				{
					const CvPlot* pFrom = busyQueueGroups[b]->plot();
					candidates.push_back(std::make_pair(stepDistance(pFrom->getX(), pFrom->getY(), pJob->iX, pJob->iY), b));
				}
			}
			if (candidates.empty())
			{
				continue;
			}
			std::sort(candidates.begin(), candidates.end());

			int iBest = -1;
			int iBestTurns = MAX_INT;
			int iTried = 0;

			for (int c = 0; c < (int)candidates.size() && iTried < JOB_DISPATCH_PATH_CANDIDATES; c++)
			{
				CvSelectionGroup* pGroup = busyQueueGroups[candidates[c].second];

				if (!pGroup->getHeadUnit()->canBuild(pPlot, pJob->eBuild))
				{
					continue;
				}
				if (!isInReachRegion(pGroup, pPlot))
				{
					iOtherRegion++;
					continue;
				}
				iTried++;
				int iTurns;
				JQ_TRY_GROUP(pGroup, pPlot, pJob->eBuild, iTurns);

				if (iTurns >= 0 && iHelperMaxTurns > 0 && iTurns > iHelperMaxTurns)
				{
					iTooFar++;
					continue;
				}
				if (iTurns >= 0 && iTurns < iBestTurns)
				{
					iBest = candidates[c].second;
					iBestTurns = iTurns;
				}
			}
			if (iBest < 0)
			{
				continue;
			}
			CvSelectionGroup* pPulled = busyQueueGroups[iBest];
			const int iOldPlot = busyPlot[iBest];
			const CvPlot* pOldPlot = kMap.plotByIndex(iOldPlot);

			jobQueueLog("  pull: %s #%d from (%d,%d) p%d (%d group(s) there) -> (%d,%d) %s p%d, %d turn(s)",
				groupName(pPulled), pPulled->getHeadUnit()->getID(), pOldPlot->getX(), pOldPlot->getY(), busyPriority[iBest],
				groupsAt[iOldPlot], pJob->iX, pJob->iY, jobQueueBuildName(pJob->eBuild), (int)pJob->ePriority, iBestTurns);

			pPulled->clearMissionQueue();	// stops its build or its way there; the old plot keeps its build progress
			busyPulled[iBest] = true;
			groupsAt[iOldPlot]--;
			workersAt[iOldPlot] -= pPulled->getNumUnits();
			busyWorkersAt[iOldPlot] -= pPulled->getNumUnits();
			workersAt[iPlotIndex] += pPulled->getNumUnits();

			kInfo.eResult = JOB_RESULT_ASSIGNED;
			kInfo.iFails = 0;
			kInfo.iRetryTurn = -1;
			CvJobAssignment kAssignment;
			kAssignment.iX = pJob->iX;
			kAssignment.iY = pJob->iY;
			kAssignment.eBuild = pJob->eBuild;
			kAssignment.ePriority = pJob->ePriority;
			kAssignment.iTurns = iBestTurns;
			kAssignment.bHelper = false;
			kState.assignments[pPulled->getID()] = kAssignment;
			kState.groups.insert(pPulled->getID());
			markPending(pPulled);
			iPulled++;
		}
	}
	#undef JQ_TRY_GROUP

	// Why the groups that are still free got nothing. Detailed log only, timed on its own ("idleWhy").
	// Per unit type, one pass over the jobs, with the type's first idle head for canBuild (a per-type diagnosis -
	// extra builds of single units are not looked at); then one line per type and reason with the number of groups
	// and the first positions. Jobs on another body or island are told apart from jobs it could have got.
	// It used to be one pass per idle group: ~200 groups x ~1,350 jobs per run in T2530-T2543.
	if (s_bDetailedLog && iFree > 0 && !bPartial)
	{
		CvJobQueueTimer kIdleTimer(JOB_PERF_IDLE);
		std::map<UnitTypes, std::vector<int> > idleByType;	// free group indices, ascending

		for (int i = 0; i < (int)freeGroups.size(); i++)
		{
			if (!taken[i])
			{
				idleByType[freeGroups[i]->getHeadUnit()->getUnitType()].push_back(i);
			}
		}
		for (std::map<UnitTypes, std::vector<int> >::const_iterator itrType = idleByType.begin(); itrType != idleByType.end(); ++itrType)
		{
			const UnitTypes eType = itrType->first;
			const std::vector<int>& members = itrType->second;
			const CvUnit* pProbe = freeGroups[members[0]]->getHeadUnit();
			int iInList = 0;
			std::vector<int> canPlots;		// plot index of each open job it can build now
			const CvJob* pNearest = NULL;	// nearest (to the first group) job with a build in its list that canBuild refuses
			int iNearest = MAX_INT;

			foreach_(const CvJob* pJob, jobs)
			{
				const int iJobPlot = kMap.plotNum(pJob->iX, pJob->iY);
				const std::map<int, CvJobDispatchInfo>::const_iterator itrInfo = kState.jobs.find(dispatchKey(pJob->iX, pJob->iY, pJob->getSlot()));

				if (itrInfo != kState.jobs.end() && itrInfo->second.eResult == JOB_RESULT_UNREACHABLE)
				{
					continue;
				}
				const std::map<int, int>::const_iterator itrWorkers = workersAt.find(iJobPlot);

				if (itrWorkers != workersAt.end() && itrWorkers->second >= iMaxWorkers)
				{
					continue;
				}
				const std::vector<UnitTypes>& types = unitTypesWithBuild(pJob->eBuild);

				if (std::find(types.begin(), types.end(), eType) == types.end())
				{
					continue;
				}
				iInList++;
				const CvPlot* pPlot = kMap.plotByIndex(iJobPlot);

				if (pPlot != NULL && pProbe->canBuild(pPlot, pJob->eBuild))
				{
					canPlots.push_back(iJobPlot);
				}
				else
				{
					const int iDistance = stepDistance(pProbe->getX(), pProbe->getY(), pJob->iX, pJob->iY);
					if (iDistance < iNearest)
					{
						iNearest = iDistance;
						pNearest = pJob;
					}
				}
			}
			// Groups reserved for a waiting job wait on purpose - say so, with how many jobs they wait for.
			std::set<int> reservedFor;	// plot index of each waiting job a member is reserved for
			for (int n = 0; n < (int)members.size(); n++)
			{
				const std::map<int, int>::const_iterator itrPark = kState.parkNear.find(freeGroups[members[n]]->getID());
				if (itrPark != kState.parkNear.end())
				{
					reservedFor.insert(itrPark->second);
				}
			}
			const CvString szReserved = CvString::format("reserved for %d waiting job(s): they start once the job before them on the tile is done",
				(int)reservedFor.size());
			// reason -> (groups, first positions)
			std::map<std::string, std::pair<int, std::string> > reasons;

			for (int n = 0; n < (int)members.size(); n++)
			{
				const int i = members[n];
				CvString szWhy;

				if (kState.parkNear.find(freeGroups[i]->getID()) != kState.parkNear.end())
				{
					szWhy = szReserved;
				}
				else if (iInList == 0)
				{
					szWhy = "no open job uses a build in its list";
				}
				else if (canPlots.empty())
				{
					szWhy = CvString::format("it can build none of them now (tech, terrain, what is already there...) - nearest to the first: (%d,%d) %s, %d step(s)",
						pNearest->iX, pNearest->iY, jobQueueBuildName(pNearest->eBuild), iNearest);
				}
				else
				{
					int iHere = 0;
					for (int k = 0; k < (int)canPlots.size(); k++)
					{
						if (groupRegionMap[i] == NULL || (*groupRegionMap[i])[canPlots[k]] == groupRegion[i])
						{
							iHere++;
						}
					}
					if (iHere == 0)
					{
						szWhy = CvString::format("it can build %d, none in its region (other body or island)", (int)canPlots.size());
					}
					else
					{
						szWhy = CvString::format("it can build %d, %d in its region - not chosen: nearer workers took them, backoff, or its paths failed",
							(int)canPlots.size(), iHere);
					}
				}
				std::pair<int, std::string>& kReason = reasons[szWhy];
				kReason.first++;
				if (kReason.first <= 5)
				{
					kReason.second += CvString::format(" (%d,%d)", freeGroups[i]->getX(), freeGroups[i]->getY());
				}
			}
			for (std::map<std::string, std::pair<int, std::string> >::const_iterator itr = reasons.begin(); itr != reasons.end(); ++itr)
			{
				jobQueueLog("    idle: %d x %s - %d open job(s) use a build in its list, %s; at%s%s", itr->second.first,
					GC.getUnitInfo(eType).getType(), iInList, itr->first.c_str(), itr->second.second.c_str(), itr->second.first > 5 ? " ..." : "");
			}
		}
	}

	// Units per job after the run (Jobs view).
	foreach_(const CvJob* pJob, jobs)
	{
		CvJobDispatchInfo& kInfo = kState.jobs[dispatchKey(pJob->iX, pJob->iY, pJob->getSlot())];
		kInfo.iWorkers = workersAt[kMap.plotNum(pJob->iX, pJob->iY)];

		if (kInfo.eResult == JOB_RESULT_NONE && kInfo.iWorkers > 0)
		{
			kInfo.eResult = JOB_RESULT_WORKED;
		}
	}
	// The groups this run left idle stay out of partial runs until something but a removal changes.
	for (int i = 0; i < (int)freeGroups.size(); i++)
	{
		if (!taken[i])
		{
			kState.idle.insert(freeGroups[i]->getID());
		}
	}
	// The Debug view's numbers are those of the turn's last full run (a partial run looks at a few groups only).
	CvJobDispatchSummary kPartialSummary;
	CvJobDispatchSummary& kSummary = bPartial ? kPartialSummary : kState.summary;
	kSummary.iTurn = iTurn;
	kSummary.iJobs = (int)jobs.size();
	kSummary.iFreeJobs = iFreeJobs;
	kSummary.iFreeGroups = (int)freeGroups.size();
	kSummary.iBusyGroups = iBusyGroups;
	kSummary.iAssigned = iAssigned;
	kSummary.iHelpers = iHelpers;
	kSummary.iIdle = iFree;
	kSummary.iPaths = iPaths;
	kSummary.iNoPath = iNoPath;
	kSummary.iNoWorker = iNoWorker;
	kSummary.iBackoff = iBackoff;
	kSummary.iUnreachable = iUnreachable;
	kSummary.iSpacing = iSpacing;
	kSummary.iWaiting = iWaiting;

	jobQueueLog("dispatch map %d%s: %d job(s) (%d free), %d free + %d busy worker group(s) -> %d assigned, %d helper(s), %d idle; %d path search(es), "
		"%d answered from this turn's earlier searches, %d candidate(s) skipped as out of reach; "
		"not assigned: %d no path, %d no free worker can build it now, %d no unit type ever can, %d backing off; max %d per job, "
		"%s, extra workers to the %s job%s (%d too far), %d pulled from lower-priority jobs, "
		"%d candidate(s) / %d job(s) skipped as presumed unreachable; %d job(s) too close to their family; overflow %s (%d beyond the max); %d helper/overflow target(s) taken without a path search; %d stuck group(s), %d job(s) spared a backoff; %d group(s) on a water tile left to step onto land first; %d waiting for the job on their tile (%d idle group(s) reserved for %d of them)",
		(int)kMap.getType(), bPartial ? " (partial)" : "", (int)jobs.size(), iFreeJobs, (int)freeGroups.size(), iBusyGroups, iAssigned, iHelpers, iFree, iPaths,
		iPathsSaved, iOtherRegion, iNoPath, iNoWorker, iUnreachable, iBackoff, iMaxWorkers,
		bFillFirst ? "fill first" : "breadth first", bMostUrgent ? "most urgent" : "nearest",
		iHelperMaxTurns > 0 ? CvString::format(" within %d turn(s)", iHelperMaxTurns).c_str() : "", iTooFar, iPulled, iPresumed, iPresumedJobs, iSpacing,
		bOverflow ? "on" : "off", iOverflow, iUnsearched, iStuck, iStuckJobs, iOnWater, iWaiting, iReserved, iReservedJobs);
}

void CvJobQueue::noteMoveFailed(const CvSelectionGroup* pGroup)
{
	DispatchState& kState = m_dispatch[GC.getMap().getType()];
	const std::map<int, CvJobAssignment>::iterator itr = kState.assignments.find(pGroup->getID());

	if (itr == kState.assignments.end())
	{
		return;
	}
	// Searched or not, the group gets nothing more before the next full run (no new run on every ask); an
	// unsearched target also makes it a searched group from now on. Why, with the detailed log on.
	const bool bUnsearched = itr->second.iTurns < 0;
	jobQueueLog("  group %d: %s target (%d,%d) not reachable from (%d,%d) - no job before the next full run%s", pGroup->getID(),
		bUnsearched ? "unsearched" : "searched", itr->second.iX, itr->second.iY, pGroup->getX(), pGroup->getY(),
		bUnsearched ? "; searched paths from now on" : "");
	logGroupDiagnosis(pGroup, GC.getMap().plot(itr->second.iX, itr->second.iY), "move failed");
	if (bUnsearched)
	{
		kState.verifyPaths.insert(pGroup->getID());
	}
	kState.assignments.erase(itr);
	kState.idle.insert(pGroup->getID());
}

void CvJobQueue::logGroupDiagnosis(const CvSelectionGroup* pGroup, const CvPlot* pTarget, const char* szWhy) const
{
	if (!s_bDetailedLog || pGroup == NULL || pGroup->getHeadUnit() == NULL || pGroup->plot() == NULL)
	{
		return;
	}
	const CvUnit* pHead = pGroup->getHeadUnit();
	const CvPlot* pHere = pGroup->plot();
	const TeamTypes eTeam = pHead->getTeam();
	const PlayerTypes eOwner = pHere->getOwner();
	int iNeighbours = 0;
	int iEnterable = 0;
	int iEnemyNear = 0;
	const CvPlot* pFirstEnterable = NULL;

	for (int iDir = 0; iDir < NUM_DIRECTION_TYPES; iDir++)
	{
		const CvPlot* pAdjacent = plotDirection(pHere->getX(), pHere->getY(), (DirectionTypes)iDir);

		if (pAdjacent == NULL)
		{
			continue;
		}
		iNeighbours++;
		if (pAdjacent->isVisibleEnemyUnit(pHead))
		{
			iEnemyNear++;
		}
		if (pHead->canEnterPlot(pAdjacent))
		{
			iEnterable++;
			if (pFirstEnterable == NULL)
			{
				pFirstEnterable = pAdjacent;
			}
		}
	}
	int iPathTurns = 0;
	const bool bNeighbourPath = pFirstEnterable != NULL
		&& pHead->generatePath(pFirstEnterable, MOVE_NO_ENEMY_TERRITORY, false, &iPathTurns);

	jobQueueLog("    diagnosis (%s): %s #%d at (%d,%d) %s/%s/%s, owner player %d%s%s, moves %d/%d%s, %d unit(s), %d mission(s); "
		"%d of %d neighbour(s) enterable, %d with a visible enemy; path to a neighbour: %s",
		szWhy, GC.getUnitInfo(pHead->getUnitType()).getType(), pHead->getID(), pHere->getX(), pHere->getY(),
		pHere->getTerrainType() != NO_TERRAIN ? GC.getTerrainInfo(pHere->getTerrainType()).getType() : "-",
		pHere->getFeatureType() != NO_FEATURE ? GC.getFeatureInfo(pHere->getFeatureType()).getType() : "-",
		pHere->getRouteType() != NO_ROUTE ? GC.getRouteInfo(pHere->getRouteType()).getType() : "-",
		(int)eOwner, eOwner == pHead->getOwner() ? " (own)" : "",
		(eOwner != NO_PLAYER && GET_TEAM(eTeam).isAtWar(GET_PLAYER(eOwner).getTeam())) ? " (AT WAR)" : "",
		pHead->movesLeft(), pHead->maxMoves(), pHead->getTransportUnit() != NULL ? " (cargo)" : "",
		pGroup->getNumUnits(), pGroup->getLengthMissionQueue(), iEnterable, iNeighbours, iEnemyNear,
		pFirstEnterable == NULL ? "no neighbour" : bNeighbourPath ? "found" : "NONE");

	if (pTarget != NULL && !pHead->atPlot(pTarget))
	{
		int iRestricted = -1;
		int iAny = -1;
		iPathTurns = 0;
		if (pHead->generatePath(pTarget, MOVE_NO_ENEMY_TERRITORY, false, &iPathTurns))
		{
			iRestricted = iPathTurns;
		}
		iPathTurns = 0;
		if (pHead->generatePath(pTarget, 0, false, &iPathTurns))
		{
			iAny = iPathTurns;
		}
		jobQueueLog("    diagnosis (%s): path to (%d,%d) %s - no-enemy-territory: %s, unrestricted: %s", szWhy,
			pTarget->getX(), pTarget->getY(), pTarget->isVisibleEnemyUnit(pHead) ? "(enemy there)" : "",
			iRestricted < 0 ? "NONE" : CvString::format("%d turn(s)", iRestricted).c_str(),
			iAny < 0 ? "NONE" : CvString::format("%d turn(s)", iAny).c_str());
	}
}

bool CvJobQueue::isWaitingForTile(PlayerTypes ePlayer, const CvJob& job) const
{
	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || job.getSlot() != JOB_SLOT_IMPROVEMENT
	|| getJob(job.iX, job.iY, JOB_SLOT_OTHER) == NULL)
	{
		return false;
	}
	const CvPlot* pPlot = GC.getMap().plot(job.iX, job.iY);
	return pPlot != NULL && !GET_PLAYER(ePlayer).canBuild(pPlot, job.eBuild, false, false);
}

int CvJobQueue::getReachRegion(PlayerTypes ePlayer, UnitTypes eType, const CvPlot* pPlot)
{
	const CvMap& kMap = GC.getMap();
	DispatchState& kState = m_dispatch[kMap.getType()];
	const int iTurn = GC.getGame().getGameTurn();

	if (kState.iRegionTurn != iTurn)
	{
		kState.regions.clear();	// terrain, features and techs may have changed
		kState.iRegionTurn = iTurn;
	}
	std::map<UnitTypes, std::vector<int> >::iterator itr = kState.regions.find(eType);

	if (itr == kState.regions.end())
	{
		CvJobQueueTimer kTimer(JOB_PERF_REGION);
		const CvUnitInfo& kUnit = GC.getUnitInfo(eType);
		const TeamTypes eTeam = GET_PLAYER(ePlayer).getTeam();
		const int iNumPlots = kMap.numPlots();

		std::vector<int>& region = kState.regions[eType];
		region.assign(iNumPlots, -1);
		std::vector<bool> stand(iNumPlots, false);
		int iStand = 0;

		for (int i = 0; i < iNumPlots; i++)
		{
			stand[i] = canTypeStandOn(kMap.plotByIndex(i), kUnit, eTeam);
			if (stand[i])
			{
				iStand++;
			}
		}
		int iRegions = 0;
		std::vector<int> open;

		for (int i = 0; i < iNumPlots; i++)
		{
			if (!stand[i] || region[i] >= 0)
			{
				continue;
			}
			region[i] = iRegions;
			open.push_back(i);

			while (!open.empty())
			{
				const CvPlot* pFrom = kMap.plotByIndex(open.back());
				open.pop_back();

				foreach_(const CvPlot* pAdj, pFrom->adjacent())
				{
					const int j = kMap.plotNum(pAdj->getX(), pAdj->getY());

					if (stand[j] && region[j] < 0)
					{
						region[j] = iRegions;
						open.push_back(j);
					}
				}
			}
			iRegions++;
		}
		if (s_bDetailedLog)
		{
			// Whether the team may cross peaks (Mountaineering etc.) - regions count peaks as passable either way.
			jobQueueLog("    regions for %s: %d of %d plot(s) enterable, %d region(s); team can pass peaks: %s", kUnit.getType(),
				iStand, iNumPlots, iRegions, GET_TEAM(eTeam).isCanPassPeaks() ? "yes" : "NO");
			dumpRegions(eType, region, iRegions, eTeam);
		}
		itr = kState.regions.find(eType);
	}
	return itr->second[kMap.plotNum(pPlot->getX(), pPlot->getY())];
}

const std::vector<int>& CvJobQueue::getReachRegions(PlayerTypes ePlayer, UnitTypes eType)
{
	const CvMap& kMap = GC.getMap();
	getReachRegion(ePlayer, eType, kMap.plotByIndex(0));	// computes them for this turn if needed
	return m_dispatch[kMap.getType()].regions[eType];
}

// --- Regions ----------------------------------------------------------------------------------------------
namespace {
	// The zone a plot's region is named after. Most terrains: their first map category (Earth, Lunar, Martian, ...).
	// Two categories lump all of space together and are split:
	// - Solar System: its plain space terrains (Solar System is their only category: inner solar system, outer solar
	//   system, transneptunian space) are zones of their own, named like the terrain;
	// - Galactic: by the second category where it names a place (Interstellar, Milky Way).
	// What lies in such space - planets, moons, the Sun, stars (a second category like Jovian, Plasma, Aquatic) - has no
	// zone of its own: bEmbedded, and updateRegions gives it the zone around it.
	const int REGION_ZONE_NONE = -1;
	const int REGION_ZONE_TERRAIN = 1000;	// a zone >= this is REGION_ZONE_TERRAIN + terrain; below it a map category

	// iBroad: the terrain's first map category. iZone: the zone; for an embedded plot its broad category for now.
	void regionZone(const CvPlot* pPlot, int& iZone, int& iBroad, bool& bEmbedded)
	{
		iZone = REGION_ZONE_NONE;
		iBroad = NO_MAPCATEGORY;
		bEmbedded = false;
		const TerrainTypes eTerrain = pPlot->getTerrainType();

		if (eTerrain == NO_TERRAIN)
		{
			return;
		}
		const std::vector<MapCategoryTypes>& categories = GC.getTerrainInfo(eTerrain).getMapCategories();

		if (categories.empty())
		{
			return;
		}
		// -1 where the XML has no such category: then nothing is split
		static const int s_iSolarSystem = GC.getInfoTypeForString("MAPCATEGORY_SOLAR_SYSTEM", true);
		static const int s_iGalactic = GC.getInfoTypeForString("MAPCATEGORY_GALACTIC", true);
		static const int s_iInterstellar = GC.getInfoTypeForString("MAPCATEGORY_INTERSTELLAR", true);
		static const int s_iMilkyWay = GC.getInfoTypeForString("MAPCATEGORY_MILKY_WAY", true);
		iBroad = categories[0];
		iZone = iBroad;

		if (iBroad == s_iSolarSystem)
		{
			if (categories.size() == 1)
			{
				iZone = REGION_ZONE_TERRAIN + eTerrain;
			}
			else
			{
				bEmbedded = true;
			}
		}
		else if (iBroad == s_iGalactic && categories.size() > 1)
		{
			if (categories[1] == s_iInterstellar || categories[1] == s_iMilkyWay)
			{
				iZone = categories[1];
			}
			else
			{
				bEmbedded = true;
			}
		}
	}

	struct RegionCache
	{
		RegionCache() : eMap(NO_MAP), iTurn(-1), iNumPlots(-1) {}
		MapTypes eMap;
		int iTurn;
		int iNumPlots;
		std::vector<int> body;				// per plot index: body id, -1 = no zone
		std::vector<int> zone;				// per body (see REGION_ZONE_TERRAIN)
		std::vector<int> number;			// per body: 1, 2, ... within its zone; 0 = the only one
	};
	RegionCache s_regions;

	void updateRegions()
	{
		const CvMap& kMap = GC.getMap();
		if (s_regions.eMap == kMap.getType() && s_regions.iTurn == GC.getGame().getGameTurn() && s_regions.iNumPlots == kMap.numPlots())
		{
			return;
		}
		const int iNumPlots = kMap.numPlots();
		s_regions.eMap = kMap.getType();
		s_regions.iTurn = GC.getGame().getGameTurn();
		s_regions.iNumPlots = iNumPlots;
		s_regions.body.assign(iNumPlots, -2);	// -2 = not visited yet
		s_regions.zone.clear();
		s_regions.number.clear();

		// The zone of every plot. Embedded plots take the zone of the nearest zone plot of their broad category: breadth
		// first from all zone plots in map order (the same on every machine). One no zone reaches keeps the category.
		std::vector<int> zone(iNumPlots, REGION_ZONE_NONE);
		std::vector<int> broad(iNumPlots, NO_MAPCATEGORY);
		std::vector<bool> embedded(iNumPlots, false);
		std::vector<int> open;

		for (int iI = 0; iI < iNumPlots; iI++)
		{
			bool bEmbedded = false;
			regionZone(kMap.plotByIndex(iI), zone[iI], broad[iI], bEmbedded);
			embedded[iI] = bEmbedded;

			if (!bEmbedded && zone[iI] != REGION_ZONE_NONE)
			{
				open.push_back(iI);
			}
		}
		for (int iHead = 0; iHead < (int)open.size(); iHead++)
		{
			const int iAt = open[iHead];
			foreach_(const CvPlot* pAdjacent, kMap.plotByIndex(iAt)->adjacent())	// wraps like the map
			{
				const int iAdjacent = kMap.plotNum(pAdjacent->getX(), pAdjacent->getY());
				if (embedded[iAdjacent] && broad[iAdjacent] == broad[iAt])
				{
					embedded[iAdjacent] = false;
					zone[iAdjacent] = zone[iAt];
					open.push_back(iAdjacent);
				}
			}
		}

		std::map<int, int> bodiesPerZone;
		std::vector<int> stack;

		for (int iI = 0; iI < iNumPlots; iI++)	// map order: the first body found gets number 1
		{
			if (s_regions.body[iI] != -2)
			{
				continue;
			}
			const int iZone = zone[iI];
			if (iZone == REGION_ZONE_NONE)
			{
				s_regions.body[iI] = -1;
				continue;
			}
			const int iBody = (int)s_regions.zone.size();
			s_regions.zone.push_back(iZone);
			s_regions.number.push_back(++bodiesPerZone[iZone]);
			s_regions.body[iI] = iBody;
			stack.push_back(iI);

			while (!stack.empty())
			{
				const CvPlot* pPlot = kMap.plotByIndex(stack.back());
				stack.pop_back();
				foreach_(const CvPlot* pAdjacent, pPlot->adjacent())	// wraps like the map
				{
					const int iAdjacent = kMap.plotNum(pAdjacent->getX(), pAdjacent->getY());
					if (s_regions.body[iAdjacent] == -2 && zone[iAdjacent] == iZone)
					{
						s_regions.body[iAdjacent] = iBody;
						stack.push_back(iAdjacent);
					}
				}
			}
		}
		for (int iI = 0; iI < (int)s_regions.number.size(); iI++)
		{
			if (bodiesPerZone[s_regions.zone[iI]] == 1)
			{
				s_regions.number[iI] = 0;	// the only body of its zone: no number
			}
		}
	}
}

void CvJobQueue::getRegion(const CvPlot* pPlot, int& iBody, CvWString& szLabel)
{
	iBody = -1;
	szLabel.clear();
	if (pPlot == NULL)
	{
		return;
	}
	updateRegions();
	const int iIndex = GC.getMap().plotNum(pPlot->getX(), pPlot->getY());

	if (iIndex < 0 || iIndex >= (int)s_regions.body.size() || s_regions.body[iIndex] < 0)
	{
		return;
	}
	iBody = s_regions.body[iIndex];
	const int iZone = s_regions.zone[iBody];
	szLabel = (iZone >= REGION_ZONE_TERRAIN) ? GC.getTerrainInfo((TerrainTypes)(iZone - REGION_ZONE_TERRAIN)).getDescription()
		: GC.getMapCategoryInfo((MapCategoryTypes)iZone).getDescription();
	if (s_regions.number[iBody] > 0)
	{
		szLabel += CvWString::format(L" %d", s_regions.number[iBody]);
	}
}

// --- Recommendations ---------------------------------------------------------------------------------------------
namespace {
	// The plot would lose a resource: its improvement trades it and eImprovement does not (the painter's purple warning).
	bool losesBonus(const CvPlot* pPlot, ImprovementTypes eImprovement, TeamTypes eTeam)
	{
		const BonusTypes eBonus = pPlot->getBonusType(eTeam);
		const ImprovementTypes eOld = pPlot->getImprovementType();

		if (eBonus == NO_BONUS || eOld == NO_IMPROVEMENT || eOld == eImprovement)
		{
			return false;
		}
		return GC.getImprovementInfo(eOld).isImprovementBonusTrade(eBonus) && !GC.getImprovementInfo(eImprovement).isImprovementBonusTrade(eBonus);
	}

	// The improvement trades the resource (also used by markConnectingRoutes further down).
	bool tradesBonus(ImprovementTypes eImprovement, BonusTypes eBonus)
	{
		return eImprovement != NO_IMPROVEMENT && eBonus != NO_BONUS && GC.getImprovementInfo(eImprovement).isImprovementBonusTrade(eBonus);
	}

	// A route on pPlot would join it to pCity's trade network: a neighbour with a route (or the city) already reaches it.
	bool routeWouldConnect(const CvPlot* pPlot, const CvCity* pCity)
	{
		foreach_(const CvPlot* pAdjacent, pPlot->adjacent())
		{
			if ((pAdjacent->isRoute() || pAdjacent->isCity()) && pAdjacent->isConnectedTo(pCity))
			{
				return true;
			}
		}
		return false;
	}

	struct RecommendOption
	{
		RecommendOption() : eBuild(NO_BUILD), iTier(0), iScore(0), iTotal(0), eGrowsInto(NO_IMPROVEMENT), iGrowTurns(0), eThenBuild(NO_BUILD),
			eAfterBuild(NO_BUILD)
		{
			for (int iI = 0; iI < NUM_YIELD_TYPES; iI++)
			{
				aiYield[iI] = 0;
			}
		}
		BuildTypes eBuild;	// NO_BUILD: the tile's current improvement, left to grow
		int iTier;		// JobRecommendBonusTiers
		int iScore;
		int iTotal;
		int aiYield[NUM_YIELD_TYPES];
		ImprovementTypes eGrowsInto;	// The yields are those of this later form (NO_IMPROVEMENT: as built)
		int iGrowTurns;
		BuildTypes eThenBuild;	// eBuild changes terrain or vegetation, this improvement build follows
		BuildTypes eAfterBuild;	// A queued terrain or vegetation job comes first; eBuild is scored by what it adds
	};

	// A gained resource first, then the ranked gain, the total gain, the quicker one (a form that still has to
	// grow loses a tie), a single build before a pair, the build index.
	bool isBetterOption(const RecommendOption& a, const RecommendOption& b)
	{
		if (a.iTier != b.iTier)
		{
			return a.iTier > b.iTier;
		}
		if (a.iScore != b.iScore)
		{
			return a.iScore > b.iScore;
		}
		if (a.iTotal != b.iTotal)
		{
			return a.iTotal > b.iTotal;
		}
		if (a.iGrowTurns != b.iGrowTurns)
		{
			return a.iGrowTurns < b.iGrowTurns;
		}
		if ((a.eThenBuild == NO_BUILD) != (b.eThenBuild == NO_BUILD))
		{
			return a.eThenBuild == NO_BUILD;
		}
		return a.eBuild < b.eBuild;
	}

	// For a route that only has to connect a resource: the quickest to build.
	bool isQuickerOption(const RecommendOption& a, const RecommendOption& b)
	{
		const int iTimeA = GC.getBuildInfo(a.eBuild).getTime();
		const int iTimeB = GC.getBuildInfo(b.eBuild).getTime();

		if (iTimeA != iTimeB)
		{
			return iTimeA < iTimeB;
		}
		return isBetterOption(a, b);
	}

	// eAs: the yields as if the improvement were already this later form. Without a build the change from
	// the tile's current improvement to eAs.
	void fillOptionYields(RecommendOption& option, const CvPlot* pPlot, PlayerTypes ePlayer, int iRankYield,
		ImprovementTypes eAs = NO_IMPROVEMENT)
	{
		RecPhaseTimer kPhase(REC_PHASE_YIELDS);
		option.iTotal = 0;
		for (int iI = 0; iI < NUM_YIELD_TYPES; iI++)
		{
			if (option.eThenBuild != NO_BUILD)
			{
				option.aiYield[iI] = pairYieldChange(pPlot, option.eBuild, option.eThenBuild, (YieldTypes)iI, ePlayer, eAs);
			}
			else if (option.eAfterBuild != NO_BUILD && option.eBuild != NO_BUILD)
			{
				// What the improvement adds to the tile the queued job leaves
				option.aiYield[iI] = pairYieldChange(pPlot, option.eAfterBuild, option.eBuild, (YieldTypes)iI, ePlayer, eAs)
					- CvJobQueue::getBuildYieldChange(pPlot, option.eAfterBuild, (YieldTypes)iI, ePlayer);
			}
			else if (option.eBuild != NO_BUILD)
			{
				option.aiYield[iI] = CvJobQueue::getBuildYieldChange(pPlot, option.eBuild, (YieldTypes)iI, ePlayer, eAs);
			}
			else
			{
				option.aiYield[iI] = improvementYield(pPlot, eAs, pPlot->getRouteType(), (YieldTypes)iI, ePlayer)
					- improvementYield(pPlot, pPlot->getImprovementType(), pPlot->getRouteType(), (YieldTypes)iI, ePlayer);
			}
			option.iTotal += option.aiYield[iI];
		}
		option.iScore = (iRankYield >= 0 && iRankYield < NUM_YIELD_TYPES) ? option.aiYield[iRankYield] : option.iTotal;
	}

	// The terrain, vegetation and improvements buildings need in a city's vicinity (PrereqOrTerrain,
	// PrereqAndTerrain, PrereqOrFeature, PrereqOrImprovements - as CvCity::isValidTerrainForBuildings checks them). A
	// built building keeps working without them (checkBuildings does not look), but no city can build it any more once
	// the last such tile is gone. One group per need, satisfied by any of its types; once per session (infos are fixed).
	struct VicinityNeed
	{
		BuildingTypes eBuilding;
		int iKind;					// JOB_VICINITY_TERRAIN / _FEATURE / _IMPROVEMENT
		std::vector<int> types;
	};

	const std::vector<VicinityNeed>& vicinityNeeds()
	{
		static std::vector<VicinityNeed> s_needs;
		static bool s_bDone = false;

		if (s_bDone)
		{
			return s_needs;
		}
		s_bDone = true;

		for (int iB = 0; iB < GC.getNumBuildingInfos(); iB++)
		{
			const CvBuildingInfo& kBuilding = GC.getBuildingInfo((BuildingTypes)iB);
			VicinityNeed orTerrain;
			orTerrain.eBuilding = (BuildingTypes)iB;
			orTerrain.iKind = JOB_VICINITY_TERRAIN;
			VicinityNeed orFeature = orTerrain;
			orFeature.iKind = JOB_VICINITY_FEATURE;
			VicinityNeed orImprovement = orTerrain;
			orImprovement.iKind = JOB_VICINITY_IMPROVEMENT;

			for (int iT = 0; iT < GC.getNumTerrainInfos(); iT++)
			{
				if (kBuilding.isPrereqOrTerrain(iT))
				{
					orTerrain.types.push_back(iT);
				}
				if (kBuilding.isPrereqAndTerrain(iT))
				{
					VicinityNeed andTerrain = orTerrain;
					andTerrain.types.assign(1, iT);
					s_needs.push_back(andTerrain);
				}
			}
			for (int iF = 0; iF < GC.getNumFeatureInfos(); iF++)
			{
				if (kBuilding.isPrereqOrFeature(iF))
				{
					orFeature.types.push_back(iF);
				}
			}
			foreach_(const ImprovementTypes eImprovement, kBuilding.getPrereqOrImprovements())
			{
				orImprovement.types.push_back(eImprovement);
			}
			if (!orTerrain.types.empty())
			{
				s_needs.push_back(orTerrain);
			}
			if (!orFeature.types.empty())
			{
				s_needs.push_back(orFeature);
			}
			if (!orImprovement.types.empty())
			{
				s_needs.push_back(orImprovement);
			}
		}
		return s_needs;
	}

	// What a tile will look like once its queued terrain/vegetation and improvement jobs are done.
	struct VicinityState
	{
		int aiType[NUM_JOB_VICINITY_KINDS];
	};

	void applyBuildToVicinity(BuildTypes eBuild, VicinityState& state)
	{
		if (eBuild == NO_BUILD)
		{
			return;
		}
		const CvBuildInfo& kBuild = GC.getBuildInfo(eBuild);
		TerrainTypes eTerrain = (TerrainTypes)state.aiType[JOB_VICINITY_TERRAIN];
		FeatureTypes eFeature = (FeatureTypes)state.aiType[JOB_VICINITY_FEATURE];
		applyBuildToState(kBuild, eTerrain, eFeature);
		state.aiType[JOB_VICINITY_TERRAIN] = eTerrain;
		state.aiType[JOB_VICINITY_FEATURE] = eFeature;

		if (CvJobQueue::getBuildImprovement(eBuild) != NO_IMPROVEMENT)
		{
			state.aiType[JOB_VICINITY_IMPROVEMENT] = CvJobQueue::getBuildImprovement(eBuild);	// Not a placeholder
		}
	}

	// Per city, how many tiles of its vicinity carry each terrain, vegetation and improvement a building needs
	// (after the queued jobs). A change that leaves a need of a city without any tile is a loss; recommendations skip
	// it, the painter warns. Counts as the game does: own tiles; vegetation also from unowned tiles while the
	// game option "strict vicinity" is off. Hills and peaks are plot types no build changes: a need they can satisfy
	// counts as met where the city has one.
	class VicinityGuard
	{
	public:
		// pOnly: just the cities whose vicinity holds this plot (one painter query); NULL: all cities of the player.
		VicinityGuard(const CvPlayer& kPlayer, const CvPlot* pOnly) : m_kQueue(kPlayer.getJobQueue()), m_eTeam(kPlayer.getTeam()),
			m_bStrict(GC.getGame().isOption(GAMEOPTION_EXP_STRICT_VICINITY)), m_iCachedPlot(-1), m_pCachedCities(NULL)
		{
			m_relevant[JOB_VICINITY_TERRAIN].assign(GC.getNumTerrainInfos(), false);
			m_relevant[JOB_VICINITY_FEATURE].assign(GC.getNumFeatureInfos(), false);
			m_relevant[JOB_VICINITY_IMPROVEMENT].assign(GC.getNumImprovementInfos(), false);

			const CvMap& kMap = GC.getMap();
			const std::vector<VicinityNeed>& needs = vicinityNeeds();
			const int iPeak = GC.getTERRAIN_PEAK();
			const int iHill = GC.getTERRAIN_HILL();
			const CvTeam& kTeam = GET_TEAM(m_eTeam);

			if (needs.empty())
			{
				return;
			}
			foreach_(const CvCity* pCity, kPlayer.cities())
			{
				if (pOnly != NULL && pCity->getCityPlotIndex(pOnly) < 0)
				{
					continue;
				}
				CityNeeds city;
				city.pCity = pCity;
				bool bHillOrPeak = false;

				foreach_(const CvPlot* pPlot, pCity->plots())
				{
					if (pPlot->getTeam() == m_eTeam && (pPlot->isHills() || pPlot->isAsPeak()))
					{
						bHillOrPeak = true;
						break;
					}
				}
				for (int iN = 0; iN < (int)needs.size(); iN++)
				{
					const VicinityNeed& kNeed = needs[iN];
					const CvBuildingInfo& kBuilding = GC.getBuildingInfo(kNeed.eBuilding);

					if (kTeam.isObsoleteBuilding(kNeed.eBuilding) || !isMapCategory(*pCity->plot(), kBuilding))
					{
						continue;
					}
					CityNeed need;
					need.eBuilding = kNeed.eBuilding;
					need.iKind = kNeed.iKind;
					bool bMet = false;

					for (int iT = 0; iT < (int)kNeed.types.size(); iT++)
					{
						if (kNeed.iKind == JOB_VICINITY_TERRAIN && (kNeed.types[iT] == iPeak || kNeed.types[iT] == iHill))
						{
							bMet = bMet || bHillOrPeak;
							continue;
						}
						need.types.push_back(kNeed.types[iT]);
					}
					if (bMet || need.types.empty())
					{
						continue;
					}
					// The same group for several buildings: one entry, named after a building the city has if any
					bool bDuplicate = false;
					for (int iC = 0; iC < (int)city.needs.size() && !bDuplicate; iC++)
					{
						if (city.needs[iC].iKind == need.iKind && city.needs[iC].types == need.types)
						{
							bDuplicate = true;
							if (!pCity->hasBuilding(city.needs[iC].eBuilding) && pCity->hasBuilding(need.eBuilding))
							{
								city.needs[iC].eBuilding = need.eBuilding;
							}
						}
					}
					if (!bDuplicate)
					{
						city.needs.push_back(need);
						for (int iT = 0; iT < (int)need.types.size(); iT++)
						{
							m_relevant[need.iKind][need.types[iT]] = true;
						}
					}
				}
				if (city.needs.empty())
				{
					continue;
				}
				const int iCity = (int)m_cities.size();

				foreach_(const CvPlot* pPlot, pCity->plots())
				{
					const int iIndex = kMap.plotNum(pPlot->getX(), pPlot->getY());
					const VicinityState state = stateOf(pPlot);

					for (int iK = 0; iK < NUM_JOB_VICINITY_KINDS; iK++)
					{
						if (isCounted(pPlot, iK) && state.aiType[iK] >= 0)
						{
							city.counts[countKey(iK, state.aiType[iK])]++;
						}
					}
					m_plotCities[iIndex].push_back(iCity);
				}
				m_cities.push_back(city);
			}
		}

		// The first need a change of the tile (eFirst, then eThen) leaves without a tile in one of its cities; false if none.
		bool findLoss(const CvPlot* pPlot, BuildTypes eFirst, BuildTypes eThen, CvJobVicinityLoss* pLoss) const
		{
			RecPhaseTimer kPhase(REC_PHASE_FIND_LOSS);
			// One lookup per tile, not per candidate - collectRecommendations asks for many builds on a tile in a row
			const int iIndex = GC.getMap().plotNum(pPlot->getX(), pPlot->getY());

			if (iIndex != m_iCachedPlot)
			{
				m_iCachedPlot = iIndex;
				const std::map<int, std::vector<int> >::const_iterator itrCities = m_plotCities.find(iIndex);
				m_pCachedCities = (itrCities == m_plotCities.end()) ? NULL : &itrCities->second;
				if (m_pCachedCities != NULL)
				{
					m_cachedState = stateOf(pPlot);
				}
			}
			if (m_pCachedCities == NULL)
			{
				return false;
			}
			const VicinityState& before = m_cachedState;
			VicinityState after = before;
			applyBuildToVicinity(eFirst, after);
			applyBuildToVicinity(eThen, after);
			bool bRelevant = false;

			for (int iK = 0; iK < NUM_JOB_VICINITY_KINDS && !bRelevant; iK++)
			{
				bRelevant = before.aiType[iK] != after.aiType[iK] && before.aiType[iK] >= 0 && m_relevant[iK][before.aiType[iK]];
			}
			if (!bRelevant)
			{
				return false;	// What goes is nothing a city needs
			}
			const std::vector<int>& cities = *m_pCachedCities;

			for (int iC = 0; iC < (int)cities.size(); iC++)
			{
				const CityNeeds& city = m_cities[cities[iC]];

				for (int iN = 0; iN < (int)city.needs.size(); iN++)
				{
					const CityNeed& need = city.needs[iN];
					const int iKind = need.iKind;

					if (before.aiType[iKind] == after.aiType[iKind] || !isCounted(pPlot, iKind))
					{
						continue;
					}
					int iBefore = 0;
					bool bLoses = false;
					for (int iT = 0; iT < (int)need.types.size(); iT++)
					{
						const std::map<int, int>::const_iterator itrCount = city.counts.find(countKey(iKind, need.types[iT]));
						iBefore += (itrCount == city.counts.end()) ? 0 : itrCount->second;
						bLoses = bLoses || need.types[iT] == before.aiType[iKind];
					}
					bool bGains = false;
					for (int iT = 0; iT < (int)need.types.size(); iT++)
					{
						bGains = bGains || need.types[iT] == after.aiType[iKind];
					}
					if (bLoses && !bGains && iBefore == 1)
					{
						if (pLoss != NULL)
						{
							pLoss->iCityID = city.pCity->getID();
							pLoss->iKind = iKind;
							pLoss->iType = before.aiType[iKind];
							pLoss->eBuilding = need.eBuilding;
						}
						return true;
					}
				}
			}
			return false;
		}

		// A recommendation of this run changes the tile: later tiles count with it.
		void commit(const CvPlot* pPlot, BuildTypes eFirst, BuildTypes eThen)
		{
			RecPhaseTimer kPhase(REC_PHASE_COMMIT);
			const int iIndex = GC.getMap().plotNum(pPlot->getX(), pPlot->getY());
			const std::map<int, std::vector<int> >::const_iterator itr = m_plotCities.find(iIndex);

			if (itr == m_plotCities.end())
			{
				return;
			}
			const VicinityState before = stateOf(pPlot);
			VicinityState after = before;
			applyBuildToVicinity(eFirst, after);
			applyBuildToVicinity(eThen, after);

			for (int iC = 0; iC < (int)itr->second.size(); iC++)
			{
				CityNeeds& city = m_cities[itr->second[iC]];

				for (int iK = 0; iK < NUM_JOB_VICINITY_KINDS; iK++)
				{
					if (before.aiType[iK] == after.aiType[iK] || !isCounted(pPlot, iK))
					{
						continue;
					}
					if (before.aiType[iK] >= 0)
					{
						city.counts[countKey(iK, before.aiType[iK])]--;
					}
					if (after.aiType[iK] >= 0)
					{
						city.counts[countKey(iK, after.aiType[iK])]++;
					}
				}
			}
			m_planned[iIndex] = after;
			m_iCachedPlot = -1;	// The tile's state changed
		}

	private:
		struct CityNeed
		{
			BuildingTypes eBuilding;
			int iKind;
			std::vector<int> types;
		};
		struct CityNeeds
		{
			const CvCity* pCity;
			std::vector<CityNeed> needs;
			std::map<int, int> counts;	// countKey -> tiles
		};

		static int countKey(int iKind, int iType)
		{
			return iKind * 0x10000 + iType;
		}

		bool isCounted(const CvPlot* pPlot, int iKind) const
		{
			return pPlot->getTeam() == m_eTeam || (iKind == JOB_VICINITY_FEATURE && !m_bStrict && pPlot->getTeam() == NO_TEAM);
		}

		VicinityState stateOf(const CvPlot* pPlot) const
		{
			const std::map<int, VicinityState>::const_iterator itr = m_planned.find(GC.getMap().plotNum(pPlot->getX(), pPlot->getY()));

			if (itr != m_planned.end())
			{
				return itr->second;
			}
			VicinityState state;
			state.aiType[JOB_VICINITY_TERRAIN] = pPlot->getTerrainType();
			state.aiType[JOB_VICINITY_FEATURE] = pPlot->getFeatureType();
			state.aiType[JOB_VICINITY_IMPROVEMENT] = pPlot->getImprovementType();
			const CvJob* pOther = m_kQueue.getJob(pPlot->getX(), pPlot->getY(), JOB_SLOT_OTHER);
			const CvJob* pImprovement = m_kQueue.getJob(pPlot->getX(), pPlot->getY(), JOB_SLOT_IMPROVEMENT);
			applyBuildToVicinity(pOther != NULL ? pOther->getEffectBuild() : NO_BUILD, state);	// A chain by its goal
			applyBuildToVicinity(pImprovement != NULL ? pImprovement->eBuild : NO_BUILD, state);
			return state;
		}

		const CvJobQueue& m_kQueue;
		const TeamTypes m_eTeam;
		const bool m_bStrict;
		std::vector<CityNeeds> m_cities;
		std::map<int, std::vector<int> > m_plotCities;	// plot index -> m_cities entries whose vicinity holds it
		std::map<int, VicinityState> m_planned;			// tiles a recommendation of this run changed
		std::vector<bool> m_relevant[NUM_JOB_VICINITY_KINDS];	// Types some city's need has
		mutable int m_iCachedPlot;						// The tile findLoss looked at last (-1 none)
		mutable const std::vector<int>* m_pCachedCities;	//   its m_plotCities entry, NULL = in no city's vicinity
		mutable VicinityState m_cachedState;			//   and its state
	};

	// Everything collectRecommendations knows about one tile.
	struct RecommendTile
	{
		const VicinityGuard* pGuard;	// NULL = no check
		bool bChains;					// A terraform may start as the first step of a chain
		const CvPlayer* pPlayer;
		const CvPlot* pPlot;
		const CvCity* pCity;		// where the tile's resource goes: the city working it, else the capital (may be NULL)
		int iCityID;
		BonusTypes eBonus;			// visible to the team and not obsolete, else NO_BONUS
		bool bConnected;			// the tile reaches pCity over the trade network
	};

	// The resource tier of a build on the tile: it trades a resource the current improvement does not.
	int improvementTier(const RecommendTile& tile, ImprovementTypes eImprovement)
	{
		if (tile.pCity == NULL || !tradesBonus(eImprovement, tile.eBonus) || tradesBonus(tile.pPlot->getImprovementType(), tile.eBonus))
		{
			return JOB_RECOMMEND_BONUS_NONE;
		}
		return tile.pPlayer->hasBonus(tile.eBonus) ? JOB_RECOMMEND_BONUS_COPY : JOB_RECOMMEND_BONUS_NEW;
	}

	// An improvement option valued by the best form eBase grows into on this tile. Growth needs the form's own
	// tech (canHaveImprovement checks it: only techs the team has) and a worked tile (CvPlot::doTurn), so only tiles
	// in a city radius count; improvements that grow under a fortified unit are left out. The option keeps its
	// own yields unless a form beats them (isBetterOption: a form that has to grow loses a tie); then it takes that
	// form's yields and resource tier, the form and the turns until it is there (summed along the chain).
	// Approximation: the forms are checked on the tile as it is now, before the build changes its vegetation.
	// canHaveImprovement on the tile with eTerrain and eFeature (after a terrain or vegetation build).
	bool canHaveOn(const CvPlot* pPlot, ImprovementTypes eImprovement, TeamTypes eTeam, TerrainTypes eTerrain, FeatureTypes eFeature)
	{
		int aiNature[NUM_YIELD_TYPES];
		for (int iI = 0; iI < NUM_YIELD_TYPES; iI++)
		{
			aiNature[iI] = std::max(0, natureYieldAs(pPlot, eTeam, eTerrain, eFeature, (YieldTypes)iI));
		}
		return pPlot->canHaveImprovementAs(eImprovement, eTeam, false, false, eTerrain, eFeature, aiNature);
	}

	// Whether eForm can be on the tile the option leaves: the tile as it is, or after the queued job and the
	// option's builds (both of a pair).
	bool canHaveForm(const CvPlot* pPlot, ImprovementTypes eForm, TeamTypes eTeam, const RecommendOption& option)
	{
		if (option.eThenBuild == NO_BUILD && option.eAfterBuild == NO_BUILD)
		{
			return pPlot->canHaveImprovement(eForm, eTeam);
		}
		TerrainTypes eTerrain = pPlot->getTerrainType();
		FeatureTypes eFeature = pPlot->getFeatureType();
		if (option.eAfterBuild != NO_BUILD)
		{
			applyBuildToState(GC.getBuildInfo(option.eAfterBuild), eTerrain, eFeature);
		}
		if (option.eBuild != NO_BUILD)
		{
			applyBuildToState(GC.getBuildInfo(option.eBuild), eTerrain, eFeature);
		}
		if (option.eThenBuild != NO_BUILD)
		{
			applyBuildToState(GC.getBuildInfo(option.eThenBuild), eTerrain, eFeature);
		}
		return canHaveOn(pPlot, eForm, eTeam, eTerrain, eFeature);
	}

	void applyGrowth(RecommendOption& option, const RecommendTile& tile, ImprovementTypes eBase, int iRankYield)
	{
		RecPhaseTimer kPhase(REC_PHASE_GROWTH);
		if (tile.iCityID < 0 || eBase == NO_IMPROVEMENT)
		{
			return;
		}
		const CvPlot* pPlot = tile.pPlot;
		const PlayerTypes ePlayer = tile.pPlayer->getID();
		const TeamTypes eTeam = tile.pPlayer->getTeam();
		RecommendOption best = option;
		std::vector<std::pair<ImprovementTypes, int> > open;	// (form, turns until it is there)
		std::vector<ImprovementTypes> seen;
		open.push_back(std::make_pair(eBase, 0));
		seen.push_back(eBase);

		for (int iI = 0; iI < (int)open.size(); iI++)
		{
			const ImprovementTypes eFrom = open[iI].first;
			const CvImprovementInfo& kFrom = GC.getImprovementInfo(eFrom);

			if (kFrom.isUpgradeRequiresFortify() || GC.getGame().getImprovementUpgradeTime(eFrom) <= 0)
			{
				continue;
			}
			const int iTurns = open[iI].second + pPlot->getUpgradeTimeLeft(eFrom, ePlayer);	// progress counts on the tile's own
			std::vector<ImprovementTypes> next;
			if (kFrom.getImprovementUpgrade() != NO_IMPROVEMENT)
			{
				next.push_back((ImprovementTypes)kFrom.getImprovementUpgrade());
			}
			for (int iJ = 0; iJ < kFrom.getNumAlternativeImprovementUpgradeTypes(); iJ++)
			{
				next.push_back((ImprovementTypes)kFrom.getAlternativeImprovementUpgradeType(iJ));
			}
			for (int iJ = 0; iJ < (int)next.size(); iJ++)
			{
				const ImprovementTypes eTo = next[iJ];

				if (eTo <= NO_IMPROVEMENT || std::find(seen.begin(), seen.end(), eTo) != seen.end())
				{
					continue;
				}
				seen.push_back(eTo);

				if (!canHaveForm(pPlot, eTo, eTeam, option) || losesBonus(pPlot, eTo, eTeam))
				{
					continue;	// the growth stops here
				}
				RecommendOption grown;
				grown.eBuild = option.eBuild;
				grown.eThenBuild = option.eThenBuild;
				grown.eAfterBuild = option.eAfterBuild;
				fillOptionYields(grown, pPlot, ePlayer, iRankYield, eTo);
				grown.iTier = improvementTier(tile, eTo);
				grown.eGrowsInto = eTo;
				grown.iGrowTurns = iTurns;

				if (isBetterOption(grown, best))
				{
					best = grown;
				}
				open.push_back(std::make_pair(eTo, iTurns));
			}
		}
		option = best;
	}

	// The first option that can be built now (in order), or -1.
	int pickOption(const std::vector<RecommendOption>& options, const RecommendTile& tile)
	{
		RecPhaseTimer kPhase(REC_PHASE_PICK);
		const CvPlot* pPlot = tile.pPlot;
		const TeamTypes eTeam = tile.pPlayer->getTeam();
		CvJob job;
		job.eMap = GC.getMap().getType();
		job.iX = pPlot->getX();
		job.iY = pPlot->getY();
		bool bPlanned = false;

		for (int iI = 0; iI < (int)options.size(); iI++)
		{
			const BuildTypes eBuild = options[iI].eBuild;
			const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(eBuild);
			job.eBuild = eBuild;

			if (CvJobQueue::isJobDone(job, pPlot) || !CvJobQueue::isBuildReachable(pPlot, eBuild)
			|| (eImprovement != NO_IMPROVEMENT && losesBonus(pPlot, eImprovement, eTeam))
			|| !CvJobQueue::canStartBuild(tile.pPlayer->getID(), pPlot, eBuild, tile.bChains)
			|| tile.pPlayer->getJobQueue().getSpacingConflict(pPlot, eBuild, NULL, bPlanned) != NULL)
			{
				continue;
			}
			return iI;
		}
		return -1;
	}

	void pushRecommendation(std::vector<CvJobRecommendation>& result, const RecommendTile& tile, const RecommendOption& option,
		int iValue, bool bNeedsRoute, const CvJob* pReplaced = NULL)
	{
		const CvBuildInfo& kBuild = GC.getBuildInfo(option.eBuild);
		CvJobRecommendation rec;
		rec.iX = tile.pPlot->getX();
		rec.iY = tile.pPlot->getY();
		rec.eBuild = option.eBuild;
		rec.eSlot = CvJobQueue::getSlotForBuild(option.eBuild);
		for (int iI = 0; iI < NUM_YIELD_TYPES; iI++)
		{
			rec.aiYield[iI] = option.aiYield[iI];
		}
		rec.iValue = iValue;
		rec.iCityID = tile.iCityID;
		// The improvement the row builds: its own, or the one of the build that follows.
		const ImprovementTypes eRowImprovement = CvJobQueue::getBuildImprovement((option.eThenBuild != NO_BUILD) ? option.eThenBuild : option.eBuild);
		rec.bUpgrades = (option.eThenBuild != NO_BUILD || rec.eSlot == JOB_SLOT_IMPROVEMENT) && eRowImprovement != NO_IMPROVEMENT
			&& GC.getImprovementInfo(eRowImprovement).getImprovementUpgrade() != NO_IMPROVEMENT;
		rec.eBonusTier = (JobRecommendBonusTiers)option.iTier;
		rec.eBonus = option.iTier != JOB_RECOMMEND_BONUS_NONE ? tile.eBonus : NO_BONUS;
		rec.bNeedsRoute = bNeedsRoute;
		rec.eReplaces = (pReplaced != NULL) ? pReplaced->getEffectBuild() : NO_BUILD;	// A chain by its goal
		rec.iReplacesPriority = (pReplaced != NULL) ? (int)pReplaced->ePriority : -1;
		rec.eGrowsInto = option.eGrowsInto;
		rec.iGrowTurns = option.iGrowTurns;
		rec.eThenBuild = option.eThenBuild;
		rec.eAfterBuild = option.eAfterBuild;
		result.push_back(rec);
	}

	// The queued job's build scored like a candidate (yields on today's tile, the resource tier the caller gives),
	// so that a candidate only replaces it when isBetterOption says so.
	RecommendOption queuedOption(const CvJob* pJob, const CvPlot* pPlot, PlayerTypes ePlayer, int iRankYield, int iTier)
	{
		RecommendOption option;
		option.eBuild = pJob->getEffectBuild();	// A queued chain counts by the terrain it leads to
		fillOptionYields(option, pPlot, ePlayer, iRankYield);
		option.iTier = iTier;
		return option;
	}

	// A build of the "other" slot changes something on this plot (removes or plants vegetation, terraforms).
	bool changesPlot(const CvPlot* pPlot, const CvBuildInfo& kBuild)
	{
		const FeatureTypes eFeature = pPlot->getFeatureType();

		return (eFeature != NO_FEATURE && kBuild.isFeatureRemove(eFeature))
			|| (kBuild.getFeatureChange() != NO_FEATURE && kBuild.getFeatureChange() != eFeature)
			|| (kBuild.getTerrainChange() != NO_TERRAIN && kBuild.getTerrainChange() != pPlot->getTerrainType());
	}

	// The build would take away what the tile's improvement or resource stands on (approximation; see Docs/JobQueue.md).
	bool breaksPlot(const CvPlot* pPlot, const CvBuildInfo& kBuild)
	{
		const ImprovementTypes eImprovement = pPlot->getImprovementType();
		const FeatureTypes eFeature = pPlot->getFeatureType();
		const bool bFeatureGoes = eFeature != NO_FEATURE && (kBuild.isFeatureRemove(eFeature) || kBuild.getFeatureChange() != NO_FEATURE);
		const TerrainTypes eNewTerrain = (TerrainTypes)kBuild.getTerrainChange();
		const bool bTerrainChanges = eNewTerrain != NO_TERRAIN && eNewTerrain != pPlot->getTerrainType();

		if (bTerrainChanges && pPlot->getBonusType() != NO_BONUS)
		{
			return true;	// a resource may need its terrain
		}
		if (eImprovement == NO_IMPROVEMENT)
		{
			return false;
		}
		const CvImprovementInfo& kImprovement = GC.getImprovementInfo(eImprovement);

		return (bFeatureGoes && kImprovement.getFeatureMakesValid(eFeature))
			|| (bTerrainChanges && kImprovement.getTerrainMakesValid(pPlot->getTerrainType()) && !kImprovement.getTerrainMakesValid(eNewTerrain));
	}

	// The first improvement option (in order) that can follow the queued terrain or vegetation job on the tile.
	// canBuild cannot say yet; the rest of pickOption's checks, with losesBonus on the tile as it is (a resource stays).
	int pickAfter(const std::vector<RecommendOption>& options, const RecommendTile& tile, const CvJob* pSelf)
	{
		const CvPlot* pPlot = tile.pPlot;
		const TeamTypes eTeam = tile.pPlayer->getTeam();
		CvJob job;
		job.eMap = GC.getMap().getType();
		job.iX = pPlot->getX();
		job.iY = pPlot->getY();

		for (int iI = 0; iI < (int)options.size(); iI++)
		{
			job.eBuild = options[iI].eBuild;
			const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(job.eBuild);
			bool bPlanned = false;

			if (CvJobQueue::isJobDone(job, pPlot) || !CvJobQueue::isBuildReachable(pPlot, job.eBuild)
			|| (eImprovement != NO_IMPROVEMENT && losesBonus(pPlot, eImprovement, eTeam))
			|| tile.pPlayer->getJobQueue().getSpacingConflict(pPlot, job.eBuild, pSelf, bPlanned) != NULL)
			{
				continue;
			}
			return iI;
		}
		return -1;
	}

	// The best pair "terrain or vegetation build (firsts), then an improvement for the changed tile" that can be
	// queued now: the first build passes pickOption; the second is checked on the changed tile (canHaveImprovementAs,
	// canBuild cannot say yet), its reach and spacing. A pair has to beat the first build alone and the tile's
	// improvement as it grows (keep); its improvement counts by its grown forms. false: none.
	bool pickPair(RecommendOption& result, const RecommendTile& tile, const std::vector<BuildTypes>& firsts,
		const std::vector<BuildTypes>& improvements, const RecommendOption& keep, bool bKeepGrows, int iRankYield)
	{
		const CvPlot* pPlot = tile.pPlot;
		const PlayerTypes ePlayer = tile.pPlayer->getID();
		const TeamTypes eTeam = tile.pPlayer->getTeam();
		std::vector<RecommendOption> pairs;

		for (int iI = 0; iI < (int)firsts.size(); iI++)
		{
			const CvBuildInfo& kFirst = GC.getBuildInfo(firsts[iI]);
			const bool bTerraforms = kFirst.getTerrainChange() != NO_TERRAIN && kFirst.getTerrainChange() != pPlot->getTerrainType();

			if (!changesPlot(pPlot, kFirst) || (bTerraforms && pPlot->getBonusType() != NO_BONUS))
			{
				continue;	// a resource may need its terrain (as in breaksPlot); the old improvement is replaced anyway
			}
			// Whether the first build can start here depends on it alone (pickOption: done, reach, canStartBuild with
			// chains, spacing) - checked before its pairs are scored, not after (most terraforms cannot start on a tile).
			s_iRecPairFirsts++;
			RecommendOption alone;
			alone.eBuild = firsts[iI];
			if (pickOption(std::vector<RecommendOption>(1, alone), tile) != 0)
			{
				s_iRecPairFirstsSkipped++;
				continue;
			}
			TerrainTypes eTerrain = pPlot->getTerrainType();
			FeatureTypes eFeature = pPlot->getFeatureType();
			applyBuildToState(kFirst, eTerrain, eFeature);
			int aiNature[NUM_YIELD_TYPES];
			for (int iY = 0; iY < NUM_YIELD_TYPES; iY++)
			{
				aiNature[iY] = std::max(0, natureYieldAs(pPlot, eTeam, eTerrain, eFeature, (YieldTypes)iY));
			}
			fillOptionYields(alone, pPlot, ePlayer, iRankYield);

			for (int iJ = 0; iJ < (int)improvements.size(); iJ++)
			{
				const CvBuildInfo& kThen = GC.getBuildInfo(improvements[iJ]);
				const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(improvements[iJ]);

				if (eImprovement == NO_IMPROVEMENT || eImprovement == pPlot->getImprovementType()
				|| (kFirst.getFeatureChange() != NO_FEATURE && kThen.isFeatureRemove((FeatureTypes)kFirst.getFeatureChange()))	// clears what was planted
				|| !pPlot->canHaveImprovementAs(eImprovement, eTeam, false, false, eTerrain, eFeature, aiNature)
				|| losesBonus(pPlot, eImprovement, eTeam)
				|| (tile.pGuard != NULL && tile.pGuard->findLoss(pPlot, firsts[iI], improvements[iJ], NULL)))
				{
					continue;
				}
				RecommendOption option;
				option.eBuild = firsts[iI];
				option.eThenBuild = improvements[iJ];
				fillOptionYields(option, pPlot, ePlayer, iRankYield);
				option.iTier = improvementTier(tile, eImprovement);
				applyGrowth(option, tile, eImprovement, iRankYield);

				if ((option.iTier != JOB_RECOMMEND_BONUS_NONE || option.iScore > 0) && isBetterOption(option, alone)
				&& (!bKeepGrows || isBetterOption(option, keep)))
				{
					pairs.push_back(option);
				}
			}
		}
		std::sort(pairs.begin(), pairs.end(), isBetterOption);
		CvJob job;
		job.eMap = GC.getMap().getType();
		job.iX = pPlot->getX();
		job.iY = pPlot->getY();

		for (int iI = 0; iI < (int)pairs.size(); iI++)
		{
			// the first build passed pickOption above; the improvement after it:
			job.eBuild = pairs[iI].eThenBuild;
			bool bPlanned = false;

			if (CvJobQueue::isJobDone(job, pPlot) || !CvJobQueue::isBuildReachable(pPlot, job.eBuild)
			|| tile.pPlayer->getJobQueue().getSpacingConflict(pPlot, job.eBuild, NULL, bPlanned) != NULL)
			{
				continue;
			}
			result = pairs[iI];
			return true;
		}
		return false;
	}
}

void CvJobQueue::collectRecommendations(PlayerTypes ePlayer, JobRecommendSources eSource, JobRecommendScopes eScope, int iRankYield,
	bool bReplace, bool bTerraform, bool bChains, std::vector<CvJobRecommendation>& result) const
{
	CvJobQueueTimer kTimer(JOB_PERF_RECOMMEND);
	const __int64 iStart = CvJobQueuePerf::now();	// One log line per call, to compare the modes
	result.clear();
	// Phase times for this call's log line
	for (int iI = 0; iI < NUM_REC_PHASES; iI++)
	{
		s_aiRecPhaseTicks[iI] = 0;
		s_aiRecPhaseCalls[iI] = 0;
	}
	s_iRecPathMisses = 0;
	s_iRecPairFirsts = 0;
	s_iRecPairFirstsSkipped = 0;
	s_bRecPhases = s_bDetailedLog;	// The phase timers cost ~3%; only with the detailed log
	__int64 iMark = iStart;

	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || eSource < 0 || eSource >= NUM_JOB_RECOMMEND_SOURCES)
	{
		return;
	}
	const bool bTransport = iRankYield == JOB_RECOMMEND_RANK_TRANSPORT;

	if (bTransport)
	{
		eSource = JOB_RECOMMEND_SCAN;	// the city AI has no opinion on route upgrades
	}
	else if (iRankYield < JOB_RECOMMEND_RANK_TOTAL || iRankYield >= NUM_YIELD_TYPES)
	{
		iRankYield = JOB_RECOMMEND_RANK_TOTAL;
	}
	const CvPlayer& kPlayer = GET_PLAYER(ePlayer);
	const TeamTypes eTeam = kPlayer.getTeam();
	const CvMap& kMap = GC.getMap();
	const CvCity* pCapital = kPlayer.getCapitalCity();

	// Builds the player can use at all - unlocked, a unit that has it -, per slot. Once per call, not per tile.
	std::vector<bool> usable(GC.getNumBuildInfos(), false);
	std::vector<BuildTypes> candidates[NUM_JOB_SLOTS];

	for (int iI = 0; iI < GC.getNumBuildInfos(); iI++)
	{
		const BuildTypes eBuild = (BuildTypes)iI;

		if (!bTerraform && GC.getBuildInfo(eBuild).getTerrainChange() != NO_TERRAIN)
		{
			continue;	// Terraforming only with the "Terraform" link on (each one costs gold)
		}
		if (isBuildUnlocked(ePlayer, eBuild) && hasUnitForBuild(ePlayer, eBuild))
		{
			usable[iI] = true;
			candidates[getSlotForBuild(eBuild)].push_back(eBuild);
		}
	}

	// The terrain and vegetation builds a pair can start with (planting and terraforming, not clearing).
	std::vector<BuildTypes> pairFirsts;
	for (int iI = 0; iI < (int)candidates[JOB_SLOT_OTHER].size(); iI++)
	{
		const CvBuildInfo& kBuild = GC.getBuildInfo(candidates[JOB_SLOT_OTHER][iI]);
		if (kBuild.getTerrainChange() != NO_TERRAIN || kBuild.getFeatureChange() != NO_FEATURE)
		{
			pairFirsts.push_back(candidates[JOB_SLOT_OTHER][iI]);
		}
	}

	// The tiles in scope, per plot index: the ID of the city working it, -1 outside every radius, -2 not in scope.
	std::vector<int> cityOf(kMap.numPlots(), -2);

	foreach_(const CvCity* pCity, kPlayer.cities())
	{
		for (int iI = 1; iI < pCity->getNumCityPlots(); iI++)	// 0 is the city tile: builds add nothing there
		{
			const CvPlot* pPlot = pCity->getCityIndexPlot(iI);

			if (pPlot != NULL && pPlot->getOwner() == ePlayer && pPlot->getWorkingCity() == pCity)
			{
				cityOf[kMap.plotNum(pPlot->getX(), pPlot->getY())] = pCity->getID();
			}
		}
	}
	if (eScope == JOB_RECOMMEND_FUTURE_RADII && eSource == JOB_RECOMMEND_SCAN)
	{
		// The tiles a city's radius grows to, owned by the player or by nobody yet (culture still has to reach
		// them; canBuild decides per tile). A tile no city works yet belongs to its nearest city, so that its row names
		// that city and growth counts.
		std::vector<int> distOf(kMap.numPlots(), MAX_INT);
		const int iRadius = JOB_RECOMMEND_FUTURE_RADIUS;

		foreach_(const CvCity* pCity, kPlayer.cities())
		{
			for (int iDY = -iRadius; iDY <= iRadius; iDY++)
			{
				for (int iDX = -iRadius; iDX <= iRadius; iDX++)
				{
					if ((iDX == 0 && iDY == 0) || !isInCityShape(iDX, iDY, iRadius))
					{
						continue;
					}
					const CvPlot* pPlot = plotXY(pCity->getX(), pCity->getY(), iDX, iDY);

					if (pPlot == NULL || pPlot->isCity() || (pPlot->getOwner() != ePlayer && pPlot->getOwner() != NO_PLAYER))
					{
						continue;
					}
					const int iIndex = kMap.plotNum(pPlot->getX(), pPlot->getY());
					const int iDist = iDX * iDX + iDY * iDY;

					if (cityOf[iIndex] == -2 || (distOf[iIndex] != MAX_INT && iDist < distOf[iIndex]))
					{
						cityOf[iIndex] = pCity->getID();
						distOf[iIndex] = iDist;	// a worked tile keeps its city: its distance stays MAX_INT
					}
				}
			}
		}
	}
	if (eScope == JOB_RECOMMEND_OWNED && eSource == JOB_RECOMMEND_SCAN)
	{
		for (int iI = 0; iI < kMap.numPlots(); iI++)
		{
			const CvPlot* pPlot = kMap.plotByIndex(iI);

			if (cityOf[iI] == -2 && pPlot->getOwner() == ePlayer && !pPlot->isCity())
			{
				cityOf[iI] = -1;
			}
		}
	}

	std::vector<RecommendOption> options;
	recPhaseAdd(REC_PHASE_SETUP, iMark);
	// No change that takes a city's last tile a building needs; transport mode only upgrades routes
	VicinityGuard* pGuard = bTransport ? NULL : new VicinityGuard(kPlayer, NULL);
	recPhaseAdd(REC_PHASE_GUARD, iMark);
	int iTiles = 0;

	for (int iI = 0; iI < kMap.numPlots(); iI++)
	{
		if (cityOf[iI] == -2)
		{
			continue;
		}
		const CvPlot* pPlot = kMap.plotByIndex(iI);
		const int iX = pPlot->getX();
		const int iY = pPlot->getY();
		iTiles++;
		if (s_bRecPhases)
		{
			iMark = CvJobQueuePerf::now();	// The tile phases below
		}

		RecommendTile tile;
		tile.pGuard = pGuard;
		tile.bChains = bTerraform && bChains;
		tile.pPlayer = &kPlayer;
		tile.pPlot = pPlot;
		tile.iCityID = cityOf[iI];
		tile.pCity = (cityOf[iI] >= 0) ? kPlayer.getCity(cityOf[iI]) : pCapital;
		tile.eBonus = pPlot->getBonusType(eTeam);
		if (tile.eBonus != NO_BONUS && GET_TEAM(eTeam).isBonusObsolete(tile.eBonus))
		{
			tile.eBonus = NO_BONUS;
		}
		tile.bConnected = tile.pCity != NULL && pPlot->isConnectedTo(tile.pCity);

		const CvJob* pImprovementJob = getJob(iX, iY, JOB_SLOT_IMPROVEMENT);
		const CvJob* pRouteJob = getJob(iX, iY, JOB_SLOT_ROUTE);
		const CvJob* pOtherJob = getJob(iX, iY, JOB_SLOT_OTHER);
		const bool bRouteJob = pRouteJob != NULL;
		const bool bOtherJob = pOtherJob != NULL;

		// Transport mode: the best route upgrade on tiles that have a route. With bReplace, also instead of a
		// queued route of a lower value.
		if (bTransport)
		{
			if (!pPlot->isRoute() || (bRouteJob && !bReplace))
			{
				continue;
			}
			const int iQueuedValue = bRouteJob ? GC.getRouteInfo((RouteTypes)GC.getBuildInfo(pRouteJob->eBuild).getRoute()).getValue() : -1;
			options.clear();
			for (int iJ = 0; iJ < (int)candidates[JOB_SLOT_ROUTE].size(); iJ++)
			{
				RecommendOption option;
				option.eBuild = candidates[JOB_SLOT_ROUTE][iJ];
				fillOptionYields(option, pPlot, ePlayer, JOB_RECOMMEND_RANK_TOTAL);
				option.iTier = JOB_RECOMMEND_BONUS_NONE;
				option.iScore = GC.getRouteInfo((RouteTypes)GC.getBuildInfo(option.eBuild).getRoute()).getValue();
				if (!bRouteJob || option.iScore > iQueuedValue)
				{
					options.push_back(option);
				}
			}
			std::sort(options.begin(), options.end(), isBetterOption);
			const int iPick = pickOption(options, tile);	// canBuild only allows routes of a higher value

			if (iPick >= 0)
			{
				pushRecommendation(result, tile, options[iPick], options[iPick].iScore, false, pRouteJob);
			}
			continue;
		}

		// The improvement the tile will have (a recommendation of this run, a queued job, or what is there).
		ImprovementTypes eImprovementAfter = pPlot->getImprovementType();
		if (pImprovementJob != NULL && CvJobQueue::getBuildImprovement(pImprovementJob->eBuild) != NO_IMPROVEMENT)
		{
			eImprovementAfter = CvJobQueue::getBuildImprovement(pImprovementJob->eBuild);
		}
		BuildTypes eImprovementBuild = (pImprovementJob != NULL) ? pImprovementJob->eBuild : NO_BUILD;

		if (eSource == JOB_RECOMMEND_AI)
		{
			// One build per tile, whatever its slot.
			if (tile.pCity == NULL || cityOf[iI] < 0)
			{
				continue;
			}
			const int iIndex = tile.pCity->getCityPlotIndex(pPlot);
			RecommendOption option;
			option.eBuild = tile.pCity->AI_getBestBuild(iIndex);

			if (option.eBuild <= NO_BUILD || option.eBuild >= GC.getNumBuildInfos() || !usable[option.eBuild])
			{
				continue;
			}
			// A queued job in its slot: with bReplace, the AI's pick replaces it when it is another build.
			const CvJob* pSlotJob = getJob(iX, iY, getSlotForBuild(option.eBuild));

			if (pSlotJob != NULL && (!bReplace || pSlotJob->getEffectBuild() == option.eBuild))
			{
				continue;
			}
			fillOptionYields(option, pPlot, ePlayer, iRankYield);
			const JobSlotTypes eSlot = getSlotForBuild(option.eBuild);
			const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(option.eBuild);
			option.iTier = JOB_RECOMMEND_BONUS_NONE;
			bool bNeedsRoute = false;

			if (eSlot == JOB_SLOT_IMPROVEMENT)
			{
				option.iTier = improvementTier(tile, eImprovement);
				bNeedsRoute = option.iTier != JOB_RECOMMEND_BONUS_NONE && !tile.bConnected;
			}
			else if (eSlot == JOB_SLOT_ROUTE && tile.pCity != NULL && !tile.bConnected && tradesBonus(eImprovementAfter, tile.eBonus)
			&& routeWouldConnect(pPlot, tile.pCity))
			{
				option.iTier = tile.pPlayer->hasBonus(tile.eBonus) ? JOB_RECOMMEND_BONUS_COPY : JOB_RECOMMEND_BONUS_NEW;
			}
			if (pGuard->findLoss(pPlot, option.eBuild, NO_BUILD, NULL))
			{
				continue;
			}
			options.clear();
			options.push_back(option);

			if (pickOption(options, tile) == 0)
			{
				pushRecommendation(result, tile, option, tile.pCity->AI_getBestBuildValue(iIndex), bNeedsRoute, pSlotJob);
				pGuard->commit(pPlot, option.eBuild, NO_BUILD);
			}
			continue;
		}

		// Own scan, improvement slot: yields first (arithmetic), the costly canBuild only for the best options until one passes.
		const ImprovementTypes eCurrent = pPlot->getImprovementType();
		// With a terrain or vegetation job queued on the tile, improvements are judged on the tile it leaves and by
		// what they add to it. canBuild cannot say yet; a queued improvement waits for that job.
		BuildTypes eAfter = NO_BUILD;
		TerrainTypes eTerrainAfter = pPlot->getTerrainType();
		FeatureTypes eFeatureAfter = pPlot->getFeatureType();
		if (bOtherJob)
		{
			const CvBuildInfo& kAfter = GC.getBuildInfo(pOtherJob->getEffectBuild());	// A chain by its goal

			if (kAfter.getTerrainChange() != NO_TERRAIN || kAfter.getFeatureChange() != NO_FEATURE)
			{
				eAfter = pOtherJob->getEffectBuild();
				applyBuildToState(kAfter, eTerrainAfter, eFeatureAfter);
			}
		}
		int aiNatureAfter[NUM_YIELD_TYPES];
		for (int iY = 0; iY < NUM_YIELD_TYPES; iY++)
		{
			aiNatureAfter[iY] = std::max(0, natureYieldAs(pPlot, eTeam, eTerrainAfter, eFeatureAfter, (YieldTypes)iY));
		}
		const FeatureTypes ePlanted = (eAfter != NO_BUILD) ? (FeatureTypes)GC.getBuildInfo(eAfter).getFeatureChange() : NO_FEATURE;

		// The tile's improvement as it will grow - a candidate has to beat that, not just today's yields. After a
		// queued terrain or vegetation job only when the improvement survives it.
		RecommendOption keep = RecommendOption();
		keep.eAfterBuild = eAfter;
		if (eAfter == NO_BUILD
		|| (eCurrent != NO_IMPROVEMENT && pPlot->canHaveImprovementAs(eCurrent, eTeam, false, false, eTerrainAfter, eFeatureAfter, aiNatureAfter)))
		{
			applyGrowth(keep, tile, eCurrent, iRankYield);
		}
		const bool bKeepGrows = keep.eGrowsInto != NO_IMPROVEMENT;
		recPhaseAdd(REC_PHASE_KEEP, iMark);
		RecommendOption improvementPick;
		bool bImprovementPick = false;

		if (pImprovementJob == NULL || bReplace)
		{
			options.clear();
			// With a queued job: only what beats it, never the improvement it builds already.
			const ImprovementTypes eQueued = (pImprovementJob != NULL) ? CvJobQueue::getBuildImprovement(pImprovementJob->eBuild) : NO_IMPROVEMENT;
			RecommendOption queued = RecommendOption();
			if (pImprovementJob != NULL)
			{
				queued = queuedOption(pImprovementJob, pPlot, ePlayer, iRankYield, eQueued != NO_IMPROVEMENT ? improvementTier(tile, eQueued) : JOB_RECOMMEND_BONUS_NONE);
				if (eAfter != NO_BUILD)
				{
					queued.eAfterBuild = eAfter;	// On the same footing as the candidates
					fillOptionYields(queued, pPlot, ePlayer, iRankYield);
				}
				applyGrowth(queued, tile, eQueued, iRankYield);	// A queued base form counts by its future too
			}

			for (int iJ = 0; iJ < (int)candidates[JOB_SLOT_IMPROVEMENT].size(); iJ++)
			{
				RecommendOption option;
				option.eBuild = candidates[JOB_SLOT_IMPROVEMENT][iJ];
				const CvBuildInfo& kCandidate = GC.getBuildInfo(option.eBuild);
				const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(option.eBuild);

				if (eImprovement == eCurrent)
				{
					continue;
				}
				if (eAfter == NO_BUILD ? !pPlot->canHaveImprovement(eImprovement, eTeam)
				: (!pPlot->canHaveImprovementAs(eImprovement, eTeam, false, false, eTerrainAfter, eFeatureAfter, aiNatureAfter)
					|| (ePlanted != NO_FEATURE && kCandidate.isFeatureRemove(ePlanted))))	// would clear what the job plants
				{
					continue;
				}
				if (pImprovementJob != NULL && (option.eBuild == pImprovementJob->eBuild || eImprovement == eQueued))
				{
					continue;
				}
				if (pGuard->findLoss(pPlot, option.eBuild, NO_BUILD, NULL))
				{
					continue;
				}
				option.eAfterBuild = eAfter;
				fillOptionYields(option, pPlot, ePlayer, iRankYield);
				option.iTier = improvementTier(tile, eImprovement);
				applyGrowth(option, tile, eImprovement, iRankYield);	// Valued by what it grows into

				if ((option.iTier != JOB_RECOMMEND_BONUS_NONE || option.iScore > 0)
				&& (pImprovementJob == NULL || isBetterOption(option, queued))
				&& (!bKeepGrows || isBetterOption(option, keep)))
				{
					options.push_back(option);
				}
			}
			std::sort(options.begin(), options.end(), isBetterOption);
			const int iPick = (eAfter == NO_BUILD) ? pickOption(options, tile) : pickAfter(options, tile, pImprovementJob);

			if (iPick >= 0)
			{
				improvementPick = options[iPick];
				bImprovementPick = true;
			}
		}
		recPhaseAdd(REC_PHASE_IMPROVEMENT, iMark);
		// A terrain or vegetation build, then the best improvement for the changed tile - where both slots are free.
		// It takes the improvement row's place when it beats it, and the other slot with it.
		bool bPair = false;
		if (pImprovementJob == NULL && !bOtherJob && !pairFirsts.empty())
		{
			RecommendOption pair;

			if (pickPair(pair, tile, pairFirsts, candidates[JOB_SLOT_IMPROVEMENT], keep, bKeepGrows, iRankYield)
			&& (!bImprovementPick || isBetterOption(pair, improvementPick)))
			{
				improvementPick = pair;
				bImprovementPick = true;
				bPair = true;
			}
		}
		if (bImprovementPick)
		{
			pushRecommendation(result, tile, improvementPick, improvementPick.iScore,
				improvementPick.iTier != JOB_RECOMMEND_BONUS_NONE && !tile.bConnected, pImprovementJob);
			eImprovementBuild = bPair ? improvementPick.eThenBuild : improvementPick.eBuild;
			pGuard->commit(pPlot, improvementPick.eBuild, improvementPick.eThenBuild);
			eImprovementAfter = CvJobQueue::getBuildImprovement(eImprovementBuild);
		}
		recPhaseAdd(REC_PHASE_PAIRS, iMark);

		// Route slot: a yield gain (routes on some improvements), or the road that brings the tile's resource to a city.
		if (!bRouteJob || bReplace)
		{
			const bool bConnects = tile.pCity != NULL && !tile.bConnected && tradesBonus(eImprovementAfter, tile.eBonus)
				&& routeWouldConnect(pPlot, tile.pCity);
			options.clear();
			// A queued route connects as well as any other: only a better yield replaces it, never a quicker road.
			RecommendOption queued = RecommendOption();
			if (bRouteJob)
			{
				queued = queuedOption(pRouteJob, pPlot, ePlayer, iRankYield, bConnects ? (kPlayer.hasBonus(tile.eBonus) ? JOB_RECOMMEND_BONUS_COPY : JOB_RECOMMEND_BONUS_NEW) : JOB_RECOMMEND_BONUS_NONE);
			}

			for (int iJ = 0; iJ < (int)candidates[JOB_SLOT_ROUTE].size(); iJ++)
			{
				RecommendOption option;
				option.eBuild = candidates[JOB_SLOT_ROUTE][iJ];
				fillOptionYields(option, pPlot, ePlayer, iRankYield);
				option.iTier = JOB_RECOMMEND_BONUS_NONE;

				if (bConnects)
				{
					option.iTier = kPlayer.hasBonus(tile.eBonus) ? JOB_RECOMMEND_BONUS_COPY : JOB_RECOMMEND_BONUS_NEW;
				}
				if ((option.iTier != JOB_RECOMMEND_BONUS_NONE || option.iScore > 0)
				&& (!bRouteJob || (option.eBuild != pRouteJob->eBuild && isBetterOption(option, queued))))
				{
					options.push_back(option);
				}
			}
			std::sort(options.begin(), options.end(), (bConnects && !bRouteJob) ? isQuickerOption : isBetterOption);
			const int iPick = pickOption(options, tile);

			if (iPick >= 0)
			{
				pushRecommendation(result, tile, options[iPick], options[iPick].iScore, false, pRouteJob);
			}
		}

		recPhaseAdd(REC_PHASE_ROUTE, iMark);
		// Other slot: vegetation and terrain builds - unless the improvement build already clears the feature.
		const FeatureTypes eFeature = pPlot->getFeatureType();
		const bool bImprovementClears = eFeature != NO_FEATURE && eImprovementBuild != NO_BUILD
			&& GC.getBuildInfo(eImprovementBuild).isFeatureRemove(eFeature);

		if ((!bOtherJob || bReplace) && !bImprovementClears && !bPair)
		{
			options.clear();
			RecommendOption queued = RecommendOption();
			if (bOtherJob)
			{
				queued = queuedOption(pOtherJob, pPlot, ePlayer, iRankYield, JOB_RECOMMEND_BONUS_NONE);
			}

			for (int iJ = 0; iJ < (int)candidates[JOB_SLOT_OTHER].size(); iJ++)
			{
				const CvBuildInfo& kBuild = GC.getBuildInfo(candidates[JOB_SLOT_OTHER][iJ]);

				if (!changesPlot(pPlot, kBuild) || breaksPlot(pPlot, kBuild)
				|| pGuard->findLoss(pPlot, candidates[JOB_SLOT_OTHER][iJ], NO_BUILD, NULL))
				{
					continue;
				}
				RecommendOption option;
				option.eBuild = candidates[JOB_SLOT_OTHER][iJ];
				fillOptionYields(option, pPlot, ePlayer, iRankYield);
				option.iTier = JOB_RECOMMEND_BONUS_NONE;

				if (option.iScore > 0 && (!bOtherJob || (option.eBuild != pOtherJob->getEffectBuild() && isBetterOption(option, queued))))	// A chain by its goal
				{
					options.push_back(option);
				}
			}
			std::sort(options.begin(), options.end(), isBetterOption);
			const int iPick = pickOption(options, tile);

			if (iPick >= 0)
			{
				pushRecommendation(result, tile, options[iPick], options[iPick].iScore, false, pOtherJob);
				pGuard->commit(pPlot, options[iPick].eBuild, NO_BUILD);
			}
		}
		recPhaseAdd(REC_PHASE_OTHER, iMark);
	}
	const bool bPhases = s_bRecPhases;
	s_bRecPhases = false;
	delete pGuard;
	int iTerraformRows = 0;
	int iChainRows = 0;
	for (int iI = 0; iI < (int)result.size(); iI++)
	{
		const BuildTypes eRowBuild = result[iI].eBuild;
		if (GC.getBuildInfo(eRowBuild).getTerrainChange() != NO_TERRAIN)
		{
			iTerraformRows++;
			const CvPlot* pRowPlot = kMap.plot(result[iI].iX, result[iI].iY);
			iChainRows += (pRowPlot != NULL && !kPlayer.canBuild(pRowPlot, eRowBuild, false, false)) ? 1 : 0;
		}
	}
	// The phases (ms; helpers with their call count - they run inside the tile phases); detailed log only
	CvString szPhases;
	if (bPhases)
	{
		szPhases = CvString::format(", %d tile(s):", iTiles);
		bool bHelpers = false;
		for (int iI = 0; iI < NUM_REC_PHASES; iI++)
		{
			if (iI >= REC_PHASE_FIRST_HELPER)
			{
				if (s_aiRecPhaseCalls[iI] > 0)
				{
					szPhases += CvString::format("%s %s %.0f (%dx)", bHelpers ? "," : "; inside:", s_aszRecPhaseNames[iI],
						perfMs(s_aiRecPhaseTicks[iI]), s_aiRecPhaseCalls[iI]);
					bHelpers = true;
				}
			}
			else if (s_aiRecPhaseTicks[iI] > 0)
			{
				szPhases += CvString::format("%s %s %.0f", iI == REC_PHASE_SETUP ? "" : ",", s_aszRecPhaseNames[iI], perfMs(s_aiRecPhaseTicks[iI]));
			}
		}
		szPhases += CvString::format("; path cache misses %d", s_iRecPathMisses);
	}
	jobQueueLog("recommend source %d scope %d rank %d, replace %s, terraform %s: %d row(s), %d terraform(s), %d chain(s), %.0f ms"
		" | pair firsts %d, %d could not start%s",
		(int)eSource, (int)eScope, iRankYield, bReplace ? "on" : "off", bTerraform ? (bChains ? "chains" : "on") : "off",
		(int)result.size(), iTerraformRows, iChainRows, perfMs(CvJobQueuePerf::now() - iStart), s_iRecPairFirsts,
		s_iRecPairFirstsSkipped, szPhases.c_str());
}

bool CvJobQueue::getVicinityLoss(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, CvJobVicinityLoss& kLoss)
{
	kLoss = CvJobVicinityLoss();

	if (ePlayer <= NO_PLAYER || ePlayer >= MAX_PLAYERS || pPlot == NULL || eBuild <= NO_BUILD || eBuild >= GC.getNumBuildInfos())
	{
		return false;
	}
	const VicinityGuard guard(GET_PLAYER(ePlayer), pPlot);
	return guard.findLoss(pPlot, eBuild, NO_BUILD, &kLoss);
}

bool CvJobQueue::isInReachRegion(const CvSelectionGroup* pGroup, const CvPlot* pPlot)
{
	const CvUnit* pHead = pGroup->getHeadUnit();

	// Only flying (a promotion can grant it) escapes the filter. bCanMoveImpassable / bCanMoveAllTerrain of the unit
	// type are modelled by canTypeStandOn (e.g. construction ships: all terrain, but TERRAIN_INNER_SOLAR_SYSTEM impassable
	// without its tech - 430 failed Earth -> Venus searches in T2466-T2468).
	if (pHead == NULL || pHead->canFliesToMove())
	{
		return true;
	}
	const int iFrom = getReachRegion(pGroup->getOwner(), pHead->getUnitType(), pGroup->plot());

	if (iFrom < 0)
	{
		return true;	// stands where its type may not (carried, or a rule we do not model): let the path search decide
	}
	return getReachRegion(pGroup->getOwner(), pHead->getUnitType(), pPlot) == iFrom;
}

int CvJobQueue::dispatchKey(int iX, int iY, JobSlotTypes eSlot)
{
	return GC.getMap().plotNum(iX, iY) * NUM_JOB_SLOTS + (int)eSlot;
}

void CvJobQueue::forgetDispatchInfo(int iX, int iY, JobSlotTypes eSlot)
{
	const std::map<MapTypes, DispatchState>::iterator itr = m_dispatch.find(GC.getMap().getType());

	if (itr != m_dispatch.end())
	{
		itr->second.jobs.erase(dispatchKey(iX, iY, eSlot));
	}
}

CvJobDispatchInfo CvJobQueue::getDispatchInfo(int iX, int iY, JobSlotTypes eSlot) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itr = m_dispatch.find(GC.getMap().getType());

	if (itr != m_dispatch.end())
	{
		const std::map<int, CvJobDispatchInfo>::const_iterator itrJob = itr->second.jobs.find(dispatchKey(iX, iY, eSlot));

		if (itrJob != itr->second.jobs.end())
		{
			return itrJob->second;
		}
	}
	return CvJobDispatchInfo();
}

void CvJobQueue::markPending(const CvSelectionGroup* pGroup)
{
	if (pGroup != NULL)
	{
		m_dispatch[GC.getMap().getType()].pending.insert(pGroup->getID());
	}
}

void CvJobQueue::markSplit(const CvSelectionGroup* pGroup)
{
	if (pGroup != NULL)
	{
		m_dispatch[GC.getMap().getType()].split.insert(pGroup->getID());
	}
}

namespace
{
	// By step distance only; ties keep the city order (pointer order could differ between machines).
	struct ParkingCityLess
	{
		bool operator()(const std::pair<int, CvCity*>& a, const std::pair<int, CvCity*>& b) const
		{
			return a.first < b.first;
		}
	};
}

void CvJobQueue::wakeAssigned(CvSelectionGroup* pGroup)
{
	if (pGroup->getLengthMissionQueue() > 0 && pGroup->AI_getMissionAIType() == MISSIONAI_JOBQUEUE_PARK)
	{
		pGroup->clearMissionQueue();	// Its walk to a city; AI_jobQueueMove pushes the job's missions
		markPending(pGroup);
	}
	else if (pGroup->getActivityType() == ACTIVITY_HOLD)
	{
		// It found nothing earlier this turn (MISSION_SKIP) and sleeps until the next one; without this, every later
		// run of the turn gave it a job it never took, and held that job's slot (T2550: idle Androids next to vactrains).
		markPending(pGroup);
	}
}

CvPlot* CvJobQueue::findParkingCity(CvSelectionGroup* pGroup)
{
	CvJobQueueTimer kTimer(JOB_PERF_PARK);
	DispatchState& kState = m_dispatch[GC.getMap().getType()];
	const int iTurn = GC.getGame().getGameTurn();
	const std::map<int, int>::const_iterator itrRetry = kState.parkRetry.find(pGroup->getID());

	if (itrRetry != kState.parkRetry.end() && itrRetry->second > iTurn)
	{
		return NULL;	// found none lately
	}
	const CvUnit* pHead = pGroup->getHeadUnit();
	std::vector<std::pair<int, CvCity*> > candidates;	// (step distance, city), in city order - sorts deterministically
	// A group reserved for a waiting job looks for the city nearest to that job, else the one nearest to itself
	int iAnchorX = pGroup->getX();
	int iAnchorY = pGroup->getY();
	const bool bReserved = getParkTarget(pGroup->getID(), iAnchorX, iAnchorY);

	foreach_(CvCity* pCity, GET_PLAYER(pGroup->getOwner()).cities())
	{
		if (isInReachRegion(pGroup, pCity->plot()))
		{
			candidates.push_back(std::make_pair(stepDistance(iAnchorX, iAnchorY, pCity->getX(), pCity->getY()), pCity));
		}
	}
	std::stable_sort(candidates.begin(), candidates.end(), ParkingCityLess());

	if (bReserved && !candidates.empty() && pHead->atPlot(candidates[0].second->plot()))
	{
		return candidates[0].second->plot();	// already in the city nearest to the job - no search
	}
	// No path search - the nearest city of the reach region; the move itself checks the path, and the city a move
	// failed for last (noteParkFailed) is passed over.
	const std::map<int, int>::const_iterator itrFailed = kState.parkFailed.find(pGroup->getID());
	const int iFailedPlot = (itrFailed == kState.parkFailed.end()) ? -1 : itrFailed->second;
	CvPlot* pBest = NULL;

	for (int c = 0; c < (int)candidates.size() && pBest == NULL; c++)
	{
		CvPlot* pCityPlot = candidates[c].second->plot();

		if (GC.getMap().plotNum(pCityPlot->getX(), pCityPlot->getY()) != iFailedPlot)
		{
			pBest = pCityPlot;
		}
	}
	if (pBest == NULL)
	{
		kState.parkRetry[pGroup->getID()] = iTurn + JOB_PARK_RETRY_TURNS;
	}
	else
	{
		kState.parkRetry.erase(pGroup->getID());
	}
	return pBest;
}

void CvJobQueue::noteParkFailed(const CvSelectionGroup* pGroup, const CvPlot* pCity)
{
	// The unsearched parking move failed - another city next time, and none for a while
	DispatchState& kState = m_dispatch[GC.getMap().getType()];
	kState.parkFailed[pGroup->getID()] = GC.getMap().plotNum(pCity->getX(), pCity->getY());
	kState.parkRetry[pGroup->getID()] = GC.getGame().getGameTurn() + JOB_PARK_RETRY_TURNS;
	jobQueueLog("  group %d: no way to the city at (%d,%d) - another one in %d turn(s)", pGroup->getID(), pCity->getX(), pCity->getY(),
		JOB_PARK_RETRY_TURNS);
}

bool CvJobQueue::shouldStepOntoLand(const CvUnit* pUnit) const
{
	const CvPlot* pPlot = pUnit->plot();

	if (pUnit->getDomainType() != DOMAIN_LAND || pUnit->isCargo() || pPlot == NULL || !pPlot->isWater() || pUnit->movesLeft() <= 0)
	{
		return false;
	}
	for (int iSlot = 0; iSlot < NUM_JOB_SLOTS; iSlot++)
	{
		const CvJob* pJob = getJob(pPlot->getX(), pPlot->getY(), (JobSlotTypes)iSlot);

		if (pJob != NULL && pUnit->canBuild(pPlot, pJob->eBuild))
		{
			return false;	// e.g. a route on the tunnel tile itself
		}
	}
	for (int iDir = 0; iDir < NUM_DIRECTION_TYPES; iDir++)
	{
		const CvPlot* pLand = plotDirection(pPlot->getX(), pPlot->getY(), (DirectionTypes)iDir);

		if (pLand != NULL && !pLand->isWater() && !pLand->isVisibleEnemyUnit(pUnit) && pUnit->canEnterPlot(pLand))
		{
			return true;
		}
	}
	return false;
}

bool CvJobQueue::isStuckThisTurn(int iGroupID) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itrState = m_dispatch.find(GC.getMap().getType());

	if (itrState == m_dispatch.end())
	{
		return false;
	}
	const std::map<int, int>::const_iterator itr = itrState->second.stuckTurn.find(iGroupID);
	return itr != itrState->second.stuckTurn.end() && itr->second == GC.getGame().getGameTurn();
}

void CvJobQueue::noteMoveTarget(const CvSelectionGroup* pGroup, const CvPlot* pTarget)
{
	DispatchState& kState = m_dispatch[GC.getMap().getType()];

	if (pTarget == NULL)
	{
		kState.moveTarget.erase(pGroup->getID());
	}
	else
	{
		kState.moveTarget[pGroup->getID()] = GC.getMap().plotNum(pTarget->getX(), pTarget->getY());
	}
}

bool CvJobQueue::getMoveTarget(int iGroupID, int& iX, int& iY) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itrState = m_dispatch.find(GC.getMap().getType());

	if (itrState == m_dispatch.end())
	{
		return false;
	}
	const std::map<int, int>::const_iterator itr = itrState->second.moveTarget.find(iGroupID);

	if (itr == itrState->second.moveTarget.end())
	{
		return false;
	}
	const CvPlot* pPlot = GC.getMap().plotByIndex(itr->second);

	if (pPlot == NULL)
	{
		return false;
	}
	iX = pPlot->getX();
	iY = pPlot->getY();
	return true;
}

bool CvJobQueue::getParkTarget(int iGroupID, int& iX, int& iY) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itrState = m_dispatch.find(GC.getMap().getType());

	if (itrState == m_dispatch.end())
	{
		return false;
	}
	const std::map<int, int>::const_iterator itr = itrState->second.parkNear.find(iGroupID);

	if (itr == itrState->second.parkNear.end())
	{
		return false;
	}
	const CvPlot* pPlot = GC.getMap().plotByIndex(itr->second);

	if (pPlot == NULL)
	{
		return false;
	}
	iX = pPlot->getX();
	iY = pPlot->getY();
	return true;
}

int CvJobQueue::markIdlePending(PlayerTypes ePlayer)
{
	DispatchState& kState = m_dispatch[GC.getMap().getType()];
	int iMarked = 0;

	foreach_(const CvSelectionGroup* pGroup, GET_PLAYER(ePlayer).groups())
	{
		const CvUnit* pHead = pGroup->getHeadUnit();

		if (pHead != NULL && pGroup->getAutomateType() == AUTOMATE_JOBQUEUE && pGroup->getLengthMissionQueue() == 0
		&& pHead->getBuildType() == NO_BUILD)
		{
			kState.pending.insert(pGroup->getID());
			iMarked++;
		}
	}
	// Idle workers ask again: one fresh run sees all of them free, and the jobs painted since the last run.
	kState.bForceRun = iMarked > 0;
	return iMarked;
}

bool CvJobQueue::hasPending() const
{
	const std::map<MapTypes, DispatchState>::const_iterator itr = m_dispatch.find(GC.getMap().getType());
	return itr != m_dispatch.end() && !itr->second.pending.empty();
}

void CvJobQueue::updatePending(PlayerTypes ePlayer)
{
	DispatchState& kState = m_dispatch[GC.getMap().getType()];

	if (kState.pending.empty())
	{
		return;
	}
	CvPlayer& kOwner = GET_PLAYER(ePlayer);

	// "Split, then automate": every unit of a marked group on its own; each one that can work the queue is
	// automated alone (CvUnit::automate marks its new group pending, so it asks the dispatch run below).
	if (!kState.split.empty())
	{
		const std::vector<int> split(kState.split.begin(), kState.split.end());
		kState.split.clear();

		foreach_(const int iGroup, split)
		{
			CvSelectionGroup* pGroup = kOwner.getSelectionGroup(iGroup);

			if (pGroup == NULL || pGroup->getNumUnits() < 2 || pGroup->getAutomateType() != AUTOMATE_JOBQUEUE)
			{
				continue;	// gone, already single, or switched away meanwhile
			}
			std::vector<CvUnit*> units;
			foreach_(CvUnit* pUnit, pGroup->units())
			{
				units.push_back(pUnit);
			}
			const int iX = units[0]->getX();
			const int iY = units[0]->getY();
			int iAutomated = 0;

			for (int i = 0; i < (int)units.size(); i++)
			{
				units[i]->joinGroup(NULL);

				if (units[i]->canAutomate(AUTOMATE_JOBQUEUE))
				{
					units[i]->automate(AUTOMATE_JOBQUEUE);
					iAutomated++;
				}
			}
			jobQueueLog("split then automate: group %d at (%d,%d) - %d unit(s) on their own, %d of them on the job queue", iGroup, iX, iY,
				(int)units.size(), iAutomated);
		}
		if (ePlayer == GC.getGame().getActivePlayer())
		{
			GC.getGame().updateSelectionListInternal();
		}
	}
	std::vector<int> pending(kState.pending.begin(), kState.pending.end());	// by group ID - same order everywhere
	kState.pending.clear();

	// A group the last run did not see free gets one fresh run for all of them, not one run each.
	foreach_(const int iGroup, pending)
	{
		if (kState.groups.find(iGroup) == kState.groups.end())
		{
			kState.bForceRun = true;
			break;
		}
	}
	int iUpdated = 0;
	int iNoMoves = 0;

	for (int i = 0; i < (int)pending.size(); i++)
	{
		CvSelectionGroup* pGroup = kOwner.getSelectionGroup(pending[i]);

		if (pGroup == NULL || pGroup->getHeadUnit() == NULL || pGroup->getAutomateType() != AUTOMATE_JOBQUEUE
		|| pGroup->getLengthMissionQueue() > 0 || pGroup->getHeadUnit()->getBuildType() != NO_BUILD)
		{
			continue;	// gone, switched away, or already working
		}
		if (pGroup->getActivityType() == ACTIVITY_HOLD)
		{
			pGroup->setActivityType(ACTIVITY_AWAKE);	// found nothing earlier this turn (MISSION_SKIP) - may ask again
		}
		if (!pGroup->readyToMove())
		{
			iNoMoves++;	// no moves left (or asleep): asks at its next normal update
			continue;
		}
		iUpdated++;
		if (pGroup->AI_update())
		{
			// The group has to wait for something (e.g. an animation): the rest go next time nothing is busy.
			for (int j = i + 1; j < (int)pending.size(); j++)
			{
				kState.pending.insert(pending[j]);
			}
			break;
		}
	}
	jobQueueLog("ask now: %d marked group(s), %d asked for a job, %d without moves left wait for their next update",
		(int)pending.size(), iUpdated, iNoMoves);
}

// --- order of jobs of the same priority ---------------------------------------------------------------------

namespace {
	struct JobOrderEntry
	{
		const CvJob* pJob;
		int iIndex;							// position in getJobsOnCurrentMap (map, x, y, slot): the last word
		int aiValue[NUM_JOB_TIEBREAKS];		// higher first
	};

	struct JobOrderLess
	{
		explicit JobOrderLess(const std::vector<int>& order) : m_order(order) {}

		bool operator()(const JobOrderEntry& a, const JobOrderEntry& b) const
		{
			if (a.pJob->ePriority != b.pJob->ePriority)
			{
				return a.pJob->ePriority < b.pJob->ePriority;
			}
			for (size_t i = 0; i < m_order.size(); i++)
			{
				const int eTie = m_order[i];
				if (a.aiValue[eTie] != b.aiValue[eTie])
				{
					return a.aiValue[eTie] > b.aiValue[eTie];
				}
			}
			// Whatever the slots, a tie left goes to the tile nearer a city, then to the map order (x, then y)
			if (a.aiValue[JOB_TIEBREAK_NEAR_CITY] != b.aiValue[JOB_TIEBREAK_NEAR_CITY])
			{
				return a.aiValue[JOB_TIEBREAK_NEAR_CITY] > b.aiValue[JOB_TIEBREAK_NEAR_CITY];
			}
			return a.iIndex < b.iIndex;
		}
		const std::vector<int>& m_order;
	};
}

void CvJobQueue::markConnectingRoutes(PlayerTypes ePlayer, const std::vector<const CvJob*>& jobs, std::map<int, int>& flags) const
{
	// Painted route jobs count as built. From every owned tile with an unconnected resource or improvement (built
	// or queued) whose tile has a route or a route job, a breadth-first search over route tiles, route jobs and cities
	// looks for the nearest tile of the owner's network (its plot group holds one of the owner's cities); the route jobs
	// on that path get the flag. Searches stop after JOB_CHAIN_MAX_PLOTS tiles each.
	static const int JOB_CHAIN_MAX_PLOTS = 400;
	const CvMap& kMap = GC.getMap();
	const TeamTypes eTeam = GET_PLAYER(ePlayer).getTeam();

	std::set<int> routeJobs;
	std::map<int, ImprovementTypes> improvementJobs;
	foreach_(const CvJob* pJob, jobs)
	{
		const int iPlot = kMap.plotNum(pJob->iX, pJob->iY);
		if (pJob->getSlot() == JOB_SLOT_ROUTE)
		{
			routeJobs.insert(iPlot);
		}
		else if (pJob->getSlot() == JOB_SLOT_IMPROVEMENT && CvJobQueue::getBuildImprovement(pJob->eBuild) != NO_IMPROVEMENT)
		{
			improvementJobs[iPlot] = CvJobQueue::getBuildImprovement(pJob->eBuild);
		}
	}
	if (routeJobs.empty())
	{
		return;
	}
	#define JQ_IS_NETWORK(pPlot) ((pPlot)->getPlotGroup(ePlayer) != NULL && (pPlot)->getPlotGroup(ePlayer)->getNumCities() > 0)
	#define JQ_IS_CHAIN(pPlot, iPlot) ((pPlot)->isRoute() || (pPlot)->isCity() || routeJobs.count(iPlot) > 0)

	for (int iTarget = 0; iTarget < kMap.numPlots(); iTarget++)
	{
		CvPlot* pTarget = kMap.plotByIndex(iTarget);

		if (pTarget->getOwner() != ePlayer || !JQ_IS_CHAIN(pTarget, iTarget) || JQ_IS_NETWORK(pTarget))
		{
			continue;
		}
		ImprovementTypes eImprovement = pTarget->getImprovementType();
		const std::map<int, ImprovementTypes>::const_iterator itrJob = improvementJobs.find(iTarget);
		if (itrJob != improvementJobs.end())
		{
			eImprovement = itrJob->second;
		}
		if (eImprovement == NO_IMPROVEMENT)
		{
			continue;
		}
		const int iBits = tradesBonus(eImprovement, pTarget->getNonObsoleteBonusType(eTeam)) ? 3 : 2;

		std::map<int, int> parent;	// plot index -> where the search came from (-1 = start)
		std::vector<int> open;
		parent[iTarget] = -1;
		open.push_back(iTarget);
		int iFound = -1;

		for (size_t iNext = 0; iNext < open.size() && iFound < 0 && (int)open.size() < JOB_CHAIN_MAX_PLOTS; iNext++)
		{
			const CvPlot* pFrom = kMap.plotByIndex(open[iNext]);

			foreach_(CvPlot* pAdj, pFrom->adjacent())
			{
				const int iAdj = kMap.plotNum(pAdj->getX(), pAdj->getY());

				if (parent.count(iAdj) > 0 || !JQ_IS_CHAIN(pAdj, iAdj))
				{
					continue;
				}
				parent[iAdj] = open[iNext];
				if (JQ_IS_NETWORK(pAdj))
				{
					iFound = iAdj;
					break;
				}
				open.push_back(iAdj);
			}
		}
		for (int iPlot = iFound; iPlot >= 0; iPlot = parent[iPlot])
		{
			if (routeJobs.count(iPlot) > 0)
			{
				flags[iPlot] |= iBits;
			}
		}
	}
	#undef JQ_IS_NETWORK
	#undef JQ_IS_CHAIN
}

std::vector<const CvJob*> CvJobQueue::getOrderedJobs(PlayerTypes ePlayer) const
{
	CvJobQueueTimer kTimer(JOB_PERF_ORDER);
	std::vector<const CvJob*> jobs = getJobsOnCurrentMap();

	std::vector<int> order;	// configured criteria, each once
	for (int i = 0; i < NUM_JOB_TIEBREAK_SLOTS; i++)
	{
		const int eTie = m_aiSettings[JOB_SETTING_TIEBREAK_1 + i];
		if (eTie > JOB_TIEBREAK_NONE && eTie < NUM_JOB_TIEBREAKS && std::find(order.begin(), order.end(), eTie) == order.end())
		{
			order.push_back(eTie);
		}
	}
	std::vector<bool> used(NUM_JOB_TIEBREAKS, false);
	foreach_(const int eTie, order)
	{
		used[eTie] = true;
	}
	const CvMap& kMap = GC.getMap();
	const CvPlayer& kOwner = GET_PLAYER(ePlayer);
	std::map<int, int> connects;

	if (used[JOB_TIEBREAK_CONNECT_RESOURCE] || used[JOB_TIEBREAK_CONNECT_IMPROVEMENT])
	{
		markConnectingRoutes(ePlayer, jobs, connects);
	}
	std::vector<JobOrderEntry> entries(jobs.size());

	// The owner's cities on this map, for "Near a city" (always computed: it is the last word too)
	std::vector<std::pair<int, int> > cityAt;
	foreach_(const CvCity* pCity, kOwner.cities())
	{
		cityAt.push_back(std::make_pair(pCity->getX(), pCity->getY()));
	}

	for (int i = 0; i < (int)jobs.size(); i++)
	{
		const CvJob* pJob = jobs[i];
		const CvPlot* pPlot = kMap.plot(pJob->iX, pJob->iY);
		JobOrderEntry& kEntry = entries[i];
		kEntry.pJob = pJob;
		kEntry.iIndex = i;
		for (int t = 0; t < NUM_JOB_TIEBREAKS; t++)
		{
			kEntry.aiValue[t] = 0;
		}
		if (pPlot == NULL)
		{
			continue;
		}
		const CvCity* pWorkingCity = pPlot->getWorkingCity();
		const bool bOwnCity = pWorkingCity != NULL && pWorkingCity->getOwner() == ePlayer;

		if (used[JOB_TIEBREAK_NEW_RESOURCE])
		{
			const BonusTypes eBonus = pPlot->getNonObsoleteBonusType(kOwner.getTeam());
			const ImprovementTypes eImprovement = CvJobQueue::getBuildImprovement(pJob->eBuild);
			kEntry.aiValue[JOB_TIEBREAK_NEW_RESOURCE] = (tradesBonus(eImprovement, eBonus) && kOwner.getNumAvailableBonuses(eBonus) == 0) ? 1 : 0;
		}
		if (used[JOB_TIEBREAK_CONNECT_RESOURCE] || used[JOB_TIEBREAK_CONNECT_IMPROVEMENT])
		{
			const std::map<int, int>::const_iterator itr = connects.find(kMap.plotNum(pJob->iX, pJob->iY));
			const int iBits = (itr == connects.end()) ? 0 : itr->second;
			kEntry.aiValue[JOB_TIEBREAK_CONNECT_RESOURCE] = (iBits & 1) ? 1 : 0;
			kEntry.aiValue[JOB_TIEBREAK_CONNECT_IMPROVEMENT] = (iBits & 2) ? 1 : 0;
		}
		if (used[JOB_TIEBREAK_WORKED])
		{
			kEntry.aiValue[JOB_TIEBREAK_WORKED] = (bOwnCity && pPlot->isBeingWorked()) ? 1 : 0;
		}
		if (used[JOB_TIEBREAK_CITY_RADIUS])
		{
			kEntry.aiValue[JOB_TIEBREAK_CITY_RADIUS] = bOwnCity ? 1 : 0;
		}
		if (used[JOB_TIEBREAK_YIELD])
		{
			int iYield = 0;
			for (int iI = 0; iI < NUM_YIELD_TYPES; iI++)
			{
				iYield += getBuildYieldChange(pPlot, pJob->eBuild, (YieldTypes)iI, ePlayer);
			}
			kEntry.aiValue[JOB_TIEBREAK_YIELD] = iYield;
		}
		if (used[JOB_TIEBREAK_AGE])
		{
			kEntry.aiValue[JOB_TIEBREAK_AGE] = -pJob->iCreatedTurn;
		}
		int iNearest = MAX_INT;
		for (int c = 0; c < (int)cityAt.size(); c++)
		{
			iNearest = std::min(iNearest, stepDistance(pJob->iX, pJob->iY, cityAt[c].first, cityAt[c].second));
		}
		kEntry.aiValue[JOB_TIEBREAK_NEAR_CITY] = (iNearest == MAX_INT) ? 0 : -iNearest;
	}
	std::sort(entries.begin(), entries.end(), JobOrderLess(order));	// iIndex makes the order total: no ties left

	for (int i = 0; i < (int)entries.size(); i++)
	{
		jobs[i] = entries[i].pJob;
	}
	return jobs;
}

bool CvJobQueue::hasAskedThisTurn(int iGroupID) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itr = m_dispatch.find(GC.getMap().getType());
	return itr != m_dispatch.end() && itr->second.iAskedTurn == GC.getGame().getGameTurn()
		&& itr->second.asked.find(iGroupID) != itr->second.asked.end();
}

const CvJobAssignment* CvJobQueue::peekAssignment(int iGroupID) const
{
	const std::map<MapTypes, DispatchState>::const_iterator itr = m_dispatch.find(GC.getMap().getType());

	if (itr == m_dispatch.end() || itr->second.iTurn != GC.getGame().getGameTurn())
	{
		return NULL;
	}
	const std::map<int, CvJobAssignment>::const_iterator itrJob = itr->second.assignments.find(iGroupID);
	return (itrJob != itr->second.assignments.end()) ? &itrJob->second : NULL;
}

CvJobDispatchSummary CvJobQueue::getDispatchSummary() const
{
	const std::map<MapTypes, DispatchState>::const_iterator itr = m_dispatch.find(GC.getMap().getType());
	return (itr != m_dispatch.end()) ? itr->second.summary : CvJobDispatchSummary();
}

// --- Debug view: full search -------------------------------------------------------------------------------------------

void CvJobQueue::debugSearch(PlayerTypes ePlayer, int iX, int iY, BuildTypes eBuild, int& iUnits, int& iCanBuild, int& iReach, int& iReachAny)
{
	CvJobQueueTimer kTimer(JOB_PERF_QUERY);
	iUnits = iCanBuild = iReach = iReachAny = 0;

	const CvPlayer& kOwner = GET_PLAYER(ePlayer);
	const TeamTypes eTeam = kOwner.getTeam();
	CvPlot* pPlot = GC.getMap().plot(iX, iY);

	if (pPlot == NULL || eBuild < 0 || eBuild >= GC.getNumBuildInfos())
	{
		jobQueueLog("debug search (%d,%d): invalid plot or build", iX, iY);
		return;
	}
	// A manual search ends the backoff: the next run tries the job again. Not in a network game: the search
	// runs on one machine only, and a backoff that ends there alone would make the dispatchers disagree (OOS).
	const std::map<MapTypes, DispatchState>::iterator itrState = m_dispatch.find(GC.getMap().getType());
	if (itrState != m_dispatch.end() && !GC.getGame().isNetworkMultiPlayer())
	{
		const std::map<int, CvJobDispatchInfo>::iterator itrJob = itrState->second.jobs.find(dispatchKey(iX, iY, getSlotForBuild(eBuild)));
		if (itrJob != itrState->second.jobs.end())
		{
			itrJob->second.iFails = 0;
			itrJob->second.iRetryTurn = -1;
		}
	}
	const PlayerTypes ePlotOwner = pPlot->getOwner();
	jobQueueLog("debug search (%d,%d) %s on map %d: owner player %d%s%s, terrain %s, feature %s, %s, area %d, impassable %d, revealed %d, reachable by a unit type %d",
		iX, iY, jobQueueBuildName(eBuild), (int)GC.getMap().getType(),
		(int)ePlotOwner, ePlotOwner == ePlayer ? " (you)" : "",
		(ePlotOwner != NO_PLAYER && GET_TEAM(eTeam).isAtWar(GET_PLAYER(ePlotOwner).getTeam())) ? " (AT WAR)" : "",
		GC.getTerrainInfo(pPlot->getTerrainType()).getType(),
		pPlot->getFeatureType() == NO_FEATURE ? "none" : GC.getFeatureInfo(pPlot->getFeatureType()).getType(),
		pPlot->isWater() ? "water" : "land", pPlot->getArea(), (int)pPlot->isImpassable(eTeam), (int)pPlot->isRevealed(eTeam, false),
		(int)isBuildReachable(pPlot, eBuild));

	const std::vector<UnitTypes>& unitTypes = unitTypesWithBuild(eBuild);

	foreach_(CvUnit* pUnit, kOwner.units())
	{
		if (std::find(unitTypes.begin(), unitTypes.end(), pUnit->getUnitType()) == unitTypes.end())
		{
			continue;
		}
		iUnits++;
		const CvSelectionGroup* pGroup = pUnit->getGroup();
		const bool bCanBuild = pUnit->canBuild(pPlot, eBuild);
		const bool bEnemy = pPlot->isVisibleEnemyUnit(pUnit);
		const bool bEnter = pUnit->canEnterPlot(pPlot);
		int iTurnsRestricted = -1;
		int iTurnsAny = -1;

		if (pUnit->atPlot(pPlot))
		{
			iTurnsRestricted = iTurnsAny = 0;
		}
		else
		{
			int iPathTurns = 0;
			if (pUnit->generatePath(pPlot, MOVE_NO_ENEMY_TERRITORY, false, &iPathTurns))
			{
				iTurnsRestricted = iPathTurns;
			}
			iPathTurns = 0;
			if (pUnit->generatePath(pPlot, 0, false, &iPathTurns))
			{
				iTurnsAny = iPathTurns;
			}
		}
		iCanBuild += bCanBuild ? 1 : 0;
		iReach += iTurnsRestricted >= 0 ? 1 : 0;
		iReachAny += iTurnsAny >= 0 ? 1 : 0;

		jobQueueLog("  %s #%d at (%d,%d) area %d%s: automate %d, can work queue %d, missions %d, moves %d/%d, %d step(s) | canBuild %d, canEnterPlot %d, enemy on plot %d | path no-enemy-territory: %s, path unrestricted: %s",
			GC.getUnitInfo(pUnit->getUnitType()).getType(), pUnit->getID(), pUnit->getX(), pUnit->getY(), pUnit->plot()->getArea(),
			pUnit->getTransportUnit() != NULL ? " (cargo)" : "",
			pGroup ? (int)pGroup->getAutomateType() : -1, (int)pUnit->canAutomate(AUTOMATE_JOBQUEUE),
			pGroup ? pGroup->getLengthMissionQueue() : 0, pUnit->movesLeft(), pUnit->maxMoves(),
			stepDistance(pUnit->getX(), pUnit->getY(), iX, iY),
			(int)bCanBuild, (int)bEnter, (int)bEnemy,
			iTurnsRestricted < 0 ? "NONE" : CvString::format("%d turn(s)", iTurnsRestricted).c_str(),
			iTurnsAny < 0 ? "NONE" : CvString::format("%d turn(s)", iTurnsAny).c_str());
	}
	jobQueueLog("debug search (%d,%d) %s: %d unit(s) with the build, %d can build it there, %d reach it as the dispatcher searches, %d without restrictions",
		iX, iY, jobQueueBuildName(eBuild), iUnits, iCanBuild, iReach, iReachAny);
}
