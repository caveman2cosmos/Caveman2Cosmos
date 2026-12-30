// Included once from CvGlobals.cpp, after CvEnginePatch.h.
#include "CvCity.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvSelectionGroup.h"
#include "CvUnit.h"
#include "Win32.h"
#include <deque>

namespace AdaptiveMapRendering
{
	bool enabled = false;
	const void* borderReader = NULL;

	inline int mapCoordinate(int coordinate, int length, bool wraps)
	{
		if (wraps)
		{
			const int remainder = coordinate % length;
			return remainder < 0 ? remainder + length : remainder;
		}
		return coordinate >= 0 && coordinate < length ? coordinate : -1;
	}

	inline int signedOffset(int from, int to, int length, bool wraps)
	{
		const int delta = to - from;
		return wraps && length > 0 ? mapCoordinate(delta + length / 2, length, true) - length / 2 : delta;
	}

	struct Tile
	{
		int x, y;
		Tile(int x, int y) : x(x), y(y) {}
	};

	struct ViewArea
	{
		int x, y, left, right, bottom, top;
		ViewArea(int x = 0, int y = 0, int radiusX = -1, int radiusY = -1)
			: x(x), y(y), left(-radiusX), right(radiusX), bottom(-radiusY), top(radiusY) {}

		bool contains(int dx, int dy) const
		{
			return dx >= left && dx <= right && dy >= bottom && dy <= top;
		}

		bool contains(const Tile& tile, int width, int height, bool wrapX, bool wrapY) const
		{
			return contains(signedOffset(x, tile.x, width, wrapX), signedOffset(y, tile.y, height, wrapY));
		}

		bool sameAs(const ViewArea& other) const
		{
			return x == other.x && y == other.y && left == other.left && right == other.right
				&& bottom == other.bottom && top == other.top;
		}
	};

	// A single bounded visit at a time, starting with the camera plot. There is
	// no list of map plots to allocate or sort when the camera moves.
	class PlotRing
	{
	public:
		PlotRing() : m_radius(0), m_index(0) {}

		bool next(int maxRadius, int& dx, int& dy)
		{
			if (m_radius > maxRadius)
			{
				return false;
			}
			if (m_radius == 0)
			{
				dx = dy = 0;
				m_radius = 1;
				return true;
			}
			const int side = m_radius * 2;
			const int offset = m_index % side;
			switch (m_index / side)
			{
			case 0: dx = offset - m_radius; dy = -m_radius; break;
			case 1: dx = m_radius; dy = offset - m_radius; break;
			case 2: dx = m_radius - offset; dy = m_radius; break;
			default: dx = -m_radius; dy = m_radius - offset; break;
			}
			if (++m_index == side * 4)
			{
				++m_radius;
				m_index = 0;
			}
			return true;
		}

	private:
		int m_radius;
		int m_index;
	};

	// Keep pending work in the overlap. Only the newly exposed strip is appended.
	inline void updateViewQueue(std::deque<Tile>& queue, const ViewArea& before,
		const ViewArea& next, const ViewArea& excluded, int width, int height, bool wrapX, bool wrapY)
	{
		const std::size_t pending = queue.size();
		for (std::size_t i = 0; i < pending; ++i)
		{
			const Tile tile = queue.front();
			queue.pop_front();
			if (next.contains(tile, width, height, wrapX, wrapY) && !excluded.contains(tile, width, height, wrapX, wrapY))
			{
				queue.push_back(tile);
			}
		}
		const int left = wrapX ? std::max(next.left, -width / 2) : std::max(next.left, -next.x);
		const int right = wrapX ? std::min(next.right, (width - 1) / 2) : std::min(next.right, width - next.x - 1);
		const int bottom = wrapY ? std::max(next.bottom, -height / 2) : std::max(next.bottom, -next.y);
		const int top = wrapY ? std::min(next.top, (height - 1) / 2) : std::min(next.top, height - next.y - 1);
		if (left > right || bottom > top)
		{
			return;
		}
		PlotRing scan;
		const int radius = std::max(std::max(-left, right), std::max(-bottom, top));
		int dx, dy;
		while (scan.next(radius, dx, dy))
		{
			if (dx < left || dx > right || dy < bottom || dy > top)
			{
				continue;
			}
			const Tile tile(mapCoordinate(next.x + dx, width, wrapX), mapCoordinate(next.y + dy, height, wrapY));
			if (!excluded.contains(tile, width, height, wrapX, wrapY)
				&& !before.contains(tile, width, height, wrapX, wrapY))
			{
				queue.push_back(tile);
			}
		}
	}

