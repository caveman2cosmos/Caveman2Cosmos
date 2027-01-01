// Native models retained across short camera reversals. Included by CvPlot.cpp.
#if defined(_WIN32) && defined(_M_IX86)
extern "C" void* _ReturnAddress(void);
#pragma intrinsic(_ReturnAddress)
#endif

namespace AdaptiveMapRendering
{
	static bool treeArt(const CvPlot& plot)
	{
		return plot.getFeatureType() != NO_FEATURE
			&& GC.getFeatureInfo(plot.getFeatureType()).getArtInfo()->getTileArtType() == TILE_ART_TYPE_TREES;
	}

	// Restrict native requests from both distance paging and direct visibility updates.
	static ECvPlotGraphics::type filterModels(const CvPlot& plot, ECvPlotGraphics::type graphics)
	{
		const ECvPlotGraphics::type lines = ECvPlotGraphics::ROUTE | ECvPlotGraphics::RIVER;
		if ((graphics & (lines | ECvPlotGraphics::FEATURE)) && outsideModels(plot))
		{
			graphics &= ~lines;
			if ((graphics & ECvPlotGraphics::FEATURE) && treeArt(plot))
				graphics &= ~ECvPlotGraphics::FEATURE;
		}
		return graphics;
	}

	// Keep the native controllers, including water flow and worked-resource
	// animations, detached from the scene. Storage is independent of map size.
	struct SavedModels
	{
		const CvPlot* plot;
		CvRiver* river;
		CvPlotBuilder* resource;
		int layout[10];

		void release()
		{
			if (river) gDLL->getRiverIFace()->destroy(river);
			if (resource) gDLL->getPlotBuilderIFace()->destroy(resource);
			river = NULL;
			resource = NULL;
			plot = NULL;
		}

		static bool describe(const CvPlot& p, int* state)
		{
			BonusTypes bonus;
			ImprovementTypes improvement;
			bool improved, worked, active;
			p.getVisibleBonusState(bonus, improved, worked);
			if (bonus == NO_BONUS) return false;
			p.getVisibleImprovementState(improvement, active);
			const PlayerTypes owner = p.getRevealedOwner(GC.getGame().getActiveTeam(), true);
			state[0] = bonus;
			state[1] = improvement;
			state[2] = improved | (worked << 1) | (active << 2) | (p.isIrrigationAvailable() << 3);
			state[3] = owner;
			state[4] = owner == NO_PLAYER ? -1 : GET_PLAYER(owner).getCurrentEra();
			state[5] = p.getRevealedRouteType(GC.getGame().getActiveTeam(), true);
			state[6] = p.getFeatureType();
			state[7] = p.getFeatureType() == NO_FEATURE ? 0 : p.getFeatureVariety();
			state[8] = p.isCity();
			state[9] = p.isRiver();
			return true;
		}
	};

	// Keep the most recently departed plots in a fixed-size ring.
	static const unsigned capacity = 128;
	static SavedModels saved[capacity];
	static unsigned cursor = 0;
	static bool haveSaved = false;
	static bool invalidated = false;

	static bool canRestore()
	{
		return haveSaved && !invalidated;
	}

	static SavedModels* findSaved(const CvPlot& plot)
	{
		for (unsigned i = 0; i < capacity; ++i)
			if (saved[i].plot == &plot && (saved[i].resource || saved[i].river)) return &saved[i];
		return NULL;
	}

	// Never reattach a river after its bed changed.
	static void invalidateModels()
	{
		invalidated = true;
	}

	void clearSavedModels()
	{
		invalidated = false;
		if (!haveSaved) return;
		for (unsigned i = 0; i < capacity; ++i) saved[i].release();
		haveSaved = false;
		cursor = 0;
	}

