//	Class representing a set of plots reachable in a fixed number of tiles with given flags

#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvCity.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvMap.h"
#include "CvPlot.h"
#include "CvReachablePlotSet.h"
#include "CvSelectionGroup.h"

CvReachablePlotSet::const_iterator::const_iterator(const CvReachablePlotSet* parent, const ReachablePlotMap::const_iterator& itr) : m_parent(parent)
{
	m_itr = itr;
}

CvReachablePlotSet::const_iterator& CvReachablePlotSet::const_iterator::operator++()
{
	PROFILE_EXTRA_FUNC();
	do
	{
		++m_itr;
	} while( m_itr != m_parent->end().m_itr && m_itr->second.iStepDistance > m_parent->m_iRange );

	return (*this);
}

bool CvReachablePlotSet::const_iterator::operator==(const const_iterator& other) const
{
	return other.m_itr == m_itr;
}

bool CvReachablePlotSet::const_iterator::operator!=(const const_iterator& other) const
{
	return other.m_itr != m_itr;
}

CvReachablePlotSet::const_iterator& CvReachablePlotSet::const_iterator::operator=(const const_iterator& other)
{
	m_itr = other.m_itr;
	m_parent = other.m_parent;

	return (*this);
}

CvPlot*	CvReachablePlotSet::const_iterator::plot() const
{
	if ( m_itr == m_parent->end().m_itr )
	{
		return NULL;
	}
	return m_itr->first;
}

int CvReachablePlotSet::const_iterator::stepDistance() const
{
	if ( m_itr == m_parent->end().m_itr )
	{
		return MAX_INT;
	}
	return m_itr->second.iStepDistance;
}

int CvReachablePlotSet::const_iterator::outsideBorderDistance() const
{
	if (m_itr == m_parent->end().m_itr)
	{
		return MAX_INT;
	}
	return m_itr->second.iOutsideOwnedDistance;
}

bool CvReachablePlotSet::const_iterator::isExpandable() const
{
	if (m_itr == m_parent->end().m_itr)
	{
		return false;
	}
	return m_itr->second.bExpandable;
}

int CvReachablePlotSet::const_iterator::getOpaqueInfo(int iActivityId) const
{
	if (m_itr == m_parent->end().m_itr)
	{
		return 0;
	}
	return m_itr->second.iOpaqueInfo[iActivityId];
}

void CvReachablePlotSet::const_iterator::setOpaqueInfo(int iActivityId, int iValue)
{
	if ( m_itr != m_parent->end().m_itr )
	{
		*(int*)&(m_itr->second.iOpaqueInfo[iActivityId]) = iValue;
	}
}

CvReachablePlotSet::CvReachablePlotSet(const CvSelectionGroup * group, int iFlags, int iRange, bool bCachable, int iOutsideOwnedRange)
{
	m_group = group;
	//	Always include move-through-enemy flag when constructing reachable sets
	//	because otherwise any flagless move that tries to target a tile to attack
	//	(so has an enemy in its terminal node) will register as unreachable
	m_iFlags = iFlags | MOVE_THROUGH_ENEMY;

	m_proxyTo = NULL;
	m_iRange = -1;
	m_iOutsideOwnedRange = iOutsideOwnedRange;
	m_bCachable = bCachable;
	m_reachablePlots = NULL;

	if ( iRange != -1 )
	{
		Populate(iRange);
	}
}

CvReachablePlotSet::~CvReachablePlotSet()
{
	SAFE_DELETE(m_reachablePlots);
}

CvReachablePlotSet::const_iterator CvReachablePlotSet::begin() const
{
	PROFILE_EXTRA_FUNC();
	CvReachablePlotSet::const_iterator result = CvReachablePlotSet::const_iterator(this, (m_proxyTo == NULL ? m_reachablePlots->begin() : m_proxyTo->m_reachablePlots->begin()));

	while (result != end() && result.stepDistance() > m_iRange)
	{
		++result;
	}
	return result;
}

CvReachablePlotSet::const_iterator CvReachablePlotSet::end() const
{
	return CvReachablePlotSet::const_iterator(this, (m_proxyTo == NULL ? m_reachablePlots->end() : m_proxyTo->m_reachablePlots->end()));
}

