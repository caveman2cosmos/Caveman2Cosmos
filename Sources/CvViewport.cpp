
#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvCity.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvDLLUtilityIFaceBase.h"
#include "CvGameAI.h"
#include "CvGlobals.h"
#include "CvInfos.h"
#include "CvMap.h"
#include "CvMessageControl.h"
#include "CvPlot.h"
#include "CvPython.h"
#include "CvSelectionGroup.h"
#include "CvUnit.h"
#include "CvViewport.h"
#include "CvPlayerAI.h"
#include "Win32.h"
#include "ViewportUnitIndicatorGuard.h"
#include "ViewportUnitIndicatorReturn.h"
#include "OffscreenInterfacePath.inl"

namespace
{
	struct BrowsingSelection
	{
		const CvViewport* viewport;
		int turn;
		bool airlift;
		std::vector<IDInfo> units;
		BrowsingSelection() : viewport(NULL), turn(-1), airlift(false) {}
	} browsingSelection;

	bool installViewportIndicatorGuard()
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
			for (unsigned int offset=0;offset+ViewportUnitIndicatorGuard::ExitOffset+4<=size;++offset)
			{
				BYTE* const candidate = image+start+offset;
				if (!ViewportUnitIndicatorGuard::matches(candidate)) continue;
				if (function) return false; // Never patch an ambiguous/unsupported executable.
				function=candidate;
			}
		}
		if (!function) return false;
		BYTE* const stub = static_cast<BYTE*>(VirtualAlloc(NULL,64,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
		if (!stub) return false;
		const ViewportUnitIndicatorGuard::Plan patch = ViewportUnitIndicatorGuard::plan(
			reinterpret_cast<unsigned int>(function),reinterpret_cast<unsigned int>(stub));
		memcpy(stub,&patch.code[0],patch.code.size());
		DWORD previous;
		if (!VirtualProtect(stub,patch.code.size(),PAGE_EXECUTE_READ,&previous)
			|| !FlushInstructionCache(GetCurrentProcess(),stub,patch.code.size()))
		{
			VirtualFree(stub,0,MEM_RELEASE);return false;
		}
		BYTE* const site = function+ViewportUnitIndicatorGuard::HookOffset;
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
		return true;
#else
		return false;
#endif
	}

	bool installViewportIndicatorGuardWithLogging()
	{
		const bool guarded = installViewportIndicatorGuard();
		if (!guarded && GC.isENABLE_NATIVE_EXE_PATCHES())
		{
			OutputDebugString("C2C: ViewportUnitIndicatorGuard failed to install -- native unit-indicator crash workaround NOT applied for this EXE build.\n");
		}
		return guarded;
	}

	bool viewportIndicatorGuardReady()
	{
		static const bool guarded = installViewportIndicatorGuardWithLogging();
		return guarded;
	}

#if defined(_M_IX86)
	// VC71 cannot name a free __thiscall pointer. One fastcall argument
	// uses the same ECX receiver and zero stack arguments as this native method.
	typedef bool (__fastcall *IndicatorClick)(void*);
	IndicatorClick originalIndicatorClick = NULL;
	bool __fastcall returnFromViewportIndicator(void* indicator, void*)
	{
		const CvUnit* const selected = gDLL->getInterfaceIFace()->getHeadSelectedUnit();
		const CvUnit* const indicated = *reinterpret_cast<const CvUnit* const*>(
			reinterpret_cast<const BYTE*>(indicator) + ViewportUnitIndicatorReturn::UnitOffset);
		// Other indicators retain their native action. Never dereference an
		// unverified native unit field, or mutate the scene on the widget stack.
		if (selected && indicated == selected && GC.getCurrentViewport()->queueReturnToSelection(selected)) return true;
		return originalIndicatorClick(indicator);
	}
	#endif

	bool installViewportIndicatorReturn()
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
			for (unsigned int offset=0; offset+ViewportUnitIndicatorReturn::ClickSize<=size; ++offset)
				if (ViewportUnitIndicatorReturn::matches(image+start+offset))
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
			for (unsigned int offset=(ViewportUnitIndicatorReturn::ClickSlot+1)*sizeof(DWORD); offset+sizeof(DWORD)<=size; offset+=sizeof(DWORD))
			{
				DWORD* const candidate = reinterpret_cast<DWORD*>(image+start+offset);
				if (*candidate != reinterpret_cast<DWORD>(function)) continue;
				const DWORD locator = candidate[-static_cast<int>(ViewportUnitIndicatorReturn::ClickSlot)-1];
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
		*entry = reinterpret_cast<DWORD>(&returnFromViewportIndicator);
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

	bool tryInstallViewportIndicatorReturn()
	{
		const bool installed = GC.isENABLE_NATIVE_EXE_PATCHES() && viewportIndicatorGuardReady() && installViewportIndicatorReturn();
		if (!installed && GC.isENABLE_NATIVE_EXE_PATCHES())
		{
			OutputDebugString("C2C: ViewportUnitIndicatorReturn failed to install -- click-to-recenter on offscreen unit indicators NOT applied for this EXE build.\n");
		}
		return installed;
	}

	bool tryInstallOffscreenInterfacePath()
	{
		const bool installed = GC.isENABLE_NATIVE_EXE_PATCHES() && OffscreenInterfacePath::install();
		if (!installed && GC.isENABLE_NATIVE_EXE_PATCHES())
		{
			OutputDebugString("C2C: OffscreenInterfacePath failed to install -- offscreen pathfinding preview NOT applied for this EXE build.\n");
		}
		return installed;
	}

}


CvViewport::CvViewport(CvMap* pMap)
	: m_pMap(pMap)
	, m_iXOffset(0)
	, m_iYOffset(0)
	, m_iXSize(0)
	, m_iYSize(0)
	, m_transformType(VIEWPORT_TRANSFORM_TYPE_WINDOW)
	, m_pLookatPlot(NULL)
	, m_minimapNavigation(false)
	, m_minimapBrowsing(false)
	, m_minimapBrowsingSinceTick(0)
	, m_pendingMinimapX(-1)
	, m_pendingMinimapY(-1)
	, m_inhibitSelection(false)
	, m_bDisplayCityScreen(false)
	, m_bSelectCity(false)
	, m_bAddSelectedCity(false)
	, m_state(VIEWPORT_ACTION_STATE_NONE)
//	, m_countdown(0)
	, m_eSpoofHiddenGraphics(VIEWPORT_SPOOF_NONE)
	, m_spoofTransitionStartTickCount(0)
{
	resizeForMap();

	m_mode = VIEWPORT_MODE_UNINITIALIZED;
}

CvViewport::~CvViewport()
{
	clearBrowsingSelection();
}

void CvViewport::setMapOffset(int iX, int iY)
{
	m_iXOffset = iX;
	m_iYOffset = iY;

	m_mode = VIEWPORT_MODE_INITIALIZED;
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
	// Native indicators may visit selected unit handles without a loaded model.
	static const bool returnInstalled = tryInstallViewportIndicatorReturn();
	(void)returnInstalled;
	static const bool pathInstalled = tryInstallOffscreenInterfacePath();
	(void)pathInstalled;
	if (m_pMap->getGridWidth() > 0 && !GC.bugInitCalled())
	{
		//	Force-load the main interface BUG module so we can get at the viewport BUG settings
		Cy::call("CvAppInterface", "initBUG");
	}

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
}

void CvViewport::bringIntoView(int iX, int iY, const CvUnit* pSelectionUnit, bool bForceCenter, bool bDisplayCityScreen, bool bSelectCity, bool bAddSelectedCity)
{
	m_minimapNavigation = false;
	m_minimapSelectedCity.reset();
	stopMinimapBrowsing();
	m_pLookatPlot = m_pMap->plot(iX, iY);
	//OutputDebugString(CvString::format("bringIntoView: x=%d, y=%d\n", iX, iY).c_str());

	if (pSelectionUnit != NULL && !pSelectionUnit->isDead())
	{
		m_preservedHeadSelectedUnitId = pSelectionUnit->getIDInfo();
	}

	m_bDisplayCityScreen = bDisplayCityScreen;
	m_bSelectCity = bSelectCity;
	m_bAddSelectedCity = bAddSelectedCity;
	if ( m_transformType != VIEWPORT_TRANSFORM_TYPE_WINDOW || !isInViewport(iX, iY, GC.getVIEWPORT_FOCUS_BORDER()) || bForceCenter)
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
	if (hasPendingAction())
	{
		m_pendingMinimapX = x;
		m_pendingMinimapY = y;
		return true;
	}
	m_pendingMinimapX = m_pendingMinimapY = -1;
	if (isInViewport(x, y))
	{
		gDLL->getInterfaceIFace()->lookAt(m_pMap->plot(x, y)->getPoint(), CAMERALOOKAT_NORMAL);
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
		browsingSelection.airlift = false;
	}
}

void CvViewport::captureBrowsingSelection()
{
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	const CvUnit* const head = ui->getHeadSelectedUnit();
	if (!head)
	{
		// A second jump can start before the next selection update after cancel.
		if (browsingSelection.viewport == this && ui->getInterfaceMode() != INTERFACEMODE_AIRLIFT)
			browsingSelection.airlift = false;
		return;
	}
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
	browsingSelection.airlift = ui->getInterfaceMode() == INTERFACEMODE_AIRLIFT;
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

CvUnit* CvViewport::getBrowsingHead() const
{
	if (browsingSelection.viewport != this || browsingSelection.units.empty()) return NULL;
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	const CvGame& game = GC.getGame();
	const PlayerTypes player = game.getActivePlayer();
	CvUnit* const head = ::getUnit(browsingSelection.units.front());
	if (GC.getCurrentViewport() != this || player == NO_PLAYER || !head || head->isDead()
		|| head->getOwner() != player || !GET_PLAYER(player).isHumanPlayer()
		|| !GET_PLAYER(player).isTurnActive() || game.getAIAutoPlay(player) > 0
		|| browsingSelection.turn != GC.getGame().getGameTurn() || ui->getHeadSelectedUnit() || ui->getHeadSelectedCity())
	{
		return NULL;
	}
	return head;
}

CvUnit* CvViewport::getBrowsingAirliftUnit() const
{
	return browsingSelection.airlift && m_minimapBrowsing && !m_inhibitSelection
		&& m_state == VIEWPORT_ACTION_STATE_NONE ? getBrowsingHead() : NULL;
}

void CvViewport::sendBrowsingAirlift(const CvPlot* target, int flags, bool shift)
{
	CvUnit* const head = getBrowsingAirliftUnit();
	if (!head || !target || !head->canAirliftAt(head->plot(), target->getX(), target->getY())) return;

	// Match the normal UI mission path, including selections that span groups.
	const std::vector<IDInfo> units = browsingSelection.units;
	bool regroup = head->getGroup()->getNumUnits() != (int)units.size();
	foreach_(const IDInfo& id, units)
	{
		const CvUnit* unit = ::getUnit(id);
		if (!unit || unit->isDead() || unit->plot() != head->plot()) return;
		if (unit->getGroup() != head->getGroup()) regroup = true;
	}
	clearBrowsingSelection();
	stopMinimapBrowsing();
	CvMessageControl& messages = CvMessageControl::getInstance();
	if (regroup)
	{
		foreach_(const IDInfo& id, units)
		{
			messages.sendJoinGroup(id.iID, id == units.front() ? FFreeList::INVALID_INDEX : head->getID());
		}
	}
	messages.sendPushMission(head->getID(), MISSION_AIRLIFT, target->getX(), target->getY(), flags, shift);
}

void CvViewport::restoreBrowsingSelection(bool finishedJump)
{
	if (browsingSelection.viewport != this || m_inhibitSelection || m_state != VIEWPORT_ACTION_STATE_NONE) return;
	CvDLLInterfaceIFaceBase* const ui = gDLL->getInterfaceIFace();
	CvUnit* const head = getBrowsingHead();
	if (!head)
	{
		// Never revive a dead selection, another player's unit, or a selection
		// superseded by a deliberate unit/city click during the transition.
		clearBrowsingSelection();
		return;
	}
	// Resume only once per jump. A later mode change is a deliberate cancel.
	if (!finishedJump && ui->getInterfaceMode() != INTERFACEMODE_AIRLIFT)
		browsingSelection.airlift = false;
	const bool airlift = browsingSelection.airlift && m_minimapBrowsing;
	// Native selection can query a missing viewport plot. Restore only the
	// targeting mode while the source remains outside the rendered area.
	if (!head->isInViewport())
	{
		if (airlift && finishedJump)
		{
			ui->setInterfaceMode(INTERFACEMODE_AIRLIFT);
			ui->setDirty(ColoredPlots_DIRTY_BIT, true);
			ui->setDirty(HighlightPlot_DIRTY_BIT, true);
		}
		return;
	}
	const PlayerTypes player = head->getOwner();
	const std::vector<IDInfo> units = browsingSelection.units;
	clearBrowsingSelection(); // Consume before callbacks into the native UI.
	if (!CvUnit::isRealEntity(head->getEntity())) head->reloadEntity(true);
	if (!CvUnit::isRealEntity(head->getEntity())) return;
	const bool inhibited = m_inhibitSelection;
	m_inhibitSelection = true;
	ui->selectionListPreChange();
	foreach_(const IDInfo& id, units)
	{
		CvUnit* unit = ::getUnit(id);
		if (!unit || unit->isDead() || unit->getOwner() != player) continue;
		if (!CvUnit::isRealEntity(unit->getEntity())) unit->reloadEntity(true);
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
	// This can re-assert m_minimapBrowsing after isMinimapBrowsingStale() force-cleared it
	// mid-transition; refresh the timestamp here too, or the stale check fires again next tick.
	if (m_minimapBrowsing) m_minimapBrowsingSinceTick = GetTickCount();
	if (airlift) ui->setInterfaceMode(INTERFACEMODE_AIRLIFT);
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
	m_minimapBrowsingSinceTick = GetTickCount();
}

void CvViewport::centerOnSelection()
{
	const CvUnit* pUnit = gDLL->getInterfaceIFace()->getHeadSelectedUnit();

	if ( pUnit != NULL )
	{
		bringIntoView( pUnit->getX(), pUnit->getY(), pUnit, true);
	}
}

void CvViewport::panToPlot(int x, int y)
{
	if (browsingSelection.viewport == this && browsingSelection.airlift && hasPendingAction())
		navigateFromMinimap(x, y);
	else if (gDLL->getInterfaceIFace()->getInterfaceMode() == INTERFACEMODE_AIRLIFT)
		browseToPlot(x, y);
	else
		bringIntoView(x, y, NULL, true);
}

void CvViewport::panLeft()
{
	int iNewCenterX = m_iXOffset - m_iXSize/2;

	if ( iNewCenterX < 0 )
	{
		if ( !m_pMap->isWrapX() )
		{
			iNewCenterX = 0;
		}
		else
		{
			iNewCenterX += m_pMap->getGridWidth();
		}
	}

	panToPlot(iNewCenterX, m_iYOffset + m_iYSize/2);
}

void CvViewport::panRight()
{
	int iNewCenterX = m_iXOffset + (3*m_iXSize)/2;

	if ( iNewCenterX >= m_pMap->getGridWidth() )
	{
		if ( !m_pMap->isWrapX() )
		{
			iNewCenterX = m_pMap->getGridWidth() - 1;
		}
		else
		{
			iNewCenterX -= m_pMap->getGridWidth();
		}
	}

	panToPlot(iNewCenterX, m_iYOffset + m_iYSize/2);
}

void CvViewport::panDown()
{
	int iNewCenterY = m_iYOffset - m_iYSize/2;

	if ( iNewCenterY < 0 )
	{
		if ( !m_pMap->isWrapY() )
		{
			iNewCenterY = 0;
		}
		else
		{
			iNewCenterY += m_pMap->getGridHeight();
		}
	}

	panToPlot(m_iXOffset + m_iXSize/2, iNewCenterY);
}

void CvViewport::panUp()
{
	int iNewCenterY = m_iYOffset + (3*m_iYSize)/2;

	if ( iNewCenterY >= m_pMap->getGridHeight() )
	{
		if ( !m_pMap->isWrapY() )
		{
			iNewCenterY = m_pMap->getGridHeight() - 1;
		}
		else
		{
			iNewCenterY -= m_pMap->getGridHeight();
		}
	}

	panToPlot(m_iXOffset + m_iXSize/2, iNewCenterY);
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
	stopMinimapBrowsing();
	m_minimapNavigation = false;
	m_pendingMinimapX = m_pendingMinimapY = -1;
	m_minimapSelectedCity.reset();
	OutputDebugString("Reseting Viewport: Start\n");
	m_pMap->reset(pInitData);
	OutputDebugString("Reseting Viewport: End\n");
}

void CvViewport::beforeSwitch()
{
	m_pMap->beforeSwitch();
}

void CvViewport::afterSwitch()
{
	setSpoofHiddenGraphics(VIEWPORT_SPOOF_ALL_UNREVEALED);

	m_pMap->afterSwitch();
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

//	Process the current action state (which may include transitioning to another state)
void CvViewport::processActionState()
{
	// Never mutate the native scene while the render window is resetting.
	if (GC.IsGraphicsInitialized() && GC.getGame().isFinalInitialized() && !Win32::isRenderWindowReady()) return;
	PROFILE_EXTRA_FUNC();
	// The isInViewport() checks below resolve visibility against GC.getCurrentViewport(), not 'this',
	// so this must only run on the current viewport. The sole caller (CvGame) already guarantees it;
	// enforce the invariant rather than leaving it implicit (same class as the CvMap current-map default bug).
	FAssertMsg(this == GC.getCurrentViewport(), "processActionState run on a non-current viewport - isInViewport() checks would resolve against the wrong one");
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

	const bool finishedJump = m_minimapNavigation && m_state == VIEWPORT_ACTION_STATE_SET_LOOKAT;
	switch(m_state)
	{
	case VIEWPORT_ACTION_STATE_NONE:
		if (m_pendingMinimapX >= 0)
		{
			const int x = m_pendingMinimapX, y = m_pendingMinimapY;
			m_pendingMinimapX = m_pendingMinimapY = -1;
			navigateFromMinimap(x, y);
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
		if ( m_mode == VIEWPORT_MODE_INITIALIZED )
		{
			beforeSwitch();
		}

		m_transformType = VIEWPORT_TRANSFORM_TYPE_WINDOW;

		// m_pLookatPlot can be NULL if bringIntoView was handed an off-map coordinate; skip
		// recentering instead of dereferencing it (the SET_LOOKAT case below guards the same way).
		if ( m_pLookatPlot != NULL )
		{
			setMapOffset(range((m_pLookatPlot->getX() - m_iXSize/2 + (m_pMap->isWrapX() ? m_pMap->getGridWidth() : 0))%m_pMap->getGridWidth(), 0, m_pMap->getGridWidth() - (m_pMap->isWrapX() ? 1 : m_iXSize)),
						 range((m_pLookatPlot->getY() - m_iYSize/2 + (m_pMap->isWrapY() ? m_pMap->getGridHeight() : 0))%m_pMap->getGridHeight(), 0, m_pMap->getGridHeight() - (m_pMap->isWrapY() ? 1 : m_iYSize)));
		}

		if ( m_mode == VIEWPORT_MODE_INITIALIZED )
		{
			afterSwitch();
		}

		m_inhibitSelection = true;
		setActionState(VIEWPORT_ACTION_STATE_BRING_INTO_VIEW_COMPLETE);
		break;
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
					gDLL->getInterfaceIFace()->addSelectedCity(city, false);
			}

			m_pMap->updateFlagSymbolsInternal(true);

			//m_countdown = 20;
			setActionState(VIEWPORT_ACTION_STATE_SET_SELECTION);
		}
		break;
	case VIEWPORT_ACTION_STATE_SET_LOOKAT:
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

			if ( !m_bDisplayCityScreen )
			{
				gDLL->getInterfaceIFace()->lookAt(m_pLookatPlot->getPoint(), CAMERALOOKAT_IMMEDIATE);
			}
		}

		m_bDisplayCityScreen = false;
		m_bSelectCity = false;
		m_bAddSelectedCity = false;
		m_minimapNavigation = false;

		setActionState(VIEWPORT_ACTION_STATE_NONE);
		break;
	case VIEWPORT_ACTION_STATE_SET_SELECTION:
		m_inhibitSelection = false;

		if (!m_minimapNavigation) GC.getGame().updateSelectionListInternal(0, false, false, true);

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
	restoreBrowsingSelection(finishedJump);
}

//	Transition to a new action state
void CvViewport::setActionState(ViewportDeferredActionState newState, bool bProcessImmediately)
{
	m_state = newState;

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
	//	Viewports never map unles they cover the entire map and the map wraps
	return (getGridWidth() == m_pMap->getGridWidth() ? m_pMap->isWrapX() : false);
}

bool CvViewport::isWrapY() const
{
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
	return m_pMap->plot(getMapXFromViewportX(iX), getMapYFromViewportY(iY));
}

CvPlot* CvViewport::pointToPlot(float fX, float fY) const
{
	return plot(pointXToPlotX(fX), pointYToPlotY(fY));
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