	const int SCREEN_SAMPLE_SIDE = 5;

	static int sampleScreen(const CvMap& map, const CvViewport& viewport, ViewArea& result, bool globe)
	{
		RECT client;
		const HWND window = GetActiveWindow();
		if (!GetClientRect(window, &client)
			|| client.right < SCREEN_SAMPLE_SIDE || client.bottom < SCREEN_SAMPLE_SIDE)
		{
			return 0;
		}
		const int width = map.getGridWidth();
		const int height = map.getGridHeight();
		const bool wrapX = map.isWrapX();
		const bool wrapY = map.isWrapY();
		CvDLLEngineIFaceBase* const engine = gDLL->getEngineIFace();
		int hits = 0;
		// On the globe only sample the corners and top/bottom midpoints.
		const int rowStep = globe ? SCREEN_SAMPLE_SIDE - 1 : 1;
		const int columnStep = globe ? SCREEN_SAMPLE_SIDE / 2 : 1;
		for (int row = 0; row < SCREEN_SAMPLE_SIDE; row += rowStep)
		{
			for (int column = 0; column < SCREEN_SAMPLE_SIDE; column += columnStep)
			{
				NiPoint3 point;
				const CvPlot* plot = engine->pickPlot(column * (client.right - 1) / (SCREEN_SAMPLE_SIDE - 1),
					row * (client.bottom - 1) / (SCREEN_SAMPLE_SIDE - 1), point);
				if (!plot || map.plot(plot->getX(), plot->getY()) != plot || !viewport.isInViewport(plot->getX(), plot->getY()))
				{
					if (globe && column == SCREEN_SAMPLE_SIDE / 2) return 0;
					continue;
				}
				const int dx = signedOffset(result.x, plot->getX(), width, wrapX);
				const int dy = signedOffset(result.y, plot->getY(), height, wrapY);
				result.left = std::min(result.left, dx - 1);
				result.right = std::max(result.right, dx + 1);
				result.bottom = std::min(result.bottom, dy - 1);
				result.top = std::max(result.top, dy + 1);
				++hits;
			}
		}
		return hits;
	}

	static ViewArea measureGlobeView(const CvMap& map)
	{
		const int width = map.getGridWidth(), height = map.getGridHeight();
		const CvPlot* camera = gDLL->getInterfaceIFace()->getLookAtPlot();
		if (camera && map.plot(camera->getX(), camera->getY()) == camera && map.getCurrentViewport())
		{
			ViewArea screen(camera->getX(), camera->getY(), 2, 2);
			const int hits = sampleScreen(map, *map.getCurrentViewport(), screen, true);
			if (hits > 0)
			{
				// Near the limb, rays miss the globe and longitude can wrap.
				// Keep every column and allow for curvature between samples.
				if (hits < 6)
				{
					screen.left = -width;
					screen.right = width;
					const int margin = (screen.top - screen.bottom) / 8;
					screen.bottom -= margin;
					screen.top += margin;
				}
				return screen;
			}
		}
		return ViewArea(0, 0, width, height);
	}


	// Construct the work queues only when the bridge and BUG both enable AMR.
	struct PendingUnit
	{
		IDInfo id;
		DWORD since;
	};

	struct Queues
	{
		std::deque<IDInfo> pendingGlobeCities;
		std::deque<Tile> entering;
		std::deque<PendingUnit> pendingUnits;
	};
	static Queues* queues = NULL;

	static void start()
	{
#if defined(_WIN32) && defined(_M_IX86)
		HMODULE bridge = GetModuleHandleA("d3d9.dll");
		if (!bridge || enabled) return;
		typedef void (__cdecl *ConfigureLandscape)(bool, bool, float);
		ConfigureLandscape configure = reinterpret_cast<ConfigureLandscape>(GetProcAddress(bridge, "C2CLandscapeCache1"));
		if (!configure)
		{
			typedef void (__cdecl *ConfigureGeometry)(bool);
			ConfigureGeometry legacy = reinterpret_cast<ConfigureGeometry>(GetProcAddress(bridge, "C2CGeometryCache1"));
			if (legacy) legacy(true);
			return;
		}
		configure(true, GC.isENABLE_NATIVE_EXE_PATCHES(), GC.getPLOT_SIZE());
		static Queues storage;
		queues = &storage;
		enabled = true;

		// Only the native culture mesh lookup may see a cropped owner grid.
		const BYTE lookup[] = { 0x6A, 0x01, 0x51, 0x8B, 0xC8, 0xFF, 0x15, 0x58, 0x29, 0xBC, 0x00, 0x83, 0xF8, 0xFF };
		if (GC.isENABLE_NATIVE_EXE_PATCHES() && (DWORD)GetModuleHandle(NULL) == CvEnginePatch::ENGINE_BASE
			&& CvEnginePatch::engineBytesMatch(0x5FCEFE, lookup, sizeof(lookup)))
			borderReader = reinterpret_cast<const void*>(0x5FCF09);
#endif
	}

