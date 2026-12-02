
#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvBugOptions.h"
#include "DynamicViewportOptions.h"
#include "CvCity.h"
#include "CvDLLEntityIFaceBase.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvDLLFAStarIFaceBase.h"
#include "CvDLLPythonIFaceBase.h"
#include "CvDLLUtilityIFaceBase.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvInfos.h"
#include "CvMap.h"
#include "CvPlayerAI.h"
#include "CvPlot.h"
#include "CvPython.h"
#include "CvUnit.h"
#include "CvViewport.h"
#include "RollingCameraScroll.h"
#include "RollingWorldEdge.h"
#include "RollingUnitIndicatorGuard.h"
#include "RollingUnitIndicatorReturn.h"
#include "Stopwatch.h"
#include "Win32.h"

#include <cmath>
#include <psapi.h>
#include "OffscreenInterfacePath.inl"

namespace DynamicViewportOptions
{
    Startup& startup() { static Startup options; return options; }
    const Settings& get() { return startup().settings; }
}

void CvViewport::configureStartupOptions()
{
    DynamicViewportOptions::Startup& options = DynamicViewportOptions::startup();
    if (!GC.bugInitCalled()) return;
    if (!options.captured)
        options.capture(DynamicViewportOptions::Settings(
            getBugOptionBOOL("MainInterface__EnableDynamicViewport", true),
            getBugOptionINT("MainInterface__DynamicViewportWidth", 40),
            getBugOptionINT("MainInterface__DynamicViewportHeight", 26),
            getBugOptionINT("MainInterface__DynamicViewportAheadX", 4),
            getBugOptionINT("MainInterface__DynamicViewportAheadY", 4)));
    const DynamicViewportOptions::Settings& settings = options.settings;
    if (GC.getENABLE_VIEWPORTS() != settings.enabled || GC.getVIEWPORT_SIZE_X() != settings.width
        || GC.getVIEWPORT_SIZE_Y() != settings.height)
    {
        GC.setDefineINT("ENABLE_VIEWPORTS", settings.enabled ? 1 : 0, false);
        GC.setDefineINT("VIEWPORT_SIZE_X", settings.width, false);
        GC.setDefineINT("VIEWPORT_SIZE_Y", settings.height, false);
        GC.cacheGlobals();
    }
}

namespace
{
	struct BrowsingSelection
	{
		const CvViewport* viewport;
		int turn;
		std::vector<IDInfo> units;
		BrowsingSelection() : viewport(NULL), turn(-1) {}
	} browsingSelection;

	const unsigned char ROLLING_TERRAIN = 1 << 6;
	const unsigned char ROLLING_BLACK_ART = 1 << 7;
	typedef char RollingWorkFlagsMustBeDisjoint[((ROLLING_BLACK_ART | ROLLING_TERRAIN) & ECvPlotGraphics::ALL) == 0 ? 1 : -1];

	// Retain one-time option reads with the master branch's VC71 compiler.


	bool rollingOption(const char* name)
	{
		char option[2] = { 0 };
		const DWORD length = GetEnvironmentVariableA(name, option, sizeof(option));
		return length == 0 || (length == 1 && option[0] == '1');
	}

	bool deferRollingBlackArt()
	{
		static const bool enabled = rollingOption("C2C_ROLLING_DEFER_BLACK_ART");
		return enabled;
	}

	bool rollingTerrainFootprint()
	{
		static const bool enabled = rollingOption("C2C_ROLLING_TERRAIN_FOOTPRINT");
		return enabled;
	}

	#if defined(_M_IX86)
	// VC71 cannot name a free __thiscall pointer. One fastcall argument
	// uses the same ECX receiver and zero stack arguments as this native method.
	typedef bool (__fastcall *IndicatorClick)(void*);
	IndicatorClick originalIndicatorClick = NULL;
	bool __fastcall returnFromRollingIndicator(void* indicator, void*)
	{
		const CvUnit* const selected = gDLL->getInterfaceIFace()->getHeadSelectedUnit();
		const CvUnit* const indicated = *reinterpret_cast<const CvUnit* const*>(
			reinterpret_cast<const BYTE*>(indicator) + RollingUnitIndicatorReturn::UnitOffset);
		// Other indicators retain their native action. Never dereference an
		// unverified native unit field, or mutate the scene on the widget stack.
		if (selected && indicated == selected && GC.getCurrentViewport()->queueReturnToSelection(selected)) return true;
		return originalIndicatorClick(indicator);
	}
	#endif

