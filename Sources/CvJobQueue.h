#pragma once

#ifndef CV_JOB_QUEUE_H
#define CV_JOB_QUEUE_H

// Job Queue mod: tile-improvement jobs a player paints on the map, worked off by workers
// automated with AUTOMATE_JOBQUEUE. One CvJobQueue per player (CvPlayer::getJobQueue()).
//
// A plot can hold one job per slot, so a road and a farm can be planned on the same tile.
// Painting a new build into an occupied slot replaces the old job.

class CvPlot;
class CvUnit;
class CvTaggedSaveFormatWrapper;

// Decision log of the Job Queue mod: <mod folder>\JobQueue.log, independent of the ini's LoggingEnabled.
// Truncated on the first write of each game session, flushed after every line. printf-style, no newline needed.
void jobQueueLog(const char* format, ...);
const char* jobQueueBuildName(BuildTypes eBuild);

// --- Performance measuring ------------------------------------------------------------------------------
// Every job-queue code path runs under a CvJobQueueTimer. The totals are kept per game turn and written as one
// "perf" line to JobQueue.log when the first timer of the next turn fires (local only, no game state).
// Python adds its own UI times through CyPlayer.addJobQueuePerf (microseconds).
enum JobPerfTypes
{
	JOB_PERF_UNIT_MOVE,		// AI_jobQueueMove, inclusive of a dispatch it triggers
	JOB_PERF_DISPATCH,		// CvJobQueue::dispatch, inclusive of its path searches
	JOB_PERF_PATH,			// generatePath calls of the dispatcher
	JOB_PERF_PRUNE,			// pruneFinished
	JOB_PERF_FILL,			// collectFillPlots (preview and fill)
	JOB_PERF_QUERY,			// other Python queries: palette, worker list, build status
	JOB_PERF_PLOT_HELP,		// job lines in the plot tooltip
	JOB_PERF_PY_OVERLAY,	// Python: overlay redraw
	JOB_PERF_PY_SCREEN,		// Python: painter screen update (per frame while open)
	JOB_PERF_REGION,		// Reach regions of a unit type (once per type and turn)
	JOB_PERF_ORDER,			// Job order with tie-breakers (dispatcher runs and the Jobs view)
	JOB_PERF_IDLE,			// Why free workers got nothing (detailed log only; inside dispatch)
	JOB_PERF_PARK,			// Idle workers looking for a city to wait in (inside unitMove)
	JOB_PERF_RECOMMEND,		// Recommendations view and overlay (collectRecommendations)
	// The steps of AI_jobQueueMove (inside unitMove, one after the other) - the "moves" log line
	JOB_PERF_MV_DANGER,		// Danger check, and the retreat it may start
	JOB_PERF_MV_STEP,		// check for and step off a water tile
	JOB_PERF_MV_ORDER,		// getAssignment, inclusive of a dispatch it triggers
	JOB_PERF_MV_WAIT,		// No job: look for a city, walk there or skip the turn
	JOB_PERF_MV_CHECK,		// canBuild on the job's tile
	JOB_PERF_MV_MOVE,		// Move mission to the job's tile (the game's own path search and the move)
	JOB_PERF_MV_BUILD,		// Build mission that leaves the build unfinished
	JOB_PERF_MV_BUILD_DONE,	// Build mission that finishes the build (the game then updates tile, city and routes)
	// The active human's turn outside the job queue - the "clock" log line
	JOB_PERF_AUTO_UNITS,	// CvPlayerAI::AI_unitUpdate from CvGame::updateMoves, inclusive of every unitMove
	JOB_PERF_END_MOVES,		// The autoMission pass over all groups after End Turn (running builds advance here)

	NUM_JOB_PERF
};
static const int JOB_PERF_FIRST_MOVE_PART = JOB_PERF_MV_DANGER;
static const int JOB_PERF_FIRST_CLOCK_PART = JOB_PERF_AUTO_UNITS;

class CvJobQueuePerf
{
public:
	static __int64 now();
	static void add(JobPerfTypes eType, __int64 iTicks);
	static void addMicroseconds(int eType, int iMicroseconds);
	// Wall clock of the active human's turn, for the "turn clock" lines of the detailed log. Local only.
	static void noteEndTurnPressed(PlayerTypes ePlayer);
	static void noteTurnOff(PlayerTypes ePlayer);
	static void noteTurnOn(PlayerTypes ePlayer, __int64 iEntryTicks);
};

// One line in CvPlayer::setTurnActive - times the switch of the active human's turn (on: their empire's doTurn).
class CvJobQueueTurnSwitch
{
public:
	CvJobQueueTurnSwitch(PlayerTypes ePlayer, bool bOn, bool bChanges)
		: m_ePlayer(ePlayer), m_bOn(bOn), m_bChanges(bChanges), m_iStart(CvJobQueuePerf::now())
	{
		if (m_bChanges && !m_bOn)
		{
			CvJobQueuePerf::noteTurnOff(m_ePlayer);
		}
	}
	~CvJobQueueTurnSwitch()
	{
		if (m_bChanges && m_bOn)
		{
			CvJobQueuePerf::noteTurnOn(m_ePlayer, m_iStart);
		}
	}
private:
	CvJobQueueTurnSwitch(const CvJobQueueTurnSwitch&);
	CvJobQueueTurnSwitch& operator=(const CvJobQueueTurnSwitch&);
	const PlayerTypes m_ePlayer;
	const bool m_bOn;
	const bool m_bChanges;
	const __int64 m_iStart;
};

