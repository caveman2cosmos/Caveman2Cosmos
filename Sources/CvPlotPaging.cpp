

#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "AdaptiveMapRendering.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvGlobals.h"
#include "CvMap.h"
#include "CvGameAI.h"
#include "Win32.h"
#include "CvPlotPaging.h"
#include "CvDLLInterfaceIFaceBase.h"

#include <psapi.h>

namespace {

	struct GraphicsPagingInfo
	{
		CvPlot* pPlot;
		unsigned int iSeq;
		GraphicsPagingInfo () : pPlot(NULL), iSeq(0U) {}
	};

	unsigned int g_iNumPagedInPlots = 0;
	unsigned int g_iCurrentSeq = 0;
	unsigned int g_iOldestSearchSeqHint = 0;
	std::vector<GraphicsPagingInfo> g_pagingTable;

	int g_iLastLookatX = -1;
	int g_iLastLookatY = -1;
	bool g_bWasGraphicsPagingEnabled = true;

	int findFreePagingTableSlot()
	{
		static size_t iSearchStartHintIndex = 0;

		for (size_t iI = 0; iI < g_pagingTable.size(); iI++)
		{
			int iIndex = iSearchStartHintIndex++;

			if (iSearchStartHintIndex >= g_pagingTable.size())
			{
				iSearchStartHintIndex = 0;
			}

			if (g_pagingTable[iIndex].pPlot == NULL)
			{
				return iIndex;
			}
		}
		return -1;
	}

	int allocateNewPagingEntry()
	{
		if (g_pagingTable.size() <= g_iNumPagedInPlots++)
		{
			g_pagingTable.push_back(GraphicsPagingInfo());
			return g_pagingTable.size() - 1;
		}
		return findFreePagingTableSlot();
	}

	int findOldestEvictablePagingEntry()
	{
		unsigned int iOldest = MAX_INT;
		int iResult = -1;

		for (int iI = 0; iI < static_cast<int>(g_pagingTable.size()); iI++)
		{
			if (g_pagingTable[iI].pPlot != NULL && g_pagingTable[iI].pPlot->getNonRequiredGraphicsMask() != ECvPlotGraphics::NONE)
			{
				if (g_pagingTable[iI].iSeq < iOldest)
				{
					iOldest = g_pagingTable[iI].iSeq;
					iResult = iI;
				}
			}
		}
		return iResult;
	}

	static const unsigned int DEFAULT_MAX_WORKING_SET_THRESHOLD_BEFORE_EVICTION = 1024U * 1024U * 1024U * 2U; // 2 GB
	static const unsigned int DEFAULT_OS_MEMORY_ALLOWANCE = 1024U * 1024U * 512U; // 512 MB

	bool NeedToFreeMemory()
	{
		PROCESS_MEMORY_COUNTERS pmc;
		static unsigned int uiMaxMem = 0xFFFFFFFF;

		if (uiMaxMem == 0xFFFFFFFF)
		{
			MEMORYSTATUSEX memoryStatus;

			memoryStatus.dwLength = sizeof(memoryStatus);
			GlobalMemoryStatusEx(&memoryStatus);

			uiMaxMem = 1024 * GC.getDefineINT("MAX_DESIRED_MEMORY_USED", DEFAULT_MAX_WORKING_SET_THRESHOLD_BEFORE_EVICTION / 1024);

			DWORDLONG usableMemory = memoryStatus.ullTotalPhys - 1024 * (DWORDLONG)GC.getDefineINT("OS_MEMORY_ALLOWANCE", DEFAULT_OS_MEMORY_ALLOWANCE / 1024);
			if (usableMemory < uiMaxMem)
			{
				uiMaxMem = (unsigned int)usableMemory;
			}
		}
		GetProcessMemoryInfo(GetCurrentProcess(), &pmc, sizeof(pmc));

		if (pmc.WorkingSetSize > uiMaxMem)
		{
			OutputDebugString(CvString::format("Found need to free memory: %u used vs %u target\n", pmc.WorkingSetSize, uiMaxMem).c_str());
			return true;
		}
		return false;
	}
}

