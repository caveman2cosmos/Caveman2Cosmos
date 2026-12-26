//  $Header:
//------------------------------------------------------------------------------------------------
//
//  FILE:	CvOutcomeMission.cpp
//
//  PURPOSE: A mission that has a cost and a result depending on an outcome list
//
//------------------------------------------------------------------------------------------------

#include "FProfiler.h"

#include "CvGameCoreDLL.h"
#include "CvGameObject.h"
#include "CvGlobals.h"
#include "CvOutcomeMission.h"
#include "CvPlayerAI.h"
#include "CvUnit.h"
#include "CvXMLLoadUtility.h"
#include "CheckSum.h"
#include "IntExpr.h"
#include "BoolExpr.h"

CvOutcomeMission::CvOutcomeMission() :
m_eMission(NO_MISSION),
m_iCost(NULL),
m_bKill(true),
m_ePayerType(NO_GAMEOBJECT),
m_pPlotCondition(NULL),
m_pUnitCondition(NULL)
{
}

CvOutcomeMission::~CvOutcomeMission()
{
	GC.removeDelayedResolution((int*)&m_eMission);
	SAFE_DELETE(m_iCost);
	SAFE_DELETE(m_pPlotCondition);
	SAFE_DELETE(m_pUnitCondition);
}

//const IntExpr* CvOutcomeMission::getCost() const
//{
//	return m_iCost;
//}

MissionTypes CvOutcomeMission::getMission() const
{
	return m_eMission;
}

const CvOutcomeList* CvOutcomeMission::getOutcomeList() const
{
	return &m_OutcomeList;
}

const CvProperties* CvOutcomeMission::getPropertyCost() const
{
	return &m_PropertyCost;
}

bool CvOutcomeMission::isKill() const
{
	return m_bKill;
}

GameObjectTypes CvOutcomeMission::getPayerType() const
{
	return m_ePayerType;
}

void callSetPayer(const CvGameObject* pObject, const CvGameObject** ppPayer)
{
	*ppPayer = pObject;
}

bool CvOutcomeMission::isPossible(const CvUnit* pUnit, bool bTestVisible) const
{
	PROFILE_EXTRA_FUNC();

	// Beta: Nomad Band's gather/defend/research/build missions only usable with Nomadic Start enabled.
	if (!GC.getGame().isOption(GAMEOPTION_NOMADIC_START))
	{
		static const char* aszNomadMissions[] =
		{
			"MISSION_NOMAD_DEFENDER",
			"MISSION_NOMAD_RESEARCH",
			"MISSION_NOMAD_RECON",
			"MISSION_NOMAD_BUILD_FORAGE_CAMP",
			"MISSION_NOMAD_BUILD_HUNTING_CAMP",
			"MISSION_NOMAD_BUILD_LORE_CIRCLE",
			"MISSION_NOMAD_BUILD_CAMPFIRE",
			"MISSION_NOMAD_BUILD_SHELTER",
			"MISSION_NOMAD_BUILD_TRADING_POST",
			"MISSION_NOMAD_BUILD_TRAPS",
			"MISSION_NOMAD_BUILD_DRUM_CIRCLE",
			"MISSION_NOMAD_BUILD_RITUAL_SITE",
			"MISSION_NOMAD_BUILD_COOKING_PIT",
			"MISSION_NOMAD_BUILD_AXES",
			"MISSION_NOMAD_BUILD_CLUBS",
			"MISSION_NOMAD_BUILD_CLUBS_WITH_STONE",
			"MISSION_NOMAD_BUILD_STONE_MACE",
			"MISSION_NOMAD_BUILD_SPEAR_WOOD",
			"MISSION_NOMAD_BUILD_SPEAR_HARDENED_WOOD",
			"MISSION_NOMAD_BUILD_SPEAR_STONE",
			"MISSION_NOMAD_BUILD_SPEAR_OBSIDIAN",
			"MISSION_NOMAD_BUILD_FIRE_STICK",
			"MISSION_NOMAD_BUILD_BURINS",
			"MISSION_NOMAD_BUILD_AWLS",
			"MISSION_NOMAD_BUILD_SCRAPER",
			"MISSION_NOMAD_BUILD_DILLY_BAG",
		};
		static std::vector<MissionTypes> aeNomadMissions;
		if (aeNomadMissions.empty())
		{
			for (size_t i = 0; i < sizeof(aszNomadMissions) / sizeof(aszNomadMissions[0]); ++i)
			{
				aeNomadMissions.push_back((MissionTypes)GC.getInfoTypeForString(aszNomadMissions[i], true));
			}
		}

		if (algo::any_of_equal(aeNomadMissions, m_eMission))
		{
			return false;
		}
	}

	if (!bTestVisible)
	{
		if (m_iCost)
		{
			if (GET_PLAYER(pUnit->getOwner()).getGold() < m_iCost->evaluate(pUnit->getGameObject()))
			{
				return false;
			}
		}

		if (m_pPlotCondition)
			if (!m_pPlotCondition->evaluate(pUnit->plot()->getGameObject()))
				return false;
	}

	if (m_pUnitCondition)
		if (!m_pUnitCondition->evaluate(pUnit->getGameObject()))
			return false;

	if (!getOutcomeList()->isPossible(*pUnit))
	{
		return false;
	}

	if (!bTestVisible)
	{
		if (!getPropertyCost()->isEmpty())
		{
			const CvGameObject* pPayer = NULL;
			if ((m_ePayerType == NO_GAMEOBJECT) || (m_ePayerType == GAMEOBJECT_UNIT))
			{
				pPayer = pUnit->getGameObject();
			}
			else
			{
				pUnit->getGameObject()->foreach(m_ePayerType, bind(callSetPayer, _1, &pPayer));
			}

			if (!pPayer)
			{
				return false;
			}

			if (! (*(pPayer->getProperties()) >= m_PropertyCost ))
			{
				return false;
			}
		}
	}

	return true;
}