class CvJobQueueTimer
{
public:
	explicit CvJobQueueTimer(JobPerfTypes eType) : m_eType(eType), m_iStart(CvJobQueuePerf::now()) {}
	~CvJobQueueTimer() { CvJobQueuePerf::add(m_eType, CvJobQueuePerf::now() - m_iStart); }
private:
	CvJobQueueTimer(const CvJobQueueTimer&);
	CvJobQueueTimer& operator=(const CvJobQueueTimer&);
	const JobPerfTypes m_eType;
	const __int64 m_iStart;
};

enum JobSlotTypes
{
	JOB_SLOT_IMPROVEMENT,	// build creates an improvement
	JOB_SLOT_ROUTE,			// build creates a route
	JOB_SLOT_OTHER,			// features: planting (bPlacesFeature improvements, FeatureChange) or removal, and anything else

	NUM_JOB_SLOTS
};

// 1 = highest ... 9 = lowest; workers take the lowest number first, then the nearest job.
// Saves from before the 1-9 scale stored 0 (normal) / 1 (high): read() maps 0 to the default, 1 stays 1.
enum JobPriorityTypes
{
	JOB_PRIORITY_HIGHEST = 1,
	JOB_PRIORITY_DEFAULT = 5,
	JOB_PRIORITY_LOWEST = 9,
};

// Flood fill: which plots a fill from one tile reaches. Every mode only takes plots where the job could be
// queued right now (revealed, player can build it there, not already done) and whose slot holds no job -
// or holds the same build at another priority than the fill's, which the fill then re-prioritises.
enum JobFillModes
{
	JOB_FILL_CONNECTED,		// from the origin through neighbouring eligible plots (8 directions)
	JOB_FILL_BORDERS,		// every eligible plot the player owns on this map
	JOB_FILL_FULL,			// every eligible plot on this map
	JOB_FILL_CITY,			// Eligible plots in the radius of the own city the origin belongs to (getFillCity)

	NUM_JOB_FILL_MODES
};
static const int JOB_FILL_MAX_PLOTS = 2000;	// hard cap per fill
static const int JOB_FILL_MAX_RADIUS = 3;	// Largest city radius (37 plots); 0 = the city's current radius
// Python and the net message carry mode and radius in one int: mode | (radius << 4). The preview query
// (CyPlayer.getJobFillPlots) adds the fill's priority as | (priority << 8) for re-prioritising (0 = none).
inline int packJobFillMode(JobFillModes eMode, int iRadius)	{ return (int)eMode | (iRadius << 4); }

// Per-player settings that change what units do: saved with the game and changed only through sendSetting,
// so every machine in a multiplayer game decides the same. The BUG options tab is only the control.
enum JobSettingTypes
{
	JOB_SETTING_WORKERS_PER_JOB,	// Max units working one job; 1 = no helpers
	JOB_SETTING_TIEBREAK_1,			// Tie-breaker slots 1-8, each a JobTieBreakTypes; among jobs of the same
	JOB_SETTING_TIEBREAK_LAST = JOB_SETTING_TIEBREAK_1 + 7,	// priority the first slot whose values differ decides
	JOB_SETTING_DISPATCH_MODE,		// JobDispatchModes
	JOB_SETTING_HELPER_TARGET,		// JobHelperTargets - where breadth first sends the workers left over
	JOB_SETTING_HELPER_MAX_TURNS,	// Extra workers only join a job at most this many path turns away; 0 = no limit
	JOB_SETTING_PULL_HELPERS,		// 1 = a free job nobody can take pulls a worker group from a job of lower priority
	JOB_SETTING_PULL_LAST,			// 1 = that may be a job's last group too (the job then waits; progress stays)
	JOB_SETTING_OVERFLOW,			// 1 = groups left over once every job has "workers per job" join one anyway

	NUM_JOB_SETTINGS
};
static const int NUM_JOB_TIEBREAK_SLOTS = JOB_SETTING_TIEBREAK_LAST - JOB_SETTING_TIEBREAK_1 + 1;

// How free workers are spread over the jobs. Stored in the settings: the numbers must not change.
enum JobDispatchModes
{
	JOB_DISPATCH_BREADTH_FIRST,	// every job in order gets one worker, the rest help (the helper target setting decides where)
	JOB_DISPATCH_FILL_FIRST,	// every job in order gets workers up to "workers per job" before the next gets any

	NUM_JOB_DISPATCH_MODES
};
// Which job in progress a left-over worker joins (breadth first). Stored in the settings.
enum JobHelperTargets
{
	JOB_HELPERS_NEAREST,		// the nearest job with room (step distance)
	JOB_HELPERS_MOST_URGENT,	// the job with room that comes first in dispatch order

	NUM_JOB_HELPER_TARGETS
};
static const int JOB_HELPER_MAX_TURNS_MAX = 50;	// Highest accepted travel limit

