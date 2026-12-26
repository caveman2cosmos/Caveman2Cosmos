//  $Header:
//------------------------------------------------------------------------------------------------
//
//  FILE:    CvDate.h
//
//  PURPOSE: Class to keep a Civ4 date and methods related to the time/turn relationship
//
//------------------------------------------------------------------------------------------------

#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvGameCoreUtils.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvInfos.h"

CvDate::CvDate()
{
	m_iTick = 0;
}

CvDate::CvDate(uint32_t iTick) :
m_iTick(iTick)
{
}

int CvDate::getYear() const
{
	return GC.getGame().getStartYear() + (m_iTick / 360);
}

int CvDate::getDay() const
{
	return ((m_iTick % 360) % 30) + 1;
}

uint32_t CvDate::GetTick() const
{
	return m_iTick;
}

void CvDate::setTick(uint32_t newTick) 
{
	m_iTick = newTick;
}

int CvDate::getMonth() const
{
	return (m_iTick % 360) / 30;
}

SeasonTypes CvDate::getSeason() const
{
	const int month = getMonth();

	if (month <= 1 || month >= 11)
	{
		return SEASON_WINTER; // Winter
	}
	if (month >= 2 && month <= 4)
	{
		return SEASON_SPRING; // Spring
	}
	if (month >= 5 && month <= 7)
	{
		return SEASON_SUMMER; // Summer
	}
	if (month >= 8 && month <= 10)
	{
		return SEASON_AUTUMN; // Autumn
	}
	return NO_SEASON; // This will never be executed
}


CvDateIncrement CvDate::getIncrement(GameSpeedTypes eGameSpeed) const
{
	PROFILE_EXTRA_FUNC();
	GameSpeedTypes eActualGameSpeed = eGameSpeed;
	if (eGameSpeed == NO_GAMESPEED)
	{
		eActualGameSpeed = GC.getGame().getGameSpeedType();
	}
	CvGameSpeedInfo& kInfo = GC.getGameSpeedInfo(eActualGameSpeed);
	const std::vector<CvDateIncrement>& aIncrements = kInfo.getIncrements();
	if (!kInfo.getEndDatesCalculated())
	{
		calculateEndDates(eActualGameSpeed);
	}

	foreach_(const CvDateIncrement& it, aIncrements)
	{
		if (*this < it.m_endDate)
		{
			return it;
		}
	}
	// size() is unsigned, so size()-1 on an empty increment vector wraps to SIZE_MAX and
	// reads wildly out of bounds; return a default increment if this speed defines none.
	if (aIncrements.empty())
	{
		return CvDateIncrement();
	}
	return aIncrements[aIncrements.size()-1];
}

void CvDate::increment(GameSpeedTypes eGameSpeed)
{
	const CvDateIncrement inc = getIncrement(eGameSpeed);

	int incrementValue = 0;
	incrementValue += static_cast<uint32_t>(inc.m_iIncrementDay);
	incrementValue += static_cast<uint32_t>(inc.m_iIncrementMonth * 30);

	m_iTick += incrementValue;
}

void CvDate::increment(int iTurns, GameSpeedTypes eGameSpeed)
{
	PROFILE_EXTRA_FUNC();
	for (int i = 0; i < iTurns; i++)
	{
		increment(eGameSpeed);
	}
}

bool CvDate::operator !=(const CvDate &kDate) const
{
	return !(*this == kDate);
}

bool CvDate::operator ==(const CvDate &kDate) const
{
	return m_iTick == kDate.GetTick();
}

bool CvDate::operator <(const CvDate &kDate) const
{
	return m_iTick < kDate.GetTick();
}

bool CvDate::operator >(const CvDate &kDate) const
{
	return m_iTick > kDate.GetTick();
}

bool CvDate::operator <=(const CvDate &kDate) const
{
	return ! (*this > kDate);
}

bool CvDate::operator >=(const CvDate &kDate) const
{
	return ! (*this < kDate);
}

CvDate CvDate::getStartingDate()
{
	return CvDate();
}

static CvDate getStandardDate(int iTurn, GameSpeedTypes eGameSpeed)
{
	CvDate date;
	int iRemainingTurns = 0;

	GameSpeedTypes eActualGameSpeed = eGameSpeed;
	if (eGameSpeed == NO_GAMESPEED)
	{
		if (GC.getGamePointer() != NULL)
		{
			eActualGameSpeed = GC.getGame().getGameSpeedType();
		}
		else
		{
			return date;
		}
	}
	CvGameSpeedInfo& kInfo = GC.getGameSpeedInfo(eActualGameSpeed);
	const std::vector<CvDateIncrement>& aIncrements = kInfo.getIncrements();
	if (!kInfo.getEndDatesCalculated())
	{
		CvDate::calculateEndDates(eActualGameSpeed);
	}

	for (int i=0; i<(int)aIncrements.size(); i++)
	{
		if (iTurn <= aIncrements[i].m_iendTurn)
		{
			if (i==0)
			{
				iRemainingTurns = iTurn;
				date = CvDate::getStartingDate();
			}
			else
			{
				iRemainingTurns = iTurn - aIncrements[i-1].m_iendTurn;
				date = aIncrements[i-1].m_endDate;
			}
			break;
		}
		else
		{
			iRemainingTurns = iTurn - aIncrements[i].m_iendTurn;
			date = aIncrements[i].m_endDate;
		}
	}

	date.increment(iRemainingTurns, eGameSpeed);
	return date;
}

