

#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvCity.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvGame.h"
#include "CvGlobals.h"
#include "CvImprovementInfo.h"
#include "CvMap.h"
#include "CvPlayerAI.h"
#include "CvPlotPaging.h"
#include "CvViewport.h"
#include "GraphicsPagingWindow.h"
#include "DynamicViewportOptions.h"
#include "Win32.h"

#include <psapi.h>

namespace {

	struct GraphicsPagingInfo
	{
		CvPlot* pPlot;
		unsigned int iSeq;
		DWORD lastNeeded;
		GraphicsPagingInfo() : pPlot(NULL), iSeq(0), lastNeeded(0) {}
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

	struct PagingCounts
	{
		unsigned int processed;
		unsigned int demoted;
		unsigned int evicted;
		PagingCounts() : processed(0), demoted(0), evicted(0) {}
	};

#if defined(_WIN32) && !defined(_WIN64)
	bool readPagingSwitch(const char* name, bool fallback)
	{
		char value[2];
		return GetEnvironmentVariableA(name, value, sizeof(value)) == 1 && (value[0] == '0' || value[0] == '1')
			? value[0] == '1' : fallback;
	}

	bool adaptivePagingEnabled()
	{
		static const bool adaptive = readPagingSwitch("C2C_PAGING_WINDOW_V2",
			GC.getDefineINT("ADAPTIVE_GRAPHICS_PAGING", 1) != 0);
		return adaptive;
	}

	bool isGraphicsAutoplay(const CvGame& game)
	{
		const PlayerTypes player = game.getActivePlayer();
		return gDLL->GetAutorun() || (player != NO_PLAYER && game.getAIAutoPlay(player) > 0);
	}

	GraphicsPagingWindow::Mode pagingModeForTurn(const CvGame& game)
	{
		const bool autoplay = isGraphicsAutoplay(game);
		const PlayerTypes player = game.getActivePlayer();
		const bool minimize = GC.minimizeAITurnSlices() && player != NO_PLAYER
			&& game.isFinalInitialized() && !game.isGameMultiPlayer();
		// The End Turn flag stays set until the player regains control. Automated
		// moves during the player's turn do not set it.
		bool endTurn = false;
		if (minimize)
		{
			const CvPlayer& active = GET_PLAYER(player);
			endTurn = active.isAlive() && active.isEndTurn();
		}
		return GraphicsPagingWindow::modeForTurn(autoplay, minimize, endTurn);
	}

	struct MemorySample
	{
		unsigned long long workingSet, privateBytes;
		unsigned long long freeAddressSpace, largestFreeRegion;
		bool addressSpaceKnown;
		MemorySample() : workingSet(0), privateBytes(0), freeAddressSpace(0), largestFreeRegion(0),
			addressSpaceKnown(false) {}
	};

	class PagingMemory
	{
	public:
		PagingMemory() : m_hasProcessSample(false), m_lastProcessSample(0), m_workingSetLimit(0),
			m_pressure(false), m_scanning(false), m_lastScan(0), m_address(0), m_free(0), m_largest(0) {}

		void update(DWORD now, const win32::Stopwatch& timer)
		{
			if (!m_hasProcessSample || now - m_lastProcessSample >= 250)
			{
				PROCESS_MEMORY_COUNTERS_EX counters;
				if (GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&counters), sizeof(counters)))
				{
					sample.workingSet = counters.WorkingSetSize;
					sample.privateBytes = counters.PrivateUsage;
				}
				if (!m_hasProcessSample)
				{
					const int desiredKiB = GC.getDefineINT("MAX_DESIRED_MEMORY_USED",
						DEFAULT_MAX_WORKING_SET_THRESHOLD_BEFORE_EVICTION / 1024);
					m_workingSetLimit = desiredKiB > 0 ? static_cast<unsigned long long>(desiredKiB) * 1024
						: DEFAULT_MAX_WORKING_SET_THRESHOLD_BEFORE_EVICTION;
					MEMORYSTATUSEX memory;
					memory.dwLength = sizeof(memory);
					const int allowanceKiB = GC.getDefineINT("OS_MEMORY_ALLOWANCE", DEFAULT_OS_MEMORY_ALLOWANCE / 1024);
					const unsigned long long allowance = allowanceKiB > 0
						? static_cast<unsigned long long>(allowanceKiB) * 1024 : 0;
					if (GlobalMemoryStatusEx(&memory) && memory.ullTotalPhys > allowance)
					{
						m_workingSetLimit = std::min(m_workingSetLimit, memory.ullTotalPhys - allowance);
					}
					m_hasProcessSample = true;
				}
				m_lastProcessSample = now;
			}
			if (!m_scanning && (!sample.addressSpaceKnown || now - m_lastScan >= 2000))
			{
				SYSTEM_INFO systemInfo;
				GetSystemInfo(&systemInfo);
				m_address = reinterpret_cast<ULONG_PTR>(systemInfo.lpMinimumApplicationAddress);
				m_free = m_largest = 0;
				m_scanning = true;
			}
			// Continue a sweep across updates so querying fragmented x86 address space
			// does not cause a single long update. Use only complete sweeps for pressure.
			for (int i = 0; m_scanning && i < 64 && timer.ElapsedMilliseconds() < 0.75; ++i)
			{
				MEMORY_BASIC_INFORMATION region;
				const SIZE_T queried = VirtualQuery(reinterpret_cast<const void*>(m_address), &region, sizeof(region));
				if (queried != 0 && region.State == MEM_FREE)
				{
					m_free += region.RegionSize;
					m_largest = std::max(m_largest, static_cast<unsigned long long>(region.RegionSize));
				}
				const ULONG_PTR next = queried != 0
					? reinterpret_cast<ULONG_PTR>(region.BaseAddress) + region.RegionSize : 0;
				if (next > m_address)
				{
					m_address = next;
				}
				else
				{
					sample.freeAddressSpace = m_free;
					sample.largestFreeRegion = m_largest;
					sample.addressSpaceKnown = true;
					m_lastScan = now;
					m_scanning = false;
				}
			}
			m_pressure = GraphicsPagingWindow::underPressure(m_pressure, sample.workingSet, m_workingSetLimit,
				sample.addressSpaceKnown, sample.freeAddressSpace, sample.largestFreeRegion);
		}