void CvOutcomeMission::buildDisplayString(CvWStringBuffer& szBuffer, const CvUnit* pUnit) const
{
	if (!m_PropertyCost.isEmpty())
	{
		szBuffer.append(NEWLINE);
		szBuffer.append(gDLL->getText("TXT_KEY_COST"));
		m_PropertyCost.buildCompactChangesString(szBuffer);
	}

	if (m_iCost)
	{
		if (m_iCost->evaluate(pUnit->getGameObject()) != 0)
		{	/*GC.getGame().getGameObject()->adaptValueToGame(m_iID, m_pExpr->evaluate(GC.getGame().getGameObject())*/
			CvWString szTempBuffer;

			szBuffer.append(NEWLINE);
			szBuffer.append(gDLL->getText("TXT_KEY_COST"));
			m_iCost->buildDisplayString(szBuffer);
		}
	}

	if (m_pPlotCondition)
	{
		if (!m_pPlotCondition->evaluate(pUnit->plot()->getGameObject()))
		{
			szBuffer.append(gDLL->getText("TXT_KEY_REQUIRES"));
			m_pPlotCondition->buildDisplayString(szBuffer);
		}
	}

	if (m_pUnitCondition)
	{
		if (!m_pUnitCondition->evaluate(pUnit->getGameObject()))
		{
			szBuffer.append(gDLL->getText("TXT_KEY_REQUIRES"));
			m_pUnitCondition->buildDisplayString(szBuffer);
		}
	}

	if (m_bKill)
	{
		szBuffer.append(NEWLINE);
		szBuffer.append(gDLL->getText("TXT_KEY_ACTION_CONSUME_UNIT"));
	}

	m_OutcomeList.buildDisplayString(szBuffer, *pUnit);
}