// What decides between jobs of the same priority (higher value first). Values are stored in the settings, so
// the numbers must not change; new criteria go at the end.
enum JobTieBreakTypes
{
	JOB_TIEBREAK_NONE,
	JOB_TIEBREAK_NEW_RESOURCE,			// the build's improvement yields a resource on the tile that the owner has none of
	JOB_TIEBREAK_CONNECT_RESOURCE,		// Route job on a painted chain linking an unconnected resource to the network
	JOB_TIEBREAK_CONNECT_IMPROVEMENT,	// The same for an unconnected improvement
	JOB_TIEBREAK_WORKED,				// a city works the tile now
	JOB_TIEBREAK_CITY_RADIUS,			// inside one of the owner's cities' work radius
	JOB_TIEBREAK_YIELD,					// sum of the yield changes (CvJobQueue::getBuildYieldChange)
	JOB_TIEBREAK_AGE,					// older job first
	JOB_TIEBREAK_NEAR_CITY,				// Nearer to the owner's nearest city first (steps); also the last word

	NUM_JOB_TIEBREAKS
};
static const int JOB_WORKERS_PER_JOB_DEFAULT = 3;
static const int JOB_WORKERS_PER_JOB_MAX = 8;
static const int JOB_DISPATCH_PATH_CANDIDATES = 3;	// Path searches per job (the nearest units by step distance)
static const int JOB_PARK_RETRY_TURNS = 5;			// Turns before a group that found no city to wait in looks again

// What the dispatcher gave a group of workers. Transient - rebuilt on demand, never saved.
struct CvJobAssignment
{
	int iX;
	int iY;
	BuildTypes eBuild;
	JobPriorityTypes ePriority;
	int iTurns;			// path turns at dispatch time; -1: picked without a path search
	bool bHelper;		// Joins a job another unit already works
};

// What the last dispatch run on a map did with a job (Jobs and Debug views). Transient, never saved.
enum JobDispatchResultTypes
{
	JOB_RESULT_NONE,		// not looked at: no free worker was left, or no run yet
	JOB_RESULT_ASSIGNED,	// a free worker got it in this run
	JOB_RESULT_WORKED,		// units were already working on it or heading there
	JOB_RESULT_NO_WORKER,	// no free queue worker can build it (CvUnit::canBuild)
	JOB_RESULT_NO_PATH,		// capable free workers were tried, none reached it
	JOB_RESULT_BACKOFF,		// Skipped after earlier NO_PATH runs, retried at iRetryTurn
	JOB_RESULT_UNREACHABLE,	// No unit type with the build may ever act on the plot (isBuildReachable)
	JOB_RESULT_SPACING,		// Too close to an improvement of its family, built or a queued job that wins
	JOB_RESULT_WAITING,		// An improvement waiting for the terrain or vegetation job on its tile
};

struct CvJobDispatchInfo
{
	CvJobDispatchInfo() : iWorkers(0), eResult(JOB_RESULT_NONE), iTried(0), iFails(0), iRetryTurn(-1) {}
	int iWorkers;			// units on it after the run (incl. helpers)
	JobDispatchResultTypes eResult;
	int iTried;				// path searches for it in the run
	int iFails;				// NO_PATH runs in a row
	int iRetryTurn;			// Skipped while the game turn is below this
};

// Numbers of the last dispatch run on a map (Debug view; the same as its "dispatch map" log line).
struct CvJobDispatchSummary
{
	CvJobDispatchSummary() : iTurn(-1), iJobs(0), iFreeJobs(0), iFreeGroups(0), iBusyGroups(0), iAssigned(0), iHelpers(0),
		iIdle(0), iPaths(0), iNoPath(0), iNoWorker(0), iBackoff(0), iUnreachable(0), iSpacing(0), iWaiting(0) {}
	int iTurn;
	int iJobs;
	int iFreeJobs;
	int iFreeGroups;
	int iBusyGroups;
	int iAssigned;
	int iHelpers;
	int iIdle;
	int iPaths;
	int iNoPath;
	int iNoWorker;			// a unit type could, but no free queue worker can build it now
	int iBackoff;
	int iUnreachable;		// No unit type ever can
	int iSpacing;			// Too close to an improvement of its family
	int iWaiting;			// Improvements waiting for the terrain or vegetation job on their tile
};
static const int JOB_BACKOFF_MAX_TURNS = 8;	// Skip 1, 2, 4, then 8 turns after NO_PATH runs

inline bool isValidJobPriority(int iPriority) { return iPriority >= JOB_PRIORITY_HIGHEST && iPriority <= JOB_PRIORITY_LOWEST; }