	bool canLoadUnit(const CvUnit* unit)
	{
		return unit && unit->getOwner() != NO_PLAYER && unit->plot() && unit->getGroup() && !unit->isDead();
	}

	static bool autoplay()
	{
		const PlayerTypes player = GC.getGame().getActivePlayer();
		return gDLL->GetAutorun() || (player != NO_PLAYER && GC.getGame().getAIAutoPlay(player) > 0);
	}

	static const CvViewport* current = NULL;
	static ViewArea area;
	static bool full = false;
	static TeamTypes globeTeam = NO_TEAM;
	static ViewArea globeArea;

	// Independent of Graphics Paging. Use the camera projection already
	// sampled for the overlays, but keep a much smaller margin for models.
	static ViewArea models;
	static ViewArea retention;
	static bool distant = false;
	static bool zoomChanging = false;
	static DWORD savedSince = 0;

	void reset(const CvViewport* view)
	{
		if (view && view != current) return;
		clearSavedModels();
		savedSince = 0;
		current = NULL;
		full = false;
		distant = false;
		zoomChanging = false;
		globeTeam = NO_TEAM;
		queues->pendingGlobeCities.clear();
		area = ViewArea();
		models = ViewArea();
		retention = ViewArea();
		queues->entering.clear();
		queues->pendingUnits.clear();
	}

	bool outside(const CvPlot& plot)
	{
		if (full) return false;
		const CvMap& map = GC.getMap();
		return !area.contains(Tile(plot.getX(), plot.getY()),
			map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY());
	}

	bool outsideCity(const CvCity& city)
	{
		if (!city.plot() || !outside(*city.plot())) return false;
		if (globeTeam == NO_TEAM || !city.isRevealed(globeTeam, true)) return true;
		const CvMap& map = GC.getMap();
		return !globeArea.contains(Tile(city.getX(), city.getY()),
			map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY());
	}

	bool billboardOnly()
	{
		return distant;
	}

	static void releaseCity(CvCity& city)
	{
		city.setVisible(false);
		city.removeEntity();
		city.destroyEntity();
	}

	static bool updateGlobeArea(bool resetView)
	{
		static DWORD lastSample;
		const DWORD now = GetTickCount();
		if (!resetView && now - lastSample < 100) return false;
		lastSample = now;
		// Picking on the curved map is expensive even when nothing moves.
		// The camera zoom getter is available only through CyCamera.
		static const CvPlot* lastCamera;
		static long lastZoom;
		static RECT lastClient;
		const CvPlot* camera = gDLL->getInterfaceIFace()->getLookAtPlot();
		RECT client = {};
		GetClientRect(GetActiveWindow(), &client);
		long zoom = -1;
		if (Cy::call_optional("CvAppInterface", "getGlobeCameraZoom", zoom)
			&& !resetView && camera == lastCamera && zoom == lastZoom && EqualRect(&client, &lastClient)) return false;
		lastCamera = camera;
		lastZoom = zoom;
		lastClient = client;
		const CvMap& map = GC.getMap();
		const ViewArea screen = measureGlobeView(map);
		const int dx = signedOffset(globeArea.x, screen.x, map.getGridWidth(), map.isWrapX());
		const int dy = signedOffset(globeArea.y, screen.y, map.getGridHeight(), map.isWrapY());
		// Leave space for billboards crossing the screen edge and reuse the
		// outer margin during small moves. Shrink again when zooming in.
		if (!resetView && globeArea.contains(dx + screen.left - 2, dy + screen.bottom - 2)
			&& globeArea.contains(dx + screen.right + 2, dy + screen.top + 2)
			&& globeArea.right - globeArea.left <= screen.right - screen.left + 14
			&& globeArea.top - globeArea.bottom <= screen.top - screen.bottom + 14) return false;
		globeArea = screen;
		globeArea.left -= 4;
		globeArea.right += 4;
		globeArea.bottom -= 4;
		globeArea.top += 4;
		return true;
	}

