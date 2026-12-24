
#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvArea.h"
#include "CvPlayerAI.h"
#include "CvInfos.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvCity.h"
#include "CvViewport.h"
#include "CvGameAI.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvInitCore.h"
#include "CvGlobals.h"
#include "CvMap.h"
#include "CvMapGenerator.h"
#include "CvPathGenerator.h"
#include "CvSelectionGroup.h"
#include "CyArea.h"
#include "CyMap.h"
#include "Win32.h"
#include "CyPlot.h"
#include "CyUnit.h"

namespace
{
	struct MinimapMemory
	{
		MinimapMemory() : team(NO_TEAM) {}
		TeamTypes team;
		std::vector<uint16_t> colors;
	};

	// Retain at most one viewer's last-known terrain/cities per map. A team
	// change discards that map's raster so hotseat viewers never share it.
	MinimapMemory minimapMemory[NUM_MAPS];
	const uint16_t unknownMinimapColor = 0xffff;
	// The viewport raster dims these water pixels in place, preserving their hue.
	const uint16_t minimapWaterFogMask = 0x8000;

	int minimapFogColor(int ownerColor, int cityColor, int fogCityColor)
	{
		const NiColorA& owner = GC.getColorInfo(static_cast<ColorTypes>(ownerColor)).getColor();
		int closest = ownerColor;
		float closestDistance = FLT_MAX;
		// Lines require existing palette IDs. Choose a uniform dim owner color
		// without using black (unexplored space) or the city marker IDs.
		for (int i = 0; i < GC.getNumColorInfos(); ++i)
		{
			const NiColorA& candidate = GC.getColorInfo(static_cast<ColorTypes>(i)).getColor();
			if (i == cityColor || i == fogCityColor || candidate.a < 1.0f
				|| (candidate.r == 0.0f && candidate.g == 0.0f && candidate.b == 0.0f))
			{
				continue;
			}
			const float r = candidate.r - owner.r * 0.6f;
			const float g = candidate.g - owner.g * 0.6f;
			const float b = candidate.b - owner.b * 0.6f;
			const float distance = r * r + g * g + b * b;
			if (distance < closestDistance)
			{
				closest = i;
				closestDistance = distance;
			}
		}
		return closest;
	}
}

//
// Python wrapper class for CvMap
//

CyMap::CyMap()
	: m_pMap(&GC.getMap())
{ }

CyMap::CyMap(MapTypes eMap)
	: m_pMap(&GC.getMapByIndex(eMap))
{ }

int CyMap::getType()
{
	return m_pMap ? m_pMap->getType() : NO_MAP;
}

CyMap& CyMap::operator=(CvMap& kMap)
{
	m_pMap = &kMap;
	return *this;
}

bool CyMap::plotsInitialized() const
{
	return m_pMap->plotsInitialized();
}

bool CyMap::viewportsEnabled()
{
	return GC.viewportsEnabled();
}

int	CyMap::getViewportWidth()
{
	return GC.getCurrentViewport()->getGridWidth();
}

int	CyMap::getViewportHeight()
{
	return GC.getCurrentViewport()->getGridHeight();
}

namespace
{
	bool viewportClientWindow(HWND& window, RECT& client)
	{
		window = GetForegroundWindow();
		DWORD process = 0;
		return window && GetWindowThreadProcessId(window, &process)
			&& process == GetCurrentProcessId() && GetClientRect(window, &client);
	}

	bool viewportMousePosition(POINT& cursor)
	{
		HWND window;
		RECT client;
		return viewportClientWindow(window, client) && GetCursorPos(&cursor)
			&& ScreenToClient(window, &cursor)
			&& cursor.x >= client.left && cursor.x < client.right
			&& cursor.y >= client.top && cursor.y < client.bottom;
	}
}

python::tuple CyMap::getViewportMousePosition() const
{
	// Capture input pixels in the UI callback; no scene raycast is needed here.
	POINT cursor;
	if (!viewportMousePosition(cursor)) return python::make_tuple(-1, -1);
	return python::make_tuple(cursor.x, cursor.y);
}