// Recommendations view: where to build what (improvements, routes, vegetation and terrain builds).
enum JobRecommendSources
{
	JOB_RECOMMEND_AI,		// the city AI's best build per worked tile (CvCityAI::AI_getBestBuild, what Automate Build follows)
	JOB_RECOMMEND_SCAN,		// own scan: per tile and slot the unlocked build with the largest gain
	NUM_JOB_RECOMMEND_SOURCES
};
// A build that gains the player a resource ranks above every yield.
enum JobRecommendBonusTiers
{
	JOB_RECOMMEND_BONUS_NONE,	// no resource gained
	JOB_RECOMMEND_BONUS_COPY,	// connects another copy of a resource the player already has
	JOB_RECOMMEND_BONUS_NEW,	// connects a resource none of the player's cities has
};
enum JobRecommendScopes
{
	JOB_RECOMMEND_CITY_TILES,	// tiles a city of the player works (its radius)
	JOB_RECOMMEND_OWNED,		// every tile the player owns (the city AI source only knows city tiles)
	JOB_RECOMMEND_FUTURE_RADII,	// Each city's radius-3 shape - what its radius grows to (own scan; the AI: city tiles)
	NUM_JOB_RECOMMEND_SCOPES
};
static const int JOB_RECOMMEND_FUTURE_RADIUS = 3;	// The largest city radius (culture expansion)
static const int JOB_RECOMMEND_RANK_TOTAL = -1;		// rank by the sum of all yields, else by one YieldTypes
static const int JOB_RECOMMEND_RANK_TRANSPORT = -2;	// transport mode: only route upgrades on tiles that have a route

// What a building needs in a city's vicinity - the kinds of CvJobVicinityLoss::iType
enum JobVicinityKinds
{
	JOB_VICINITY_TERRAIN,
	JOB_VICINITY_FEATURE,
	JOB_VICINITY_IMPROVEMENT,
	NUM_JOB_VICINITY_KINDS
};

// A build would take a city's last tile of a terrain, vegetation or improvement a building needs there
struct CvJobVicinityLoss
{
	CvJobVicinityLoss() : iCityID(-1), iKind(-1), iType(-1), eBuilding(NO_BUILDING) {}
	int iCityID;
	int iKind;			// JobVicinityKinds
	int iType;			// TerrainTypes / FeatureTypes / ImprovementTypes that goes
	BuildingTypes eBuilding;	// a building that needs it (one the city has, if any)
};

struct CvJobRecommendation
{
	int iX;
	int iY;
	BuildTypes eBuild;
	JobSlotTypes eSlot;
	int aiYield[NUM_YIELD_TYPES];	// getBuildYieldChange per yield
	int iValue;						// AI source: the city AI's value; scan: the ranked yield gain; transport: the route's value
	int iCityID;					// the city working the tile, -1 outside every radius
	bool bUpgrades;					// the improvement grows into another one over time
	BonusTypes eBonus;				// the resource the build connects (NO_BONUS: none)
	JobRecommendBonusTiers eBonusTier;
	bool bNeedsRoute;				// it trades the resource, but the tile still needs a route to reach a city
	BuildTypes eReplaces;			// The queued job of the slot it would replace (NO_BUILD: the slot is free)
	int iReplacesPriority;			// that job's priority (-1: none) - a replacement keeps it
	ImprovementTypes eGrowsInto;	// Scored as this later form of its improvement (NO_IMPROVEMENT: as built)
	int iGrowTurns;					// Turns of growth to that form while the tile is worked (0: none)
	BuildTypes eThenBuild;			// The improvement for the tile that eBuild (terrain or vegetation) prepares
	BuildTypes eAfterBuild;			// The queued terrain or vegetation job the improvement eBuild comes after
};

struct CvJob
{
	CvJob() : eMap(NO_MAP), iX(-1), iY(-1), eBuild(NO_BUILD), ePriority(JOB_PRIORITY_DEFAULT), iCreatedTurn(-1), eFinalBuild(NO_BUILD) {}

	MapTypes eMap;
	int iX;
	int iY;
	BuildTypes eBuild;
	JobPriorityTypes ePriority;
	int iCreatedTurn;
	// A terraform chain - eBuild is the current step, eFinalBuild the terraform the player asked for (its terrain is
	// the chain's goal); the next step is queued when one finishes. NO_BUILD: an ordinary job.
	BuildTypes eFinalBuild;

	JobSlotTypes getSlot() const;
	// The build whose result the job stands for: the chain's last terraform, else eBuild.
	BuildTypes getEffectBuild() const { return eFinalBuild != NO_BUILD ? eFinalBuild : eBuild; }
};

class CvJobQueue
{
public:
	CvJobQueue();

	// GAMEOPTION_JOB_QUEUE. Off: no queue automation, no job changes (net messages are dropped), no job check-off,
	// no tooltip lines; Python hides the painter and the overlay. The jobs stay in the save, dormant.
	static bool isEnabled();
	// CvGame::setOption after a switch in a running game. Off: queue workers lose their automation and the dispatch
	// state is dropped. On: jobs finished while the option was off are pruned.
	static void onOptionChanged(bool bEnabled);

	// The improvement eBuild leaves on the tile - NO_IMPROVEMENT for a build that changes terrain or vegetation
	// (its improvement is a placeholder the game never places)
	static ImprovementTypes getBuildImprovement(BuildTypes eBuild);
	static JobSlotTypes getSlotForBuild(BuildTypes eBuild);

	// Session-wide change counter, bumped by every change to any player's queue (also clear and load).
	// Never goes back, so the Python overlay redraws only when this differs from what it last drew.
	static int getRevision();
	static int getWorkRevision();	// Like getRevision, but not bumped when jobs only go away (done or removed)