		bool pressure() const { return m_pressure; }
		MemorySample sample;

	private:
		bool m_hasProcessSample;
		DWORD m_lastProcessSample;
		unsigned long long m_workingSetLimit;
		bool m_pressure;
		bool m_scanning;
		DWORD m_lastScan;
		ULONG_PTR m_address;
		unsigned long long m_free, m_largest;
	};

	PagingMemory g_pagingMemory;
	using GraphicsPagingWindow::Tile;
	using GraphicsPagingWindow::ViewArea;

	struct PagingWindow
	{
		MapTypes map;
		TeamTypes team;
		const CvViewport* viewport;
		int width, height, offsetX, offsetY, transform;
		int centerX, centerY, leadX, leadY, backgroundPlot;
		size_t stalePlot, limitPlot;
		DWORD lastProjection;
		bool globe, landmarksOnly, restoringGraphics, deferredPageIns;
		ViewArea screen, ahead;
		std::deque<Tile> screenQueue, aheadQueue;
		GraphicsPagingWindow::PlotRing nearPlots;
		PagingWindow() : map(NO_MAP), team(NO_TEAM), viewport(NULL), width(0), height(0), offsetX(0), offsetY(0),
			transform(0), centerX(-1), centerY(-1), leadX(0), leadY(0), backgroundPlot(0), stalePlot(0), limitPlot(0),
			lastProjection(0), globe(false), landmarksOnly(false), restoringGraphics(false), deferredPageIns(false) {}
	};

	PagingWindow g_pagingWindow;

	ECvPlotGraphics::type landmarkLayers(const CvPlot& plot, TeamTypes team, bool debug)
	{
		ECvPlotGraphics::type result = ECvPlotGraphics::NONE;
		const CvCity* city = plot.getPlotCity();
		if (city && city->isRevealed(team, debug))
		{
			result |= ECvPlotGraphics::CITY;
		}
		const ImprovementTypes improvement = plot.getRevealedImprovementType(team, debug);
		if (improvement != NO_IMPROVEMENT)
		{
			const CvImprovementInfo& info = GC.getImprovementInfo(improvement);
			if (info.isActsAsCity() && info.isMilitaryStructure())
			{
				result |= ECvPlotGraphics::FEATURE;
			}
		}
		return result;
	}

	ECvPlotGraphics::type allowedGraphics(const CvPlot& plot, ECvPlotGraphics::type layers, bool landmarksOnly)
	{
		const TeamTypes team = GC.getGame().getActiveTeam();
		const bool revealed = team != NO_TEAM && plot.isRevealed(team, true);
		const ECvPlotGraphics::type landmarks = landmarksOnly && revealed
			? landmarkLayers(plot, team, true) : ECvPlotGraphics::NONE;
		return static_cast<ECvPlotGraphics::type>(GraphicsPagingWindow::allowedLayers(layers, landmarks, landmarksOnly, revealed));
	}

	struct PagingDistances
	{
		int radii[ECvPlotGraphics::NUM];
		ECvPlotGraphics::type managed;
		int nearRadius;

		PagingDistances() : managed(ECvPlotGraphics::NONE), nearRadius(8)
		{
			radii[0] = GC.getDefineINT("PAGE_IN_DIST_SYMBOLS", 100);
			radii[1] = GC.getDefineINT("PAGE_IN_DIST_FEATURES", 7);
			radii[2] = GC.getDefineINT("PAGE_IN_DIST_RIVER", 40);
			radii[3] = GC.getDefineINT("PAGE_IN_DIST_ROUTE", 100);
			radii[4] = GC.getDefineINT("PAGE_IN_DIST_UNIT", 15);
			radii[5] = GC.getDefineINT("PAGE_IN_DIST_CITY", 5);
			for (int i = 0; i < ECvPlotGraphics::NUM; ++i)
			{
				if (radii[i] != -1)
				{
					managed = managed | ECvPlotGraphics::fromIndex(i);
				}
			}
			nearRadius = std::min(32, std::max(nearRadius, std::max(radii[1], std::max(radii[4], radii[5]))));
		}

		ECvPlotGraphics::type demand(const CvMap& map, const CvPlot& plot, int warmBorder) const
		{
			const int dx = GraphicsPagingWindow::axisDistance(g_pagingWindow.centerX, plot.getX(),
				map.getGridWidth(), map.isWrapX());
			const int dy = GraphicsPagingWindow::axisDistance(g_pagingWindow.centerY, plot.getY(),
				map.getGridHeight(), map.isWrapY());
			ECvPlotGraphics::type result = ECvPlotGraphics::NONE;
			for (int i = 0; i < ECvPlotGraphics::NUM; ++i)
			{
				const ECvPlotGraphics::type type = ECvPlotGraphics::fromIndex(i);
				const int extra = (type & (ECvPlotGraphics::FEATURE | ECvPlotGraphics::UNIT | ECvPlotGraphics::CITY))
					? warmBorder : 0;
				if (radii[i] != -1 && GraphicsPagingWindow::withinDistance(dx, dy,
					static_cast<long long>(radii[i]) + extra))
				{
					result = result | type;
				}
			}
			return result;
		}
	};

	CvPlot* plotAtOffset(const CvMap& map, const CvViewport& viewport, int dx, int dy)
	{
		const int width = map.getGridWidth();
		const int height = map.getGridHeight();
		// On wrapping maps each plot has one offset, including at half-map distance.
		if ((map.isWrapX() && (dx < -width / 2 || dx > (width - 1) / 2))
			|| (map.isWrapY() && (dy < -height / 2 || dy > (height - 1) / 2)))
		{
			return NULL;
		}
		const int x = GraphicsPagingWindow::mapCoordinate(g_pagingWindow.centerX + dx, width, map.isWrapX());
		const int y = GraphicsPagingWindow::mapCoordinate(g_pagingWindow.centerY + dy, height, map.isWrapY());
		return x >= 0 && y >= 0 && viewport.isInViewport(x, y) ? map.plot(x, y) : NULL;
	}

	const int SCREEN_SAMPLE_SIDE = 5;

	int sampleScreen(const CvMap& map, const CvViewport& viewport, ViewArea& result, int minimumClientSize = 1)
	{
		RECT client;
		const HWND window = GetActiveWindow();
		if (!GetClientRect(window, &client)
			|| client.right < minimumClientSize || client.bottom < minimumClientSize)
		{
			return 0;
		}
		const int width = map.getGridWidth();
		const int height = map.getGridHeight();
		const bool wrapX = map.isWrapX();
		const bool wrapY = map.isWrapY();
		CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
		int hits = 0;
		for (int row = 0; row < SCREEN_SAMPLE_SIDE; ++row)
		{
			for (int column = 0; column < SCREEN_SAMPLE_SIDE; ++column)
			{
				NiPoint3 point;
				const CvPlot* plot = engine->pickPlot(column * (client.right - 1) / (SCREEN_SAMPLE_SIDE - 1),
					row * (client.bottom - 1) / (SCREEN_SAMPLE_SIDE - 1), point);
				if (!plot || map.plot(plot->getX(), plot->getY()) != plot || !viewport.isInViewport(plot->getX(), plot->getY()))
				{
					continue;
				}
				const int dx = GraphicsPagingWindow::signedOffset(result.x, plot->getX(), width, wrapX);
				const int dy = GraphicsPagingWindow::signedOffset(result.y, plot->getY(), height, wrapY);
				result.left = std::min(result.left, dx - 1);
				result.right = std::max(result.right, dx + 1);
				result.bottom = std::min(result.bottom, dy - 1);
				result.top = std::max(result.top, dy + 1);
				++hits;
			}
		}
		return hits;
	}

	ViewArea measureScreen(const CvMap& map, const CvViewport& viewport)
	{
		ViewArea result(g_pagingWindow.centerX, g_pagingWindow.centerY, 2, 2);
		if (sampleScreen(map, viewport, result) < SCREEN_SAMPLE_SIDE)
		{
			return ViewArea(result.x, result.y, 5, 5);
		}
		// Keep the priority queues bounded at extreme zoom. The normal paging pass fills the rest.
		result.left = std::max(result.left, -24);
		result.right = std::min(result.right, 24);
		result.bottom = std::max(result.bottom, -24);
		result.top = std::min(result.top, 24);
		return result;
	}

	void updateViewQueues(const CvMap& map, const CvViewport& viewport, bool reset, DWORD now)
	{
		ViewArea screen = g_pagingWindow.screen;
		screen.x = g_pagingWindow.centerX;
		screen.y = g_pagingWindow.centerY;
		if (g_pagingWindow.globe)
		{
			screen = ViewArea(screen.x, screen.y);
		}
		else if (reset || now - g_pagingWindow.lastProjection >= 100)
		{
			screen = measureScreen(map, viewport);
			g_pagingWindow.lastProjection = now;
		}
		const ViewArea ahead = g_pagingWindow.globe ? screen : screen.ahead(g_pagingWindow.leadX, g_pagingWindow.leadY,
			DynamicViewportOptions::get().aheadX, DynamicViewportOptions::get().aheadY);
		const ViewArea empty;
		if (reset || !screen.sameAs(g_pagingWindow.screen) || !ahead.sameAs(g_pagingWindow.ahead))
		{
			if (reset)
			{
				g_pagingWindow.screenQueue.clear();
				g_pagingWindow.aheadQueue.clear();
			}
			GraphicsPagingWindow::updateViewQueue(g_pagingWindow.screenQueue, reset ? empty : g_pagingWindow.screen,
				empty, screen, empty, map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY());
			GraphicsPagingWindow::updateViewQueue(g_pagingWindow.aheadQueue, reset ? empty : g_pagingWindow.ahead,
				reset ? empty : g_pagingWindow.screen, ahead, screen,
				map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY());
			g_pagingWindow.screen = screen;
			g_pagingWindow.ahead = ahead;
		}
	}

	void pageIn(CvPlot& plot, ECvPlotGraphics::type required, PagingCounts& counts)
	{
		const bool limited = g_pagingWindow.landmarksOnly;
		const ECvPlotGraphics::type allowed = allowedGraphics(plot, required, limited);
		const bool fort = limited && ((required & ECvPlotGraphics::FEATURE) ? (allowed & ECvPlotGraphics::FEATURE) != 0
			: allowedGraphics(plot, ECvPlotGraphics::FEATURE, true) != ECvPlotGraphics::NONE);
		const bool changed = plot.setPagingGraphicsLimited(limited, fort);
		// Remember demand for black plots. The draw gate waits until they are revealed.
		if (!limited || allowed != ECvPlotGraphics::NONE)
		{
			plot.setRequireGraphicsVisible(limited ? allowed : required, true);
		}
		if (allowed != ECvPlotGraphics::NONE)
		{
			if (!limited && (changed || g_pagingWindow.restoringGraphics))
			{
				plot.refreshPagingGraphics(allowed);
			}
			++counts.processed;
		}
	}

	void preloadVisibleRollingModels(const CvMap& map, const CvViewport& viewport, const PagingDistances& distances,
		const win32::Stopwatch& timer, PagingCounts& counts)
	{
		if (g_pagingWindow.landmarksOnly || g_pagingWindow.globe || g_pagingMemory.pressure()) return;

		const std::vector<CvPlot*>& candidates = viewport.rollingModelCandidates();
		// Give entering models priority inside the same budget as the screen queue.
		const double deadline = std::min(3.0, timer.ElapsedMilliseconds() + 1.0);
		int preloaded = 0;
		for (size_t index = 0; index < candidates.size() && preloaded < 2 && timer.ElapsedMilliseconds() < deadline;)
		{
			CvPlot* const plot = candidates[index];
			const Tile tile(plot->getX(), plot->getY());
			if (g_pagingWindow.screen.contains(tile, map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY())
				&& !viewport.isRollingTerrainDeferred(*plot))
			{
				const ECvPlotGraphics::type layers = viewport.rollingModelRequests(*plot, distances.managed);
				if (layers != ECvPlotGraphics::NONE)
				{
					pageIn(*plot, layers, counts);
					++preloaded;
					// Applying the final layer can remove this plot from the candidate list.
					if (index >= candidates.size() || candidates[index] != plot) continue;
				}
			}
			++index;
		}
	}

	void visitViewQueue(std::deque<Tile>& queue, const CvMap& map, const CvViewport& viewport,
		const PagingDistances& distances, const win32::Stopwatch& timer, PagingCounts& counts, bool onScreen)
	{
		for (int i = 0; i < 96 && !queue.empty() && timer.ElapsedMilliseconds() < 3.0; ++i)
		{
			const Tile tile = queue.front();
			queue.pop_front();
			if (viewport.isInViewport(tile.x, tile.y))
			{
				CvPlot& plot = *map.plot(tile.x, tile.y);
				// The visible screen takes precedence over distance. Ahead of it, extend
				// just the light layers that would otherwise appear late at the edge.
				const ECvPlotGraphics::type light = ECvPlotGraphics::ROUTE | ECvPlotGraphics::RIVER | ECvPlotGraphics::SYMBOLS;
				pageIn(plot, onScreen ? distances.managed : distances.demand(map, plot, 0) | (distances.managed & light), counts);
			}
		}
	}

	void visitNearPlots(const CvMap& map, const CvViewport& viewport, const PagingDistances& distances,
		const win32::Stopwatch& timer, PagingCounts& counts)
	{
		int dx, dy;
		for (int i = 0; i < 64 && timer.ElapsedMilliseconds() < 3.0
			&& g_pagingWindow.nearPlots.next(distances.nearRadius, dx, dy); ++i)
		{
			if (CvPlot* plot = plotAtOffset(map, viewport, dx, dy))
			{
				pageIn(*plot, distances.demand(map, *plot, 0), counts);
			}
		}
	}

	void visitStalePlots(const CvMap& map, const CvViewport& viewport, const PagingDistances& distances,
		const win32::Stopwatch& timer, PagingCounts& counts, DWORD now)
	{
		if (retainLoadedViewportGraphics(viewport, false)) return;
		const bool pressure = g_pagingMemory.pressure();
		const int warmBorder = pressure ? 2 : 8;
		const size_t limit = std::min(static_cast<size_t>(256), g_pagingTable.size());
		const double deadline = std::min(5.0, timer.ElapsedMilliseconds() + 1.0);
		for (size_t i = 0; i < limit && timer.ElapsedMilliseconds() < deadline; ++i)
		{
			if (g_pagingWindow.stalePlot >= g_pagingTable.size())
			{
				g_pagingWindow.stalePlot = 0;
			}
			GraphicsPagingInfo& entry = g_pagingTable[g_pagingWindow.stalePlot++];
			CvPlot* plot = entry.pPlot;
			if (!plot || map.plot(plot->getX(), plot->getY()) != plot)
			{
				continue;
			}
			ECvPlotGraphics::type retained = ECvPlotGraphics::NONE;
			if (viewport.isInViewport(plot->getX(), plot->getY()))
			{
				const Tile tile(plot->getX(), plot->getY());
				retained = distances.demand(map, *plot, warmBorder);
				if (g_pagingWindow.screen.contains(tile, map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY()))
				{
					retained = distances.managed;
				}
				else if (g_pagingWindow.ahead.contains(tile, map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY()))
				{
					retained |= distances.managed & (ECvPlotGraphics::ROUTE | ECvPlotGraphics::RIVER | ECvPlotGraphics::SYMBOLS);
				}
				if (retained & ECvPlotGraphics::FEATURE)
				{
					entry.lastNeeded = now;
				}
			}
			if (g_pagingWindow.landmarksOnly && pressure && retained != ECvPlotGraphics::NONE)
			{
				retained = allowedGraphics(*plot, retained, true);
			}
			const ECvPlotGraphics::type unneeded = distances.managed & ~retained;
			if (unneeded == ECvPlotGraphics::NONE)
			{
				continue;
			}
			const ECvPlotGraphics::type before = plot->getNonRequiredGraphicsMask();
			plot->setRequireGraphicsVisible(unneeded, false, false);
			const ECvPlotGraphics::type unused = plot->getNonRequiredGraphicsMask();
			if ((unused & ~before) != ECvPlotGraphics::NONE)
			{
				++counts.demoted;
			}
			ECvPlotGraphics::type evictable = ECvPlotGraphics::NONE;
			if (pressure)
			{
				evictable = ECvPlotGraphics::ALL;
			}
			else if (!g_pagingWindow.globe && !GraphicsPagingWindow::keepRecentGraphics(pressure, now, entry.lastNeeded))
			{
				evictable = ECvPlotGraphics::FEATURE;
			}
			const ECvPlotGraphics::type eviction = unused & distances.managed & evictable;
			if (eviction != ECvPlotGraphics::NONE)
			{
				plot->hideGraphics(eviction, false);
				++counts.evicted;
			}
		}
	}

	void limitResidentGraphics(const CvMap& map, const CvViewport& viewport, const win32::Stopwatch& timer)
	{
		for (int i = 0; i < 256 && g_pagingWindow.limitPlot < g_pagingTable.size()
			&& timer.ElapsedMilliseconds() < 4.0; ++i)
		{
			CvPlot* plot = g_pagingTable[g_pagingWindow.limitPlot++].pPlot;
			if (plot && map.plot(plot->getX(), plot->getY()) == plot && viewport.isInViewport(plot->getX(), plot->getY()))
			{
				const bool fort = (allowedGraphics(*plot, ECvPlotGraphics::FEATURE, true) & ECvPlotGraphics::FEATURE) != 0;
				plot->setPagingGraphicsLimited(true, fort);
			}
		}
	}

	void updateWindowPaging(const CvMap& map, const CvPlot& lookatPlot, const win32::Stopwatch& timer,
		PagingCounts& counts, bool landmarksOnly, bool pageInsPaused, DWORD now)
	{
		const CvViewport& viewport = *map.getCurrentViewport();
		int offsetX, offsetY;
		viewport.getMapOffset(offsetX, offsetY);
		const bool globe = gDLL->getEngineIFace()->isGlobeviewUp();
		const int transform = viewport.getTransformType();
		const TeamTypes team = GC.getGame().getActiveTeam();
		const bool changedView = g_pagingWindow.map != map.getType() || g_pagingWindow.team != team
			|| g_pagingWindow.viewport != &viewport || g_pagingWindow.width != viewport.getGridWidth()
			|| g_pagingWindow.height != viewport.getGridHeight() || g_pagingWindow.offsetX != offsetX
			|| g_pagingWindow.offsetY != offsetY || g_pagingWindow.transform != transform
			|| g_pagingWindow.globe != globe || g_pagingWindow.landmarksOnly != landmarksOnly;
		const int dx = GraphicsPagingWindow::signedOffset(g_pagingWindow.centerX, lookatPlot.getX(), map.getGridWidth(), map.isWrapX());
		const int dy = GraphicsPagingWindow::signedOffset(g_pagingWindow.centerY, lookatPlot.getY(), map.getGridHeight(), map.isWrapY());
		if (pageInsPaused)
		{
			// Keep the resident scene. Evict stale layers only if the saved view still describes the screen.
			if (g_pagingMemory.pressure() && !changedView && dx == 0 && dy == 0)
			{
				visitStalePlots(map, viewport, PagingDistances(), timer, counts, now);
			}
			return;
		}
		// Revisit requests that arrived during the pause without refreshing resident graphics.
		const bool newView = changedView || g_pagingWindow.deferredPageIns;
		g_pagingWindow.deferredPageIns = false;
		if (newView || dx != 0 || dy != 0)
		{
			const bool jump = newView || std::abs(dx) > 4 || std::abs(dy) > 4;
			g_pagingWindow.leadX = jump ? 0 : dx;
			g_pagingWindow.leadY = jump ? 0 : dy;
			g_pagingWindow.nearPlots.reset();
			if (newView)
			{
				g_pagingWindow.backgroundPlot = 0;
				g_pagingWindow.limitPlot = 0;
			}
			g_pagingWindow.map = map.getType();
			g_pagingWindow.team = team;
			g_pagingWindow.viewport = &viewport;
			g_pagingWindow.width = viewport.getGridWidth();
			g_pagingWindow.height = viewport.getGridHeight();
			g_pagingWindow.offsetX = offsetX;
			g_pagingWindow.offsetY = offsetY;
			g_pagingWindow.transform = transform;
			g_pagingWindow.globe = globe;
			if (g_pagingWindow.landmarksOnly != landmarksOnly)
			{
				g_pagingWindow.restoringGraphics = !landmarksOnly;
			}
			g_pagingWindow.landmarksOnly = landmarksOnly;
			g_pagingWindow.centerX = lookatPlot.getX();
			g_pagingWindow.centerY = lookatPlot.getY();
		}
		const PagingDistances distances;
		updateViewQueues(map, viewport, newView, now);
		// Under memory pressure reserve some of the frame for eviction before page-ins.
		if (g_pagingMemory.pressure())
		{
			visitStalePlots(map, viewport, distances, timer, counts, now);
		}
		// The viewport globe uses the engine's globe view and existing city
		// entities. Keep the regular view warm without loading extra detail.
		if (globe && GC.viewportsEnabled() && transform == VIEWPORT_TRANSFORM_TYPE_WINDOW)
		{
			return;
		}
		preloadVisibleRollingModels(map, viewport, distances, timer, counts);
		visitViewQueue(g_pagingWindow.screenQueue, map, viewport, distances, timer, counts, true);
		visitViewQueue(g_pagingWindow.aheadQueue, map, viewport, distances, timer, counts, false);
		visitNearPlots(map, viewport, distances, timer, counts);
		if (landmarksOnly)
		{
			limitResidentGraphics(map, viewport, timer);
		}
		if (g_pagingWindow.screenQueue.empty() && g_pagingWindow.aheadQueue.empty()
			&& g_pagingWindow.nearPlots.finished(distances.nearRadius))
		{
			g_pagingWindow.restoringGraphics = false;
		}
		if (!g_pagingMemory.pressure() && !landmarksOnly)
		{
			visitStalePlots(map, viewport, distances, timer, counts, now);
		}
		// Keep coverage for user-defined ranges beyond the near pass.
		const int longestRadius = *std::max_element(distances.radii, distances.radii + ECvPlotGraphics::NUM);
		for (int i = 0; i < 256 && !landmarksOnly && longestRadius > distances.nearRadius
			&& timer.ElapsedMilliseconds() < 4.0; ++i)
		{
			if (g_pagingWindow.backgroundPlot >= viewport.numPlots())
			{
				g_pagingWindow.backgroundPlot = 0;
				break;
			}
			CvPlot* plot = viewport.plotByIndex(g_pagingWindow.backgroundPlot++);
			if (plot && viewport.isInViewport(plot->getX(), plot->getY()))
			{
				pageIn(*plot, distances.demand(map, *plot, 0), counts);
			}
		}
	}

	void logPagingTrace(DWORD now, bool adaptive, const CvMap& map, const CvPlot& lookat,
		const PagingCounts& counts, double elapsedMilliseconds)
	{
		static DWORD intervalStart = now;
		static unsigned int frames = 0;
		static PagingCounts totals;
		static unsigned long long totalMicroseconds = 0;
		static unsigned int maximumMicroseconds = 0;
		static bool wroteHeader = false;

		const unsigned int microseconds = static_cast<unsigned int>(elapsedMilliseconds * 1000.0);
		++frames;
		totalMicroseconds += microseconds;
		maximumMicroseconds = std::max(maximumMicroseconds, microseconds);
		totals.processed += counts.processed;
		totals.demoted += counts.demoted;
		totals.evicted += counts.evicted;
		if (now - intervalStart < 2000)
		{
			return;
		}
		const char* log = "GraphicsPagingWindow.log";
		if (!wroteHeader)
		{
			gDLL->logMsg(log, "tick_ms\tmode\tmap\tcenter_x\tcenter_y\tworking_set_kib\tprivate_kib\t"
				"free_va_kib\tlargest_free_va_kib\tpressure\tframes\ttotal_update_us\tmax_update_us\t"
				"processed\tdemoted\tevicted\tresident", false, false);
			wroteHeader = true;
		}
		const MemorySample& sample = g_pagingMemory.sample;
		gDLL->logMsg(log, CvString::format("%u\t%d\t%d\t%d\t%d\t%I64u\t%I64u\t%I64u\t%I64u\t%d\t"
			"%u\t%I64u\t%u\t%u\t%u\t%u\t%u", static_cast<unsigned int>(now), adaptive ? 1 : 0,
			static_cast<int>(map.getType()), lookat.getX(), lookat.getY(), sample.workingSet / 1024,
			sample.privateBytes / 1024, sample.freeAddressSpace / 1024, sample.largestFreeRegion / 1024,
			g_pagingMemory.pressure() ? 1 : 0, frames, totalMicroseconds, maximumMicroseconds,
			totals.processed, totals.demoted, totals.evicted, g_iNumPagedInPlots).c_str(), false, false);
		intervalStart = now;
		frames = 0;
		totals = PagingCounts();
		totalMicroseconds = 0;
		maximumMicroseconds = 0;
	}