CvReachablePlotSet::const_iterator CvReachablePlotSet::find(CvPlot* plot) const
{
	if ( m_proxyTo == NULL )
	{
		return CvReachablePlotSet::const_iterator(this, m_reachablePlots->find(plot));
	}
	CvReachablePlotSet::const_iterator result = m_proxyTo->find(plot);

	if (result.stepDistance() <= m_iRange)
	{
		// Re-wrap with 'this' as the parent instead of the cache root (m_proxyTo) that
		// produced result, so the iterator clips against this set's range if it is ever
		// incremented, consistent with begin()/end().
		return CvReachablePlotSet::const_iterator(this, result.m_itr);
	}
	return end();
}

int CvReachablePlotSet::getRange() const
{
	return m_proxyTo == NULL ? m_iRange : m_proxyTo->m_iRange;
}

void CvReachablePlotSet::setRange(int iRange)
{
	if (m_proxyTo == NULL)
	{
		m_iRange = iRange;
	}
	else m_proxyTo->m_iRange = iRange;
}

typedef struct CvReachablePlotSetCacheEntry
{
	CvReachablePlotSet*	plotSet;
	int					iLRUSeq;
} CvReachablePlotSetCacheEntry;

// C2C Optimization: Increased cache size from 2 to 16 to reduce cache eviction rate
// during AI pathing and group movement evaluations across large mod maps.
#define	PLOT_SET_CACHE_SIZE	16
typedef struct
{
	CvReachablePlotSetCacheEntry	cacheEntries[PLOT_SET_CACHE_SIZE];
	int								iNextLRU;
} PlotSetCache;

static PlotSetCache* CachedPlotSets = NULL;

void CvReachablePlotSet::ClearCache()
{
	PROFILE_EXTRA_FUNC();
	if (CachedPlotSets != NULL)
	{
		for (int iI = 0; iI < PLOT_SET_CACHE_SIZE; iI++)
		{
			SAFE_DELETE(CachedPlotSets->cacheEntries[iI].plotSet);
		}
	}
}

CvReachablePlotSet* CvReachablePlotSet::findCachedPlotSet(const CvSelectionGroup* pGroup, int iFlags, int iOutsideOwnedRange)
{
	PROFILE_EXTRA_FUNC();
	if (CachedPlotSets == NULL)
	{
		CachedPlotSets = new PlotSetCache;

		CachedPlotSets->iNextLRU = 1;

		for(int iI = 0; iI < PLOT_SET_CACHE_SIZE; iI++)
		{
			CachedPlotSets->cacheEntries[iI].iLRUSeq = 0;
			CachedPlotSets->cacheEntries[iI].plotSet = NULL;
		}
	}

	CvReachablePlotSetCacheEntry* pLRUEntry = NULL;
	int iBestLRU = MAX_INT;

	for (int iI = 0; iI < PLOT_SET_CACHE_SIZE; iI++)
	{
		CvReachablePlotSetCacheEntry* entry = &CachedPlotSets->cacheEntries[iI];

		if (entry->plotSet == NULL)
		{
			pLRUEntry = entry;
			break;
		}
		if (entry->plotSet->m_group == pGroup && entry->plotSet->m_iFlags == iFlags && entry->plotSet->m_iOutsideOwnedRange == iOutsideOwnedRange)
		{
			entry->iLRUSeq = CachedPlotSets->iNextLRU++;
			return entry->plotSet;
		}
		if (entry->iLRUSeq < iBestLRU)
		{
			iBestLRU = entry->iLRUSeq;
			pLRUEntry = entry;
		}
	}

	// ARCHITECTURAL NOTE: evicting the LRU root frees it even if some live wrapper's m_proxyTo
	// still points at it, which would dangle that proxy (use-after-free). This is safe only
	// because cachable wrappers are short-lived stack locals: none stays alive across the
	// PLOT_SET_CACHE_SIZE distinct-key lookups it would take to evict its own root. If that ever
	// stops holding (deeper nesting of cachable sets in one scope), this needs pinning/refcounting.
	SAFE_DELETE(pLRUEntry->plotSet);

	// Must pass iOutsideOwnedRange through: it is part of the cache key (above), so
	// defaulting it to -1 here both computes the set unconstrained and guarantees the
	// cached entry can never match a real requested border range on a later lookup.
	pLRUEntry->plotSet = new CvReachablePlotSet(pGroup, iFlags, -1, true, iOutsideOwnedRange);
	pLRUEntry->plotSet->m_reachablePlots = new ReachablePlotMap();
	pLRUEntry->iLRUSeq = CachedPlotSets->iNextLRU++;

	return pLRUEntry->plotSet;
}