	// Yield preview: how much eYield on the plot changes once eBuild is done, for ePlayer. Accounts for the
	// feature removed or planted, the improvement replaced and the route built (incl. the improvement's route
	// bonus). Thresholds (golden age, extra-yield civics) are not re-applied, so it is a close estimate.
	// eAs: an improvement build counted as if it placed eAs - a form its improvement grows into.
	static int getBuildYieldChange(const CvPlot* pPlot, BuildTypes eBuild, YieldTypes eYield, PlayerTypes ePlayer,
		ImprovementTypes eAs = NO_IMPROVEMENT);

	// Palette filter for the painter: the build is not disabled, not obsolete and its tech is known.
	static bool isBuildUnlocked(PlayerTypes ePlayer, BuildTypes eBuild);

	// True if at least one unit the player owns has the build in its build list (else no worker can take it).
	static bool hasUnitForBuild(PlayerTypes ePlayer, BuildTypes eBuild);

	// True if at least one unit type with eBuild in its build list may act on the plot at all - a shared map
	// category (C2C keeps land units out of space and so on) and a fitting domain (CvPlot::isValidDomainForAction).
	// Unit type data only (no tech, promotions or path), so it is cheap enough for whole-map scans; the worker AI
	// still checks the real unit. Without it, fills and highlights offered e.g. roads in space.
	// An impassable plot (peaks excepted) also needs a unit type with bCanMoveImpassable - e.g. TERRAIN_ORBIT,
	// where Cislunar workers may build orbital trajectories but never stand.
	static bool isBuildReachable(const CvPlot* pPlot, BuildTypes eBuild);

	// Spacing rule: an improvement with iUniqueRange may not be built within that many tiles (a square) of
	// another improvement of its family - the same finalImprovementUpgrade, so Abatis ... Command Center are one
	// family (CvPlot::canBuild). Range 0 / NO_IMPROVEMENT: the build has no such rule.
	static int getSpacingRange(BuildTypes eBuild);
	static ImprovementTypes getSpacingFamily(BuildTypes eBuild);

	// Flood fill. collectFillPlots is used for both the preview and the fill itself, so they never differ.
	// Returns at most JOB_FILL_MAX_PLOTS plots, in a deterministic order (same on every machine).
	// iRadius: JOB_FILL_CITY only (0 = the city's current radius).
	// iPriority: plots whose slot holds eBuild at another priority are taken too (0 = never).
	// bSpaced: a build with a spacing rule keeps only the plots out of range of plots picked before them, in
	// the fill's order; false for the possible-tile highlight, which shows every plot a single job could take.
	std::vector<CvPlot*> collectFillPlots(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, int iRadius = 0,
		int iPriority = 0, bool bSpaced = true) const;
	// Queues eBuild with ePriority on every plot collectFillPlots returns. Returns the number of jobs added.
	int fill(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, int iRadius = 0);
	// The own city a city-radius fill from pPlot covers: the city on the plot, else the own city working the plot,
	// else the nearest own city (step distance, first in city order on a tie) whose fill radius reaches the plot. NULL if none.
	static const CvCity* getFillCity(PlayerTypes ePlayer, const CvPlot* pPlot, int iRadius);
	// The radius a fill of pCity uses (iRadius, or the city's current one for 0); 0 for NULL.
	static int getFillCityRadius(const CvCity* pCity, int iRadius);

	void clear();	// all jobs (keeps the settings)
	void reset();	// jobs, settings and dispatch state (new game / player reset)

	// --- Settings -------------------------------------------------------------------------------------
	int getSetting(JobSettingTypes eSetting) const;
	bool setSetting(JobSettingTypes eSetting, int iValue);	// false (and no change) for an invalid value
	static void sendSetting(PlayerTypes ePlayer, JobSettingTypes eSetting, int iValue);

	// --- Dispatcher ------------------------------------------------------------------------------
	// The job assigned to the group of pUnit, or NULL (nothing for it). Runs dispatch() first when the turn, the
	// map or the queue changed since the last run, or the group was not free at that run.
	const CvJobAssignment* getAssignment(const CvUnit* pUnit);

	// Per-candidate lines in JobQueue.log. Local (no game state), set from the BUG option.
	static void setDetailedLog(bool bDetailed);
	static bool isDetailedLog();

	// The last run's result for a job on the current map, and the run's numbers.
	CvJobDispatchInfo getDispatchInfo(int iX, int iY, JobSlotTypes eSlot) const;
	CvJobDispatchSummary getDispatchSummary() const;
	// Worker list: true if the group's automation asked for a job this turn (on the current map). An idle queue
	// worker that has not asked yet simply was not moved yet - after a load, or switched to the queue this turn.
	bool hasAskedThisTurn(int iGroupID) const;
	// The group's job from this turn's last dispatcher run on the current map, or NULL - without a new run.
	const CvJobAssignment* peekAssignment(int iGroupID) const;

	// Tries EVERY unit of the player that has eBuild in its build list (any automation, cargo included)
	// on the plot: canBuild, canEnterPlot, enemy, path with the dispatcher's flags and without, and writes it all
	// to JobQueue.log. Also ends a backoff of that job. Local: reads game state, changes only dispatch info.
	void debugSearch(PlayerTypes ePlayer, int iX, int iY, BuildTypes eBuild, int& iUnits, int& iCanBuild, int& iReach, int& iReachAny);