CyPlot* CyMap::pickViewportPlot(int x, int y) const
{
	// Resolve in gameUpdate, when the current scene is ready for picking.
	if (m_pMap != &GC.getMap() || !m_pMap->plotsInitialized()
		|| !GC.getGame().isFinalInitialized() || isMidSwitch() || !Win32::isRenderWindowReady()
		|| GC.getCurrentViewport()->hasPendingAction()
		|| GC.getCurrentViewport()->getTransformType() != VIEWPORT_TRANSFORM_TYPE_WINDOW)
	{
		return NULL;
	}
	HWND window;
	RECT client;
	if (!viewportClientWindow(window, client)
		|| x < client.left || x >= client.right
		|| y < client.top || y >= client.bottom) return NULL;

	NiPoint3 worldPoint;
	CvPlot* const plot = gDLL->getEngineIFace()->pickPlot(x, y, worldPoint);
	return plot && plot->isInViewport() ? new CyPlot(plot) : NULL;
}

CyPlot* CyMap::getPlotUnderMouse() const
{
	// The EXE can retain getMouseOverPlot() across viewport/camera changes.
	POINT cursor;
	return viewportMousePosition(cursor) ? pickViewportPlot(cursor.x, cursor.y) : NULL;
}


int	CyMap::getMapXFromViewportX(int iX)
{
	return GC.getCurrentViewport()->getMapXFromViewportX(iX);
}

int	CyMap::getMapYFromViewportY(int iY)
{
	return GC.getCurrentViewport()->getMapYFromViewportY(iY);
}

int	CyMap::getViewportXFromMapX(int iX)
{
	return GC.getCurrentViewport()->getViewportXFromMapX(iX);
}

int	CyMap::getViewportYFromMapY(int iY)
{
	return GC.getCurrentViewport()->getViewportYFromMapY(iY);
}

bool CyMap::isInViewport(int iX, int iY)
{
	return GC.getCurrentViewport()->isInViewport(iX, iY);
}

bool CyMap::navigateFromMinimap(int x, int y)
{
	return m_pMap == &GC.getMap() && GC.getCurrentViewport()->navigateFromMinimap(x, y);
}

bool CyMap::hasPendingMinimapNavigation() const
{
	return m_pMap == &GC.getMap() && GC.getCurrentViewport()->hasPendingMinimapNavigation();
}

python::tuple CyMap::getViewportMinimapView() const
{
	const CvViewport* const viewport = GC.getCurrentViewport();
	int x, y;
	viewport->getMapOffset(x, y);
	const CvPlot* const camera = gDLL->getInterfaceIFace()->getLookAtPlot();
	const bool hasCamera = camera && viewport->isInViewport(camera->getX(), camera->getY());
	return python::make_tuple(x, y, viewport->getGridWidth(), viewport->getGridHeight(),
		hasCamera ? camera->getX() : -1, hasCamera ? camera->getY() : -1);
}