void CvReachablePlotSet::Populate(int iRange)
{
	PROFILE_FUNC();

	if (m_bCachable)
	{
		m_proxyTo = findCachedPlotSet(m_group, m_iFlags, m_iOutsideOwnedRange);
	}
	else if ( m_reachablePlots == NULL )
	{
		m_reachablePlots = new ReachablePlotMap();
	}
	else
	{
		m_reachablePlots->clear();
	}
	m_iRange = getRange();

	if (m_iRange < iRange)
	{
		std::vector<std::pair<CvPlot*,int> > seedPlots;

		if ( m_iRange == -1 )
		{
			ReachablePlotMap* reachablePlots = (m_proxyTo == NULL ? m_reachablePlots : m_proxyTo->m_reachablePlots);

			CvReachablePlotInfo	info;

			memset(&info, 0, sizeof(info));
			info.bExpandable = true; // the origin is always a valid expansion seed

			(*reachablePlots)[m_group->plot()] = info;
			seedPlots.push_back(std::make_pair(m_group->plot(),0));

			m_iRange = 0;
			setRange(0);
		}
		else
		{
			for(CvReachablePlotSet::const_iterator itr = begin(), itrend = end(); itr != itrend; ++itr)
			{
				// Only reseed from boundary plots that were actual expansion seeds; a
				// terminus-only or unrevealed boundary plot was deliberately not expanded.
				if ( itr.stepDistance() == m_iRange && itr.isExpandable() )
				{
					seedPlots.push_back(std::make_pair(itr.plot(), itr.outsideBorderDistance()));
				}
			}
		}
		enumerateReachablePlotsInternal(iRange - getRange(), getRange()+1, seedPlots);
		setRange(iRange);
	}

	m_iRange = iRange;
}

bool CvReachablePlotSet::canMoveBetweenWithFlags(const CvSelectionGroup* group, const CvPlot* pFromPlot, const CvPlot* pToPlot, int iFlags)
{
	if (group->getDomainType() == DOMAIN_SEA)
	{
		// Can't cross diagonally across 'land'
		if (pFromPlot->isWater() && pToPlot->isWater()
		&& !GC.getMap().plot(pFromPlot->getX(), pToPlot->getY())->isWater() && !GC.getMap().plot(pToPlot->getX(), pFromPlot->getY())->isWater()
		&& !group->canMoveAllTerrain())
		{
			return false;
		}

		// If told to allow adjacent coasts to be included in the generated set, do so now.
		if ((MOVE_ALLOW_ADJACENT_COASTAL & iFlags) != 0)
		{
			if (pFromPlot->isWater() && pToPlot->isCoastalLand())
			{
				return true;
			}
			if (!pFromPlot->isWater() && !pFromPlot->isFriendlyCity(*group->getHeadUnit(), true))
			{
				return false;
			}
		}
	}

	if (GC.getGame().isOption(GAMEOPTION_UNSUPPORTED_ZONE_OF_CONTROL))
	{
		const TeamTypes eTeam = group->getTeam();
		const PlayerTypes eOwner = group->getHeadOwner();

		// ZoC don't apply into cities of the unit owner
		if (pToPlot->getPlotCity() == NULL || pToPlot->getPlotCity()->getTeam() != eTeam)
		{
			// Fort ZoC
			const PlayerTypes eDefender = pFromPlot->controlsAdjacentZOCSource(eTeam);
			if (eDefender != NO_PLAYER)
			{
				const CvPlot* pZoneOfControl = pFromPlot->isInFortControl(true, eDefender, eOwner);
				const CvPlot* pForwardZoneOfControl = pToPlot->isInFortControl(true, eDefender, eOwner);
				if (pZoneOfControl != NULL && pForwardZoneOfControl != NULL
				&& pZoneOfControl == pToPlot->isInFortControl(true, eDefender, eOwner, pZoneOfControl)
				&& !group->canIgnoreZoneofControl())
				{
					return false;
				}
			}
			// City ZoC
			if (pFromPlot->isInCityZoneOfControl(eOwner) && pToPlot->isInCityZoneOfControl(eOwner) && !group->canIgnoreZoneofControl())
			{
				return false;
			}
		}
		// Promotion ZoC
		if (GC.getGame().isAnyoneHasUnitZoneOfControl() && !group->canIgnoreZoneofControl()
		&& pFromPlot->isInUnitZoneOfControl(eOwner) && pToPlot->isInUnitZoneOfControl(eOwner))
		{
			return false;
		}
	}
	return moveToValid(group, pToPlot, iFlags);
}