	// Puts the unit's group on AUTOMATE_JOBQUEUE on every machine (same as the game's automate command).
	static void sendAutomate(PlayerTypes ePlayer, int iUnitID);

	// --- ask now instead of next turn ------------------------------------------------------------
	// A human's automated groups only run their AI when the game says so (no unit waiting for orders, or end of
	// turn), and a queue worker that found nothing holds for the rest of the turn (MISSION_SKIP). So a group
	// switched to the queue mid-turn, or one that idles while new jobs were painted, can wait a whole turn.
	// CvUnit::automate(AUTOMATE_JOBQUEUE) marks the group. SendDispatchIdle marks every idle queue
	// group of the player on every machine. updatePending (CvGame::updateMoves, human players, nothing busy)
	// then runs one fresh dispatch for all marked groups and lets each one act on its job right away.
	void markPending(const CvSelectionGroup* pGroup);
	// "Split, then automate": CvUnit::automate(AUTOMATE_JOBQUEUE_SPLIT) automates the group and marks it here; the
	// next updatePending splits it into single units and automates each queue worker alone. Not at once: the command
	// reaches the units inside CvSelectionGroup::doCommand's loop over the group, which a split would break.
	void markSplit(const CvSelectionGroup* pGroup);
	int markIdlePending(PlayerTypes ePlayer);		// returns the number of groups marked
	bool hasPending() const;						// current map
	void updatePending(PlayerTypes ePlayer);

	// The own city an idle queue group should wait in - nearest by steps in its reach region, checked by
	// path search (up to JOB_DISPATCH_PATH_CANDIDATES cities) - or NULL. A group that found none asks again after
	// JOB_PARK_RETRY_TURNS turns. The dispatcher counts a group on its way there (MISSIONAI_JOBQUEUE_PARK) as free
	// and stops it when it gets a job.
	CvPlot* findParkingCity(CvSelectionGroup* pGroup);
	// The waiting job an idle group was reserved for at the last full run (its plot), if any.
	bool getParkTarget(int iGroupID, int& iX, int& iY) const;
	void noteParkFailed(const CvSelectionGroup* pGroup, const CvPlot* pCity);
	bool isStuckThisTurn(int iGroupID) const;	// Found stuck in a run this turn
	// A land unit (not cargo) with moves left on a water tile (a tunnel), with an enterable land neighbour and no
	// queued job it can build on its own tile - it steps onto land before it asks for a job, and no run plans it.
	bool shouldStepOntoLand(const CvUnit* pUnit) const;
	// Where a group's last move mission was heading (a job or a city to wait in). A unit that stops on a water
	// tile on the way steps off it towards that tile, not back to where it came from. NULL forgets it.
	void noteMoveTarget(const CvSelectionGroup* pGroup, const CvPlot* pTarget);
	bool getMoveTarget(int iGroupID, int& iX, int& iY) const;
	// The group's move to a helper or overflow target picked without a path search failed - drop that assignment
	// and search its paths from now on.
	void noteMoveFailed(const CvSelectionGroup* pGroup);
	// With the detailed log on, one line on why a group may not get away from its plot (and the path to pTarget).
	void logGroupDiagnosis(const CvSelectionGroup* pGroup, const CvPlot* pTarget, const char* szWhy) const;

	// Reach region per plot index on the current map for units of eType owned by ePlayer (-1 = may not stand
	// there) - the reach regions, for the Debug view's region display.
	const std::vector<int>& getReachRegions(PlayerTypes ePlayer, UnitTypes eType);

	// Recommended builds on the current map (Recommendations view and its overlay), at most one per tile and slot.
	// Leaves out slots that hold a job, builds already there, builds no unit type can reach, builds no unit of the
	// player has, and builds that would cost a resource. The scan picks per tile and slot the build that gains a
	// resource, else the one with the largest gain in iRankYield (JOB_RECOMMEND_RANK_TOTAL = all yields), and keeps
	// only gains above 0. A route is recommended for a gain in yield or to connect a resource to a city.
	// JOB_RECOMMEND_RANK_TRANSPORT lists only route upgrades instead (best route per tile that has one).
	// bReplace: slots with a queued job are scanned too; a build is recommended there only when it beats the
	// queued one (isBetterOption; the city AI source: when its pick differs), as a replacement of that job.
	// bTerraform: builds that change the terrain are candidates too (alone and as the first build of a pair).
	// bChains: a terraform the tile cannot take directly counts as the chain to its terrain.
	void collectRecommendations(PlayerTypes ePlayer, JobRecommendSources eSource, JobRecommendScopes eScope, int iRankYield,
		bool bReplace, bool bTerraform, bool bChains, std::vector<CvJobRecommendation>& result) const;
	static void sendDispatchIdle(PlayerTypes ePlayer);

	// Adds or replaces the job in the build's slot on that plot of the current map. The same build at another
	// priority only changes the priority (age and dispatch state stay). Returns false (and changes nothing) for an
	// invalid plot, build or priority, or when the slot holds exactly this job already.
	// With ePlayer, a terraform the tile cannot take directly becomes a chain (its first step, eFinalBuild = eBuild).
	bool addJob(int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, PlayerTypes ePlayer = NO_PLAYER);
	// The shortest row of terraform builds (unlocked for the player) from eFrom to eTo; false if none or eFrom == eTo.
	static bool getTerraformPath(PlayerTypes ePlayer, TerrainTypes eFrom, TerrainTypes eTo, std::vector<BuildTypes>& path);
	// The player can build eBuild on the plot now - or, with bChains, the first step of a chain to its terrain.
	static bool canStartBuild(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, bool bChains);