	// The native billboard needs a city entity. Leave the regular model and
	// border areas untouched, and resolve IDs again if a city changes hands.
	static void updateGlobeCities(TeamTypes team)
	{
		if (updateGlobeArea(globeTeam != team))
		{
			const bool changedTeam = globeTeam != NO_TEAM && globeTeam != team;
			globeTeam = team;
			queues->pendingGlobeCities.clear();
			for (int i = 0; i < MAX_PLAYERS; ++i)
			{
				const CvPlayer& player = GET_PLAYER((PlayerTypes)i);
				if (!player.isAlive()) continue;
				foreach_(CvCity* city, player.cities())
				{
					if (city->getEntity())
					{
						if (outsideCity(*city)) releaseCity(*city);
						else if (changedTeam) city->updateVisibility();
					}
					else if (city->isRevealed(team, true) && !outsideCity(*city))
						queues->pendingGlobeCities.push_back(city->getIDInfo());
				}
			}
		}
		if (queues->pendingGlobeCities.empty()) return;
		win32::Stopwatch timer;
		timer.Start();
		while (!queues->pendingGlobeCities.empty() && timer.ElapsedMilliseconds() < 2.0)
		{
			CvCity* city = ::getCity(queues->pendingGlobeCities.front());
			queues->pendingGlobeCities.pop_front();
			if (city && !city->getEntity() && city->isRevealed(team, true))
				city->updateVisibility();
		}
	}

	bool outsideModels(const CvPlot& plot)
	{
		if (full) return false;
		const CvMap& map = GC.getMap();
		return !models.contains(Tile(plot.getX(), plot.getY()),
			map.getGridWidth(), map.getGridHeight(), map.isWrapX(), map.isWrapY());
	}

	bool outsideUnitModels(const CvPlot& plot)
	{
		return outsideModels(plot) && GC.getENABLE_DYNAMIC_UNIT_ENTITIES();
	}

	void deferUnitRelease(const CvUnit& unit)
	{
		if (CvUnit::isRealEntity(unit.getEntity()))
		{
			const PendingUnit entry = { unit.getIDInfo(), GetTickCount() };
			queues->pendingUnits.push_back(entry);
		}
	}

	static void releaseUnits()
	{
		if (queues->pendingUnits.empty() || full || CvMap::isSwitchInProgress()
			|| current != GC.getMap().getCurrentViewport() || autoplay()) return;
		const DWORD now = GetTickCount();
		for (int i = 0; i < 16 && !queues->pendingUnits.empty() && now - queues->pendingUnits.front().since >= 500; ++i)
		{
			const IDInfo id = queues->pendingUnits.front().id;
			queues->pendingUnits.pop_front();
			CvUnit* unit = ::getUnit(id);
			if (!canLoadUnit(unit) || !CvUnit::isRealEntity(unit->getEntity())
				|| !outsideUnitModels(*unit->plot())) continue;
			if (unit->IsSelected() || unit->isDelayedDeath() || unit->getGroup()->isBusy())
			{
				deferUnitRelease(*unit);
				continue;
			}
			unit->reloadEntity(false, true);
		}
	}

	static void moveModels(const CvMap& map, const ViewArea& next,
		const ViewArea& keep, bool resetView)
	{
		const ViewArea empty;
		const int w = map.getGridWidth(), h = map.getGridHeight();
		const bool wrapX = map.isWrapX(), wrapY = map.isWrapY();
		if (!resetView && !full && models.sameAs(next) && retention.sameAs(keep)) return;
		if (resetView || full) queues->entering.clear();
		std::deque<Tile> departing;
		if (!resetView && !full)
		{
			updateViewQueue(departing, empty, retention, keep, w, h, wrapX, wrapY);
		}
		updateViewQueue(queues->entering, resetView || full ? empty : models, next, empty, w, h, wrapX, wrapY);
		// A short reversal can reuse the native animation controllers. A jump
		// should release them before populating the new camera footprint.
		const bool scroll = !resetView && !full && models.contains(Tile(next.x, next.y), w, h, wrapX, wrapY);
		if (!scroll) clearSavedModels();
		else if (!departing.empty()) savedSince = GetTickCount();
		models = next;
		retention = keep;
		if (full && !resetView)
		{
			// Returning from the editor can leave models anywhere.
			for (int i = 0; i < map.numPlots(); ++i)
			{
				CvPlot* plot = map.plotByIndex(i);
				if (!models.contains(Tile(plot->getX(), plot->getY()), w, h, wrapX, wrapY))
					plot->setLandscapeModels(false);
			}
		}
		for (std::deque<Tile>::const_iterator it = departing.begin(); it != departing.end(); ++it)
		{
			if (CvPlot* plot = map.plot(it->x, it->y)) plot->setLandscapeModels(false, scroll);
		}
	}