	bool installRollingIndicatorReturn()
	{
#if defined(_M_IX86)
		BYTE* const image = reinterpret_cast<BYTE*>(GetModuleHandleA(NULL));
		if (!image) return false;
		const IMAGE_DOS_HEADER* const dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
		if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
		const IMAGE_NT_HEADERS32* const nt = reinterpret_cast<const IMAGE_NT_HEADERS32*>(image + dos->e_lfanew);
		if (nt->Signature != IMAGE_NT_SIGNATURE || nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC) return false;
		const IMAGE_SECTION_HEADER* const sections = IMAGE_FIRST_SECTION(nt);
		const unsigned int base = reinterpret_cast<unsigned int>(image), imageSize = nt->OptionalHeader.SizeOfImage;
		BYTE* function = NULL;
		for (unsigned int i=0; i<nt->FileHeader.NumberOfSections; ++i)
		{
			const unsigned int start = sections[i].VirtualAddress, size = sections[i].Misc.VirtualSize;
			if (start>imageSize || size>imageSize-start) return false;
			if (!(sections[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
			for (unsigned int offset=0; offset+RollingUnitIndicatorReturn::ClickSize<=size; ++offset)
				if (RollingUnitIndicatorReturn::matches(image+start+offset))
				{
					if (function) return false;
					function = image+start+offset;
				}
		}
		if (!function) return false;
		DWORD* entry = NULL;
		for (unsigned int i=0; i<nt->FileHeader.NumberOfSections; ++i)
		{
			if (!(sections[i].Characteristics & IMAGE_SCN_MEM_READ) || (sections[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
			const unsigned int start = sections[i].VirtualAddress, size = sections[i].Misc.VirtualSize;
			for (unsigned int offset=(RollingUnitIndicatorReturn::ClickSlot+1)*sizeof(DWORD); offset+sizeof(DWORD)<=size; offset+=sizeof(DWORD))
			{
				DWORD* const candidate = reinterpret_cast<DWORD*>(image+start+offset);
				if (*candidate != reinterpret_cast<DWORD>(function)) continue;
				const DWORD locator = candidate[-static_cast<int>(RollingUnitIndicatorReturn::ClickSlot)-1];
				if (locator<base || locator-base>imageSize-20) continue;
				const DWORD type = reinterpret_cast<const DWORD*>(locator)[3];
				static const char name[] = ".?AVCvPlotIndicator@@";
				if (type<base || type-base>imageSize-8-sizeof(name)
					|| memcmp(reinterpret_cast<const void*>(type+8),name,sizeof(name))) continue;
				if (entry) return false; // Fail closed on an ambiguous or unsupported EXE.
				entry = candidate;
			}
		}
		if (!entry) return false;
		DWORD previous;
		if (!VirtualProtect(entry,sizeof(DWORD),PAGE_READWRITE,&previous)) return false;
		originalIndicatorClick = reinterpret_cast<IndicatorClick>(*entry);
		*entry = reinterpret_cast<DWORD>(&returnFromRollingIndicator);
		DWORD ignored; VirtualProtect(entry,sizeof(DWORD),previous,&ignored);
		char path[MAX_PATH];
		const DWORD length = GetEnvironmentVariableA("C2C_UNIT_RETURN_TRACE",path,sizeof(path));
		if (length && length<sizeof(path))
			if (FILE* file=fopen(path,"at")) {fprintf(file,"installed\t%p\t%p\n",function,entry);fclose(file);}
		return true;
#else
		return false;
#endif
	}

	bool installRollingIndicatorGuard()
	{
#if defined(_M_IX86)
		BYTE* const image = reinterpret_cast<BYTE*>(GetModuleHandleA(NULL));
		const IMAGE_DOS_HEADER* const dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
		if (!image || dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
		const IMAGE_NT_HEADERS32* const nt = reinterpret_cast<const IMAGE_NT_HEADERS32*>(image + dos->e_lfanew);
		if (nt->Signature != IMAGE_NT_SIGNATURE || nt->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC) return false;
		const IMAGE_SECTION_HEADER* const sections = IMAGE_FIRST_SECTION(nt);
		BYTE* function = NULL;
		for (unsigned int i=0;i<nt->FileHeader.NumberOfSections;++i)
		{
			if (!(sections[i].Characteristics & IMAGE_SCN_MEM_EXECUTE)) continue;
			const unsigned int start = sections[i].VirtualAddress;
			const unsigned int size = sections[i].Misc.VirtualSize;
			if (start > nt->OptionalHeader.SizeOfImage || size > nt->OptionalHeader.SizeOfImage-start) return false;
			for (unsigned int offset=0;offset+RollingUnitIndicatorGuard::ExitOffset+4<=size;++offset)
			{
				BYTE* const candidate = image+start+offset;
				if (!RollingUnitIndicatorGuard::matches(candidate)) continue;
				if (function) return false; // Never patch an ambiguous/unsupported executable.
				function=candidate;
			}
		}
		if (!function) return false;
		BYTE* const stub = static_cast<BYTE*>(VirtualAlloc(NULL,64,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
		if (!stub) return false;
		const RollingUnitIndicatorGuard::Plan patch = RollingUnitIndicatorGuard::plan(
			reinterpret_cast<unsigned int>(function),reinterpret_cast<unsigned int>(stub));
		memcpy(stub,&patch.code[0],patch.code.size());
		DWORD previous;
		if (!VirtualProtect(stub,patch.code.size(),PAGE_EXECUTE_READ,&previous)
			|| !FlushInstructionCache(GetCurrentProcess(),stub,patch.code.size()))
		{
			VirtualFree(stub,0,MEM_RELEASE);return false;
		}
		BYTE* const site = function+RollingUnitIndicatorGuard::HookOffset;
		if (!VirtualProtect(site,patch.entry.size(),PAGE_EXECUTE_READWRITE,&previous))
		{
			VirtualFree(stub,0,MEM_RELEASE);return false;
		}
		memcpy(site,&patch.entry[0],patch.entry.size());
		DWORD ignored;
		VirtualProtect(site,patch.entry.size(),previous,&ignored);
		FlushInstructionCache(GetCurrentProcess(),site,patch.entry.size());
		// Process-lifetime trampoline contains only native x86 instructions and
		// EXE addresses; it does not reference this DLL. No on-disk EXE change.
		char path[MAX_PATH]={0};
		const DWORD length=GetEnvironmentVariableA("C2C_ROLLING_INDICATOR_GUARD_TRACE",path,sizeof(path));
		if (length && length<sizeof(path))
			if (FILE* file=fopen(path,"wt")) {fprintf(file,"installed\t%p\t%p\n",function,stub);fclose(file);}
		return true;
#else
		return false;
#endif
	}

	bool rollingIndicatorGuardReady()
	{
		static const bool guarded = installRollingIndicatorGuard();
		return guarded;
	}

	void hideRollingModels(CvPlot& plot)
	{
		if (CvCity* city = plot.getPlotCity())
		{
			if (city->getEntity()) city->setVisible(false);
		}
		foreach_(CvUnit* unit, plot.units())
		{
			if (CvUnit::isRealEntity(unit->getEntity()))
			{
				unit->setPagingGraphicsHidden(true);
				// The native entity can have been replaced while the hidden flag was
				// already set. Always hide the current scene instance as well.
				unit->setVisible(false);
			}
		}
	}

	bool retireRollingUnit(CvUnit& unit)
	{
		if (!CvUnit::isRealEntity(unit.getEntity())) return false;
		unit.setVisible(false);
		gDLL->getEntityIFace()->RemoveUnitFromBattle(&unit);
		unit.removeEntity();
		unit.destroyEntity();
		gDLL->getEntityIFace()->createUnitEntity(&unit);
		if (CvUnit::isRealEntity(unit.getEntity())) unit.setVisible(false);
		return true;
	}

	bool prioritizeRollingVisibleTerrain()
	{
		struct CachedValue { static bool read()
		{
			char option[2] = { 0 };
			return GetEnvironmentVariableA("C2C_ROLLING_VISIBLE_FIRST", option, sizeof(option)) == 1
				&& option[0] == '1';

		} };
		static const bool enabled = CachedValue::read();
		return enabled;
	}

	bool splitRollingSeamGeometry()
	{
		static const bool enabled = rollingOption("C2C_ROLLING_SPLIT_GEOMETRY");
		return enabled;
	}

	bool skipRollingUnrevealedTerrain()
	{
		static const bool enabled = rollingOption("C2C_ROLLING_TERRAIN_SKIP_UNREVEALED");
		return enabled;
	}

	int rollingTerrainAheadTiles(bool vertical = false)
	{
		struct CachedValue { static int read()
		{
			char option[2] = { 0 };
			const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_TERRAIN_AHEAD", option, sizeof(option));
			return length == 1 && option[0] >= '0' && option[0] <= '4' ? option[0] - '0' : -1;

		} };
		static const int tiles = CachedValue::read();
		return tiles >= 0 ? tiles : (vertical ? DynamicViewportOptions::get().aheadY : DynamicViewportOptions::get().aheadX);
	}

	void logTerrainFootprint(const char* event, const CvPlot& camera, int originX, int originY, int screenSamples,
		int deferred, int pending, int visiblePending, int loadedVisible, int loadedAhead, double elapsed,
		int neutralAdmissions = 0, int lightened = 0, int darkened = 0, int blackAdmissions = 0, int blackReveals = 0,
		int treeCleanup = 0)
	{
		struct CachedValue { static std::string read()
		{
			char option[MAX_PATH] = { 0 };
			const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_TERRAIN_FOOTPRINT_TRACE", option, sizeof(option));
			return length > 0 && length < sizeof(option) ? std::string(option, length) : std::string();

		} };
		static const std::string path = CachedValue::read();
		if (path.empty()) return;
		if (FILE* trace = fopen(path.c_str(), "at"))
		{
			fseek(trace, 0, SEEK_END);
			if (ftell(trace) == 0)
			{
				fputs("event\tutc_seconds\tcamera_x\tcamera_y\torigin_x\torigin_y\tscreen_samples\tdeferred\t"
					"pending\tvisible_pending\tloaded_visible\tloaded_ahead\telapsed_ms\tneutral_admissions\t"
					"native_lighten\tnative_darken\tblack_admissions\tblack_reveals\ttree_cleanup\n", trace);
			}
			FILETIME timestamp;
			GetSystemTimeAsFileTime(&timestamp);
			ULARGE_INTEGER ticks;
			ticks.LowPart = timestamp.dwLowDateTime;
			ticks.HighPart = timestamp.dwHighDateTime;
			const double utc = (ticks.QuadPart - 116444736000000000ULL) / 10000000.0;
			fprintf(trace, "%s\t%.3f\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%.3f\t%d\t%d\t%d\t%d\t%d\t%d\n", event, utc,
				camera.getX(), camera.getY(), originX, originY, screenSamples, deferred, pending,
				visiblePending, loadedVisible, loadedAhead, elapsed, neutralAdmissions, lightened, darkened, blackAdmissions,
				blackReveals, treeCleanup);
			fclose(trace);
		}
	}

	FILE* openRollingBlackPlotArtTrace()
	{
		struct CachedValue { static std::string read()
		{
			char option[MAX_PATH] = { 0 };
			const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_DEFER_BLACK_ART_TRACE", option, sizeof(option));
			return length > 0 && length < sizeof(option) ? std::string(option, length) : std::string();

		} };
		static const std::string path = CachedValue::read();
		if (path.empty()) return NULL;
		if (FILE* trace = fopen(path.c_str(), "at"))
		{
			fseek(trace, 0, SEEK_END);
			if (ftell(trace) == 0)
			{
				fputs("event\tworld_x\tworld_y\tslot_x\tslot_y\trevealed\n", trace);
			}
			return trace;
		}
		return NULL;
	}

	void logRollingBlackPlotArt(FILE* trace, const char* event, const CvPlot& plot, int x, int y, bool revealed)
	{
		fprintf(trace, "%s\t%d\t%d\t%d\t%d\t%d\n", event, plot.getX(), plot.getY(), x, y, revealed ? 1 : 0);
	}

	struct StripResidency
	{
		int samples, incoming, departing, paged, released, units, deferredBlackArt;
		StripResidency() : samples(0), incoming(0), departing(0), paged(0), released(0), units(0), deferredBlackArt(0) {}
	};

	size_t rollingPrivateBytes()
	{
		PROCESS_MEMORY_COUNTERS_EX memory;
		return GetProcessMemoryInfo(GetCurrentProcess(), reinterpret_cast<PROCESS_MEMORY_COUNTERS*>(&memory), sizeof(memory))
			? memory.PrivateUsage : 0;
	}

	void sampleStripOnScreen(CvDLLEngineIFaceBase& engine, bool vertical, int origin, int first, int width,
		int worldSize, bool wraps, int& samples, int& stripSamples)
	{
		RECT client;
		if (!GetClientRect(GetActiveWindow(), &client) || client.right < 5 || client.bottom < 5) return;
		for (int row = 0; row <= 4; ++row)
		{
			for (int col = 0; col <= 4; ++col)
			{
				NiPoint3 point;
				const CvPlot* const plot = engine.pickPlot(col * (client.right - 1) / 4,
					row * (client.bottom - 1) / 4, point);
				if (!plot) continue;
				++samples;
				const int rawDistance = (vertical ? plot->getY() : plot->getX()) - origin;
				const int distance = wraps ? RollingViewport::wrap(rawDistance, worldSize) : rawDistance;
				if (distance >= first && distance < first + width) ++stripSamples;
			}
		}
	}

	int rollingColumnsPerUpdate()
	{
		struct CachedValue { static int read()
		{
			char option[2] = { 0 };
			if (GetEnvironmentVariableA("C2C_ROLLING_VIEWPORT_BATCH_COLUMNS", option, sizeof(option)) != 1)
			{
				return 0;
			}
			const int value = option[0] - '0';
			return value >= 1 && value <= RollingViewport::MaxColumnsPerUpdate ? value : 1;

		} };
		static const int columns = CachedValue::read();
		if (columns) return columns;
		return RollingViewport::ColumnsPerUpdate;
	}

	void logRollingShift(const char* action, int previous, int next, const CvPlot& camera,
		int retained, int rebuilt, DWORD elapsed)
	{
		char path[MAX_PATH] = { 0 };
		const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_VIEWPORT_TRACE", path, sizeof(path));
		if (length == 0 || length >= sizeof(path)) return;
		if (FILE* trace = fopen(path, "at"))
		{
			fseek(trace, 0, SEEK_END);
			if (ftell(trace) == 0)
			{
				fputs("action\told_x\tnew_x\tcamera_x\tcamera_y\tretained\trebuilt\telapsed_ms\n", trace);
			}
			fprintf(trace, "%s\t%d\t%d\t%d\t%d\t%d\t%d\t%lu\n", action, previous, next,
				camera.getX(), camera.getY(), retained, rebuilt, elapsed);
			fclose(trace);
		}
	}

	void logRollingBatch(unsigned int shiftId, const char* phase, int previous, int next, const CvPlot& camera,
		int columnsLeft, int rebuilt, double elapsed, DWORD age, bool vertical)
	{
		char path[MAX_PATH] = { 0 };
		const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_VIEWPORT_BATCH_TRACE", path, sizeof(path));
		if (length == 0 || length >= sizeof(path)) return;
		if (FILE* trace = fopen(path, "at"))
		{
			fseek(trace, 0, SEEK_END);
			if (ftell(trace) == 0)
			{
				fputs("shift_id\tphase\told_x\tnew_x\tcamera_x\tcamera_y\tcolumns_left\tplots_rebuilt\telapsed_ms\tage_ms\taxis\n", trace);
			}
			fprintf(trace, "%u\t%s\t%d\t%d\t%d\t%d\t%d\t%d\t%.3f\t%lu\t%c\n", shiftId, phase, previous, next,
				camera.getX(), camera.getY(), columnsLeft, rebuilt, elapsed, age, vertical ? 'Y' : 'X');
			fclose(trace);
		}
	}

	void logAutoplayCamera(const char* action, int x, int y)
	{
		char path[MAX_PATH];
		const DWORD length = GetEnvironmentVariableA("C2C_AUTOPLAY_CAMERA_TRACE", path, sizeof(path));
		if (!length || length >= sizeof(path)) return;
		if (FILE* trace = fopen(path, "at"))
		{
			fprintf(trace, "%s\t%d\t%d\t%d\n", action, GC.getGame().getGameTurn(), x, y);
			fclose(trace);
		}
	}

	void logRollingPick(int origin, const CvPlot& camera)
	{
		char path[MAX_PATH] = { 0 };
		const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_VIEWPORT_PICK_TRACE", path, sizeof(path));
		if (length == 0 || length >= sizeof(path)) return;
		RECT client;
		if (!GetClientRect(GetActiveWindow(), &client) || client.right <= 0 || client.bottom <= 0) return;
		NiPoint3 point;
		const CvPlot* const picked = gDLL->getEngineIFace()->pickPlot((client.right - 1) / 2, (client.bottom - 1) / 2, point);
		if (FILE* trace = fopen(path, "at"))
		{
			fseek(trace, 0, SEEK_END);
			if (ftell(trace) == 0)
			{
				fputs("origin_x\tcamera_x\tcamera_y\tpick_x\tpick_y\n", trace);
			}
			fprintf(trace, "%d\t%d\t%d\t%d\t%d\n", origin, camera.getX(), camera.getY(),
				picked ? picked->getX() : -1, picked ? picked->getY() : -1);
			fclose(trace);
		}
	}
}

namespace
{
	const int CAMERA_PRELOAD_SIZE = 10;

	// The active scene continues to request graphics through the pager after a shift.
	const CvViewport* pagedCameraViewport = NULL;
	DWORD cameraPreloadStart = 0;
	const CvViewport* pendingLoadedViewport = NULL;
	const CvViewport* loadedViewport = NULL;
	int loadedViewportX, loadedViewportY, loadedViewportWidth, loadedViewportHeight;
	TeamTypes loadedViewportTeam = NO_TEAM;

	// Paging OFF keeps resident graphics, but entering strips still need a draw order.
	const CvViewport* unpagedRollingViewport = NULL;
	std::vector<CvPlot*> unpagedRollingGraphics;

	void clearUnpagedRollingGraphics(const CvViewport& viewport)
	{
		if (unpagedRollingViewport != &viewport) return;
		unpagedRollingGraphics.clear();
		unpagedRollingViewport = NULL;
	}

	void queueUnpagedRollingGraphics(CvViewport& viewport, bool vertical, int delta)
	{
		if (GC.isGraphicalPaging() || delta == 0) return;
		if (unpagedRollingViewport != &viewport) unpagedRollingGraphics.clear();
		unpagedRollingViewport = &viewport;
		int x, y;
		viewport.getMapOffset(x, y);
		const int width = abs(delta);
		const int axisSize = vertical ? viewport.getGridHeight() : viewport.getGridWidth();
		const int crossSize = vertical ? viewport.getGridWidth() : viewport.getGridHeight();
		const int first = delta > 0 ? axisSize - width : 0;
		for (int axis = first; axis < first + width; ++axis)
		{
			for (int cross = 0; cross < crossSize; ++cross)
			{
				CvPlot* plot = GC.getMap().plot(x + (vertical ? cross : axis), y + (vertical ? axis : cross));
				if (!plot) continue;
				// Deferred terrain will apply this demand when its surface is ready.
				plot->setRequireGraphicsVisible(ECvPlotGraphics::ALL, true, false);
				if (std::find(unpagedRollingGraphics.begin(), unpagedRollingGraphics.end(), plot) == unpagedRollingGraphics.end())
					unpagedRollingGraphics.push_back(plot);
			}
		}
	}

	void updateUnpagedRollingGraphics(CvViewport& viewport)
	{
		if (unpagedRollingViewport != &viewport) return;
		if (GC.isGraphicalPaging())
		{
			clearUnpagedRollingGraphics(viewport);
			return;
		}
		if (viewport.hasPendingAction() || CvPlotPaging::landmarksOnly()) return;
		const CvPlot* camera = gDLL->getInterfaceIFace()->getLookAtPlot();
		if (!camera) return;
		const CvMap& map = GC.getMap();
		const CvPlotPaging::TerrainView view = CvPlotPaging::measureTerrainView(map, viewport, *camera, 0, 0, rollingTerrainAheadTiles(), rollingTerrainAheadTiles(true));
		win32::Stopwatch timer;
		timer.Start();
		int background = 0;
		// Finish visible demand first. Ahead/background work yields between frames;
		// unlike adaptive paging, it is eventually all loaded and never evicted here.
		for (int pass = CvPlotPaging::TERRAIN_SCREEN; pass >= CvPlotPaging::TERRAIN_BACKGROUND; --pass)
		{
			for (size_t i = 0; i < unpagedRollingGraphics.size();)
			{
				CvPlot* plot = unpagedRollingGraphics[i];
				if (!viewport.isInViewport(plot->getX(), plot->getY()))
				{
					unpagedRollingGraphics.erase(unpagedRollingGraphics.begin() + i);
					continue;
				}
				if (view.priority(map, plot->getX(), plot->getY()) != pass) { ++i; continue; }
				if (pass != CvPlotPaging::TERRAIN_SCREEN && (background >= 4 || timer.ElapsedMilliseconds() >= 3.0)) return;
				plot->showRequiredGraphics();
				unpagedRollingGraphics.erase(unpagedRollingGraphics.begin() + i);
				if (pass != CvPlotPaging::TERRAIN_SCREEN) ++background;
			}
		}
		if (unpagedRollingGraphics.empty()) unpagedRollingViewport = NULL;
	}


	void preloadLoadedViewport(CvViewport& viewport)
	{
		if (!GC.viewportsEnabled() || !GC.isGraphicalPaging() || !GC.IsGraphicsInitialized()
			|| GC.getGame().getActiveTeam() == NO_TEAM
			|| CvPlotPaging::deferPageIns() || CvPlotPaging::landmarksOnly()) return;

		loadedViewport = &viewport;
		viewport.getMapOffset(loadedViewportX, loadedViewportY);
		loadedViewportWidth = viewport.getGridWidth();
		loadedViewportHeight = viewport.getGridHeight();
		loadedViewportTeam = GC.getGame().getActiveTeam();
		for (int i = 0; i < viewport.numPlots(); ++i)
		{
			CvPlot* plot = viewport.plotByIndex(i);
			if (!plot) continue;
			plot->setPagingGraphicsLimited(false, false);
			// The normal visibility filter still keeps unexplored graphics hidden.
			plot->setRequireGraphicsVisible(ECvPlotGraphics::ALL, true);
			if (CvCity* city = plot->getPlotCity())
			{
				if (city->isRevealed(loadedViewportTeam, false)) city->setupGraphical();
			}
			if (plot->isVisible(loadedViewportTeam, false))
			{
				foreach_(CvUnit* unit, plot->units())
				{
					if (CvUnit::isRealEntity(unit->getEntity()) && !unit->isDead()
						&& !unit->isInvisible(loadedViewportTeam, false))
						unit->setupGraphical();
				}
			}
		}
	}

	struct PreloadAxis
	{
		int start, end, size;

		PreloadAxis(int length, int center, bool wraps) : size(length)
		{
			const int lengthToLoad = std::min(length, CAMERA_PRELOAD_SIZE);
			start = center < 0 || (wraps && lengthToLoad == length)
				? (length - lengthToLoad) / 2 : center - CAMERA_PRELOAD_SIZE / 2;
			end = start + lengthToLoad;
			if (!wraps)
			{
				start = std::max(0, start);
				end = std::min(length, end);
			}
		}

		int coordinate(int index) const
		{
			return (index + size) % size;
		}
	};

	struct PreloadArea
	{
		PreloadAxis x, y;

		PreloadArea(const CvViewport& view, int worldX, int worldY) :
			x(view.getGridWidth(), worldX < 0 ? -1 : view.getViewportXFromMapX(worldX), view.isWrapX()),
			y(view.getGridHeight(), worldY < 0 ? -1 : view.getViewportYFromMapY(worldY), view.isWrapY())
		{
		}
	};

	bool canPreloadPlot(const CvPlot& plot, TeamTypes team)
	{
		return plot.isRevealed(team, false) && plot.isVisible(team, false);
	}

	bool cameraAreaReady(const CvViewport& view, int worldX, int worldY)
	{
		const TeamTypes team = GC.getGame().getActiveTeam();
		if (team == NO_TEAM)
		{
			return true;
		}
		const PreloadArea area(view, worldX, worldY);
		for (int y = area.y.start; y < area.y.end; ++y)
		{
			for (int x = area.x.start; x < area.x.end; ++x)
			{
				const CvPlot& plot = *view.plot(area.x.coordinate(x), area.y.coordinate(y));
				if (!canPreloadPlot(plot, team))
				{
					continue;
				}
				if (plot.isLayoutDirty())
				{
					return false;
				}
				for (int layer = 0; layer < ECvPlotGraphics::NUM; ++layer)
				{
					if (!plot.isGraphicsVisible(ECvPlotGraphics::fromIndex(layer)))
					{
						return false;
					}
				}
				const CvCity* const city = plot.getPlotCity();
				if (city && city->isRevealed(team, false) && (!city->getEntity() || city->isLayoutDirty()))
				{
					return false;
				}
				foreach_(const CvUnit* unit, plot.units())
				{
					if (!unit->isInvisible(team, false) && !unit->isDead())
					{
						const CvUnit* const center = plot.getCenterUnit(false);
						if (!center || !center->getEntity() || center->isUsingDummyEntities())
						{
							return false;
						}
						break;
					}
				}
			}
		}
		return true;
	}

	bool exportsTreeTileArt(const CvPlot& plot)
	{
		const FeatureTypes feature = plot.getFeatureTypeExternal();
		return feature != NO_FEATURE
			&& GC.getFeatureInfo(feature).getArtInfo()->getTileArtType() == TILE_ART_TYPE_TREES;
	}


}

void resetLoadedViewportGraphics()
{
	pendingLoadedViewport = loadedViewport = NULL;
}

bool retainLoadedViewportGraphics(const CvViewport& viewport, bool discard)
{
	if (!loadedViewport) return false;
	int x, y;
	viewport.getMapOffset(x, y);
	if (discard || loadedViewport != &viewport || loadedViewportTeam != GC.getGame().getActiveTeam()
		|| loadedViewportWidth != viewport.getGridWidth() || loadedViewportHeight != viewport.getGridHeight()
		|| loadedViewportX != x || loadedViewportY != y
		|| viewport.getTransformType() != VIEWPORT_TRANSFORM_TYPE_WINDOW)
	{
		loadedViewport = NULL;
		return false;
	}
	return true;
}

void CvViewport::preloadCameraArea()
{
	const TeamTypes team = GC.getGame().getActiveTeam();
	if (team == NO_TEAM || !m_pLookatPlot)
	{
		return;
	}
	const PreloadArea area(*this, m_pLookatPlot->getX(), m_pLookatPlot->getY());
	for (int y = area.y.start; y < area.y.end; ++y)
	{
		for (int x = area.x.start; x < area.x.end; ++x)
		{
			CvPlot& target = *plot(area.x.coordinate(x), area.y.coordinate(y));
			if (canPreloadPlot(target, team))
			{
				target.setRequireGraphicsVisible(ECvPlotGraphics::ALL, true);
			}
		}
	}
	cameraPreloadStart = GetTickCount();
}

void CvViewport::clearCameraPaging()
{
	if (pagedCameraViewport == this)
	{
		pagedCameraViewport = NULL;
	}
}

bool isCameraPagedPlot(const CvPlot& plot)
{
	return pagedCameraViewport && GC.isGraphicalPaging() && GC.getCurrentViewport() == pagedCameraViewport
		&& plot.isInViewport() && pagedCameraViewport->plot(plot.getViewportX(), plot.getViewportY()) == &plot;
}

CvViewport::CvViewport(CvMap* pMap)
	: m_pMap(pMap)
	, m_iXOffset(0)
	, m_iYOffset(0)
	, m_iXSize(0)
	, m_iYSize(0)
	, m_rollingX(RollingViewport::Width)
	, m_rollingXInProgress(false)
	, m_lastRollingFrame(0)
	, m_rollingStart(0)
	, m_rollingShiftId(0)
	, m_rollingStartX(0)
	, m_rollingColumns(0)
	, m_rollingVertical(false)
	, m_rollingRebuilds(0)
	, m_rollingSeamCount(0)
	, m_transformType(VIEWPORT_TRANSFORM_TYPE_WINDOW)
	, m_pLookatPlot(NULL)
	, m_autoplayCameraPlayer(NO_PLAYER)
	, m_autoplayCameraX(0)
	, m_autoplayCameraY(0)
	, m_autoplayCameraForceCenter(false)
	, m_globeTexturePending(false)
	, m_pathPreviewPending(false)
	, m_pathPreviewTurn(-1)
	, m_pathPreviewInteractive(false)
	, m_pendingMinimapX(-1)
	, m_pendingMinimapY(-1)
	, m_boundaryRebase(false)
	, m_rebaseOffsetX(0)
	, m_rebaseOffsetY(0)
	, m_rebasePreload(false)
	, m_minimapNavigation(false)
	, m_minimapBrowsing(false)
	, m_inhibitSelection(false)
	, m_bDisplayCityScreen(false)
	, m_bSelectCity(false)
	, m_bAddSelectedCity(false)
	, m_state(VIEWPORT_ACTION_STATE_NONE)
//	, m_countdown(0)
	, m_eSpoofHiddenGraphics(VIEWPORT_SPOOF_NONE)
	, m_spoofTransitionStartTickCount(0)
{
	clearRollingWork();
	resizeForMap();

	m_mode = VIEWPORT_MODE_UNINITIALIZED;
}

CvViewport::~CvViewport()
{
	clearBrowsingSelection();
	clearUnpagedRollingGraphics(*this);
	clearCameraPaging();
	if (pendingLoadedViewport == this) pendingLoadedViewport = NULL;
	if (loadedViewport == this) loadedViewport = NULL;
}

void CvViewport::setMapOffset(int iX, int iY)
{
	m_iXOffset = iX;
	m_iYOffset = iY;
	m_rollingX.reset();
	m_rollingY.reset();
	clearRollingWork();
	m_globeTexturePending = false;

	m_mode = VIEWPORT_MODE_INITIALIZED;
	m_pathPreviewPending = true;
}

void CvViewport::setupInterfacePathFinder()
{
	// Preview requests use viewport coordinates, not canonical map coordinates.
	// Reconfigure after a resize/transform change as well as on initial setup.
	gDLL->getFAStarIFace()->Initialize(&GC.getInterfacePathFinder(m_pMap->getType()),
		getGridWidth(), getGridHeight(), isWrapX(), isWrapY(), pathDestValid,
		interfacePathHeuristic, pathCost, pathValid, pathAdd, NULL, NULL);
	m_pathPreviewPending = true;
}

void CvViewport::invalidatePathPreview()
{
	// Retained EXE nodes refer to slots whose world plots may just have changed.
	gDLL->getFAStarIFace()->ForceReset(&GC.getInterfacePathFinder(m_pMap->getType()));
	m_pathPreviewPending = true;
}

void CvViewport::refreshPathPreview()
{
	if (m_rollingXInProgress || m_state != VIEWPORT_ACTION_STATE_NONE
		|| m_inhibitSelection || m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW)
	{
		return;
	}
	CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	if (player == NO_PLAYER || !GET_PLAYER(player).isHumanPlayer() || !GET_PLAYER(player).isTurnActive()
		|| GET_PLAYER(player).isEndTurn() || gDLL->GetAutorun() || game.getAIAutoPlay(player) > 0
		|| gDLL->GetWorldBuilderMode())
	{
		// Keep the request pending until interactive human control resumes.
		m_pathPreviewInteractive = false;
		return;
	}
	CvUnit* selected = gDLL->getInterfaceIFace()->getHeadSelectedUnit();
	if (!selected || selected->isDead() || selected->getOwner() != player
		|| !selected->plot())
	{
		// Auto-selection can finish later in CvGame::update.
		m_pathPreviewInteractive = false;
		return;
	}
	const IDInfo selection = selected->getIDInfo();
	const bool resident = selected->plot()->isInViewport();
	if (resident && (!m_pathPreviewInteractive || !(m_pathPreviewSelection == selection)
		|| m_pathPreviewTurn != game.getGameTurn()))
	{
		// The EXE can retain a preview for the previous unit/turn even without
		// a viewport remap or mouse movement during automatic selection.
		invalidatePathPreview();
	}
	if (!resident) m_pathPreviewInteractive = false;
	if (!m_pathPreviewPending) return;
	m_pathPreviewSelection = selection;
	m_pathPreviewTurn = game.getGameTurn();
	m_pathPreviewInteractive = resident;
	m_pathPreviewPending = false;
	// Defer callbacks into the EXE until every admitted slot has been remapped.
	// A stationary mouse and unchanged selection still need a fresh preview.
	// Explicit browsing keeps an offscreen source selected for distant orders.
	// Retain remap/cursor refreshes there, without reentering selection updates.
	if (resident) gDLL->getInterfaceIFace()->makeSelectionListDirty();
	gDLL->getInterfaceIFace()->setDirty(ColoredPlots_DIRTY_BIT, true);
	gDLL->getInterfaceIFace()->setDirty(HighlightPlot_DIRTY_BIT, true);
	gDLL->getInterfaceIFace()->updateCursorType();
}

bool CvViewport::usesRollingViewport() const
{
	return GC.viewportsEnabled() && m_transformType == VIEWPORT_TRANSFORM_TYPE_WINDOW
		&& m_iXSize > 0 && m_iYSize > 0
		&& m_iXSize <= DynamicViewportOptions::MaxSize && m_iYSize <= DynamicViewportOptions::MaxSize
		&& (m_pMap->getGridWidth() > m_iXSize || m_pMap->getGridHeight() > m_iYSize);
}

bool CvViewport::usesRollingX() const
{
	return usesRollingViewport() && m_pMap->getGridWidth() > m_iXSize;
}

bool CvViewport::usesRollingY() const
{
	return usesRollingViewport() && m_pMap->getGridHeight() > m_iYSize;
}

void CvViewport::clearRollingWork()
{
	clearUnpagedRollingGraphics(*this);
	m_rollingModelCandidates.clear();
	m_rollingColumns = 0;
	m_rollingSeamCount = 0;
	m_rollingTerrainPending = 0;
	m_rollingTerrainCameraX = m_rollingTerrainCameraY = -1;
	m_rollingTerrainLeadX = m_rollingTerrainLeadY = 0;
	const int slots = GC.viewportsEnabled() && m_iXSize <= DynamicViewportOptions::MaxSize
        && m_iYSize <= DynamicViewportOptions::MaxSize ? m_iXSize * m_iYSize : 0;
    m_rollingPlotWork.assign(slots, 0);
    m_rollingUnrevealedTerrain.assign(slots, 0);
	m_rollingWorldVoid.assign(slots, 0);
	m_edgeCameraActive = false;
    m_rollingSeamSlots.resize(slots);
}

namespace RollingCameraScroll
{
#if defined(_WIN32) && defined(_M_IX86)
	namespace
	{
		// The checked GOG BtS 3.19 executable shares these paths between arrows
		// and mouse-edge scrolling. Up and down use different instructions.
		const DWORD scrollSites[] = { 0x2DC3F, 0x2DCAF, 0x2DD48, 0x2DDE1 };
		const BYTE original[] = {
			0xD9, 0x44, 0x24, 0x30, 0xD8, 0x4C, 0x24, 0x10,
			0xD9, 0x44, 0x24, 0x34, 0xD8, 0x4C, 0x24, 0x10,
			0xD9, 0x44, 0x24, 0x38, 0xD8, 0x4C, 0x24, 0x10
		};
		const BYTE verticalOriginal[] = {
			0xD9, 0x44, 0x24, 0x3C, 0xD8, 0x4C, 0x24, 0x10,
			0xD9, 0x44, 0x24, 0x40, 0xD8, 0x4C, 0x24, 0x10,
			0xD9, 0x44, 0x24, 0x44, 0xD8, 0x4C, 0x24, 0x10
		};
		const SIZE_T patchLength = scrollSites[3] - scrollSites[0] + sizeof(original);
		// The host caches CAMERA_MAX_DISTANCE here. Stay below the 9900-unit
		// globe terrain transition while the renderer contains only a local ring.
		const DWORD cameraMaxDistanceOffset = 0x88717C;
		const float rollingMaxCameraDistance = 8200.0f;
		BYTE* patchedImage = NULL;
		float* scale = NULL;
		float previousMaxCameraDistance = 0.0f;
		float appliedMaxCameraDistance = 0.0f;

		BYTE* compatibleImage()
		{
			const HMODULE host = GetModuleHandleA(NULL);
			if (!host || GetModuleHandleA("Civ4BeyondSword.exe") != host)
				return NULL;

			BYTE* const image = reinterpret_cast<BYTE*>(host);
			const IMAGE_DOS_HEADER* const dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
			if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew != 0x140)
				return NULL;

			const IMAGE_NT_HEADERS32* const pe = reinterpret_cast<const IMAGE_NT_HEADERS32*>(image + dos->e_lfanew);
			if (pe->Signature != IMAGE_NT_SIGNATURE
				|| pe->FileHeader.Machine != IMAGE_FILE_MACHINE_I386
				|| pe->FileHeader.TimeDateStamp != 0x4A0C27E6
				|| pe->OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR32_MAGIC
				|| pe->OptionalHeader.SizeOfImage != 0xC0A000
				|| pe->OptionalHeader.AddressOfEntryPoint != 0x4F47FA
				|| pe->OptionalHeader.CheckSum != 0xBEEBF4)
				return NULL;

			for (size_t direction = 0; direction < 4; ++direction)
				if (memcmp(image + scrollSites[direction], direction < 2 ? verticalOriginal : original, sizeof(original)) != 0)
					return NULL;

			return image;
		}

		bool install()
		{
			BYTE* const image = compatibleImage();
			if (!image) return false;

			SYSTEM_INFO systemInfo;
			GetSystemInfo(&systemInfo);
			const DWORD pageSize = systemInfo.dwPageSize;
			BYTE* const allocation = static_cast<BYTE*>(VirtualAlloc(NULL, 2 * pageSize,
				MEM_RESERVE | MEM_COMMIT, PAGE_READWRITE));
			if (!allocation) return false;

			// Same three x87 products as the original code, multiplied by the
			// scroll scale. CALL moved each ESP-relative operand by 4 bytes.
			BYTE instructions[] = {
				0xD9, 0x44, 0x24, 0x34, 0xD8, 0x4C, 0x24, 0x14, 0xD8, 0x0D, 0, 0, 0, 0,
				0xD9, 0x44, 0x24, 0x38, 0xD8, 0x4C, 0x24, 0x14, 0xD8, 0x0D, 0, 0, 0, 0,
				0xD9, 0x44, 0x24, 0x3C, 0xD8, 0x4C, 0x24, 0x14, 0xD8, 0x0D, 0, 0, 0, 0,
				0xC3
			};
			const DWORD scaleAddress = reinterpret_cast<DWORD>(allocation);
			for (size_t operand = 10; operand + sizeof(scaleAddress) < sizeof(instructions); operand += 14)
				memcpy(instructions + operand, &scaleAddress, sizeof(scaleAddress));

			float* const multiplier = reinterpret_cast<float*>(allocation);
			*multiplier = 1.0f;
			BYTE* const stub = allocation + pageSize;
			memcpy(stub, instructions, sizeof(instructions));
			// The vertical path uses a different local vector. Its three FLD
			// operands are 12 bytes later in the same native stack frame.
			for (size_t operand = 3; operand < sizeof(instructions); operand += 14)
				instructions[operand] += 12;
			BYTE* const verticalStub = stub + 64;
			memcpy(verticalStub, instructions, sizeof(instructions));
			DWORD protection;
			if (!VirtualProtect(stub, 64 + sizeof(instructions), PAGE_EXECUTE_READ, &protection)
				|| !FlushInstructionCache(GetCurrentProcess(), stub, 64 + sizeof(instructions)))
			{
				VirtualFree(allocation, 0, MEM_RELEASE);
				return false;
			}

			BYTE* const patchStart = image + scrollSites[0];
			if (!VirtualProtect(patchStart, patchLength, PAGE_EXECUTE_READWRITE, &protection))
			{
				VirtualFree(allocation, 0, MEM_RELEASE);
				return false;
			}

			for (size_t direction = 0; direction < 4; ++direction)
			{
				BYTE* const site = image + scrollSites[direction];
				const DWORD target = reinterpret_cast<DWORD>(direction < 2 ? verticalStub : stub) - reinterpret_cast<DWORD>(site + 5);
				site[0] = 0xE8;
				memcpy(site + 1, &target, sizeof(target));
				memset(site + 5, 0x90, sizeof(original) - 5);
			}
			DWORD ignored;
			if (!FlushInstructionCache(GetCurrentProcess(), patchStart, patchLength)
				|| !VirtualProtect(patchStart, patchLength, protection, &ignored))
			{
				for (size_t direction = 0; direction < 4; ++direction)
					memcpy(image + scrollSites[direction], direction < 2 ? verticalOriginal : original, sizeof(original));
				VirtualProtect(patchStart, patchLength, protection, &ignored);
				if (FlushInstructionCache(GetCurrentProcess(), patchStart, patchLength))
					VirtualFree(allocation, 0, MEM_RELEASE);
				return false;
			}
			patchedImage = image;
			scale = multiplier;
			return true;
		}

		void traceInstallation(bool supported)
		{
			char path[MAX_PATH] = { 0 };
			const DWORD length = GetEnvironmentVariableA("C2C_ROLLING_CAMERA_SCROLL_TRACE", path, sizeof(path));
			if (length == 0 || length >= sizeof(path)) return;
			if (FILE* const trace = fopen(path, "wt"))
			{
				fputs("horizontal_scale\tvertical_scale\tpatched_directions\n", trace);
				fputs(supported ? "0.7\t0.7\t4\n" : "1.0\t1.0\t0\n", trace);
				fclose(trace);
			}
		}
	}

	void updateZoomLimit(bool active)
	{
		if (!patchedImage) return;
		float& maxDistance = *reinterpret_cast<float*>(patchedImage + cameraMaxDistanceOffset);
		if (active)
		{
			const CvViewport* viewport = GC.getCurrentViewport();
            const float limit = rollingMaxCameraDistance * DynamicViewportOptions::cameraScale(
                viewport->getGridWidth(), viewport->getGridHeight());
            if (maxDistance > limit)
			{
				previousMaxCameraDistance = maxDistance;
				maxDistance = limit;
				appliedMaxCameraDistance = limit;
			}
		}
		else if (previousMaxCameraDistance > 0.0f)
		{
			if (maxDistance == appliedMaxCameraDistance) maxDistance = previousMaxCameraDistance;
			previousMaxCameraDistance = 0.0f;
		}
	}

	bool isZoomLimited()
	{
		return previousMaxCameraDistance > 0.0f;
	}

	void setActive(bool active)
	{
		// Called by the game's frame update on the same thread as scrolling.
		if (active)
		{
			struct CachedValue { static bool read()
		{
				const bool installed = install();
				if (installed) *scale = 0.7f;
				traceInstallation(installed);
				return installed;

		} };
		static const bool supported = CachedValue::read();
			if (supported) *scale = 0.7f;
		}
		else if (scale)
		{
			*scale = 1.0f;
		}
		updateZoomLimit(active);
	}

	void detach()
	{
		if (!scale) return;
		updateZoomLimit(false);
		*scale = 1.0f;
		BYTE* const patchStart = patchedImage + scrollSites[0];
		DWORD protection;
		if (!VirtualProtect(patchStart, patchLength, PAGE_EXECUTE_READWRITE, &protection))
			return;
		for (size_t direction = 0; direction < 4; ++direction)
			memcpy(patchedImage + scrollSites[direction], direction < 2 ? verticalOriginal : original, sizeof(original));
		DWORD ignored;
		VirtualProtect(patchStart, patchLength, protection, &ignored);
		if (FlushInstructionCache(GetCurrentProcess(), patchStart, patchLength))
			VirtualFree(scale, 0, MEM_RELEASE);
	}
#else
	void setActive(bool) {}
	void detach() {}
	bool isZoomLimited() { return false; }
#endif
}

bool CvViewport::isRollingCameraZoomLimited()
{
	return RollingCameraScroll::isZoomLimited();
}

void CvViewport::updateRollingFrame()
{
	// Scene setup pumps native frame callbacks; keep them out of its teardown/rebuild.
	if (CvMap::isSwitchInProgress()) return;
	if (GC.IsGraphicsInitialized() && GC.getGame().isFinalInitialized() && !Win32::isRenderWindowReady()) return;
	if (GC.IsGraphicsInitialized() && GC.getGame().isFinalInitialized())
	{
		CvViewport* const viewport = GC.getCurrentViewport();
		RollingCameraScroll::setActive(viewport && GC.viewportsEnabled()
			&& viewport->m_mode == VIEWPORT_MODE_INITIALIZED && viewport->usesRollingViewport());
		if (viewport && !viewport->hasPendingAction()) viewport->updateRollingWorldEdges();
		if (viewport && (!viewport->hasPendingAction() || viewport->m_rollingSeamCount)) viewport->updateRollingX(true);
		if (viewport && !viewport->hasPendingAction()) viewport->updateRollingWorldEdges();
		if (viewport) updateUnpagedRollingGraphics(*viewport);
		if (viewport) viewport->restoreBrowsingSelection();
	}
	else
	{
		RollingCameraScroll::setActive(false);
	}
}

ECvPlotGraphics::type CvViewport::rollingModelRequests(const CvPlot& plot, ECvPlotGraphics::type requested) const
{
	if (m_rollingXInProgress || !usesRollingViewport() || !isInViewport(plot.getX(), plot.getY()))
	{
		return ECvPlotGraphics::NONE;
	}
	const unsigned char pending = m_rollingPlotWork[plotNum(getViewportXFromMapX(plot.getX()), getViewportYFromMapY(plot.getY()))];
	ECvPlotGraphics::type ready = static_cast<ECvPlotGraphics::type>(pending & requested);
	if ((ready & ECvPlotGraphics::UNIT) && !plot.isActiveVisible(false)) ready &= ~ECvPlotGraphics::UNIT;
	if (ready & ECvPlotGraphics::CITY)
	{
		const CvCity* const city = plot.getPlotCity();
		if (!city || !city->isRevealed(GC.getGame().getActiveTeam(), false)) ready &= ~ECvPlotGraphics::CITY;
	}
	return ready;
}

ECvPlotGraphics::type CvViewport::takeRollingModelRequests(const CvPlot& plot, ECvPlotGraphics::type requested)
{
	const ECvPlotGraphics::type ready = rollingModelRequests(plot, requested);
	if (ready != ECvPlotGraphics::NONE)
	{
		unsigned char& pending = m_rollingPlotWork[plotNum(getViewportXFromMapX(plot.getX()), getViewportYFromMapY(plot.getY()))];
		pending &= ~ready;
		if (!(pending & (ECvPlotGraphics::UNIT | ECvPlotGraphics::CITY)))
		{
			const std::vector<CvPlot*>::iterator candidate = std::find(m_rollingModelCandidates.begin(), m_rollingModelCandidates.end(), &plot);
			if (candidate != m_rollingModelCandidates.end()) m_rollingModelCandidates.erase(candidate);
		}
	}
	return ready;
}

bool CvViewport::isRollingWorldVoid(const CvPlot& plot) const
{
	if (!usesRollingViewport() || !isInViewport(plot.getX(), plot.getY())
		|| m_pMap->plot(plot.getX(), plot.getY()) != &plot) return false;
	const int index = plotNum(getViewportXFromMapX(plot.getX()), getViewportYFromMapY(plot.getY()));
	return index >= 0 && index < static_cast<int>(m_rollingWorldVoid.size()) && m_rollingWorldVoid[index];
}

void CvViewport::updateRollingWorldEdges()
{
	if (!usesRollingViewport() || m_mode != VIEWPORT_MODE_INITIALIZED
		|| gDLL->getEngineIFace()->isGlobeviewUp() || gDLL->getEngineIFace()->isCameraLocked()
		|| gDLL->getInterfaceIFace()->isCityScreenUp()) return;
	const int edgeX = RollingWorldEdge::side(m_pMap->isWrapX(), m_iXOffset, m_iXSize, m_pMap->getGridWidth());
	const int edgeY = usesRollingY()
		? RollingWorldEdge::side(m_pMap->isWrapY(), m_iYOffset, m_iYSize, m_pMap->getGridHeight()) : 0;
	// The native scene wraps its resident slots even in the middle of the world.
	// Keep the camera inside the resident buffer while strip/seam work catches up.
	const int guardX = m_pMap->getGridWidth() > m_iXSize
		? RollingWorldEdge::cameraGuard(m_iXSize, RollingViewport::HorizontalMargin, RollingViewport::HorizontalStep) : -1;
	const int guardY = usesRollingY()
		? RollingWorldEdge::cameraGuard(m_iYSize, RollingViewport::VerticalMargin, RollingViewport::VerticalStep) : -1;
	CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
	float width, height;
	engine->GetLandscapeGameDimensions(width, height);
	if (width <= 0.0f || height <= 0.0f) return;
	bool succeeded = false;
	const long encoded = Cy::call<long>("CvAppInterface", "clampViewportWorldCamera", Cy::Args()
		<< plotXToPointX(m_rollingX.slot(0)) << plotYToPointY(m_rollingY.slot(0))
		<< width << height << m_iXSize << m_iYSize << edgeX << edgeY << !m_edgeCameraActive
		<< guardX << guardY, &succeeded);
	if (!succeeded) return;
	m_edgeCameraActive = true;
	if (!edgeX && !edgeY && std::find(m_rollingWorldVoid.begin(), m_rollingWorldVoid.end(), 1) == m_rollingWorldVoid.end()) return;
	const int cameraX = encoded % 256, cameraY = encoded / 256;
	bool changed = false;
	// Only change slots whose nearest rendered copy is beyond the real world.
	// Gameplay terrain, ownership, exploration and map dimensions stay intact.
	for (int y = 0; y < m_iYSize; ++y)
	{
		for (int x = 0; x < m_iXSize; ++x)
		{
			const int index = plotNum(x, y);
			const bool empty = RollingWorldEdge::isVoid(m_rollingX.distance(x), cameraX, m_iXSize, edgeX)
				|| RollingWorldEdge::isVoid(m_rollingY.distance(y), cameraY, m_iYSize, edgeY);
			CvPlot& resident = *plot(x, y);
			if (empty == (m_rollingWorldVoid[index] != 0))
			{
				if (empty) hideRollingModels(resident);
				continue;
			}
			m_rollingWorldVoid[index] = empty;
			changed = true;
			if (m_rollingPlotWork[index] & ROLLING_TERRAIN)
			{
				m_rollingPlotWork[index] &= ~ROLLING_TERRAIN;
				--m_rollingTerrainPending;
			}
			// Clear placeholders before RebuildPlot reads the exported terrain.
			m_rollingUnrevealedTerrain[index] = false;
			m_rollingPlotWork[index] &= ~ROLLING_BLACK_ART;
			if (empty)
			{
				resident.destroyGraphics(false);
				resident.setRequireGraphicsVisible(ECvPlotGraphics::ALL, false, false);
				// These plots remain resident. The EXE iterates their cities and
				// dereferences each entity even when its model is hidden.
				hideRollingModels(resident);
				engine->BlackenVisibility(resident.getFOWIndex());
			}
			engine->RebuildPlot(x, y, true, true);
			engine->RebuildRiverPlotTile(x, y, true, false);
			engine->RebuildTileArt(x, y);
			if (!empty)
			{
				// A restored slot must expose real art and restore its native FOW.
				// setupGraphical() restores models only; it does not undo BlackenVisibility.
				const TeamTypes team = GC.getGame().getActiveTeam();
				if (team != NO_TEAM && resident.isRevealed(team, false))
				{
					if (resident.isActiveVisible(false) || gDLL->getInterfaceIFace()->isBareMapMode())
						engine->LightenVisibility(resident.getFOWIndex());
					else engine->DarkenVisibility(resident.getFOWIndex());
				}
				if (CvCity* city = resident.getPlotCity())
				{
					city->setupGraphical();
					city->updateVisibility();
				}
				foreach_(CvUnit* unit, resident.units()) unit->setupGraphical();
				resident.setRequireGraphicsVisible(ECvPlotGraphics::ALL, true, false);
				resident.setupGraphical();
			}
		}
	}
	if (changed)
	{
		engine->SetDirty(CultureBorders_DIRTY_BIT, true);
		CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
		ui->setDirty(GlobeLayer_DIRTY_BIT, true);
		ui->setDirty(CityInfo_DIRTY_BIT, true);
		ui->setDirty(ColoredPlots_DIRTY_BIT, true);
		ui->setDirty(HighlightPlot_DIRTY_BIT, true);
	}
}

bool CvViewport::isRollingTerrainDeferred(const CvPlot& plot) const
{
	if (isRollingWorldVoid(plot)) return true;
	if (!rollingTerrainFootprint() || (!m_rollingTerrainPending && !skipRollingUnrevealedTerrain())
		|| !usesRollingViewport() || !isInViewport(plot.getX(), plot.getY()) || m_pMap->plot(plot.getX(), plot.getY()) != &plot)
	{
		return false;
	}
	const int index = plotNum(getViewportXFromMapX(plot.getX()), getViewportYFromMapY(plot.getY()));
	return (m_rollingPlotWork[index] & ROLLING_TERRAIN) != 0 || m_rollingUnrevealedTerrain[index];
}

bool CvViewport::restoreRollingUnrevealedTerrain(CvPlot& plot)
{
	if (isRollingWorldVoid(plot) || !skipRollingUnrevealedTerrain() || !rollingTerrainFootprint() || m_rollingXInProgress || !usesRollingViewport()
		|| !isInViewport(plot.getX(), plot.getY()) || m_pMap->plot(plot.getX(), plot.getY()) != &plot)
	{
		return false;
	}
	const int x = getViewportXFromMapX(plot.getX());
	const int y = getViewportYFromMapY(plot.getY());
	const int index = plotNum(x, y);
	const TeamTypes team = GC.getGame().getActiveTeam();
	if (!m_rollingUnrevealedTerrain[index] || team == NO_TEAM
		|| (!plot.isRevealed(team, true) && !plot.isAdjacentRevealed(team, true)))
	{
		return false;
	}
	win32::Stopwatch timer;
	timer.Start();
	m_rollingXInProgress = true;
	m_rollingUnrevealedTerrain[index] = false;
	m_rollingPlotWork[index] |= ROLLING_TERRAIN;
	++m_rollingTerrainPending;
	int lightened = 0, darkened = 0;
	if (plot.isWater()) gDLL->getEngineIFace()->RebuildPlot(x, y, true, false);
	finishRollingTerrain(plot, x, y, lightened, darkened);
	m_rollingXInProgress = false;
	plot.showRequiredGraphics(true);
	gDLL->getEngineIFace()->MarkBridgesDirty();
	logTerrainFootprint("black-reveal", plot, m_iXOffset, m_iYOffset, 0, 0, m_rollingTerrainPending,
		0, 0, 0, timer.ElapsedMilliseconds(), 0, lightened, darkened, 0, 1);
	return true;
}

void CvViewport::restoreAdjacentRollingUnrevealedTerrain(const CvPlot& plot)
{
	if (!skipRollingUnrevealedTerrain() || m_rollingXInProgress || !usesRollingViewport()) return;
	foreach_(CvPlot* adjacent, plot.adjacent()) restoreRollingUnrevealedTerrain(*adjacent);
}

bool CvViewport::usesRollingNeutralTerrain() const
{
	struct CachedValue { static bool read()
		{
		char option[2] = { 0 };
		return GetEnvironmentVariableA("C2C_ROLLING_TERRAIN_NEUTRAL", option, sizeof(option)) == 1 && option[0] == '1';

		} };
		static const bool enabled = CachedValue::read();
	return enabled && rollingTerrainFootprint();
}

bool CvViewport::usesRollingTerrainTreeCleanup() const
{
	struct CachedValue { static bool read()
		{
		char option[2] = { 0 };
		return GetEnvironmentVariableA("C2C_ROLLING_TERRAIN_TREE_CLEANUP", option, sizeof(option)) != 1 || option[0] != '0';

		} };
		static const bool enabled = CachedValue::read();
	return enabled && rollingTerrainFootprint();
}

void CvViewport::finishRollingTerrain(CvPlot& plot, int x, int y, int& lightened, int& darkened)
{
	CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
	unsigned char& pending = m_rollingPlotWork[plotNum(x, y)];
	const bool neutralTerrain = usesRollingNeutralTerrain();
	// Expose the real visual terrain before the EXE reads it; FOW remains black until it is ready.
	if (neutralTerrain) pending &= ~ROLLING_TERRAIN;
	engine->RebuildPlot(x, y, neutralTerrain, true);
	engine->RebuildRiverPlotTile(x, y, true, false);
	pending &= ~ROLLING_TERRAIN;
	engine->RebuildTileArt(x, y);
	--m_rollingTerrainPending;
	const TeamTypes team = GC.getGame().getActiveTeam();
	if (team != NO_TEAM && plot.isRevealed(team, false))
	{
		if (plot.isActiveVisible(false) || gDLL->getInterfaceIFace()->isBareMapMode())
		{
			engine->LightenVisibility(plot.getFOWIndex());
			++lightened;
		}
		else
		{
			engine->DarkenVisibility(plot.getFOWIndex());
			++darkened;
		}
	}
}

void CvViewport::refreshRollingTerrain(const CvPlot& camera, const CvPlotPaging::TerrainView& view, bool visibleOnly)
{
	if (m_rollingTerrainPending == 0) return;
	win32::Stopwatch timer;
	timer.Start();
	int visible = 0;
	int ahead = 0;
	int lightened = 0;
	int darkened = 0;
	const int lastPass = visibleOnly ? CvPlotPaging::TERRAIN_SCREEN : CvPlotPaging::TERRAIN_AHEAD;
	for (int pass = CvPlotPaging::TERRAIN_SCREEN; pass >= lastPass; --pass)
	{
		for (int index = 0; index < numPlots(); ++index)
		{
			if (!(m_rollingPlotWork[index] & ROLLING_TERRAIN)) continue;
			CvPlot& resident = *plotByIndex(index);
			if (view.priority(*m_pMap, resident.getX(), resident.getY()) != pass) continue;
			if (pass == CvPlotPaging::TERRAIN_AHEAD && (ahead >= 4 || timer.ElapsedMilliseconds() >= 12.0)) break;
			m_rollingXInProgress = true;
			finishRollingTerrain(resident, index % m_iXSize, index / m_iXSize, lightened, darkened);
			m_rollingXInProgress = false;
			resident.updateVisibility();
			resident.showRequiredGraphics(true);
			if (pass == CvPlotPaging::TERRAIN_SCREEN) ++visible;
			else ++ahead;
		}
	}
	if (visible || ahead)
	{
		gDLL->getEngineIFace()->MarkBridgesDirty();
		gDLL->getInterfaceIFace()->setDirty(HighlightPlot_DIRTY_BIT, true);
	}
	logTerrainFootprint("refresh", camera, m_iXOffset, m_iYOffset, view.screenSamples, 0, m_rollingTerrainPending,
		visible, visible, ahead, timer.ElapsedMilliseconds(), 0, lightened, darkened);
}

bool CvViewport::restoreRollingBlackPlotArt(CvPlot& plot, bool adjacentCoastRebuilt)
{
	if (!deferRollingBlackArt() || m_rollingXInProgress || !usesRollingViewport() || !isInViewport(plot.getX(), plot.getY()))
	{
		return false;
	}
	const int x = getViewportXFromMapX(plot.getX());
	const int y = getViewportYFromMapY(plot.getY());
	unsigned char& pending = m_rollingPlotWork[plotNum(x, y)];
	const TeamTypes team = GC.getGame().getActiveTeam();
	if (!(pending & ROLLING_BLACK_ART) || team == NO_TEAM)
	{
		return false;
	}
	const bool revealed = plot.isRevealed(team, true);
	if (!revealed && !plot.isAdjacentRevealed(team, true))
	{
		return false;
	}
	pending &= ~ROLLING_BLACK_ART;
	CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
	const bool rebuildCoast = !revealed && plot.isWater() && !adjacentCoastRebuilt;
	if (revealed || rebuildCoast) engine->RebuildPlot(x, y, true, true);
	engine->RebuildRiverPlotTile(x, y, true, false);
	engine->RebuildTileArt(x, y);
	if (rebuildCoast) plot.setLayoutDirty(true);
	if (FILE* trace = openRollingBlackPlotArtTrace())
	{
		logRollingBlackPlotArt(trace, "restore", plot, x, y, revealed);
		fclose(trace);
	}
	return revealed;
}

void CvViewport::restoreAdjacentRollingBlackPlotArt(const CvPlot& revealedPlot, bool adjacentCoastRebuilt)
{
	if (!deferRollingBlackArt() || m_rollingXInProgress || !usesRollingViewport()) return;
	foreach_(CvPlot* plot, revealedPlot.adjacent())
	{
		restoreRollingBlackPlotArt(*plot, adjacentCoastRebuilt);
	}
}

void CvViewport::updateRollingX(bool fromFrame)
{
	if (m_rollingXInProgress || CvMap::isSwitchInProgress() || !GC.getGame().isFinalInitialized() || !GC.viewportsEnabled()
		|| !GC.IsGraphicsInitialized() || m_mode != VIEWPORT_MODE_INITIALIZED
		|| m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW || !usesRollingViewport() || !Win32::isRenderWindowReady())
	{
		return;
	}

	// Finish visible seams before admission; background work remains queued by slot.
	if (m_rollingSeamCount)
	{
		const DWORD now = GetTickCount();
		if (!fromFrame && now - m_lastRollingFrame < 400) return;
		m_lastRollingFrame = now;
		CvPlotPaging::TerrainView terrainView;
		if (const CvPlot* camera = gDLL->getInterfaceIFace()->getLookAtPlot())
		{
			terrainView = CvPlotPaging::measureTerrainView(*m_pMap, *this, *camera,
				m_rollingTerrainLeadX, m_rollingTerrainLeadY, rollingTerrainAheadTiles(), rollingTerrainAheadTiles(true));
		}
		finishRollingSeam(terrainView);
	}
	if (hasPendingAction()) return;
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	if (player == NO_PLAYER || !GET_PLAYER(player).isHumanPlayer() || !GET_PLAYER(player).isTurnActive()
		|| GET_PLAYER(player).isEndTurn() || gDLL->GetAutorun() || game.getAIAutoPlay(player) > 0
		|| gDLL->GetWorldBuilderMode() || gDLL->getEngineIFace()->isGlobeviewUp() || ui->isCityScreenUp()
		|| gDLL->getEngineIFace()->isCameraLocked() || ui->isDiploOrPopupWaiting()
		|| (!fromFrame && (ui->isFocused() || ui->isFocusedWidget()))
		|| ui->getInterfaceMode() != INTERFACEMODE_SELECTION)
	{
		return;
	}
	const CvPlot* const camera = ui->getLookAtPlot();
	if (!camera || !isInViewport(camera->getX(), camera->getY())) return;
	if (!fromFrame) logRollingPick(m_iXOffset, *camera);

	const DWORD now = GetTickCount();
	if (fromFrame) m_lastRollingFrame = now;
	else if (now - m_lastRollingFrame < 400) return;
	const int distance = m_pMap->isWrapX()
		? RollingViewport::wrap(camera->getX() - m_iXOffset, m_pMap->getGridWidth()) : camera->getX() - m_iXOffset;
	const int delta = RollingViewport::shiftForAxis(camera->getX(), m_iXOffset, m_pMap->getGridWidth(), m_iXSize,
		RollingViewport::HorizontalStep, std::min<int>(RollingViewport::HorizontalMargin, (m_iXSize - RollingViewport::HorizontalStep) / 2), m_pMap->isWrapX());
	const int deltaY = RollingViewport::shiftForAxis(camera->getY(), m_iYOffset, m_pMap->getGridHeight(), m_iYSize,
		RollingViewport::VerticalStep, std::min<int>(RollingViewport::VerticalMargin, (m_iYSize - RollingViewport::VerticalStep) / 2), m_pMap->isWrapY());

	CvPlotPaging::TerrainView terrainView;
	const bool shiftPending = m_rollingColumns || delta || deltaY;
	const bool visibleFirst = prioritizeRollingVisibleTerrain();
	const bool measureTerrain = rollingTerrainFootprint() && (m_rollingTerrainPending || shiftPending);
	if (rollingTerrainFootprint())
	{
		const int x = camera->getX();
		const int y = camera->getY();
		if (m_rollingTerrainCameraX >= 0 && (x != m_rollingTerrainCameraX || y != m_rollingTerrainCameraY))
		{
			const int width = m_pMap->getGridWidth();
			const int dx = m_pMap->isWrapX() ? RollingViewport::wrap(x - m_rollingTerrainCameraX + width / 2, width) - width / 2 : x - m_rollingTerrainCameraX;
			const int height = m_pMap->getGridHeight();
			const int dy = m_pMap->isWrapY() ? RollingViewport::wrap(y - m_rollingTerrainCameraY + height / 2, height) - height / 2 : y - m_rollingTerrainCameraY;
			const bool jump = abs(dx) > RollingViewport::Step || abs(dy) > RollingViewport::Step;
			m_rollingTerrainLeadX = jump ? 0 : dx;
			m_rollingTerrainLeadY = jump ? 0 : dy;
		}
		m_rollingTerrainCameraX = x;
		m_rollingTerrainCameraY = y;
	}
	if (measureTerrain)
	{
		win32::Stopwatch projection;
		projection.Start();
		terrainView = CvPlotPaging::measureTerrainView(*m_pMap, *this, *camera,
			m_rollingTerrainLeadX, m_rollingTerrainLeadY, rollingTerrainAheadTiles(), rollingTerrainAheadTiles(true));
		logTerrainFootprint("projection", *camera, m_iXOffset, m_iYOffset, terrainView.screenSamples,
			0, m_rollingTerrainPending, 0, 0, 0, projection.ElapsedMilliseconds());
		// Keep the visible surface ready before moving the ring. Spend the look-ahead
		// budget on updates that do not already have a strip to rebuild.
		refreshRollingTerrain(*camera, terrainView, visibleFirst && shiftPending);
	}
	const int activeDelta = m_rollingVertical ? deltaY : delta;
	if (m_rollingColumns * activeDelta < 0)
	{
		const int origin = m_rollingVertical ? m_iYOffset : m_iXOffset;
		logRollingBatch(m_rollingShiftId, "cancel", origin, origin, *camera,
			abs(m_rollingColumns), 0, 0, now - m_rollingStart, m_rollingVertical);
		m_rollingColumns = 0;
	}
	if (m_rollingColumns == 0)
	{
		if (delta == 0 && deltaY == 0) return;
		m_rollingVertical = deltaY != 0 && delta == 0;
		if (visibleFirst && delta && deltaY && terrainView.valid)
		{
			const int xClearance = RollingViewport::screenClearance(delta, distance, terrainView.screen.left, terrainView.screen.right, m_iXSize);
			const int yClearance = RollingViewport::screenClearance(deltaY, camera->getY() - m_iYOffset,
				terrainView.screen.bottom, terrainView.screen.top, m_iYSize);
			// The camera is nearer to showing the edge with less clearance.
			m_rollingVertical = yClearance < xClearance;
		}
		m_rollingColumns = m_rollingVertical ? deltaY : delta;
		m_rollingStartX = m_rollingVertical ? m_iYOffset : m_iXOffset;
		m_rollingStart = now;
		m_rollingRebuilds = 0;
		++m_rollingShiftId;
	}

	const bool vertical = m_rollingVertical;
	const int previous = vertical ? m_iYOffset : m_iXOffset;
	const int batch = RollingViewport::nextBatch(m_rollingColumns, rollingColumnsPerUpdate());
	win32::Stopwatch timer;
	timer.Start();
	m_rollingXInProgress = true;
	int deferredSeams = 0;
	const bool shifted = rollAxis(vertical, batch, true, *camera, measureTerrain ? &terrainView : NULL, &deferredSeams);
	m_rollingXInProgress = false;
	if (!shifted) return;
	queueUnpagedRollingGraphics(*this, vertical, batch);
	m_rollingColumns -= batch;
	const DWORD finished = GetTickCount();
	const int rebuilt = (abs(batch) + 2 + (usesRollingNeutralTerrain() ? abs(batch) : 0))
		* (vertical ? m_iXSize : m_iYSize) - deferredSeams;
	const int next = vertical ? m_iYOffset : m_iXOffset;
	m_rollingRebuilds += rebuilt;
	logRollingBatch(m_rollingShiftId, m_rollingColumns ? "batch" : "ready", previous, next, *camera,
		abs(m_rollingColumns), rebuilt, timer.ElapsedMilliseconds(), finished - m_rollingStart, vertical);
	if (!m_rollingColumns)
	{
		logRollingShift(vertical ? "rolling-y" : "rolling", m_rollingStartX, next, *camera, numPlots() - (vertical ? abs(next - m_rollingStartX) * m_iXSize : RollingViewport::HorizontalStep * m_iYSize),
			m_rollingRebuilds, finished - m_rollingStart);
	}
	if (measureTerrain && usesRollingNeutralTerrain()) refreshRollingTerrain(*camera, terrainView, true);
}

void CvViewport::queueRollingSeam(int index)
{
	short* const end = (&m_rollingSeamSlots[0]) + m_rollingSeamCount;
	if (std::find((&m_rollingSeamSlots[0]), end, index) == end)
	{
		FAssert(m_rollingSeamCount < static_cast<int>(m_rollingSeamSlots.size()));
		m_rollingSeamSlots[m_rollingSeamCount++] = static_cast<short>(index);
	}
}

void CvViewport::cancelRollingSeam(int index)
{
	short* const end = (&m_rollingSeamSlots[0]) + m_rollingSeamCount;
	m_rollingSeamCount = static_cast<int>(std::remove((&m_rollingSeamSlots[0]), end, index) - (&m_rollingSeamSlots[0]));
}

void CvViewport::finishRollingSeam(const CvPlotPaging::TerrainView& terrainView)
{
	if (!m_rollingSeamCount || m_rollingXInProgress) return;

	win32::Stopwatch timer;
	timer.Start();
	CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
	m_rollingXInProgress = true;
	for (int i = 0; i < m_rollingSeamCount; ++i)
	{
		const int index = m_rollingSeamSlots[i];
		const CvPlot& resident = *plotByIndex(index);
		// An incomplete projection treats all slots as visible. A fast camera move
		// can also bring a previously offscreen slot into view before its turn.
		if (terrainView.priority(*m_pMap, resident.getX(), resident.getY()) == CvPlotPaging::TERRAIN_SCREEN)
		{
			engine->RebuildPlot(index % m_iXSize, index / m_iXSize, true,
				!(m_rollingPlotWork[index] & ROLLING_TERRAIN) && !m_rollingUnrevealedTerrain[index]);
			m_rollingSeamSlots[i] = -1;
		}
	}
	int offscreenRebuilt = 0;
	for (int pass = CvPlotPaging::TERRAIN_AHEAD; pass >= CvPlotPaging::TERRAIN_BACKGROUND; --pass)
	{
		for (int i = 0; i < m_rollingSeamCount && offscreenRebuilt < 12 && timer.ElapsedMilliseconds() < 8.0; ++i)
		{
			const int index = m_rollingSeamSlots[i];
			if (index < 0) continue;
			const CvPlot& resident = *plotByIndex(index);
			if (terrainView.priority(*m_pMap, resident.getX(), resident.getY()) != pass) continue;
			engine->RebuildPlot(index % m_iXSize, index / m_iXSize, true,
				!(m_rollingPlotWork[index] & ROLLING_TERRAIN) && !m_rollingUnrevealedTerrain[index]);
			m_rollingSeamSlots[i] = -1;
			++offscreenRebuilt;
		}
	}
	int remaining = 0;
	for (int i = 0; i < m_rollingSeamCount; ++i)
		if (m_rollingSeamSlots[i] >= 0) m_rollingSeamSlots[remaining++] = m_rollingSeamSlots[i];
	m_rollingSeamCount = remaining;
	m_rollingXInProgress = false;
}

bool CvViewport::rollAxis(bool vertical, int delta, bool deferModels, const CvPlot& camera,
	const CvPlotPaging::TerrainView* terrainView, int* deferredSeams)
{
	if (deferredSeams) *deferredSeams = 0;
	int& origin = vertical ? m_iYOffset : m_iXOffset;
	RollingViewport& ring = vertical ? m_rollingY : m_rollingX;
	const int previous = origin;
	const int axisSize = vertical ? m_iYSize : m_iXSize;
	const int crossSize = vertical ? m_iXSize : m_iYSize;
	const int worldSize = vertical ? m_pMap->getGridHeight() : m_pMap->getGridWidth();
	const bool wraps = vertical ? m_pMap->isWrapY() : m_pMap->isWrapX();
	const int width = abs(delta);
	const int first = delta > 0 ? 0 : axisSize - width;
	const int end = first + width;
	CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();

	// The renderer can enumerate the whole viewport while rebuilding a slot.
	// Prepare incoming city handles while the outgoing viewport is still valid.
	const int incomingStart = previous + (delta > 0 ? axisSize : -width);
	int incomingCities = 0;
	std::vector<CvCity*> newCityEntities(width * crossSize, static_cast<CvCity*>(NULL));
	int newCityEntityCount = 0;
	for (int column = 0; column < width; ++column)
	{
		const int axis = wraps ? RollingViewport::wrap(incomingStart + column, worldSize) : incomingStart + column;
		for (int cross = 0; cross < crossSize; ++cross)
		{
			const int x = vertical ? getMapXFromViewportX(cross) : axis;
			const int y = vertical ? axis : getMapYFromViewportY(cross);
			if (CvCity* city = m_pMap->plot(x, y)->getPlotCity())
			{
				++incomingCities;
				if (!city->getEntity())
				{
					if (!city->ensureGraphicsEntity())
					{
						for (int i = 0; i < newCityEntityCount; ++i) newCityEntities[i]->destroyEntity();
						return false;
					}
					newCityEntities[newCityEntityCount++] = city;
				}
			}
		}
	}

	const CvUnit* const selectedUnit = ui->getHeadSelectedUnit();
	const CvCity* const selectedCity = ui->getHeadSelectedCity();
	const TeamTypes team = GC.getGame().getActiveTeam();
	const bool deferBlackArt = deferModels && team != NO_TEAM && deferRollingBlackArt()
		&& !GC.getGame().isModderGameOption(MODDERGAMEOPTION_FOGWAR_DECAY);
	const int selected = selectedUnit ? (vertical ? selectedUnit->getY() : selectedUnit->getX())
		: (selectedCity ? (vertical ? selectedCity->getY() : selectedCity->getX()) : -1);
	const int selectedDistance = selected < 0 ? -1 : (wraps ? RollingViewport::wrap(selected - previous, worldSize) : selected - previous);
	if (selectedDistance >= first && selectedDistance < end)
	{
		captureBrowsingSelection();
		ui->clearSelectionList();
		ui->clearSelectedCities();
		m_minimapBrowsing = true;
	}

	char tracePath[MAX_PATH] = { 0 };
	const DWORD traceLength = GetEnvironmentVariableA("C2C_ROLLING_VIEWPORT_RESIDENCY_TRACE", tracePath, sizeof(tracePath));
	const bool trace = traceLength > 0 && traceLength < sizeof(tracePath);
	StripResidency residency;
	int departingSamples = 0;
	if (trace)
	{
		sampleStripOnScreen(*engine, vertical, previous, first, width, worldSize, wraps, departingSamples, residency.departing);
	}
	const size_t privateBefore = trace ? rollingPrivateBytes() : 0;
	FILE* const blackArtTrace = deferBlackArt ? openRollingBlackPlotArtTrace() : NULL;
	std::vector<unsigned char> cleanBlackSlots(numPlots(), 0);
	std::vector<unsigned char> outsideScreen(numPlots(), 0);
	std::vector<unsigned char> outgoingTreeSlots(numPlots(), 0);
	int newlyDeferred = 0;
	int newlyBlack = 0;
	int treeCleanup = 0;
	const bool neutralTerrain = terrainView && usesRollingNeutralTerrain();
	const bool skipUnrevealed = terrainView && skipRollingUnrevealedTerrain() && team != NO_TEAM;
	const bool cleanTrees = terrainView && usesRollingTerrainTreeCleanup() && team != NO_TEAM;
	const bool splitSeam = terrainView && terrainView->valid && splitRollingSeamGeometry();
	std::vector<CvCity*> departingCities(width * crossSize, static_cast<CvCity*>(NULL));
	int departingCityCount = 0;

	for (int cross = 0; cross < crossSize; ++cross)
	{
		for (int column = first; column < end; ++column)
		{
			const int slot = ring.slot(column);
			const int x = vertical ? cross : slot;
			const int y = vertical ? slot : cross;
			CvPlot& departing = *plot(x, y);
			const int index = plotNum(x, y);
			cancelRollingSeam(index);
			if (cleanTrees) outgoingTreeSlots[index] = exportsTreeTileArt(departing);
			if (terrainView)
			{
				outsideScreen[index] = terrainView->priority(*m_pMap, departing.getX(), departing.getY()) != CvPlotPaging::TERRAIN_SCREEN;
			}
			if (deferBlackArt)
			{
				// A recycled slot must not retain native art from its old occupant.
				cleanBlackSlots[index] = !departing.isRevealed(team, true) && departing.getFeatureType() == NO_FEATURE
					&& !departing.isRiverMask() && !departing.isAdjacentRevealed(team, true);
			}
			if (blackArtTrace && (m_rollingPlotWork[index] & ROLLING_BLACK_ART))
			{
				logRollingBlackPlotArt(blackArtTrace, "discard", departing, x, y, departing.isRevealed(team, true));
			}
			if (m_rollingPlotWork[index] & ROLLING_TERRAIN) --m_rollingTerrainPending;
			if (m_rollingPlotWork[index] & (ECvPlotGraphics::UNIT | ECvPlotGraphics::CITY))
			{
				const std::vector<CvPlot*>::iterator candidate = std::find(m_rollingModelCandidates.begin(), m_rollingModelCandidates.end(), &departing);
				if (candidate != m_rollingModelCandidates.end()) m_rollingModelCandidates.erase(candidate);
			}
			m_rollingPlotWork[index] = 0;
			m_rollingUnrevealedTerrain[index] = false;
			m_rollingWorldVoid[index] = false;
			const bool wasPaged = trace && departing.isGraphicPagingEnabled();
			departing.destroyGraphics(false);
			if (wasPaged)
			{
				++residency.paged;
				if (!departing.isGraphicPagingEnabled()) ++residency.released;
			}
			departing.setRequireGraphicsVisible(ECvPlotGraphics::ALL, false, false);
			if (CvCity* city = departing.getPlotCity())
			{
				if (city->getEntity())
				{
					city->setVisible(false);
					city->removeEntity();
					departingCities[departingCityCount++] = city;
				}
			}
			foreach_(CvUnit* unit, departing.units())
			{
				if (retireRollingUnit(*unit))
				{
					++residency.units;
				}
			}
			engine->BlackenVisibility(departing.getFOWIndex());
		}
	}
	// Keep the overlapping plots in the same engine slots, including the camera target.
	const int firstSlot = ring.slot(first);
	origin = wraps ? RollingViewport::wrap(previous + delta, worldSize) : previous + delta;
	ring.shift(delta);
	invalidatePathPreview();

	for (int i = 0; i < departingCityCount; ++i)
	{
		departingCities[i]->destroyEntity();
	}
	const size_t privateAfterRelease = trace ? rollingPrivateBytes() : 0;

	// Rebuild the changed columns and one neighbouring column at each end for terrain blending.
	for (int column = -1; column <= width; ++column)
	{
		// After the near seam, build the newly admitted columns in camera travel order.
		const int relative = delta > 0 ? column : width - 1 - column;
		const int slot = RollingViewport::wrap(firstSlot + relative, axisSize);
		for (int cross = 0; cross < crossSize; ++cross)
		{
			const int x = vertical ? cross : slot;
			const int y = vertical ? slot : cross;
			CvPlot& incoming = *plot(x, y);
			const int index = plotNum(x, y);
			const bool newOccupant = relative >= 0 && relative < width;
			FAssert(!newOccupant || !incoming.getPlotCity() || incoming.getPlotCity()->getEntity());
			if (splitSeam && column == width
				&& terrainView->priority(*m_pMap, incoming.getX(), incoming.getY()) == CvPlotPaging::TERRAIN_BACKGROUND)
			{
				// This trailing seam retained its world plot and native slot.
				queueRollingSeam(index);
				if (deferredSeams) ++*deferredSeams;
				continue;
			}
			cancelRollingSeam(index);
			const bool deepBlack = newOccupant && skipUnrevealed && !incoming.isRevealed(team, true)
				&& !incoming.isAdjacentRevealed(team, true);
			const bool deferTerrain = newOccupant && terrainView && !deepBlack && (neutralTerrain || (outsideScreen[index]
				&& terrainView->priority(*m_pMap, incoming.getX(), incoming.getY()) == CvPlotPaging::TERRAIN_BACKGROUND));
			if (deepBlack)
			{
				m_rollingUnrevealedTerrain[index] = true;
				++newlyBlack;
			}
			if (deferTerrain)
			{
				if (neutralTerrain) engine->RebuildPlot(x, y, true, false);
				m_rollingPlotWork[index] = ROLLING_TERRAIN;
				++m_rollingTerrainPending;
				++newlyDeferred;
			}
			if (neutralTerrain && deferTerrain) engine->RebuildPlot(x, y, false, true);
			else engine->RebuildPlot(x, y, true, (m_rollingPlotWork[index] & ROLLING_TERRAIN) == 0
				&& !m_rollingUnrevealedTerrain[index]);
			if (newOccupant)
			{
				// Native tree art belongs to this local slot. Invalidate it after remapping, before fog can show the new plot.
				if (cleanTrees && outgoingTreeSlots[index] && (deferTerrain || deepBlack))
				{
					engine->RebuildTileArt(x, y);
					++treeCleanup;
				}
				if (!deferTerrain && !deepBlack && deferBlackArt && cleanBlackSlots[index] && !incoming.isRevealed(team, true)
					&& !incoming.isAdjacentRevealed(team, true))
				{
					m_rollingPlotWork[index] = ROLLING_BLACK_ART;
					if (blackArtTrace) logRollingBlackPlotArt(blackArtTrace, "defer", incoming, x, y, false);
					++residency.deferredBlackArt;
				}
				else if (!deferTerrain && !deepBlack)
				{
					engine->RebuildRiverPlotTile(x, y, true, false);
					engine->RebuildTileArt(x, y);
				}
				// Update the new occupants of these render slots without changing gameplay fog or RNG.
				if (!deferTerrain && incoming.isRevealed(team, false))
				{
					if (incoming.isActiveVisible(false) || ui->isBareMapMode())
					{
						engine->LightenVisibility(incoming.getFOWIndex());
					}
					else
					{
						engine->DarkenVisibility(incoming.getFOWIndex());
					}
				}
				incoming.updateMinimapColor();
				if (deferModels)
				{
					CvCity* const city = incoming.getPlotCity();
					const bool hasUnits = incoming.getNumUnits() != 0;
					m_rollingPlotWork[index] |= (city ? ECvPlotGraphics::CITY : 0)
						| (hasUnits ? ECvPlotGraphics::UNIT : 0);
					if (!deepBlack && team != NO_TEAM && incoming.isRevealed(team, true)
						&& ((city && city->isRevealed(team, false)) || (hasUnits && incoming.isActiveVisible(false))))
					{
						m_rollingModelCandidates.push_back(&incoming);
					}
				}
				else
				{
					if (CvCity* city = incoming.getPlotCity()) city->setupGraphical();
					foreach_(CvUnit* unit, incoming.units())
					{
						unit->setupGraphical();
					}
				}
			}
		}
	}
	if (blackArtTrace) fclose(blackArtTrace);
	if (terrainView)
	{
		logTerrainFootprint("admit", camera, m_iXOffset, m_iYOffset, terrainView->screenSamples,
			newlyDeferred, m_rollingTerrainPending, 0, 0, 0, 0.0, neutralTerrain ? newlyDeferred : 0, 0, 0, newlyBlack,
			0, treeCleanup);
	}
	engine->MarkBridgesDirty();
	engine->SetDirty(MinimapTexture_DIRTY_BIT, true);
	m_globeTexturePending = true;
	engine->SetDirty(CultureBorders_DIRTY_BIT, true);
	ui->setDirty(ColoredPlots_DIRTY_BIT, true);
	ui->setDirty(HighlightPlot_DIRTY_BIT, true);
	ui->setDirty(BlockadedPlots_DIRTY_BIT, true);
	if (trace)
	{
		const size_t privateAfterTerrain = rollingPrivateBytes();
		const int incomingFirst = delta > 0 ? axisSize - width : 0;
		sampleStripOnScreen(*engine, vertical, origin, incomingFirst, width, worldSize, wraps, residency.samples, residency.incoming);
		if (FILE* file = fopen(tracePath, "at"))
		{
			fseek(file, 0, SEEK_END);
			if (ftell(file) == 0)
			{
				fputs("axis\told_origin\tnew_origin\tcamera_x\tcamera_y\tincoming_plots\tdeparting_plots\tvalid_screen_samples\tincoming_screen_samples\tdeparting_screen_samples\tdeparting_paged_plots\tpaged_plots_released\tdeparting_city_models\tdeparting_unit_models\torigin_x\torigin_y\tutc_seconds\tprivate_before\tprivate_after_release\tprivate_after_terrain\tdeferred_black_plot_art\tincoming_cities\tprepared_city_entities\n", file);
			}
			FILETIME timestamp;
			GetSystemTimeAsFileTime(&timestamp);
			ULARGE_INTEGER ticks;
			ticks.LowPart = timestamp.dwLowDateTime;
			ticks.HighPart = timestamp.dwHighDateTime;
			const double utc = (ticks.QuadPart - 116444736000000000ULL) / 10000000.0;
			fprintf(file, "%c\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%.3f\t%Iu\t%Iu\t%Iu\t%d\t%d\t%d\n", vertical ? 'Y' : 'X', previous, origin,
				camera.getX(), camera.getY(), width * crossSize, width * crossSize, std::min(departingSamples, residency.samples),
				residency.incoming, residency.departing, residency.paged, residency.released, departingCityCount, residency.units,
				m_iXOffset, m_iYOffset, utc, privateBefore, privateAfterRelease, privateAfterTerrain, residency.deferredBlackArt,
				incomingCities, newCityEntityCount);
			fclose(file);
		}
	}
	// Re-enumerate indicators after slots change world ownership.
	ui->setDirty(GlobeLayer_DIRTY_BIT, true);
	return true;
}

void CvViewport::getMapOffset(int& iX, int& iY) const
{
	iX = m_iXOffset;
	iY = m_iYOffset;
}

void CvViewport::setOffsetToShow(int iX, int iY)	//	Make this the centre or near as appropiate
{
	int iNewX = iX - m_iXSize/2;
	int iNewY = iY - m_iYSize/2;

	if ( !m_pMap->isWrapX() )
	{
		iNewX = range(iNewX, 0, m_pMap->getGridWidth() - m_iXSize);
	}

	if ( !m_pMap->isWrapY() )
	{
		iNewY = range(iNewY, 0, m_pMap->getGridHeight() - m_iYSize);
	}

	setMapOffset(iNewX, iNewY);
}

void CvViewport::resizeForMap()
{
	// Full and rolling viewport changes can leave valid handles without models.
	static const bool returnInstalled = rollingIndicatorGuardReady() && installRollingIndicatorReturn();
	(void)returnInstalled;
	static const bool pathInstalled = OffscreenInterfacePath::install();
	(void)pathInstalled;
	if (m_pMap->getGridWidth() > 0 && !GC.bugInitCalled())
	{
		//	Force-load the main interface BUG module so we can get at the viewport BUG settings
		Cy::call("CvAppInterface", "initBUG");
	}

	configureStartupOptions();
	const int previousWidth = m_iXSize, previousHeight = m_iYSize;
	m_iXSize = GC.getENABLE_VIEWPORTS() ? GC.getVIEWPORT_SIZE_X() : m_pMap->getGridWidth();
	m_iYSize = GC.getENABLE_VIEWPORTS() ? GC.getVIEWPORT_SIZE_Y() : m_pMap->getGridHeight();

	//	For now we don't allow maps smaller than the viewport size
	if (m_iXSize > m_pMap->getGridWidth())
	{
		m_iXSize = m_pMap->getGridWidth();
	}

	if (m_iYSize > m_pMap->getGridHeight())
	{
		m_iYSize = m_pMap->getGridHeight();
	}
    if (m_iXSize != previousWidth || m_iYSize != previousHeight)
    {
        m_rollingX.resize(m_iXSize);
        m_rollingY.resize(m_iYSize);
        clearRollingWork();
    }

}

void CvViewport::bringIntoView(int iX, int iY, const CvUnit* pSelectionUnit, bool bForceCenter, bool bDisplayCityScreen, bool bSelectCity, bool bAddSelectedCity)
{
	CvPlot* destination = m_pMap->plot(iX, iY);
	if (!destination)
	{
		return;
	}
	m_autoplayCameraPlayer = NO_PLAYER;
	m_boundaryRebase = false;
	m_rebasePreload = false;
	m_minimapNavigation = false;
	stopMinimapBrowsing();
	m_minimapSelectedCity.reset();
	m_pLookatPlot = destination;
	//OutputDebugString(CvString::format("bringIntoView: x=%d, y=%d\n", iX, iY).c_str());

	if (pSelectionUnit != NULL && !pSelectionUnit->isDead())
	{
		m_preservedHeadSelectedUnitId = pSelectionUnit->getIDInfo();
	}

	m_bDisplayCityScreen = bDisplayCityScreen;
	m_bSelectCity = bSelectCity;
	m_bAddSelectedCity = bAddSelectedCity;
	// Resident selections only move the camera. The dynamic rings retain their
	// scene slots; forcing a centered view must not rebuild them as static pages.
	// A locked city view still needs its surrounding work area resident.
	const bool cityAreaMissing = (bDisplayCityScreen || bSelectCity)
		&& !isInViewport(iX, iY, GC.getVIEWPORT_FOCUS_BORDER());
	if (m_mode != VIEWPORT_MODE_INITIALIZED || pendingLoadedViewport == this
		|| m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW || !isInViewport(iX, iY) || cityAreaMissing)
	{
		gDLL->getInterfaceIFace()->clearSelectionList();
		gDLL->getInterfaceIFace()->clearSelectedCities();
		m_inhibitSelection = true;

		setActionState(VIEWPORT_ACTION_STATE_BRING_INTO_VIEW);
	}
	else
	{
		setActionState(VIEWPORT_ACTION_STATE_SET_LOOKAT);
	}
}

void CvViewport::bringIntoViewForEvent(int x, int y, const CvUnit* selectionUnit, bool forceCenter)
{
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	if (player != NO_PLAYER && game.isFinalInitialized() && !game.isGameMultiPlayer()
		&& GC.minimizeAITurnSlices() && GC.viewportsEnabled() && GC.IsGraphicsInitialized()
		&& m_mode == VIEWPORT_MODE_INITIALIZED && m_transformType == VIEWPORT_TRANSFORM_TYPE_WINDOW
		&& (game.getAIAutoPlay(player) > 0 || gDLL->GetAutorun()) && m_pMap->isPlot(x, y))
	{
		m_autoplayCameraPlayer = player;
		m_autoplayCameraX = x;
		m_autoplayCameraY = y;
		m_autoplayCameraUnit = selectionUnit ? selectionUnit->getIDInfo() : IDInfo();
		m_autoplayCameraForceCenter = forceCenter;
		logAutoplayCamera("queued", x, y);
		return;
	}
	bringIntoView(x, y, selectionUnit, forceCenter);
}

bool CvViewport::restoreAutoplayCamera()
{
	if (m_autoplayCameraPlayer == NO_PLAYER) return false;
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	if (player != m_autoplayCameraPlayer || !GET_PLAYER(player).isAlive())
	{
		m_autoplayCameraPlayer = NO_PLAYER;
		return false;
	}
	const CvPlayer& active = GET_PLAYER(player);
	if (game.getAIAutoPlay(player) > 0 || gDLL->GetAutorun() || !active.isHumanPlayer()
		|| !active.isTurnActive() || active.isEndTurn() || gDLL->GetWorldBuilderMode()
		|| gDLL->getEngineIFace()->isGlobeviewUp() || gDLL->getInterfaceIFace()->isCityScreenUp())
	{
		return false;
	}
	const CvUnit* selectionUnit = ::getUnit(m_autoplayCameraUnit);
	logAutoplayCamera("restored", m_autoplayCameraX, m_autoplayCameraY);
	bringIntoView(m_autoplayCameraX, m_autoplayCameraY, selectionUnit, m_autoplayCameraForceCenter);
	return true;
}

bool CvViewport::queueReturnToSelection(const CvUnit* unit)
{
	if (!unit || unit->isDead() || !unit->plot() || !GC.IsGraphicsInitialized() || !GC.viewportsEnabled()
		|| !GC.getGame().isFinalInitialized() || m_mode != VIEWPORT_MODE_INITIALIZED
		|| m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW || gDLL->GetWorldBuilderMode()
		|| gDLL->getEngineIFace()->isGlobeviewUp() || gDLL->getInterfaceIFace()->isCityScreenUp()
		|| m_pMap->plot(unit->getX(),unit->getY()) != unit->plot()) return false;
	// Capture world coordinates at the click. Native m_Target is a cached local
	// scene point and can belong to a render slot now occupied by another plot.
	// The existing navigation queue performs the rebase after the click returns.
	m_pendingMinimapX = unit->getX();
	m_pendingMinimapY = unit->getY();
	char path[MAX_PATH];
	const DWORD length = GetEnvironmentVariableA("C2C_UNIT_RETURN_TRACE",path,sizeof(path));
	if (length && length<sizeof(path))
		if (FILE* file=fopen(path,"at")) {fprintf(file,"queued\t%d\t%d\t%d\t%d\t%d\n",unit->getID(),m_pendingMinimapX,m_pendingMinimapY,m_iXOffset,m_iYOffset);fclose(file);}
	return true;
}

bool CvViewport::navigateFromMinimap(int x, int y)
{
	if (!GC.IsGraphicsInitialized() || !GC.viewportsEnabled() || m_mode != VIEWPORT_MODE_INITIALIZED
		|| m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW || !m_pMap->isPlot(x, y)
		|| gDLL->GetWorldBuilderMode() || gDLL->getEngineIFace()->isGlobeviewUp()
		|| gDLL->getInterfaceIFace()->isCityScreenUp())
	{
		return false;
	}
	m_autoplayCameraPlayer = NO_PLAYER;
	if (hasPendingAction())
	{
		m_pendingMinimapX = x;
		m_pendingMinimapY = y;
		return true;
	}
	m_pendingMinimapX = m_pendingMinimapY = -1;
	CvDLLInterfaceIFaceBase* ui = gDLL->getInterfaceIFace();
	const bool resident = isInViewport(x, y);
	const bool cameraFits = resident && (!usesRollingX()
		|| (RollingWorldEdge::cameraFits(m_rollingX.distance(getViewportXFromMapX(x)), m_iXSize,
			m_pMap->getGridWidth() > m_iXSize ? RollingWorldEdge::cameraGuard(m_iXSize, RollingViewport::HorizontalMargin, RollingViewport::HorizontalStep) : -1,
			RollingWorldEdge::side(m_pMap->isWrapX(), m_iXOffset, m_iXSize, m_pMap->getGridWidth()))
		&& (!usesRollingY() || RollingWorldEdge::cameraFits(m_rollingY.distance(getViewportYFromMapY(y)), m_iYSize,
			RollingWorldEdge::cameraGuard(m_iYSize, RollingViewport::VerticalMargin, RollingViewport::VerticalStep),
			RollingWorldEdge::side(m_pMap->isWrapY(), m_iYOffset, m_iYSize, m_pMap->getGridHeight())))));
	if (cameraFits)
	{
		// Reuse the scene only when its margins can contain the destination.
		// A jump into a trailing buffer edge must be centered on fresh residency.
		CvPlot& destination = *m_pMap->plot(x, y);
		// A minimap jump can cross terrain that a gradual camera move would have warmed.
		finishRollingSeam(CvPlotPaging::TerrainView());
		if (m_rollingTerrainPending)
		{
			refreshRollingTerrain(destination, CvPlotPaging::TerrainView());
		}
		const CvUnit* const selected = ui->getHeadSelectedUnit();
		m_minimapBrowsing = !ui->getHeadSelectedCity() && (!selected || !selected->plot() || !selected->plot()->isInViewport());
		ui->lookAt(destination.getPoint(), CAMERALOOKAT_NORMAL);
		return true;
	}
	browseToPlot(x, y);
	return true;
}

void CvViewport::clearBrowsingSelection()
{
	if (browsingSelection.viewport == this)
	{
		browsingSelection.viewport = NULL;
		browsingSelection.units.clear();
		browsingSelection.turn = -1;
	}
}

void CvViewport::captureBrowsingSelection()
{
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	const CvUnit* const head = ui->getHeadSelectedUnit();
	if (!head) return; // A previous transition may already have cleared the UI.
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	if (player == NO_PLAYER || head->getOwner() != player || head->isDead()
		|| !GET_PLAYER(player).isHumanPlayer() || !GET_PLAYER(player).isTurnActive()
		|| game.getAIAutoPlay(player) > 0 || !head->plot()
		|| m_pMap->plot(head->getX(), head->getY()) != head->plot())
	{
		clearBrowsingSelection();
		return;
	}
	browsingSelection.viewport = this;
	browsingSelection.turn = GC.getGame().getGameTurn();
	browsingSelection.units.clear();
	browsingSelection.units.push_back(head->getIDInfo());
	for (CLLNode<IDInfo>* node = ui->headSelectionListNode(); node; node = ui->nextSelectionListNode(node))
	{
		const CvUnit* unit = ::getUnit(node->m_data);
		if (unit && !unit->isDead() && unit->getOwner() == player
			&& std::find(browsingSelection.units.begin(), browsingSelection.units.end(), node->m_data) == browsingSelection.units.end())
		{
			browsingSelection.units.push_back(node->m_data);
		}
	}
}

void CvViewport::restoreBrowsingSelection()
{
	if (browsingSelection.viewport != this || browsingSelection.units.empty()
		|| m_rollingXInProgress || m_inhibitSelection || m_state != VIEWPORT_ACTION_STATE_NONE)
	{
		return;
	}
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	CvUnit* const head = ::getUnit(browsingSelection.units.front());
	if (GC.getCurrentViewport() != this || player == NO_PLAYER || !head || head->isDead()
		|| head->getOwner() != player || !GET_PLAYER(player).isHumanPlayer()
		|| !GET_PLAYER(player).isTurnActive() || game.getAIAutoPlay(player) > 0
		|| browsingSelection.turn != GC.getGame().getGameTurn() || ui->getHeadSelectedUnit() || ui->getHeadSelectedCity())
	{
		// Never revive a dead selection, another player's unit, or a selection
		// superseded by a deliberate unit/city click during the transition.
		clearBrowsingSelection();
		return;
	}
	const std::vector<IDInfo> units = browsingSelection.units;
	clearBrowsingSelection(); // Consume before callbacks into the native UI.
	if (!CvUnit::isRealEntity(head->getEntity())) head->reloadEntity(true, true);
	if (!CvUnit::isRealEntity(head->getEntity())) return;
	const bool inhibited = m_inhibitSelection;
	m_inhibitSelection = true;
	ui->selectionListPreChange();
	foreach_(const IDInfo& id, units)
	{
		CvUnit* unit = ::getUnit(id);
		if (!unit || unit->isDead() || unit->getOwner() != player) continue;
		if (!CvUnit::isRealEntity(unit->getEntity())) unit->reloadEntity(true, true);
		if (CvUnit::isRealEntity(unit->getEntity()))
		{
			// Restore the exact UI list, not its whole gameplay group. Calling
			// selectUnit would bring an offscreen source back into view.
			ui->insertIntoSelectionList(unit, false, false, false, false, true);
		}
	}
	ui->selectionListPostChange();
	foreach_(const IDInfo& id, units)
	{
		CvUnit* unit = ::getUnit(id);
		if (unit && CvUnit::isRealEntity(unit->getEntity()) && !isInViewport(unit->getX(), unit->getY()))
		{
			// Native selection can make its empty scene handle visible again.
			// Keep offscreen selection graphics out of recycled render slots.
			unit->setVisible(false);
		}
	}
	m_inhibitSelection = inhibited;
	m_minimapBrowsing = !isInViewport(head->getX(), head->getY());
	ui->makeSelectionListDirty();
	ui->setDirty(ColoredPlots_DIRTY_BIT, true);
	ui->setDirty(HighlightPlot_DIRTY_BIT, true);
}

void CvViewport::browseToPlot(int x, int y)
{
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	captureBrowsingSelection();
	const CvCity* selectedCity = ui->getHeadSelectedCity();
	const IDInfo selectedCityId = selectedCity ? selectedCity->getIDInfo() : IDInfo();
	m_preservedHeadSelectedUnitId.reset();
	bringIntoView(x, y, ui->getHeadSelectedUnit(), true);
	m_minimapSelectedCity = selectedCityId;
	m_minimapNavigation = true;
	m_minimapBrowsing = true;
}



void CvViewport::centerOnSelection()
{
	const CvUnit* pUnit = gDLL->getInterfaceIFace()->getHeadSelectedUnit();

	if ( pUnit != NULL )
	{
		bringIntoView( pUnit->getX(), pUnit->getY(), pUnit, true);
	}
}






void CvViewport::init(CvMapInitData* pInitData)
{
	m_pMap->init(pInitData);
}

void CvViewport::setupGraphical()
{
	m_mode = VIEWPORT_MODE_INITIALIZED;

	m_pMap->setupGraphical();
}

void CvViewport::reset(CvMapInitData* pInitData)
{
	clearBrowsingSelection();
	clearCameraPaging();
	m_rollingX.reset();
	m_rollingY.reset();
	clearRollingWork();
	m_autoplayCameraPlayer = NO_PLAYER;
	m_globeTexturePending = false;
	m_pendingMinimapX = m_pendingMinimapY = -1;
	m_boundaryRebase = false;
	m_rebasePreload = false;
	m_minimapNavigation = false;
	stopMinimapBrowsing();
	m_minimapSelectedCity.reset();
	OutputDebugString("Reseting Viewport: Start\n");
	m_pMap->reset(pInitData);
	OutputDebugString("Reseting Viewport: End\n");
}

void CvViewport::beforeSwitch()
{
	clearRollingWork();
	m_pMap->beforeSwitch();
}

void CvViewport::collectTreeSlots(std::vector<int>& slots) const
{
	if (GC.getGame().getActiveTeam() == NO_TEAM)
	{
		return;
	}
	for (int y = 0; y < m_iYSize; ++y)
	{
		for (int x = 0; x < m_iXSize; ++x)
		{
			if (exportsTreeTileArt(*plot(x, y)))
			{
				slots.push_back(y * m_iXSize + x);
			}
		}
	}
}

void CvViewport::rebuildVacatedTreeSlots(const std::vector<int>& slots) const
{
	// The landscape reuses local cells after an offset change. Tile art can
	// outlive the world plot that used to occupy the cell.
	foreach_(const int slot, slots)
	{
		const int x = slot % m_iXSize;
		const int y = slot / m_iXSize;
		if (!exportsTreeTileArt(*plot(x, y)))
		{
			gDLL->getEngineIFace()->RebuildTileArt(x, y);
		}
	}
}

void CvViewport::afterSwitch(const std::vector<int>* previousTreeSlots, bool preserveCamera, bool refreshCameraBounds)
{
	setupInterfacePathFinder();
	setSpoofHiddenGraphics(m_boundaryRebase ? VIEWPORT_SPOOF_NOT_ADJACENT_TO_REVEALED : VIEWPORT_SPOOF_ALL_UNREVEALED);

	// Rebuild the viewport scene without InitGraphics resetting the live camera.
	// Full jumps still use the normal complete graphics setup (no partial preload).
	// As with rolling strips, rebuild the globe texture only when it is opened.
	// Its render pass temporarily repositions the native camera.
	if (m_boundaryRebase || preserveCamera) m_globeTexturePending = true;
	m_pMap->afterSwitch(m_boundaryRebase || preserveCamera, previousTreeSlots, refreshCameraBounds);
}

void CvViewport::closeAdvisor(int advisorWidth, int iMinimapLeft, int iMinimapRight, int iMinimapTop, int iMinimapBottom)
{
	if ( m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW )
	{
		//	Minimap clicks (in the advisor) don't tell us where in the minmap the click occured, so this
		//	routine takes the minimap coordinates (within the advisor screen) and figures out where the mouse
		//	is from first principals
		if ( iMinimapLeft != -1 )
		{
			CURSORINFO cursorInfo;

			cursorInfo.cbSize = sizeof(cursorInfo);
			GetCursorInfo(&cursorInfo);

			HWND hWnd = GetActiveWindow();

			WINDOWINFO windowInfo;

			windowInfo.cbSize = sizeof(windowInfo);
			GetWindowInfo(hWnd, &windowInfo);

			int iAdvisorScreenLeft = ((windowInfo.rcClient.right - windowInfo.rcClient.left) - advisorWidth)/2 + windowInfo.rcClient.left;
			int iAdvisorScreenTop = ((windowInfo.rcClient.bottom - windowInfo.rcClient.top) - 768)/2 + windowInfo.rcClient.top;

			iMinimapTop += iAdvisorScreenTop;
			iMinimapBottom += iAdvisorScreenTop;
			iMinimapLeft += iAdvisorScreenLeft;
			iMinimapRight += iAdvisorScreenLeft;

			//	Calculate what plot was clicked on
			int iMapX = range(((cursorInfo.ptScreenPos.x - iMinimapLeft)*m_pMap->getGridWidth())/(iMinimapRight - iMinimapLeft), 0, m_pMap->getGridWidth()-1);
			int iMapY = range(((iMinimapBottom - cursorInfo.ptScreenPos.y)*m_pMap->getGridHeight())/(iMinimapBottom - iMinimapTop), 0, m_pMap->getGridHeight()-1);

			//	Save the lookatPlot for after the viewport switch so it can be set in the new view
			m_pLookatPlot = m_pMap->plot(iMapX, iMapY);
		}

		bringIntoView(m_pLookatPlot->getX(), m_pLookatPlot->getY(), ::getUnit(m_preservedHeadSelectedUnitId));
	}
}

void CvViewport::refreshGlobeTexture()
{
	if (!m_globeTexturePending) return;
	m_globeTexturePending = false;
	gDLL->getEngineIFace()->SetDirty(GlobeTexture_DIRTY_BIT, true);
}

//	Process the current action state (which may include transitioning to another state)
void CvViewport::processActionState()
{
	PROFILE_EXTRA_FUNC();
	if (m_globeTexturePending && gDLL->getEngineIFace()->isGlobeviewUp()) refreshGlobeTexture();
	/*
	if (m_countdown > 0)
	{
		m_countdown--;
		return;
	}
	*/
	if (m_spoofTransitionStartTickCount > 0 && GetTickCount() - m_spoofTransitionStartTickCount > 5000)
	{
		setSpoofHiddenGraphics(VIEWPORT_SPOOF_NOT_ADJACENT_TO_REVEALED);

		for (int iI = numPlots() - 1; iI > -1; iI--)
		{
			CvPlot*	pPlot = plotByIndex(iI);

			if (pPlot != NULL && pPlot->isRiverMask()
			&& !pPlot->isRevealed(GC.getGame().getActiveTeam(), true)
			&&  pPlot->isAdjacentRevealed(GC.getGame().getActiveTeam(), true))
			{
				pPlot->updateRiverSymbol(true, false);
			}
		}
	}

	switch(m_state)
	{
	case VIEWPORT_ACTION_STATE_NONE:
		if (m_pendingMinimapX >= 0)
		{
			if (!Win32::isRenderWindowReady()) break;
			const int x = m_pendingMinimapX;
			const int y = m_pendingMinimapY;
			m_pendingMinimapX = m_pendingMinimapY = -1;
			navigateFromMinimap(x, y);
		}
		else if (!restoreAutoplayCamera())
		{
			updateRollingX();
		}
		break;
	case VIEWPORT_ACTION_STATE_LAUNCH_MILITARY_ADVISOR:
		gDLL->getInterfaceIFace()->clearSelectionList();
		gDLL->getInterfaceIFace()->clearSelectedCities();

		m_pLookatPlot = gDLL->getInterfaceIFace()->getLookAtPlot();

		m_inhibitSelection = true;

		setActionState(VIEWPORT_ACTION_STATE_MILITARY_ADVISOR_LAUNCHING);
		break;
	case VIEWPORT_ACTION_STATE_MILITARY_ADVISOR_LAUNCHING:
		if ( gDLL->getInterfaceIFace()->getHeadSelectedUnit() != NULL )
		{
			m_preservedHeadSelectedUnitId = gDLL->getInterfaceIFace()->getHeadSelectedUnit()->getIDInfo();
		}
		else
		{
			m_preservedHeadSelectedUnitId.reset();
		}

		beforeSwitch();
		m_transformType = VIEWPORT_TRANSFORM_TYPE_SCALE;
		m_inhibitSelection = true;

		afterSwitch();
		gDLL->getPythonIFace()->callFunction(PYScreensModule, "showMilitaryAdvisor");

		setActionState(VIEWPORT_ACTION_STATE_MILITARY_ADVISOR_LAUNCHED);
		break;
	case VIEWPORT_ACTION_STATE_MILITARY_ADVISOR_LAUNCHED:
		break;
	case VIEWPORT_ACTION_STATE_BRING_INTO_VIEW:
	{
		std::vector<int> previousTreeSlots;
		const bool previousWrapX = isWrapX(), previousWrapY = isWrapY();
		const bool preserveCamera = GC.viewportsEnabled() && GC.IsGraphicsInitialized() && m_mode == VIEWPORT_MODE_INITIALIZED
			&& m_transformType == VIEWPORT_TRANSFORM_TYPE_WINDOW;
		m_rebasePreload = m_boundaryRebase && m_mode == VIEWPORT_MODE_INITIALIZED && GC.isGraphicalPaging();
		if ((m_boundaryRebase || preserveCamera) && m_mode == VIEWPORT_MODE_INITIALIZED)
		{
			collectTreeSlots(previousTreeSlots);
			if (m_boundaryRebase) pagedCameraViewport = m_rebasePreload ? this : NULL;
		}
		if ( m_mode == VIEWPORT_MODE_INITIALIZED )
		{
			beforeSwitch();
		}

		m_transformType = VIEWPORT_TRANSFORM_TYPE_WINDOW;

		if (m_boundaryRebase)
		{
			const float oldX = m_pLookatPlot->getPointX();
			const float oldY = m_pLookatPlot->getPointY();
			float periodX, periodY;
			gDLL->getEngineIFace()->GetLandscapeGameDimensions(periodX, periodY);
			// Capture the old scene's wrap flags before resetting its rolling slots.
			if (!isWrapX()) periodX = 0.0f;
			if (!isWrapY()) periodY = 0.0f;
			setMapOffset(m_rebaseOffsetX, m_rebaseOffsetY);
			// Rebase the actual camera offset, including unwrapped ring coordinates.
			Cy::call("CvAppInterface", "translateViewportCamera",
				Cy::Args() << oldX << oldY << m_pLookatPlot->getPointX() << m_pLookatPlot->getPointY()
					<< periodX << periodY);
		}
		else
		{
			setOffsetToShow(m_pLookatPlot->getX(), m_pLookatPlot->getY());
		}

		if ( m_mode == VIEWPORT_MODE_INITIALIZED )
		{
			if (preserveCamera && !m_boundaryRebase)
			{
				const NiPoint3 target = m_pLookatPlot->getPoint();
				Cy::call("CvAppInterface", "centerViewportCamera", Cy::Args() << target.x << target.y << target.z);
			}
			afterSwitch(&previousTreeSlots, preserveCamera, preserveCamera && (previousWrapX != isWrapX() || previousWrapY != isWrapY()));
			if (preserveCamera && !m_boundaryRebase)
			{
				// RebuildAllPlots has now supplied the new terrain height. Translate
				// once more instead of asking the EXE to animate another lookAt.
				const NiPoint3 target = m_pLookatPlot->getPoint();
				Cy::call("CvAppInterface", "centerViewportCamera", Cy::Args() << target.x << target.y << target.z);
				m_boundaryRebase = true; // The camera completion is already translated.
			}
		}

		m_inhibitSelection = true;
		setActionState(VIEWPORT_ACTION_STATE_BRING_INTO_VIEW_COMPLETE);
		break;
	}
	case VIEWPORT_ACTION_STATE_BRING_INTO_VIEW_COMPLETE:
		{
			CvUnit* pUnit = ::getUnit(m_preservedHeadSelectedUnitId);
			if (!m_minimapNavigation && pUnit != NULL && !pUnit->isDead() && pUnit->plot()->isInViewport())
			{
				gDLL->getInterfaceIFace()->selectUnit(pUnit, true, true);
			}
			if (m_minimapNavigation)
			{
				CvCity* city = ::getCity(m_minimapSelectedCity);
				if (city && city->getOwner() == GC.getGame().getActivePlayer() && city->isInViewport())
				{
					gDLL->getInterfaceIFace()->addSelectedCity(city, false);
				}
			}

			m_pMap->updateFlagSymbolsInternal(true);

			//m_countdown = 20;
			setActionState(VIEWPORT_ACTION_STATE_SET_SELECTION);
		}
		break;
	case VIEWPORT_ACTION_STATE_SET_LOOKAT:
		// Let the native renderer settle after the centered plots have been requested.
		if (m_rebasePreload && m_pLookatPlot && GetTickCount() - cameraPreloadStart < 5000
			&& !cameraAreaReady(*this, m_pLookatPlot->getX(), m_pLookatPlot->getY()))
		{
			break;
		}
		if (!m_minimapNavigation && ::getUnit(m_preservedHeadSelectedUnitId) == NULL && !m_bDisplayCityScreen && !m_bSelectCity)
		{
			GC.getGame().cycleSelectionGroups(true, true, false, false, false);
		}
		m_preservedHeadSelectedUnitId.reset();
		if ( m_pLookatPlot != NULL && m_pLookatPlot->isInViewport() )
		{
			if ( (m_bDisplayCityScreen || m_bSelectCity) && m_pLookatPlot->getPlotCity() != NULL )
			{
				if ( m_bAddSelectedCity )
				{
					gDLL->getInterfaceIFace()->addSelectedCity(m_pLookatPlot->getPlotCity());
				}
				else
				{
					gDLL->getInterfaceIFace()->selectCity(m_pLookatPlot->getPlotCity(), true);
				}
			}

			if (!m_boundaryRebase && !m_bDisplayCityScreen)
			{
				gDLL->getInterfaceIFace()->lookAt(m_pLookatPlot->getPoint(), CAMERALOOKAT_IMMEDIATE);
			}
		}

		m_bDisplayCityScreen = false;
		m_bSelectCity = false;
		m_bAddSelectedCity = false;
		m_inhibitSelection = false;

		setActionState(VIEWPORT_ACTION_STATE_NONE);
		if (m_minimapBrowsing)
		{
			gDLL->getInterfaceIFace()->updateCursorType();
		}
		break;
	case VIEWPORT_ACTION_STATE_SET_SELECTION:
		m_inhibitSelection = false;

		if (!m_minimapNavigation)
		{
			GC.getGame().updateSelectionListInternal(0, false, false, true);
		}

		//m_countdown = 20;
		setActionState(VIEWPORT_ACTION_STATE_SET_LOOKAT);
		break;
	case VIEWPORT_ACTION_STATE_LOADING:
		{
			CvUnit* pSelectedUnit = gDLL->getInterfaceIFace()->getHeadSelectedUnit();

			setActionState(VIEWPORT_ACTION_STATE_NONE);

			//	At load tim we need to scroll the viewport to look at the selected unit, or if there is
			//	none get one selected
			if ( pSelectedUnit == NULL )
			{
				GC.getGame().updateSelectionListInternal();
				pSelectedUnit = gDLL->getInterfaceIFace()->getHeadSelectedUnit();
			}

			if ( pSelectedUnit != NULL )
			{
				bringIntoView(pSelectedUnit->getX(), pSelectedUnit->getY(), pSelectedUnit, true);
			}

//#if 0
//			//	The above should have set of a new sequence of state transitions,
//			//	but in case no unit was found to select default to a middle-of-map
//			//	viewport
//			if ( m_state == VIEWPORT_ACTION_STATE_NONE && m_state == VIEWPORT_MODE_UNINITIALIZED)
//			{
//				bringIntoView(m_pMap->getGridWidth()/2, m_pMap->getGridHeight()/2, NULL, true);
//			}
//#endif
		}
		break;
	case VIEWPORT_ACTION_STATE_SAVING:
		GC.getGame().processGreatWall(true);

		setActionState(VIEWPORT_ACTION_STATE_NONE);
		break;
	case VIEWPORT_ACTION_STATE_AFTER_SWITCH:
		gDLL->getEngineIFace()->SetDirty(MinimapTexture_DIRTY_BIT, true);
		gDLL->getInterfaceIFace()->setDirty(MinimapSection_DIRTY_BIT, true);
		gDLL->getInterfaceIFace()->setDirty(Fog_DIRTY_BIT, true);
		Cy::call("CvAppInterface", "resetCameraZoom");
		setActionState(VIEWPORT_ACTION_STATE_NONE);
		break;
	}
	if (pendingLoadedViewport == this && m_state == VIEWPORT_ACTION_STATE_NONE
		&& GC.IsGraphicsInitialized() && GC.getGame().getActiveTeam() != NO_TEAM
		&& !CvPlotPaging::deferPageIns() && !CvPlotPaging::landmarksOnly())
	{
		// Loading can finish without a camera transition when the selection is
		// already in view. Consume before entering native graphics callbacks.
		pendingLoadedViewport = NULL;
		preloadLoadedViewport(*this);
	}
	restoreBrowsingSelection();
	refreshPathPreview();
}

//	Transition to a new action state
void CvViewport::setActionState(ViewportDeferredActionState newState, bool bProcessImmediately)
{
	if (newState == VIEWPORT_ACTION_STATE_LOADING)
	{
		resetLoadedViewportGraphics();
		pendingLoadedViewport = this;
	}
	m_state = newState;
	if (newState == VIEWPORT_ACTION_STATE_NONE)
	{
		m_boundaryRebase = false;
		m_rebasePreload = false;
		m_minimapNavigation = false;
		m_minimapSelectedCity.reset();
	}
	if ( bProcessImmediately )
	{
		processActionState();
	}
}

void CvViewport::erasePlots()
{
	m_pMap->erasePlots();
}

void CvViewport::updateFlagSymbols()
{
	m_pMap->updateFlagSymbols();
}

void CvViewport::updateFog(const bool bApplyDecay)
{
	m_pMap->updateFog(bApplyDecay);
}

void CvViewport::updateSymbolVisibility()
{
	m_pMap->updateSymbolVisibility();
}

void CvViewport::updateMinimapColor()
{
	m_pMap->updateMinimapColor();
}

void CvViewport::updateCenterUnit()
{
	m_pMap->updateCenterUnit();
}

CvCity* CvViewport::findCity(int iX, int iY, PlayerTypes eOwner, TeamTypes eTeam, bool bSameArea, bool bCoastalOnly, TeamTypes eTeamAtWarWith, DirectionTypes eDirection, const CvCity* pSkipCity) const
{
	return m_pMap->findCity(iX, iY, eOwner, eTeam, bSameArea, bCoastalOnly, eTeamAtWarWith, eDirection, pSkipCity);
}

bool CvViewport::isPlot(int iX, int iY) const
{
	return m_pMap->isPlot(getMapXFromViewportX(iX), getMapYFromViewportY(iY));
}

int CvViewport::numPlots() const
{
	return m_iXSize * m_iYSize;
}

int CvViewport::plotNum(int iX, int iY) const
{
	return iY*m_iXSize + iX;
}
/*
int CvViewport::plotX(int iIndex) const
{
	return iIndex % m_iXSize;
}

int CvViewport::plotY(int iIndex) const
{
	return iIndex/m_iXSize;
}
*/

int CvViewport::pointXToPlotX(float fX) const
{
	float fWidth, fHeight;
	gDLL->getEngineIFace()->GetLandscapeGameDimensions(fWidth, fHeight);

	const float fNormalizedX = fX + (fWidth/2.0f);
	if (usesRollingX() && isWrapX())
	{
		if (fWidth <= 0.0f) return INVALID_PLOT_COORD;
		return RollingViewport::wrap(static_cast<int>(std::floor(fNormalizedX * getGridWidth() / fWidth)), getGridWidth());
	}
	return fNormalizedX >= 0 ? (int)((fNormalizedX / fWidth) * getGridWidth()) : INVALID_PLOT_COORD;
}

float CvViewport::plotXToPointX(int iX) const
{
	float fWidth, fHeight;
	gDLL->getEngineIFace()->GetLandscapeGameDimensions(fWidth, fHeight);
	return ((iX * fWidth) / ((float)getGridWidth())) - (fWidth / 2.0f) + (GC.getPLOT_SIZE() / 2.0f);
}

int CvViewport::pointYToPlotY(float fY) const
{
	float fWidth, fHeight;
	gDLL->getEngineIFace()->GetLandscapeGameDimensions(fWidth, fHeight);

	const float fNormalizedY = fY + (fHeight/2.0f);
	if (usesRollingY())
	{
		if (fHeight <= 0.0f) return INVALID_PLOT_COORD;
		return RollingViewport::wrap(static_cast<int>(std::floor(fNormalizedY * getGridHeight() / fHeight)), getGridHeight());
	}
	return fNormalizedY >= 0 ? (int)((fNormalizedY / fHeight) * getGridHeight()) : INVALID_PLOT_COORD;
}

float CvViewport::plotYToPointY(int iY) const
{
	float fWidth, fHeight;
	gDLL->getEngineIFace()->GetLandscapeGameDimensions(fWidth, fHeight);
	return ((iY * fHeight) / ((float)getGridHeight())) - (fHeight / 2.0f) + (GC.getPLOT_SIZE() / 2.0f);
}
/*
float CvViewport::getWidthCoords() const
{
	return (GC.getPLOT_SIZE() * ((float)getGridWidth()));
}

float CvViewport::getHeightCoords() const
{
	return (GC.getPLOT_SIZE() * ((float)getGridHeight()));
}
*/
int CvViewport::getGridWidth() const
{
	return m_iXSize;
}

int CvViewport::getGridHeight() const
{
	return m_iYSize;
}

bool CvViewport::isWrapX() const
{
	if (usesRollingX()) return m_pMap->isWrapX() || m_pMap->getGridWidth() > m_iXSize;
	//	Viewports never map unles they cover the entire map and the map wraps
	return (getGridWidth() == m_pMap->getGridWidth() ? m_pMap->isWrapX() : false);
}

bool CvViewport::isWrapY() const
{
	// Keep the render ring's topology stable at both world poles. World-space
	// scrolling remains clipped by shiftOnClippedAxis, without a scene rebase.
	if (usesRollingY()) return true;
	//	Viewports never map unles they cover the entire map and the map wraps
	return (getGridHeight() == m_pMap->getGridHeight() ? m_pMap->isWrapY() : false);
}

bool CvViewport::isWrap() const
{
	return isWrapX() || isWrapY();
}

CvPlot* CvViewport::plotByIndex(int iIndex) const
{
	return plot(iIndex % m_iXSize, iIndex/m_iXSize);
}

CvPlot* CvViewport::plot(int iX, int iY) const
{
	if ((!isWrapX() && (iX < 0 || iX >= m_iXSize))
		|| (!isWrapY() && (iY < 0 || iY >= m_iYSize)))
	{
		return NULL;
	}
	return m_pMap->plot(getMapXFromViewportX(iX), getMapYFromViewportY(iY));
}

CvPlot* CvViewport::pointToPlot(float fX, float fY) const
{
	CvPlot* const result = plot(pointXToPlotX(fX), pointYToPlotY(fY));
	return result && isRollingWorldVoid(*result) ? NULL : result;
}

void CvViewport::setSpoofHiddenGraphics(ViewportGraphicalSpoofingState eValue)
{
	m_eSpoofHiddenGraphics = eValue;

	if (eValue == VIEWPORT_SPOOF_ALL_UNREVEALED)
	{
		m_spoofTransitionStartTickCount = GetTickCount();
	}
	else m_spoofTransitionStartTickCount = 0;
}