	// Removes the job in one slot, or in all slots when eSlot == NUM_JOB_SLOTS. Returns the number removed.
	int removeJob(int iX, int iY, JobSlotTypes eSlot = NUM_JOB_SLOTS);

	// Job in a slot on that plot of the current map, or NULL.
	const CvJob* getJob(int iX, int iY, JobSlotTypes eSlot) const;
	// An improvement job that waits for the terrain or vegetation job on its tile (it cannot be built before).
	bool isWaitingForTile(PlayerTypes ePlayer, const CvJob& job) const;
	// Whether eBuild on the plot (after the queued jobs there) takes the last tile of a terrain, vegetation or
	// improvement a building needs in the vicinity of one of the player's cities (the first such need goes to kLoss).
	static bool getVicinityLoss(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, CvJobVicinityLoss& kLoss);

	// The plot that keeps eBuild off pPlot by the spacing rule, or NULL. First a built improvement of the
	// family within the build's range (pPlot itself included, as in CvPlot::canBuild); then a queued job of the family
	// on another plot within either job's range that wins over pSelf (priority, then age, then plot order). pSelf ==
	// NULL means a new job: every queued one wins. bPlanned: the conflict is a queued job.
	const CvPlot* getSpacingConflict(const CvPlot* pPlot, BuildTypes eBuild, const CvJob* pSelf, bool& bPlanned) const;

	int getNumJobs() const;							// all maps
	int getNumJobsOnCurrentMap() const;

	// All jobs on the current map, in a stable order (map, x, y, slot).
	std::vector<const CvJob*> getJobsOnCurrentMap() const;
	// The jobs on the current map in the dispatcher's order: priority, then the tie-breaker slots, then (map, x,
	// y, slot). Computed from the game state at the call - the dispatcher never reuses an older result (MP).
	std::vector<const CvJob*> getOrderedJobs(PlayerTypes ePlayer) const;

	// A build finished on that plot of the current map: drop the job in its slot if it asked for this build.
	void onBuildFinished(int iX, int iY, BuildTypes eBuild);

	// Drop jobs on the current map whose plot already shows the result (the improvement or one of its
	// upgrades, an equal or better route, the feature gone). Catches work done by hand or by other units.
	// Returns the number of jobs removed.
	int pruneFinished();
	bool continueChain(const CvJob& done);	// Queues the next step of a finished chain step; true if it did
	bool freesWaitingJob(int iX, int iY) const;

	// True if the plot already has what the job asks for (see pruneFinished).
	static bool isJobDone(const CvJob& job, const CvPlot* pPlot);
	// Region of a plot for the views' "Group: region": its terrain's first map category (Earth, Lunar,
	// Martian, ...), split into connected bodies; a category with several bodies numbers them in map order
	// ("Martian 1", "Martian 2"). Flood fill per map and turn, cached. iBody: -1 = terrain without a category.
	static void getRegion(const CvPlot* pPlot, int& iBody, CvWString& szLabel);

	void read(CvTaggedSaveFormatWrapper& wrapper);
	void write(CvTaggedSaveFormatWrapper& wrapper) const;

	// --- Network (multiplayer-safe changes) ---------------------------------------------------------------
	// Every change made by a player goes out as a ModNetMessage and is applied by executeNetMessage on all
	// machines in the same order. Format: iData1 = JOB_NET_MAGIC | op, iData2 = player, iData3 = (x << 16) | y,
	// iData4 = build (ADD, FILL) or slot (REMOVE), iData5 = priority (ADD) or (fill mode << 8) | priority (FILL).
	// SETTING: iData3 = setting, iData4 = value. AUTOMATE: iData3 = unit ID. DISPATCH_IDLE: no data.
	static void sendAdd(PlayerTypes ePlayer, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority);
	static void sendRemove(PlayerTypes ePlayer, int iX, int iY, JobSlotTypes eSlot);	// NUM_JOB_SLOTS = all slots
	static void sendClear(PlayerTypes ePlayer);
	static void sendFill(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, JobPriorityTypes ePriority, int iRadius = 0);

	// Called from CvNetModNetMessage::Execute. Returns true if the message was a job queue message (handled
	// here, not passed on to Python); false for any other mod's message.
	static bool executeNetMessage(int iData1, int iData2, int iData3, int iData4, int iData5);

private:
	struct Key
	{
		Key(MapTypes eMap, int iX, int iY, JobSlotTypes eSlot) : eMap(eMap), iX(iX), iY(iY), eSlot(eSlot) {}

		bool operator<(const Key& other) const
		{
			if (eMap != other.eMap) return eMap < other.eMap;
			if (iX != other.iX) return iX < other.iX;
			if (iY != other.iY) return iY < other.iY;
			return eSlot < other.eSlot;
		}

		MapTypes eMap;
		int iX;
		int iY;
		JobSlotTypes eSlot;
	};
	typedef std::map<Key, CvJob> JobMap;