void CvOutcomeMission::execute(CvUnit* pUnit) const
{
	PROFILE_EXTRA_FUNC();
	if (m_iCost)
	{
		GET_PLAYER(pUnit->getOwner()).changeGold(-(m_iCost->evaluate(pUnit->getGameObject())));
	}

	m_OutcomeList.execute(*pUnit);

	if (!getPropertyCost()->isEmpty())
	{
		const CvGameObject* pPayer = NULL;
		if ((m_ePayerType == NO_GAMEOBJECT) || (m_ePayerType == GAMEOBJECT_UNIT))
		{
			pPayer = pUnit->getGameObject();
		}
		else
		{
			pUnit->getGameObject()->foreach(m_ePayerType, bind(callSetPayer, _1, &pPayer));
		}

		if (pPayer)
		{
			pPayer->getProperties()->subtractProperties(&m_PropertyCost);
		}
	}

	pUnit->finishMoves();
}

bool CvOutcomeMission::read(CvXMLLoadUtility *pXML)
{
	CvString szTextVal;
	pXML->GetChildXmlValByName(szTextVal, L"MissionType");
	GC.addDelayedResolution((int*)&m_eMission, szTextVal);
	//m_eMission = (MissionTypes) pXML->FindInInfoClass(szTextVal);
	pXML->GetOptionalChildXmlValByName(&m_bKill, L"bKill", true);
	pXML->GetOptionalChildXmlValByName(szTextVal, L"PayerType");
	m_ePayerType = (GameObjectTypes) pXML->GetInfoClass(szTextVal);
	m_PropertyCost.read(pXML, L"PropertyCost");
	m_OutcomeList.read(pXML, L"ActionOutcomes");
	if (pXML->TryMoveToXmlFirstChild(L"PlotCondition"))
	{
		m_pPlotCondition = BoolExpr::read(pXML);
		pXML->MoveToXmlParent();
	}

	if (pXML->TryMoveToXmlFirstChild(L"UnitCondition"))
	{
		m_pUnitCondition = BoolExpr::read(pXML);
		pXML->MoveToXmlParent();
	}

	if (pXML->TryMoveToXmlFirstChild(L"iCost"))
	{
		m_iCost = IntExpr::read(pXML);
		pXML->MoveToXmlParent();
	}

	return true;
}

void CvOutcomeMission::copyNonDefaults(CvOutcomeMission* pOutcomeMission)
{
	GC.copyNonDefaultDelayedResolution((int*)&m_eMission, (int*)&(pOutcomeMission->m_eMission));
	//if (m_eMission == NO_MISSION)
	//{
	//	m_eMission = pOutcomeMission->getMission();
	//}

	// m_bKill defaults to true here (unlike CvOutcome's bKill, which defaults false), so
	// "inherit the base value while still at default" is the if-true form below, not if-false.
	// Do NOT flip this to !m_bKill - that would invert inheritance. A module that explicitly sets
	// bKill true over a base of false can't be told apart from the default and still inherits;
	// that ambiguity is inherent to value-based copyNonDefaults and is not fixable without a
	// tri-state flag.
	if (m_bKill)
	{
		m_bKill = pOutcomeMission->isKill();
	}

	if (m_ePayerType == NO_GAMEOBJECT)
	{
		m_ePayerType = pOutcomeMission->getPayerType();
	}

	m_PropertyCost.copyNonDefaults(pOutcomeMission->getPropertyCost());
	m_OutcomeList.copyNonDefaults(&pOutcomeMission->m_OutcomeList);
	if (!m_pPlotCondition)
	{
		m_pPlotCondition = pOutcomeMission->m_pPlotCondition;
		pOutcomeMission->m_pPlotCondition = NULL;
	}

	if (!m_pUnitCondition)
	{
		m_pUnitCondition = pOutcomeMission->m_pUnitCondition;
		pOutcomeMission->m_pUnitCondition = NULL;
	}

	if (!m_iCost)
	{
		m_iCost = pOutcomeMission->m_iCost;
		pOutcomeMission->m_iCost = NULL;
	}
}

void CvOutcomeMission::getCheckSum(uint32_t& iSum) const
{
	CheckSum(iSum, m_eMission);
	CheckSum(iSum, m_bKill);
	CheckSum(iSum, m_ePayerType);
	m_PropertyCost.getCheckSum(iSum);
	m_OutcomeList.getCheckSum(iSum);
	if (m_iCost)
	{
		m_iCost->getCheckSum(iSum);
	}
}