python::tuple CyMap::getMinimapCameraBounds() const
{
	// Scene picking must run in gameUpdate, outside the EXE's GUI projection.
	const CvViewport* const viewport = GC.getCurrentViewport();
	HWND window;
	RECT client;
	if (m_pMap != &GC.getMap() || !m_pMap->plotsInitialized()
		|| !GC.getGame().isFinalInitialized() || isMidSwitch() || !Win32::isRenderWindowReady()
		|| !viewport || viewport->hasPendingAction() || viewport->getTransformType() != VIEWPORT_TRANSFORM_TYPE_WINDOW
		|| !viewportClientWindow(window, client) || client.right < 5 || client.bottom < 5)
	{
		return python::tuple();
	}
	const CvPlot* const camera = gDLL->getInterfaceIFace()->getLookAtPlot();
	if (!camera || !camera->isInViewport()) return python::tuple();
	float periodX, periodY;
	gDLL->getEngineIFace()->GetLandscapeGameDimensions(periodX, periodY);
	if (periodX <= 0 || periodY <= 0) return python::tuple();
	const float cellX = periodX / viewport->getGridWidth();
	const float cellY = periodY / viewport->getGridHeight();
	const float anchorX = camera->getX() + 0.5f, anchorY = camera->getY() + 0.5f;
	float left = FLT_MAX, bottom = FLT_MAX, right = -FLT_MAX, top = -FLT_MAX;
	int hits = 0;
	for (int row = 0; row < 5; ++row)
	{
		for (int col = 0; col < 5; ++col)
		{
			NiPoint3 point;
			const CvPlot* const plot = gDLL->getEngineIFace()->pickPlot(
				col * (client.right - 1) / 4, row * (client.bottom - 1) / 4, point);
			if (!plot || !plot->isInViewport()) continue;
			const float sceneX = (point.x + periodX * 0.5f) / cellX;
			const float sceneY = (point.y + periodY * 0.5f) / cellY;
			float x = plot->getX() + sceneX - std::floor(sceneX);
			float y = plot->getY() + sceneY - std::floor(sceneY);
			if (m_pMap->isWrapX()) x -= std::floor((x - anchorX) / m_pMap->getGridWidth() + 0.5f) * m_pMap->getGridWidth();
			if (m_pMap->isWrapY()) y -= std::floor((y - anchorY) / m_pMap->getGridHeight() + 0.5f) * m_pMap->getGridHeight();
			left = std::min(left, x); right = std::max(right, x);
			bottom = std::min(bottom, y); top = std::max(top, y);
			++hits;
		}
	}
	if (hits < 4 || left >= right || bottom >= top) return python::tuple();
	return python::make_tuple(left, bottom, right, top);
}

void CyMap::resetViewportMinimap()
{
	for (int i = 0; i < NUM_MAPS; ++i)
	{
		minimapMemory[i].team = NO_TEAM;
		std::vector<uint16_t>().swap(minimapMemory[i].colors);
	}
}