CvDate CvDate::getDate(int iTurn, GameSpeedTypes eGameSpeed)
{
	PROFILE_EXTRA_FUNC();
	CvDate date;
	int iRemainingTurns = 0;

	GameSpeedTypes eActualGameSpeed = eGameSpeed;
	if (eGameSpeed == NO_GAMESPEED)
	{
		// Guard the game pointer like getStandardDate() does; without a game there is
		// no speed to resolve, so return the default date rather than dereferencing null.
		if (GC.getGamePointer() == NULL)
		{
			return date;
		}
		eActualGameSpeed = GC.getGame().getGameSpeedType();
	}
	CvGameSpeedInfo& kInfo = GC.getGameSpeedInfo(eActualGameSpeed);
	const std::vector<CvDateIncrement>& aIncrements = kInfo.getIncrements();
	if (!kInfo.getEndDatesCalculated())
	{
		calculateEndDates(eActualGameSpeed);
	}


	for (int i=0; i<(int)aIncrements.size(); i++)
	{
		if (iTurn <= aIncrements[i].m_iendTurn)
		{
			if (i==0)
			{
				iRemainingTurns = iTurn;
				date = getStartingDate();
			}
			else
			{
				iRemainingTurns = iTurn - aIncrements[i-1].m_iendTurn;
				date = aIncrements[i-1].m_endDate;
			}
			break;
		}
		else
		{
			iRemainingTurns = iTurn - aIncrements[i].m_iendTurn;
			date = aIncrements[i].m_endDate;
		}
	}

	CvDate standardDate = date;
	standardDate.increment(iRemainingTurns, eGameSpeed);

	bool bHistoricalCalendar = GC.getGame().isModderGameOption(MODDERGAMEOPTION_USE_HISTORICAL_ACCURATE_CALENDAR);
	if (bHistoricalCalendar) 
	{
		int iHACTick = GC.getGame().getTurnHACValue(iTurn);
		if (iHACTick != -1)
		{
			date.setTick(iHACTick);
		}
		else
		{
			int iCurrentTurn = 0;
			int iCurrentHACTick = 0;
			int iCurrentStandardTick = 0;

			if (GC.getGamePointer() != NULL)
			{
				iCurrentTurn = GC.getGame().getGameTurn();
				int iHACVal = GC.getGame().getTurnHACValue(iCurrentTurn);
				if (iHACVal != -1)
				{
					iCurrentHACTick = iHACVal;
				}
				else
				{
					iCurrentHACTick = calculateCurrentTick();
				}
				iCurrentStandardTick = getStandardDate(iCurrentTurn, eGameSpeed).GetTick();
			}
			int iShift = iCurrentHACTick - iCurrentStandardTick;
			// GetTick()/setTick are unsigned, so a large negative iShift would underflow
			// standardDate.GetTick() + iShift to a huge tick; compute signed and floor at 0.
			const int iShiftedTick = static_cast<int>(standardDate.GetTick()) + iShift;
			date.setTick(iShiftedTick > 0 ? static_cast<uint32_t>(iShiftedTick) : 0u);
		}
	}
	else
	{
		date.increment(iRemainingTurns, eGameSpeed);
	}
	return date;
}

void CvDate::calculateEndDates(GameSpeedTypes eGameSpeed)
{
	PROFILE_EXTRA_FUNC();
	CvGameSpeedInfo& kInfo = GC.getGameSpeedInfo(eGameSpeed);
	std::vector<CvDateIncrement>& aIncrements = kInfo.getIncrements();
	kInfo.setEndDatesCalculated(true);
	for (int i=0; i<(int)aIncrements.size(); i++)
	{
		aIncrements[i].m_endDate = CvDate(MAX_UNSIGNED_INT);
		// These cached bracket dates are the HAC-independent baseline that getDate() shifts
		// from, so compute them with getStandardDate(); using the HAC-aware getDate() here
		// baked HAC offsets into the baseline and corrupted the shift getDate() later applies.
		aIncrements[i].m_endDate = getStandardDate(aIncrements[i].m_iendTurn, eGameSpeed);
	}
}