#endif

	bool NeedToFreeMemory()
	{
		PROCESS_MEMORY_COUNTERS pmc;
		static unsigned int uiMaxMem = 0xFFFFFFFF;
		static const unsigned int PAGING_TEST_ALLOC = GC.getDefineINT("PAGING_TEST_ALLOC", 0);
		static const unsigned int PAGING_TEST_ALLOC_NUM = GC.getDefineINT("PAGING_TEST_ALLOC_NUM", 0);

		if (PAGING_TEST_ALLOC != 0 && PAGING_TEST_ALLOC_NUM != 0)
		{
			std::vector<void*> test_allocs;
			for (unsigned int i = 0; i < PAGING_TEST_ALLOC_NUM; ++i)
			{
				void* test_alloc = malloc(PAGING_TEST_ALLOC);

				if (!test_alloc) break;

				test_allocs.push_back(test_alloc);
			}
			for (size_t i = 0; i < test_allocs.size(); ++i)
			{
				free(test_allocs[i]);
			}
			return false;
		}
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

CvPlotPaging::paging_handle CvPlotPaging::AddPlot(CvPlot* plot)
{
	int newHandle = allocateNewPagingEntry();
	FAssertMsg(newHandle >= 0, "Couldn't allocate plot paging entry!");

	GraphicsPagingInfo* pPagingInfo = &g_pagingTable[newHandle];

	pPagingInfo->iSeq = ++g_iCurrentSeq;
	pPagingInfo->pPlot = plot;
	pPagingInfo->lastNeeded = GetTickCount();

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
	resetLoadedViewportGraphics();
	g_bWasGraphicsPagingEnabled = true;
	g_iLastLookatX = -1;
	g_iLastLookatY = -1;
#if defined(_WIN32) && !defined(_WIN64)
	g_pagingWindow = PagingWindow();
#endif
}

bool CvPlotPaging::landmarksOnly()
{
#if defined(_WIN32) && !defined(_WIN64)
	return GC.IsGraphicsInitialized() && isGraphicsAutoplay(GC.getGame());
#else
	return false;
#endif
}

bool CvPlotPaging::deferPageIns()
{
#if defined(_WIN32) && !defined(_WIN64)
	if (GC.isGraphicalPaging() && adaptivePagingEnabled()
		&& pagingModeForTurn(GC.getGame()) == GraphicsPagingWindow::PAUSE_PAGE_INS)
	{
		g_pagingWindow.deferredPageIns = true;
		return true;
	}
#endif
	return false;
}

unsigned int CvPlotPaging::filterGraphics(const CvPlot& plot, unsigned int layers)
{
#if defined(_WIN32) && !defined(_WIN64)
	const bool limited = landmarksOnly();
	if (limited || (GC.isGraphicalPaging() && adaptivePagingEnabled()))
	{
		return allowedGraphics(plot, static_cast<ECvPlotGraphics::type>(layers), limited);
	}
#endif
	return layers;
}

CvPlotPaging::TerrainPriority CvPlotPaging::TerrainView::priority(const CvMap& map, int x, int y) const
{
	if (!valid) return TERRAIN_SCREEN;
	const int dx = GraphicsPagingWindow::signedOffset(this->x, x, map.getGridWidth(), map.isWrapX());
	const int dy = GraphicsPagingWindow::signedOffset(this->y, y, map.getGridHeight(), map.isWrapY());
	if (screen.contains(dx, dy)) return TERRAIN_SCREEN;
	return ahead.contains(dx, dy) ? TERRAIN_AHEAD : TERRAIN_BACKGROUND;
}

CvPlotPaging::TerrainView CvPlotPaging::measureTerrainView(const CvMap& map, const CvViewport& viewport,
	const CvPlot& camera, int leadX, int leadY, int aheadTiles, int aheadTilesY)
{
	TerrainView view;
#if defined(_WIN32) && !defined(_WIN64)
	const int x = camera.getX();
	const int y = camera.getY();
	if (GC.IsGraphicsInitialized() && !IsIconic(GetActiveWindow()) && !gDLL->getEngineIFace()->isGlobeviewUp()
		&& map.getCurrentViewport() == &viewport && viewport.isInViewport(x, y) && map.plot(x, y) == &camera)
	{
		GraphicsPagingWindow::ViewArea screen(x, y, 2, 2);
		// Terrain can only be delayed with a complete projection. A missing ray may cross an unloaded edge.
		view.screenSamples = sampleScreen(map, viewport, screen, SCREEN_SAMPLE_SIDE);
		view.valid = view.screenSamples == SCREEN_SAMPLE_SIDE * SCREEN_SAMPLE_SIDE;
		const GraphicsPagingWindow::ViewArea ahead = screen.ahead(leadX, leadY, aheadTiles, aheadTilesY < 0 ? aheadTiles : aheadTilesY);
		view.x = x;
		view.y = y;
		const TerrainBounds screenBounds = { screen.left, screen.right, screen.bottom, screen.top };
		view.screen = screenBounds;
		const TerrainBounds aheadBounds = { ahead.left, ahead.right, ahead.bottom, ahead.top };
		view.ahead = aheadBounds;
	}
#endif
	return view;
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


static void updateLegacyPaging(const CvPlot* lookatPlot, PagingCounts* counts)
{
	if (GC.isGraphicalPaging())
	{
		if (!lookatPlot)
		{
			return;
		}
		const int centerX = lookatPlot->getX();
		const int centerY = lookatPlot->getY();

		// Gather and sort all plots by distance to view center
		std::vector<PlotDist> plots;
		const CvMap& map = GC.getMap();
		plots.reserve(map.numPlots());
		for (int i = 0; i < map.numPlots(); i++)
		{
			CvPlot* plot = map.plotByIndex(i);
			if (plot)
			{
				plots.push_back(PlotDist(map.plotByIndex(i), ToroidalDistanceSq(centerX, centerY, plot->getX(), plot->getY(), map.getGridWidth(), map.getGridHeight())));
			}
		}
		algo::sort(plots);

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
			if (counts)
			{
				++counts->evicted;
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
		for (std::vector<PlotDist>::iterator itr = plots.begin(); itr != plots.end() && pageTimer.ElapsedMilliseconds() < pagingFrameTime; ++itr)
		{
#if defined(_WIN32) && !defined(_WIN64)
			const bool changed = itr->plot->isInViewport() && itr->plot->setPagingGraphicsLimited(false, false);
#endif
			if (counts)
			{
				++counts->processed;
			}
			for (int graphicsType = 0; graphicsType < ECvPlotGraphics::NUM; ++graphicsType)
			{
				if (pageInDistances[graphicsType] != -1)
				{
					itr->plot->setRequireGraphicsVisible(ECvPlotGraphics::fromIndex(graphicsType), itr->dist2 < pageInDistances[graphicsType] * pageInDistances[graphicsType]);
				}
			}
#if defined(_WIN32) && !defined(_WIN64)
			if (changed)
			{
				itr->plot->refreshPagingGraphics(ECvPlotGraphics::ALL);
			}
#endif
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
			CvPlot* plot = map.plotByIndex(i);
#if defined(_WIN32) && !defined(_WIN64)
			const bool changed = plot->isInViewport() && plot->setPagingGraphicsLimited(false, false);
#endif
			plot->disableGraphicsPaging();
#if defined(_WIN32) && !defined(_WIN64)
			if (changed)
			{
				plot->refreshPagingGraphics(ECvPlotGraphics::ALL);
			}
#endif
		}
		g_bWasGraphicsPagingEnabled = false;
#if defined(_WIN32) && !defined(_WIN64)
		g_pagingWindow = PagingWindow();
#endif
	}
}

void CvPlotPaging::UpdatePaging()
{
	PROFILE_EXTRA_FUNC();
	if (GC.IsGraphicsInitialized() && GC.getGame().isFinalInitialized() && !Win32::isRenderWindowReady()) return;

#if defined(_WIN32) && !defined(_WIN64)
	static const bool trace = readPagingSwitch("C2C_PAGING_WINDOW_TRACE", false);
	const bool paging = GC.isGraphicalPaging();
	if (!paging) resetLoadedViewportGraphics();
	const bool graphicsInitialized = GC.IsGraphicsInitialized();
	const GraphicsPagingWindow::Mode mode = graphicsInitialized ? pagingModeForTurn(GC.getGame()) : GraphicsPagingWindow::NORMAL;
	const bool limited = mode == GraphicsPagingWindow::LANDMARKS_ONLY;
	const bool adaptive = paging && adaptivePagingEnabled();
	const bool paused = adaptive && mode == GraphicsPagingWindow::PAUSE_PAGE_INS;
	const bool restoring = g_pagingWindow.landmarksOnly || g_pagingWindow.restoringGraphics;
	const bool useWindow = adaptive || limited || restoring;
	const CvPlot* lookatPlot = graphicsInitialized && (paging || useWindow)
		? gDLL->getInterfaceIFace()->getLookAtPlot() : NULL;
	if (!lookatPlot || (!useWindow && !trace))
	{
		updateLegacyPaging(lookatPlot, NULL);
		return;
	}

	const CvMap& map = GC.getMap();
	win32::Stopwatch timer;
	timer.Start();
	const DWORD now = GetTickCount();
	g_pagingMemory.update(now, timer);
	PagingCounts counts;
	// Keep the freshly loaded viewport complete until its first shift. Once it
	// moves, the existing screen/ahead queues and scrolling budgets take over.
	retainLoadedViewportGraphics(*map.getCurrentViewport(),
		!paging || mode != GraphicsPagingWindow::NORMAL || g_pagingMemory.pressure());
	if (!useWindow)
	{
		updateLegacyPaging(lookatPlot, &counts);
	}
	else if (graphicsInitialized && map.getGridWidth() > 0 && map.getGridHeight() > 0
		&& map.plot(lookatPlot->getX(), lookatPlot->getY()) == lookatPlot)
	{
		updateWindowPaging(map, *lookatPlot, timer, counts, limited, paused, now);
		g_bWasGraphicsPagingEnabled = paging || limited || restoring;
	}
	if (trace)
	{
		logPagingTrace(now, useWindow, map, *lookatPlot, counts, timer.ElapsedMilliseconds());
	}
#else
	updateLegacyPaging(GC.isGraphicalPaging() ? gDLL->getInterfaceIFace()->getLookAtPlot() : NULL, NULL);
#endif
}

const int CvPlotPaging::INVALID_HANDLE = -1;