python::str CyMap::getViewportMinimapColors(int team) const
{
	if (team < 0 || team != GC.getGame().getActiveTeam() || m_pMap != &GC.getMap()
		|| !m_pMap->plotsInitialized() || m_pMap->getType() == NO_MAP
		|| GC.getNumColorInfos() >= minimapWaterFogMask)
	{
		return python::str();
	}

	const TeamTypes activeTeam = static_cast<TeamTypes>(team);
	const int black = GC.getInfoTypeForString("COLOR_BLACK");
	const int cityColor = GC.getInfoTypeForString("COLOR_WHITE");
	const int fogCityColor = GC.getInfoTypeForString("COLOR_LIGHT_GREY");
	const int land = GC.getInfoTypeForString("COLOR_PLAYER_DARK_GREEN");
	const int fogLand = GC.getInfoTypeForString("COLOR_PLAYER_DARK_DARK_GREEN");
	const int highland = GC.getInfoTypeForString("COLOR_PLAYER_LIGHT_BROWN");
	const int fogHighland = GC.getInfoTypeForString("COLOR_CITY_BROWN");
	const int coast = GC.getInfoTypeForString("COLOR_STEELBLUE_4");
	const int fogCoast = coast | minimapWaterFogMask;
	const int ocean = GC.getInfoTypeForString("COLOR_CITY_BLUE");
	const int fogOcean = ocean | minimapWaterFogMask;
	// Space maps use land plots for empty space as well as for planetary surfaces.
	const char* const spaceBackgroundTypes[] = {
		"TERRAIN_NONE", "TERRAIN_ORBIT", "TERRAIN_CISLUNAR_SPACE", "TERRAIN_INNER_SOLAR_SYSTEM",
		"TERRAIN_OUTER_SOLAR_SYSTEM", "TERRAIN_TRANSNEPTUNIAN_SPACE", "TERRAIN_TRANSTELLAR_SPACE",
		"TERRAIN_ORION_ARM", "TERRAIN_MILKY_WAY", "TERRAIN_LOCAL_GROUP", "TERRAIN_VIRGO_SUPERCLUSTER",
		"TERRAIN_OBSERVABLE_UNIVERSE", "TERRAIN_INTERGALACTIC_VOID", "TERRAIN_DISTANT_COSMOS", "TERRAIN_HYPERSPACE"
	};
	std::vector<bool> spaceBackground(GC.getNumTerrainInfos(), false);
	foreach_(const char* type, spaceBackgroundTypes)
	{
		const int terrain = GC.getInfoTypeForString(type, true);
		if (terrain >= 0 && terrain < GC.getNumTerrainInfos())
		{
			spaceBackground[terrain] = true;
		}
	}
	const int count = m_pMap->numPlots();
	MinimapMemory& memory = minimapMemory[m_pMap->getType()];
	if (memory.team != activeTeam || memory.colors.size() != static_cast<size_t>(count))
	{
		memory.team = activeTeam;
		memory.colors.assign(count, unknownMinimapColor);
	}
	int playerColors[MAX_PLAYERS];
	int playerFogColors[MAX_PLAYERS];
	std::fill_n(playerColors, MAX_PLAYERS, -1);
	std::fill_n(playerFogColors, MAX_PLAYERS, -1);
	// Reserve unused palette slots in the private cache for last-seen minor
	// owners. Their colors can change without seeing the plot again.
	const int ownerBase = GC.getNumColorInfos();
	const bool rememberMinors = GC.getGame().isOption(GAMEOPTION_START_AS_BARBARIANS)
		&& ownerBase + MAX_PC_PLAYERS <= minimapWaterFogMask;
	std::string pixels(count * 2, '\0');
	for (int index = 0; index < count; ++index)
	{
		const CvPlot& plot = *m_pMap->plotByIndex(index);
		// Revealed space can also be black. Keep unexplored plots distinct for minimap scaling.
		int color = unknownMinimapColor;
		uint16_t& known = memory.colors[index];
		if (!plot.isRevealed(activeTeam, false))
		{
			known = unknownMinimapColor;
		}
		else
		{
			const bool visible = plot.isVisible(activeTeam, false);
			if (visible || known == unknownMinimapColor)
			{
				int fogColor;
				const CvCity* city = plot.getPlotCity();
				const PlayerTypes owner = plot.getRevealedOwner(activeTeam, false);
				const TerrainTypes terrain = plot.getTerrainType();
				if (city && city->isRevealed(activeTeam, false))
				{
					color = cityColor;
					fogColor = fogCityColor;
				}
				else if (plot.isWater())
				{
					const bool shallow = terrain != NO_TERRAIN && GC.getTerrainInfo(terrain).getDistanceToLand() <= 2;
					color = shallow ? coast : ocean;
					fogColor = shallow ? fogCoast : fogOcean;
				}
				else
				{
					const bool raised = plot.isHills() || plot.isPeak();
					const bool emptySpace = terrain != NO_TERRAIN && spaceBackground[terrain];
					color = emptySpace ? black : (raised ? highland : land);
					fogColor = emptySpace ? black : (raised ? fogHighland : fogLand);
					if (owner >= 0 && owner < MAX_PLAYERS)
					{
						int& ownerColor = playerColors[owner];
						if (ownerColor < 0)
						{
							const PlayerColorTypes playerColor = GET_PLAYER(owner).getPlayerColor();
							if (playerColor != NO_PLAYERCOLOR)
							{
								ownerColor = GC.getPlayerColorInfo(playerColor).getColorTypePrimary();
								if (ownerColor >= 0)
								{
									playerFogColors[owner] = minimapFogColor(ownerColor, cityColor, fogCityColor);
								}
							}
						}
						if (ownerColor >= 0)
						{
							color = ownerColor;
							fogColor = rememberMinors && GET_PLAYER(owner).usesBarbarianAppearance()
								? ownerBase + owner : playerFogColors[owner];
						}
					}
				}
				known = static_cast<uint16_t>(fogColor);
			}
			if (!visible)
			{
				color = known;
				if (rememberMinors && known >= ownerBase && known < ownerBase + MAX_PC_PLAYERS)
				{
					const PlayerTypes owner = (PlayerTypes)(known - ownerBase);
					int& fog = playerFogColors[owner];
					if (fog < 0)
					{
						const PlayerColorTypes playerColor = GET_PLAYER(owner).getPlayerColor();
						fog = playerColor == NO_PLAYERCOLOR ? fogLand :
							minimapFogColor(GC.getPlayerColorInfo(playerColor).getColorTypePrimary(), cityColor, fogCityColor);
					}
					color = fog;
				}
			}
		}
		pixels[index * 2] = static_cast<char>(color & 0xff);
		pixels[index * 2 + 1] = static_cast<char>((color >> 8) & 0xff);
	}
	return python::str(pixels.data(), pixels.size());
}