	static void saveModels(const CvPlot& plot, CvRiver*& river, CvPlotBuilder*& builder, bool clean)
	{
		CvDLLRiverIFaceBase* api = gDLL->getRiverIFace();
		const bool water = river && !api->IsHidden(river);
		int state[10];
		const bool bonus = clean && builder && plot.getBonusType() != NO_BONUS && SavedModels::describe(plot, state);
		if (!water && !bonus) return;
		if (invalidated) clearSavedModels();
		SavedModels* existing = findSaved(plot);
		SavedModels& entry = existing ? *existing : saved[cursor++ % capacity];
		entry.release();
		entry.plot = &plot;
		haveSaved = true;
		if (water)
		{
			api->Hide(river, true);
			if (api->IsHidden(river))
			{
				gDLL->getEntityIFace()->removeEntity(reinterpret_cast<CvEntity*>(river));
				entry.river = river;
				river = NULL;
			}
		}
		if (bonus)
		{
			memcpy(entry.layout, state, sizeof(state));
			CvEntity* entity = reinterpret_cast<CvEntity*>(builder);
			gDLL->getEntityIFace()->setVisible(entity, false);
			gDLL->getEntityIFace()->removeEntity(entity);
			entry.resource = builder;
			builder = NULL;
		}
	}

	static CvRiver* takeRiver(const CvPlot& plot)
	{
		SavedModels* found = findSaved(plot);
		if (!found || !found->river) return NULL;
		SavedModels& entry = *found;
		CvRiver* river = entry.river;
		entry.river = NULL;
		gDLL->getEntityIFace()->addEntity(reinterpret_cast<CvEntity*>(river), 2 /* static entity */);
		gDLL->getRiverIFace()->Hide(river, false);
		return river;
	}

	static CvPlotBuilder* takeResource(const CvPlot& plot)
	{
		SavedModels* found = findSaved(plot);
		if (!found || !found->resource) return NULL;
		SavedModels& entry = *found;
		int state[10];
		if (!SavedModels::describe(plot, state) || memcmp(entry.layout, state, sizeof(state)))
		{
			entry.release();
			return NULL;
		}
		CvPlotBuilder* builder = entry.resource;
		entry.resource = NULL;
		CvEntity* entity = reinterpret_cast<CvEntity*>(builder);
		gDLL->getEntityIFace()->addEntity(entity, 2 /* static entity */);
		gDLL->getEntityIFace()->setVisible(entity, true);
		return builder;
	}
}

void CvPlot::setLandscapeModels(bool visible, bool retain)
{
	const ECvPlotGraphics::type lines = ECvPlotGraphics::ROUTE | ECvPlotGraphics::RIVER;
	if (visible)
	{
		// The feature can remain visible while its resource builder is absent.
		const ECvPlotGraphics::type layers = lines | ECvPlotGraphics::FEATURE | ECvPlotGraphics::UNIT;
		const bool alreadyVisible = (m_visibleGraphics & layers) == layers;
		setRequireGraphicsVisible(layers, true);
		if (alreadyVisible) setLayoutDirty(true);
		// Restore the cached center and active animations. Selecting a unit
		// or changing the center restores the rest of a stack on demand.
		if (isActiveVisible(false))
		{
			foreach_(CvUnit* unit, units())
			{
				if (!unit->isUsingDummyEntities() || !AdaptiveMapRendering::canLoadUnit(unit)) continue;
				if (unit == m_pCenterUnit || (unit->getOwner() == GC.getGame().getActivePlayer()
					&& (unit->isCombat() || unit->getGroup()->getMissionTimer() > 0
						|| unit->getGroup()->getActivityType() == ACTIVITY_INTERCEPT)))
					unit->reloadEntity(false, true);
			}
		}
	}
	else
	{
		if (GC.getENABLE_DYNAMIC_UNIT_ENTITIES())
		{
			foreach_(CvUnit* unit, units())
				AdaptiveMapRendering::deferUnitRelease(*unit);
		}
		if (retain && (m_pRiverSymbol || m_pPlotBuilder))
			AdaptiveMapRendering::saveModels(*this, m_pRiverSymbol, m_pPlotBuilder, !m_bPlotLayoutDirty && !isLayoutStateDifferent());
		if (m_pPlotBuilder) gDLL->getPlotBuilderIFace()->destroy(m_pPlotBuilder);
		m_pPlotBuilder = NULL;
		m_bPlotLayoutDirty = false;

		// Clear FEATURE before asking the engine to rebuild departing trees.
		const bool trees = (m_visibleGraphics & ECvPlotGraphics::FEATURE) && AdaptiveMapRendering::treeArt(*this);
		const ECvPlotGraphics::type layers = trees ? lines | ECvPlotGraphics::FEATURE : lines;
		m_requiredVisibleGraphics &= ~layers;
		hideGraphics(layers, false);
		if (trees) gDLL->getEngineIFace()->RebuildTileArt(getViewportX(), getViewportY());
	}
}