	static void loadModels()
	{
		if (distant || zoomChanging || queues->entering.empty() || full || CvMap::isSwitchInProgress()
			|| current != GC.getMap().getCurrentViewport() || autoplay()) return;
		win32::Stopwatch timer;
		timer.Start();
		while (!queues->entering.empty() && timer.ElapsedMilliseconds() < 2.0)
		{
			const Tile tile = queues->entering.front();
			queues->entering.pop_front();
			if (CvPlot* plot = GC.getMap().plot(tile.x, tile.y)) plot->setLandscapeModels(true);
		}
	}

	static void update(const CvMap& map, const CvViewport* view)
	{
		const bool all = gDLL->GetWorldBuilderMode()
			|| view->getTransformType() != VIEWPORT_TRANSFORM_TYPE_WINDOW;
		const bool globe = !all && gDLL->getEngineIFace()->isGlobeviewUp();
		static int savedTurn = -1;
		static TeamTypes savedTeam = NO_TEAM;
		if (all || globe || savedTurn != GC.getGame().getGameTurn() || savedTeam != GC.getGame().getActiveTeam()
			|| (savedSince && GetTickCount() - savedSince >= 5000))
		{
			clearSavedModels();
			savedSince = 0;
			savedTurn = GC.getGame().getGameTurn();
			savedTeam = GC.getGame().getActiveTeam();
		}
		if (globe)
		{
			distant = true;
			updateGlobeCities(GC.getGame().getActiveTeam());
			return;
		}
		// Reconcile cities even when the camera returns to the same plot.
		const bool leavingGlobe = globeTeam != NO_TEAM;
		const bool resetView = current != view;
		std::vector<int> bounds;
		if (all)
		{
			if (!resetView && full && !leavingGlobe) return;
			distant = false;
			queues->entering.clear();
			queues->pendingUnits.clear();
		}
		else
		{
			const CvPlot* camera = gDLL->getInterfaceIFace()->getLookAtPlot();
			if (!camera || map.plot(camera->getX(), camera->getY()) != camera) return;
			const int x = camera->getX(), y = camera->getY();
			static int lastX, lastY, lastSpan;
			static DWORD lastSample;
			const DWORD now = GetTickCount();
			const bool sameCenter = !resetView && !full && x == lastX && y == lastY;
			if (sameCenter && !leavingGlobe && now - lastSample < 100) return;
			lastX = x;
			lastY = y;
			lastSample = now;
			ViewArea screen(x, y, 2, 2);
			const int samples = sampleScreen(map, *view, screen, false);
			const bool valid = samples == SCREEN_SAMPLE_SIDE * SCREEN_SAMPLE_SIDE;
			// Missing rays at a pole should not shrink the visible area.
			const int rx = valid ? 2 : 12, ry = valid ? 2 : 8;
			const int left = std::min(-rx, screen.left), right = std::max(rx, screen.right);
			const int bottom = std::min(-ry, screen.bottom), top = std::max(ry, screen.top);
			// sampleScreen already includes a one-tile guard. Keep models in the
			// outer margin on reversals, but do not load that margin on jumps.
			ViewArea keep(x, y);
			keep.left = left - 2;
			keep.right = right + 2;
			keep.bottom = bottom - 2;
			keep.top = top + 2;
			ViewArea next = keep;
			if (valid)
			{
				next.left = left;
				next.right = right;
				next.bottom = bottom;
				next.top = top;
			}
			// Estimate tile width from the sampled footprint without the guard
			// tiles. Scale the thresholds down on smaller displays so normal
			// play still has models. The gap avoids toggling at a zoom step.
			if (resetView || full) distant = false;
			const int span = screen.right - screen.left - 2;
			// Avoid filling transient rings during a zoom. Allow one tile of
			// projection jitter and never delay a move to another plot.
			zoomChanging = sameCenter && valid && lastSpan > 0 && std::abs(span - lastSpan) > 1;
			lastSpan = valid ? span : 0;
			RECT client;
			if (samples && span > 0 && GetClientRect(GetActiveWindow(), &client)
				&& client.right > 0 && client.bottom > 0)
			{
				const int pixels = client.right / span;
				const int height = std::min(1440, (int)client.bottom);
				distant = distant ? pixels * 1440 < 120 * height : pixels * 1440 <= 104 * height;
			}
			// Freeze both the resident window and its unfinished queue. On
			// zoom-in moveModels discards stale requests before loading again.
			// Borders, signs and city billboards keep following the camera.
			if (!distant && !zoomChanging) moveModels(map, next, keep, resetView);
			else if (resetView || full)
			{
				const ViewArea empty;
				moveModels(map, empty, empty, resetView);
			}
			const int dx = signedOffset(area.x, x, map.getGridWidth(), map.isWrapX());
			const int dy = signedOffset(area.y, y, map.getGridHeight(), map.isWrapY());
			// Keep the artificial edge of the ownership grid off screen. Reuse
			// the margin while scrolling, but shrink again after zooming in.
			const bool keepArea = !resetView && !full && area.contains(dx + left - 2, dy + bottom - 2)
				&& area.contains(dx + right + 2, dy + top + 2)
				&& area.right - area.left <= right - left + 16 && area.top - area.bottom <= top - bottom + 16;
			if (keepArea && !leavingGlobe) return;
			if (!keepArea)
			{
				area.x = x;
				area.y = y;
				area.left = left - 5;
				area.right = right + 5;
				area.bottom = bottom - 5;
				area.top = top + 5;
				const int data[] = { x, y, area.left, area.right, area.bottom, area.top,
					map.isWrapX() ? map.getGridWidth() : 0, map.isWrapY() ? map.getGridHeight() : 0 };
				bounds.assign(data, data + 8);
			}
		}
		if (leavingGlobe)
		{
			globeTeam = NO_TEAM;
			queues->pendingGlobeCities.clear();
		}
		current = view;
		full = all;
		if (resetView) gDLL->getInterfaceIFace()->setDirty(MinimapSection_DIRTY_BIT, true);
		// Without distance paging, restore missing layers once on entry to the editor.
		if (all && !GC.isGraphicalPaging())
		{
			for (int i = 0; i < map.numPlots(); ++i)
				map.plotByIndex(i)->setRequireGraphicsVisible(ECvPlotGraphics::ROUTE | ECvPlotGraphics::RIVER | ECvPlotGraphics::FEATURE, true);
		}
		const bool refreshOverlays = all || !bounds.empty();
		if (refreshOverlays && borderReader) gDLL->getEngineIFace()->SetDirty(CultureBorders_DIRTY_BIT, true);
		// The billboard belongs to the native city entity. Keep CvCity and
		// its simulation data alive, recreating the entity only on entry.
		for (int i = 0; i < MAX_PLAYERS; ++i)
		{
			const CvPlayer& player = GET_PLAYER((PlayerTypes)i);
			if (!player.isAlive()) continue;
			if (all && GC.getENABLE_DYNAMIC_UNIT_ENTITIES())
			{
				foreach_(CvUnit* unit, player.units())
				{
					if (unit->isUsingDummyEntities() && canLoadUnit(unit))
						unit->reloadEntity(false, true);
				}
			}
			foreach_(CvCity* city, player.cities())
			{
				if (outside(*city->plot()))
				{
					if (city->getEntity()) releaseCity(*city);
				}
				else if (!city->getEntity()) city->updateVisibility();
			}
		}
		if (refreshOverlays) Cy::call("CvAppInterface", "updateCameraSigns", Cy::Args() << bounds << resetView);
	}

	void updateFrame()
	{
		if (!GC.IsGraphicsInitialized() || !GC.getGame().isFinalInitialized() || !Win32::isRenderWindowReady()
			|| CvMap::isSwitchInProgress() || GC.getGame().getActiveTeam() == NO_TEAM) return;
		const CvMap& map = GC.getMap();
		const CvViewport* view = map.getCurrentViewport();
		if (!view || map.getGridWidth() <= 0 || map.getGridHeight() <= 0) return;
		update(map, view);
		loadModels();
		releaseUnits();
	}
}