void CyMap::setViewportActionState(ViewportDeferredActionState newState)
{
	GC.getCurrentViewport()->setActionState(newState);
}

bool CyMap::isMidSwitch() const
{
	return CvMap::m_bSwitchInProgress;
}

void CyMap::closeAdvisor(int advisorWidth, int iMinimapLeft, int iMinimapRight, int iMinimapTop, int iMinimapBottom)
{
	GC.getCurrentViewport()->closeAdvisor(advisorWidth, iMinimapLeft, iMinimapRight, iMinimapTop, iMinimapBottom);
}

void CyMap::bringIntoView(int iX, int iY, bool bLookAt, bool bForceCenter, bool bDisplayCityScreen, bool bSelectCity, bool bAddSelectedCity)
{
	GC.getCurrentViewport()->bringIntoView(iX, iY, NULL, bForceCenter, bDisplayCityScreen, bSelectCity, bAddSelectedCity);
}

void CyMap::erasePlots()
{
	if (m_pMap)
		m_pMap->erasePlots();
}

void CyMap::setRevealedPlots(int /*TeamTypes*/ eTeam, bool bNewValue, bool bTerrainOnly)
{
	if (m_pMap)
		m_pMap->setRevealedPlots((TeamTypes) eTeam, bNewValue, bTerrainOnly);
}

void CyMap::resetRevealedPlots(int /*TeamTypes*/ eTeam)
{
	if (m_pMap)
		m_pMap->resetRevealedPlots((TeamTypes)eTeam);
}

void CyMap::setAllPlotTypes(int /*PlotTypes*/ ePlotType)
{
	if (m_pMap)
		m_pMap->setAllPlotTypes((PlotTypes) ePlotType);
}


void CyMap::verifyUnitValidPlot()
{
	if (m_pMap)
		m_pMap->verifyUnitValidPlot();
}

void CyMap::updateVisibility()
{
	if (m_pMap)
		m_pMap->updateVisibility();
}

CyPlot* CyMap::syncRandPlot(int iFlags, int iArea, int iMinUnitDistance, int iTimeout)
{
	return m_pMap ? new CyPlot(m_pMap->syncRandPlot(iFlags, iArea, iMinUnitDistance, iTimeout)) : NULL;
}

CyArea* CyMap::findBiggestArea(bool bWater)
{
	CvArea* area = m_pMap->findBiggestArea(bWater);
	return area ? new CyArea(area) : NULL;
}

int CyMap::getMapFractalFlags()
{
	return m_pMap ? m_pMap->getMapFractalFlags() : -1;
}

bool CyMap::isPlot(int iX, int iY)
{
	return m_pMap ? m_pMap->isPlot(iX, iY) : false;
}

int CyMap::numPlots()
{
	return m_pMap ? m_pMap->numPlots() : -1;
}

int CyMap::plotNum(int iX, int iY)
{
	return m_pMap ? m_pMap->plotNum(iX, iY) : -1;
}

int CyMap::plotX(int iIndex)
{
	return m_pMap ? m_pMap->plotX(iIndex) : -1;
}

int CyMap::plotY(int iIndex)
{
	return m_pMap ? m_pMap->plotY(iIndex) : -1;
}

int CyMap::getGridWidth()
{
	return m_pMap->getGridWidth();
}

int CyMap::getGridHeight()
{
	return m_pMap->getGridHeight();
}

int CyMap::getLandPlots()
{
	return m_pMap ? m_pMap->getLandPlots() : -1;
}

