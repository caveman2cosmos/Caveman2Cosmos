#include "CvGameCoreDLL.h"
#include "CvHallOfFameInfo.h"
#include "FProfiler.h"
#include "CvReplayInfo.h"

CvHallOfFameInfo::CvHallOfFameInfo()
{
}

CvHallOfFameInfo::~CvHallOfFameInfo()
{
	{
		PROFILE_EXTRA_FUNC();
		for (uint i = 0; i < m_aReplays.size(); i++)
		{
			SAFE_DELETE(m_aReplays[i]);
		}
	}
}

void CvHallOfFameInfo::loadReplays()
{
	gDLL->loadReplays(m_aReplays);
}

int CvHallOfFameInfo::getNumGames() const
{
	return (int)m_aReplays.size();
}

CvReplayInfo* CvHallOfFameInfo::getReplayInfo(int i)
{
	// i is caller-controlled through the Python binding; return NULL instead of reading out of bounds
	// (CyReplayInfo tolerates a NULL inner pointer).
	if (i < 0 || i >= (int)m_aReplays.size())
	{
		return NULL;
	}
	return m_aReplays[i];
}