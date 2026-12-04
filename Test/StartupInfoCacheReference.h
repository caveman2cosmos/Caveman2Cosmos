// Frozen pre-optimization functions from master 4fc6e8866.
bool ReferenceUnit::setQualifiedPromotionType(const int iPromo, std::vector<int>& checklist)
{
	PROFILE_EXTRA_FUNC();
	if (iPromo == -1 || isQualifiedPromotionType(iPromo))
	{
		return true;
	}
	// infinite recursion sanity valve - Allow a couple revisits.
	if (std::count(checklist.begin(), checklist.end(), iPromo) > 2)
	{
		return false; // A sensible conclusion at this point.
	}
	checklist.push_back(iPromo);

	const CvPromotionInfo& promo = GC.getPromotionInfo(static_cast<PromotionTypes>(iPromo));

	if (setQualifiedPromotionType((int)promo.getPrereqPromotion(), checklist)
	&& (setQualifiedPromotionType((int)promo.getPrereqOrPromotion1(), checklist)
	||  setQualifiedPromotionType((int)promo.getPrereqOrPromotion2(), checklist)))
	{
		// There is a theoretical possibility that this promo got qualified in any of the three above recursion calls..
		if (isQualifiedPromotionType(iPromo))
		{
			return true;
		}
		for (int iI = 0; iI < promo.getNumDisqualifiedUnitCombatTypes(); iI++)
		{
			if (hasUnitCombat((UnitCombatTypes)promo.getDisqualifiedUnitCombatType(iI)))
			{
				return false;
			}
		}
		for (int iI = 0; iI < promo.getNumQualifiedUnitCombatTypes(); iI++)
		{
			if (hasUnitCombat((UnitCombatTypes)promo.getQualifiedUnitCombatType(iI)))
			{
				const PromotionLineTypes ePromotionline = promo.getPromotionLine();
				if (ePromotionline != NO_PROMOTIONLINE)
				{
					for (int iK = 0; iK < GC.getPromotionLineInfo(ePromotionline).getNumNotOnDomainTypes(); iK++)
					{
						if (m_iDomainType == GC.getPromotionLineInfo(ePromotionline).getNotOnDomainType(iK))
						{
							return false;
						}
					}
				}
				for (int iK = 0; iK < promo.getNumNotOnDomainTypes(); iK++)
				{
					if (m_iDomainType == promo.getNotOnDomainType(iK))
					{
						return false;
					}
				}
				m_aiQualifiedPromotionTypes.push_back(iPromo);
				return true;
			}
		}
	}
	return false;
}

void ReferenceUnit::setQualifiedPromotionTypes()
{
	PROFILE_EXTRA_FUNC();
	m_aiQualifiedPromotionTypes.clear();

	for (int iI = 0; iI < GC.getNumPromotionInfos(); iI++)
	{
		std::vector<int> checklist;
		checklist.clear();
		setQualifiedPromotionType(iI, checklist);
	}
}

bool referenceEnablesUnits(const CvBuildingInfo& kBuilding, BuildingTypes eBuilding)
	{
		PROFILE_EXTRA_FUNC();
		// add the building and its bonuses to the query to see if they influence the construct condition of a building
		std::vector<GOMQuery> queries;
		GOMQuery query;
		query.GOM = GOM_BUILDING;
		query.id = eBuilding;
		queries.push_back(query);
		query.GOM = GOM_BONUS;
		foreach_(const BonusModifier& kFreeBonus, kBuilding.getFreeBonuses())
		{
			query.id = kFreeBonus.first;
			queries.push_back(query);
		}

		for (int iI = 0; iI < GC.getNumUnitInfos(); iI++)
		{
			const CvUnitInfo& kUnit = GC.getUnitInfo((UnitTypes)iI);

			const BoolExpr* condition = kUnit.getTrainCondition();
			if (condition != NULL && condition->getInvolvesGOM(queries))
			{
				return true;
			}

			if (kUnit.isPrereqAndBuilding(eBuilding))
			{
				return true;
			}

			for (int iK = 0; iK < kUnit.getPrereqOrBuildingsNum(); iK++)
			{
				if (kUnit.getPrereqOrBuilding((BuildingTypes)iK) == eBuilding)
				{
					return true;
				}
			}

			if (kBuilding.getFreeBonuses().hasValue((BonusTypes)kUnit.getPrereqAndBonus()))
			{
				return true;
			}

			foreach_(const BonusTypes eBonus, kUnit.getPrereqOrBonuses())
			{
				if (kBuilding.getFreeBonuses().hasValue(eBonus))
				{
					return true;
				}
			}
		}
		return false;
	}

void CvBuildingInfo::referenceDependencies(int iThis)
{
	m_aEnabledBuildingsList.clear();
	std::vector<GOMQuery> queries;
	GOMQuery query;
	query.GOM = GOM_BUILDING;
	query.id = iThis;
	queries.push_back(query);
	query.GOM = GOM_BONUS;
	foreach_(const BonusModifier& kFreeBonus, getFreeBonuses())
	{
		query.id = kFreeBonus.first;
		queries.push_back(query);
		GC.getBonusInfo(kFreeBonus.first).addBuildingProvidingBonus((BuildingTypes)iThis);
	}

	for (int iJ = 0; iJ < GC.getNumBuildingInfos(); iJ++)
	{
		const BuildingTypes eType = static_cast<BuildingTypes>(iJ);
		const CvBuildingInfo& loopBuilding = GC.getBuildingInfo(eType);

		bool bEnables = false;
		if (loopBuilding.isPrereqInCityBuilding(iThis) || loopBuilding.isPrereqOrBuilding(iThis))
		{
			bEnables = true;
		}
		else
		{
			foreach_(const BonusTypes eFreeBonus, getFreeBonuses() | map_keys)
			{
				if (loopBuilding.getPrereqAndBonus() == eFreeBonus || algo::any_of_equal(loopBuilding.getPrereqOrBonuses(), eFreeBonus))
				{
					bEnables = true;
					break;
				}
			}
		}

		if (!bEnables)
		{
			const BoolExpr* condition = loopBuilding.getConstructCondition();
			if (condition != NULL && condition->getInvolvesGOM(queries))
			{
				bEnables = true;
			}
		}

		if (bEnables)
		{
			m_aEnabledBuildingsList.push_back(eType);
		}
	}
	m_bEnablesOtherBuildings = !m_aEnabledBuildingsList.empty();
	m_bEnablesUnits = referenceEnablesUnits(*this, (BuildingTypes)iThis);

}