int CyMap::getOwnedPlots()
{
	return m_pMap ? m_pMap->getOwnedPlots() : -1;
}

int CyMap::getTopLatitude()
{
	return m_pMap ? m_pMap->getTopLatitude() : -1;
}

int CyMap::getBottomLatitude()
{
	return m_pMap ? m_pMap->getBottomLatitude() : -1;
}

int CyMap::getNextRiverID()
{
	return m_pMap ? m_pMap->getNextRiverID() : -1;
}

void CyMap::incrementNextRiverID()
{
	if (m_pMap)
		m_pMap->incrementNextRiverID();
}

bool CyMap::isWrapX()
{
	return m_pMap ? m_pMap->isWrapX() : false;
}

bool CyMap::isWrapY()
{
	return m_pMap ? m_pMap->isWrapY() : false;
}

std::wstring CyMap::getMapScriptName()
{
	return GC.getInitCore().getMapScriptName().GetCString();
}

WorldSizeTypes CyMap::getWorldSize()
{
	return m_pMap ? m_pMap->getWorldSize() : NO_WORLDSIZE;
}

ClimateTypes CyMap::getClimate()
{
	return m_pMap ? m_pMap->getClimate() : NO_CLIMATE;
}

SeaLevelTypes CyMap::getSeaLevel()
{
	return m_pMap ? m_pMap->getSeaLevel() : NO_SEALEVEL;
}

int CyMap::getNumCustomMapOptions()
{
	return m_pMap ? m_pMap->getNumCustomMapOptions() : 0;
}

CustomMapOptionTypes CyMap::getCustomMapOption(int iOption)
{
	return m_pMap ? m_pMap->getCustomMapOption(iOption) : NO_CUSTOM_MAPOPTION;
}

int CyMap::getNumBonuses(int /* BonusTypes */ eIndex)
{
	return m_pMap ? m_pMap->getNumBonuses((BonusTypes)eIndex) : -1;
}

int CyMap::getNumBonusesOnLand(int /* BonusTypes */ eIndex)
{
	return m_pMap ? m_pMap->getNumBonusesOnLand((BonusTypes)eIndex) : -1;
}

python::list CyMap::plots() const
{
	PROFILE_EXTRA_FUNC();
	python::list list = python::list();

	for (int i = 0, numPlots = m_pMap->numPlots(); i < numPlots; i++)
	{
		list.append(CyPlot(m_pMap->plotByIndex(i)));
	}
	return list;
}

python::list CyMap::getUnownedBorderPlotIndices(int player, bool water) const
{
	python::list result;
	if (!m_pMap || player < 0 || player >= MAX_PLAYERS) return result;
	const std::vector<int>& indices = m_pMap->getUnownedBorderPlotIndices((PlayerTypes)player, water);
	for (size_t i = 0; i < indices.size(); ++i) result.append(indices[i]);
	return result;
}

CyPlot* CyMap::plotByIndex(int iIndex)
{
	return m_pMap ? new CyPlot(m_pMap->plotByIndex(iIndex)) : NULL;
}

//
// static version
//
CyPlot* CyMap::sPlotByIndex(int iIndex)
{
	if (m_pMap && m_pMap->plotByIndex(iIndex))
	{
		static CyPlot plot;
		plot.setPlot(m_pMap->plotByIndex(iIndex));
		return &plot;
	}
	return NULL;
}

CyPlot* CyMap::plot(int iX, int iY)
{
	if (m_pMap->plot(iX, iY))
	{
		return new CyPlot(m_pMap->plot(iX, iY));
	}
	return NULL;
}

//
// static version
//
CyPlot* CyMap::sPlot(int iX, int iY)
{
	static CyPlot p;
	p.setPlot(m_pMap->plot(iX, iY));
	return &p;
}

CyPlot* CyMap::pointToPlot(float fX, float fY)
{
	return m_pMap ? new CyPlot(m_pMap->pointToPlot(fX, fY)) : NULL;
}

int CyMap::getNumAreas()
{
	return m_pMap ? m_pMap->getNumAreas() : -1;
}