	static void bumpRevision(bool bRemovalOnly = false);

	// The plot could take eBuild as a new fill job: see JobFillModes.
	bool isFillEligible(PlayerTypes ePlayer, const CvPlot* pPlot, BuildTypes eBuild, int iPriority = 0) const;
	// collectFillPlots without the spacing pass.
	std::vector<CvPlot*> collectFillCandidates(PlayerTypes ePlayer, JobFillModes eMode, int iX, int iY, BuildTypes eBuild, int iRadius,
		int iPriority) const;

	// Assigns jobs on the current map to the owner's free AUTOMATE_JOBQUEUE groups (see CvJobQueue.cpp).
	// bPartial: only jobs went away since the last run this turn - plan just the groups that are new to the plan
	// or lost their job; the rest keep their assignments, and the last full run's per-job verdicts stand.
	void dispatch(PlayerTypes ePlayer, bool bPartial = false);
	// Plot index -> bits (1 = connects a resource, 2 = an improvement) for the route jobs that do so.
	void markConnectingRoutes(PlayerTypes ePlayer, const std::vector<const CvJob*>& jobs, std::map<int, int>& flags) const;

	// The reach region of the plot for units of eType owned by ePlayer, -1 if such units may not stand there.
	// Regions are the connected plots such a unit may stand on by type-level rules (map category, domain, impassable
	// terrain/features without the tech, impassable plots), computed once per type and turn. Never stricter than
	// CvUnit::canEnterPlot; transport, borders and units in the way are left to the path search.
	int getReachRegion(PlayerTypes ePlayer, UnitTypes eType, const CvPlot* pPlot);
	// False only if the group's head can certainly not walk to pPlot (other region). Promotions that change movement
	// (flying, impassable, all terrain) and a head outside every region (e.g. carried) make it true.
	bool isInReachRegion(const CvSelectionGroup* pGroup, const CvPlot* pPlot);
	// A group that just got a job acts on it right away: one on its way to a city stops that walk, one that
	// skipped earlier this turn (ACTIVITY_HOLD) is woken. Both via markPending / updatePending.
	void wakeAssigned(CvSelectionGroup* pGroup);

	// Key of a job slot on the current map in DispatchState::jobs.
	static int dispatchKey(int iX, int iY, JobSlotTypes eSlot);
	// A (re)painted job starts without backoff.
	void forgetDispatchInfo(int iX, int iY, JobSlotTypes eSlot);

	JobMap m_jobs;
	int m_aiSettings[NUM_JOB_SETTINGS];

	// Dispatcher state per map, transient. Per map because C2C keeps the selection groups per map (IDs can repeat
	// across maps) and the AI switches maps while it moves units - one shared state re-dispatched on every switch.
	struct DispatchState
	{
		DispatchState() : iTurn(-1), iRevision(-1), iWorkRevision(-1), iAskedTurn(-1), bForceRun(false), iRegionTurn(-1), iPathTurn(-1) {}
		int iTurn;
		int iRevision;
		int iWorkRevision;							// getWorkRevision() at the last run
		std::set<int> idle;							// Groups that were free at a run this turn and got nothing
		std::map<UnitTypes, int> workforce;			// Queue worker units per type at the last run
		std::map<int, CvJobAssignment> assignments;	// by group ID
		std::set<int> groups;						// groups that were free at the last run (or asked since)
		std::map<int, CvJobDispatchInfo> jobs;		// by dispatchKey; rebuilt each run, backoff carried over
		CvJobDispatchSummary summary;
		int iAskedTurn;
		std::set<int> asked;						// groups whose automation called getAssignment in iAskedTurn
		std::set<int> pending;						// Groups to update as soon as nothing is busy
		bool bForceRun;								// Next getAssignment runs dispatch() even if nothing changed
		int iRegionTurn;							// Turn the regions were computed in
		std::map<UnitTypes, std::vector<int> > regions;	// Per unit type, region per plot index (-1 = cannot stand)
		// Path searches done this turn, ((mover, moves), (group plot index, job plot index)) -> path turns, -1 = no
		// path. Mover: a single-unit group is its unit type (-1 - type), so a stack of one type on a tile searches
		// once; a bigger group is its ID. Moves: moves left * 8192 + max moves. Not searched again until the turn ends.
		// Same runs on every machine, so it is MP-safe like the backoff.
		typedef std::pair<std::pair<int, int>, std::pair<int, int> > PathKey;
		int iPathTurn;
		std::map<PathKey, int> paths;
		std::map<int, int> parkRetry;				// Group ID -> first turn to look for a city again
		std::map<int, int> stuckTurn;				// Group ID -> turn it was found stuck in (no job that turn)
		std::map<int, int> parkNear;				// Idle group ID -> plot index of the waiting job reserved for it
		std::map<int, int> parkFailed;				// Group ID -> plot index of the city its last parking move failed for
		std::set<int> verifyPaths;					// Groups whose unsearched helper move failed - searched again
		std::set<int> split;						// Groups to split into single queue workers (not saved: lost on a save)
		std::map<int, int> moveTarget;				// Group ID -> plot index its last move mission was heading for
	};
	std::map<MapTypes, DispatchState> m_dispatch;
};

#endif