bool EvictGraphics()
{
	int iEvictionIndex = findOldestEvictablePagingEntry();

	if (iEvictionIndex == -1)
	{
		return false;
	}

	g_pagingTable[iEvictionIndex].pPlot->hideNonRequiredGraphics();
	return true;
}

struct PlotDist
{
	CvPlot* plot;
	int dist2;

	PlotDist(CvPlot* plot, int dist2) : plot(plot), dist2(dist2)
	{
	}

	PlotDist() : plot(NULL), dist2(0) {}

	bool operator<(const PlotDist& other) const
	{
		return dist2 < other.dist2;
	}
};

// Cache of all plots sorted by distance to the view center. Distances (and therefore
// sort order) only change when the view center moves, so this is only rebuilt when it
// has - or when the active map or paging-enabled state changed, since otherwise it
// would be stale or hold CvPlot* for the wrong map (e.g. switching to/from Cislunar).
static std::vector<PlotDist> g_sortedPlotsByDist;
static MapTypes g_lastPagingMapType = NO_MAP;

CvPlotPaging::paging_handle CvPlotPaging::AddPlot(CvPlot* plot)
{
	int newHandle = allocateNewPagingEntry();
	FAssertMsg(newHandle >= 0, "Couldn't allocate plot paging entry!");

	GraphicsPagingInfo* pPagingInfo = &g_pagingTable[newHandle];

	pPagingInfo->iSeq = ++g_iCurrentSeq;
	pPagingInfo->pPlot = plot;

	return newHandle;
}

void CvPlotPaging::RemovePlot(CvPlotPaging::paging_handle handle)
{
	FAssertMsg(handle >= 0 && handle < static_cast<CvPlotPaging::paging_handle>(g_pagingTable.size()), "CvPlot paging handle is not valid");
	FAssertMsg(g_pagingTable[handle].pPlot != NULL, "CvPlot was not paged");
	g_pagingTable[handle].pPlot = NULL;
	--g_iNumPagedInPlots;
}
void CvPlotPaging::ResetPaging()
{
	if (AdaptiveMapRendering::enabled) AdaptiveMapRendering::reset();
	// Must stay unconditionally true: when graphical paging is off, the else-if disable path below is what
	// forces every plot's graphics visible on reset/load (disableGraphicsPaging -> setRequireGraphicsVisible
	// ALL true). Setting this to the actual paging state skips that pass and leaves features (e.g. forests)
	// unrendered on load until a later refresh. The debug-only isGraphicPagingEnabled assert it trips is benign.
	g_bWasGraphicsPagingEnabled = true;
	g_iLastLookatX = -1;
	g_iLastLookatY = -1;
	g_sortedPlotsByDist.clear();
	g_lastPagingMapType = NO_MAP;
}

// Straight line distance squared, wrapped in x and y direction.
// It doesn't really matter that some maps don't wrap, perf of the paging will
// be consistent regardless.
int ToroidalDistanceSq (int x1, int y1, int x2, int y2, int w, int h)
{
	int dx = std::abs(x2 - x1);
	int dy = std::abs(y2 - y1);

	if (dx > w / 2)
		dx = w - dx;

	if (dy > h / 2)
		dy = h - dy;

	return dx * dx + dy * dy;
}