int CyMap::getNumLandAreas()
{
	return m_pMap ? m_pMap->getNumLandAreas() : -1;
}

CyArea* CyMap::getArea(int iID)
{
	return m_pMap ? new CyArea(m_pMap->getArea(iID)) : NULL;
}

python::list CyMap::areas() const
{
	PROFILE_EXTRA_FUNC();
	python::list list = python::list();

	foreach_(CvArea* area, m_pMap->areas())
	{
		list.append(CyArea(area));
	}
	return list;
}

void CyMap::recalculateAreas()
{
	if (m_pMap)
		m_pMap->recalculateAreas();
}

void CyMap::resetPathDistance()
{
	if (m_pMap)
		m_pMap->resetPathDistance();
}

int CyMap::calculatePathDistance(const CyPlot* pSource, const CyPlot* pDest) const
{
	return m_pMap ? m_pMap->calculatePathDistance(pSource->getPlot(), pDest->getPlot()) : -1;
}

void CyMap::rebuild(int iGridW, int iGridH, int iTopLatitude, int iBottomLatitude, bool bWrapX, bool bWrapY, WorldSizeTypes eWorldSize, ClimateTypes eClimate, SeaLevelTypes eSeaLevel, int iNumCustomMapOptions, CustomMapOptionTypes * aeCustomMapOptions)
{
	if (m_pMap)
		m_pMap->rebuild(iGridW, iGridH, iTopLatitude, iBottomLatitude, bWrapX, bWrapY, eWorldSize, eClimate, eSeaLevel, iNumCustomMapOptions, aeCustomMapOptions);
}

void CyMap::regenerateGameElements()
{
	if (m_pMap)
	{
		CvMapGenerator* pMapGen = &CvMapGenerator::GetInstance();
		pMapGen->eraseRivers();
		pMapGen->eraseFeatures();
		pMapGen->eraseBonuses();
		pMapGen->eraseGoodies();
		pMapGen->addGameElements();
	}
}

void CyMap::updateFog()
{
	if (m_pMap)
	{
		m_pMap->updateFog();
	}
}

void CyMap::updateMinimapColor()
{
	if (m_pMap)
	{
		m_pMap->updateMinimapColor();
	}
}

void CyMap::updateMinOriginalStartDist(const CyArea* pArea)
{
	if (m_pMap)
	{
		m_pMap->updateMinOriginalStartDist(pArea->getArea());
	}
}


bool CyMap::generatePathForHypotheticalUnit(const CyPlot* pFrom, const CyPlot* pTo, int ePlayer, int eUnit, int iFlags, int iMaxTurns) const
{
	return CvSelectionGroup::getPathGenerator()->generatePathForHypotheticalUnit(pFrom->getPlot(), pTo->getPlot(), (PlayerTypes)ePlayer, (UnitTypes)eUnit, iFlags, iMaxTurns);
}

int CyMap::getLastPathStepNum() const
{
	PROFILE_EXTRA_FUNC();
	// length of the path is not the number of steps so we have to count
	CvPath::const_iterator it = CvSelectionGroup::getPathGenerator()->getLastPath().begin();
	int i = 0;
	while (it.plot())
	{
		i++;
		++it;
	}
	return i;
}

CyPlot* CyMap::getLastPathPlotByIndex(int index) const
{
	PROFILE_EXTRA_FUNC();
	// we can only start from the beginning if we don't want to expose the iterator to Python
	CvPath::const_iterator it = CvSelectionGroup::getPathGenerator()->getLastPath().begin();
	for (int i = 0; i < index; i++)
		++it;
	if (it.plot())
	{
		return new CyPlot(it.plot());
	}
	return NULL;
}

void CyMap::moveUnitToMap(const CyUnit* unit, int numTravelTurns)
{
	m_pMap->moveUnitToMap(*unit->getUnit(), numTravelTurns);
}

void CyMap::setClimateZone(const int y, const ClimateZoneTypes eClimate)
{
	m_pMap->setClimateZone(y, eClimate);
}