void CvReachablePlotSet::enumerateReachablePlotsInternal(int iRange, int iDepth, std::vector< std::pair<CvPlot*,int> >& prevRing)
{
	PROFILE_EXTRA_FUNC();
	if (iRange > 0 && !prevRing.empty())
	{
		std::vector<std::pair<CvPlot*,int> >	nextRing;

		ReachablePlotMap* reachablePlots = (m_proxyTo == NULL ? m_reachablePlots : m_proxyTo->m_reachablePlots);

		for (std::vector<std::pair<CvPlot*,int> >::const_iterator itr = prevRing.begin(), itrend = prevRing.end(); itr != itrend; ++itr)
		{
			foreach_(CvPlot* pAdjacentPlot, (*itr).first->adjacent())
			{
				if (reachablePlots->find(pAdjacentPlot) == reachablePlots->end())
				{
					bool bValidAsTerminus = false;
					bool bValid = ContextFreeNewPathValidFunc(m_group, (*itr).first->getX(), (*itr).first->getY(), pAdjacentPlot->getX(), pAdjacentPlot->getY(), m_iFlags, false, false, 0, NULL, &bValidAsTerminus);

					if (!bValid)
					{
						bool bDummy;

						bValidAsTerminus |= NewPathDestValid(m_group, pAdjacentPlot->getX(), pAdjacentPlot->getY(), m_iFlags, bDummy);
					}

					// With MOVE_ALLOW_ADJACENT_COASTAL a sea group's water -> adjacent coastal
					// land step is a valid landing-site terminus (amphibious assault / coastal
					// drop-off). It stays a terminus (bValid false) so the search does not
					// continue overland from it. This restores the effect that used to live in
					// canMoveBetweenWithFlags(), whose only call site just below is commented out.
					if ((m_iFlags & MOVE_ALLOW_ADJACENT_COASTAL) != 0
					&& m_group->getDomainType() == DOMAIN_SEA
					&& (*itr).first->isWater() && pAdjacentPlot->isCoastalLand())
					{
						bValidAsTerminus = true;
					}

					//if ( canMoveBetweenWithFlags(m_group, (*itr), pAdjacentPlot, m_iFlags) )
					if ( bValid || bValidAsTerminus )
					{
						CvReachablePlotInfo	info;

						memset(&info, 0, sizeof(info));
						info.iStepDistance = iDepth;

						// Border distance is a property of the destination plot (pAdjacentPlot),
						// not the predecessor ((*itr).first); testing the predecessor's team made
						// every outside-owned distance lag one tile.
						if (pAdjacentPlot->getTeam() != m_group->getTeam())
						{
							info.iOutsideOwnedDistance = (*itr).second + 1;

							if ( m_iOutsideOwnedRange != -1 && info.iOutsideOwnedDistance >= m_iOutsideOwnedRange )
							{
								bValid = false;
							}
						}
						else
						{
							info.iOutsideOwnedDistance = 0;
						}

						// Only revealed, still-valid (not terminus-only) plots are expanded from.
						// Record that so a warm-cache range extension reseeds from the same set.
						const bool bExpand = bValid && pAdjacentPlot->isRevealed(m_group->getTeam(), false);
						info.bExpandable = bExpand;

						(*reachablePlots)[pAdjacentPlot] = info;

						if (bExpand)
						{
							nextRing.push_back(std::make_pair(pAdjacentPlot, info.iOutsideOwnedDistance));
						}
					}
				}
			}
		}
		enumerateReachablePlotsInternal(iRange - 1, iDepth + 1, nextRing);
	}
}