void CvPlotPaging::UpdatePaging()
{
	if (GC.IsGraphicsInitialized() && GC.getGame().isFinalInitialized() && !Win32::isRenderWindowReady()) return;
	PROFILE_EXTRA_FUNC();

	if (GC.isGraphicalPaging())
	{
		const CvPlot* lookatPlot = gDLL->getInterfaceIFace()->getLookAtPlot();
		if (!lookatPlot)
		{
			return;
		}
		const int centerX = lookatPlot->getX();
		const int centerY = lookatPlot->getY();
		const CvMap& map = GC.getMap();

		// Only re-gather and re-sort every plot when the view center actually moved,
		// or the cache could otherwise be stale (just re-enabled, or a different map).
		if (centerX != g_iLastLookatX || centerY != g_iLastLookatY
		|| !g_bWasGraphicsPagingEnabled || map.getType() != g_lastPagingMapType)
		{
			g_sortedPlotsByDist.clear();
			g_sortedPlotsByDist.reserve(map.numPlots());
			for (int i = 0; i < map.numPlots(); i++)
			{
				CvPlot* plot = map.plotByIndex(i);
				if (plot)
				{
					g_sortedPlotsByDist.push_back(PlotDist(plot, ToroidalDistanceSq(centerX, centerY, plot->getX(), plot->getY(), map.getGridWidth(), map.getGridHeight())));
				}
			}
			algo::sort(g_sortedPlotsByDist);
			g_lastPagingMapType = map.getType();
		}

		// How far did the camera move since last frame?
		const int moveDist2 = (centerX - g_iLastLookatX) * (centerX - g_iLastLookatX) + (centerY - g_iLastLookatY) * (centerY - g_iLastLookatY);

		// How much time we can allow for paging this frame, it varies by how fast the camera is moving
		const int pagingFrameTime = 10 + GC.getDefineINT("PAGING_FRAME_TIME_MS", 100) / (1 + 4*moveDist2);

		win32::Stopwatch pageTimer;
		pageTimer.Start();

		// Evict graphics first, allowing at least 1/2 our time budget for it (we definitely want to make sure we don't run out of memory!)
		while (NeedToFreeMemory() && pageTimer.ElapsedMilliseconds() < pagingFrameTime * 0.5)
		{
			if (!EvictGraphics())
			{
				break; // we in trouble now!
			}
		}

		// The min distance different plot graphics should be paged in at
		const int pageInDistances[] = {
			GC.getDefineINT("PAGE_IN_DIST_SYMBOLS", 100),
			GC.getDefineINT("PAGE_IN_DIST_FEATURES", 7),
			GC.getDefineINT("PAGE_IN_DIST_RIVER", 40),
			GC.getDefineINT("PAGE_IN_DIST_ROUTE", 100),
			GC.getDefineINT("PAGE_IN_DIST_UNIT", 15),
			GC.getDefineINT("PAGE_IN_DIST_CITY", 5),
		};

		// Loop all plots in order from distance to the view center, toggling the appropriate plot graphics flags
		for (std::vector<PlotDist>::iterator itr = g_sortedPlotsByDist.begin(); itr != g_sortedPlotsByDist.end() && pageTimer.ElapsedMilliseconds() < pagingFrameTime; ++itr)
		{
			for (int graphicsType = 0; graphicsType < ECvPlotGraphics::NUM; ++graphicsType)
			{
				if (pageInDistances[graphicsType] != -1)
				{
					itr->plot->setRequireGraphicsVisible(ECvPlotGraphics::fromIndex(graphicsType), itr->dist2 < pageInDistances[graphicsType] * pageInDistances[graphicsType]);
				}
			}
		}
		g_iLastLookatX = centerX;
		g_iLastLookatY = centerY;

		g_bWasGraphicsPagingEnabled = true;
	}
	else if (g_bWasGraphicsPagingEnabled)
	{
		const CvMap& map = GC.getMap();
		for (int i = 0; i < map.numPlots(); i++)
		{
			// Call on every plot, not just paged ones: when paging is off this pass is what shows all
			// graphics on load (setRequireGraphicsVisible ALL true). Guarding on isGraphicPagingEnabled()
			// skips never-paged plots and leaves their features unrendered until a later refresh.
			map.plotByIndex(i)->disableGraphicsPaging();
		}
		g_bWasGraphicsPagingEnabled = false;
	}
}

const int CvPlotPaging::INVALID_HANDLE = -1;
