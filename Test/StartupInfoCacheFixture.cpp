#include <algorithm>
#include <cassert>
#include <cstdio>
#include <vector>
#include <utility>

#define PROFILE_EXTRA_FUNC() ((void)0)
#define FASSERT_BOUNDS(a,b,c) ((void)0)
#define foreach_(item, range) for (item : range)
typedef int BuildingTypes;
typedef int BonusTypes;
typedef int UnitTypes;
typedef int UnitCombatTypes;
typedef int PromotionTypes;
typedef int PromotionLineTypes;
enum { NO_PROMOTIONLINE = -1, GOM_BUILDING = 1, GOM_BONUS = 2 };

namespace algo { template<class T> bool any_of_equal(const std::vector<T>& v, T item) { return std::find(v.begin(),v.end(),item)!=v.end(); } }
struct GOMQuery { int GOM, id; };
struct BoolExpr
{
	std::vector<GOMQuery> references;
	bool getInvolvesGOM(const std::vector<GOMQuery>& queries) const
	{
		for (size_t i=0;i<references.size();++i) for (size_t j=0;j<queries.size();++j)
			if (references[i].GOM==queries[j].GOM && references[i].id==queries[j].id) return true;
		return false;
	}
};
typedef std::pair<BonusTypes,int> BonusModifier;
struct Bonuses : std::vector<BonusModifier>
{
	bool hasValue(int id) const { for(size_t i=0;i<size();++i)if((*this)[i].first==id)return true;return false; }
};
struct MapKeys {} map_keys;
static std::vector<int> operator|(const Bonuses& bonuses,MapKeys)
{
	std::vector<int> keys;for(size_t i=0;i<bonuses.size();++i)keys.push_back(bonuses[i].first);return keys;
}
struct CvPromotionInfo
{
	int prereq,or1,or2,line;std::vector<int> qualified,disqualified,domains;
	int getPrereqPromotion() const{return prereq;}int getPrereqOrPromotion1()const{return or1;}int getPrereqOrPromotion2()const{return or2;}
	int getPromotionLine()const{return line;}
	int getNumDisqualifiedUnitCombatTypes()const{return disqualified.size();}int getDisqualifiedUnitCombatType(int i)const{return disqualified[i];}
	int getNumQualifiedUnitCombatTypes()const{return qualified.size();}int getQualifiedUnitCombatType(int i)const{return qualified[i];}
	int getNumNotOnDomainTypes()const{return domains.size();}int getNotOnDomainType(int i)const{return domains[i];}
};
struct PromotionLine { std::vector<int> domains;int getNumNotOnDomainTypes()const{return domains.size();}int getNotOnDomainType(int i)const{return domains[i];} };
struct UnitData
{
	int m_iDomainType,combatMask,bonus;std::vector<int> m_aiQualifiedPromotionTypes,andBuildings,orBuildings,bonuses;
	BoolExpr condition;bool conditional;
	bool hasUnitCombat(int i)const{return i>=0 && i<4 && (combatMask&(1<<i))!=0;}
	bool isQualifiedPromotionType(int i)const{return algo::any_of_equal(m_aiQualifiedPromotionTypes,i);}
	int getNumPrereqAndBuildings()const{return andBuildings.size();}int getPrereqAndBuilding(int i)const{return andBuildings[i];}
	bool isPrereqAndBuilding(int i)const{return algo::any_of_equal(andBuildings,i);}
	int getPrereqOrBuildingsNum()const{return orBuildings.size();}int getPrereqOrBuilding(int i)const{return orBuildings[i];}
	int getPrereqAndBonus()const{return bonus;}const std::vector<int>& getPrereqOrBonuses()const{return bonuses;}
	const BoolExpr* getTrainCondition()const{return conditional?&condition:NULL;}
};
struct CvUnitInfo : UnitData
{
	bool setQualifiedPromotionType(int,std::vector<int>&);
	bool setQualifiedPromotionType(int,std::vector<int>&,std::vector<bool>&);
	void setQualifiedPromotionTypes();
};
struct ReferenceUnit : UnitData
{
	bool setQualifiedPromotionType(int,std::vector<int>&);
	void setQualifiedPromotionTypes();
};
struct CvBuildingInfo
{
	std::vector<int> inCity,orBuildings,bonuses;int bonus;Bonuses freeBonuses;
	BoolExpr condition;bool conditional;
	std::vector<int> m_aEnabledBuildingsList;bool m_bEnablesUnits,m_bEnablesOtherBuildings;
	int getNumPrereqInCityBuildings()const{return inCity.size();}int getPrereqInCityBuilding(int i)const{return inCity[i];}
	int getNumPrereqOrBuilding()const{return orBuildings.size();}int getPrereqOrBuilding(int i)const{return orBuildings[i];}
	bool isPrereqInCityBuilding(int i)const{return algo::any_of_equal(inCity,i);}bool isPrereqOrBuilding(int i)const{return algo::any_of_equal(orBuildings,i);}
	int getPrereqAndBonus()const{return bonus;}const std::vector<int>& getPrereqOrBonuses()const{return bonuses;}
	const Bonuses& getFreeBonuses()const{return freeBonuses;}const BoolExpr* getConstructCondition()const{return conditional?&condition:NULL;}
	void referenceDependencies(int);
	static void cacheBuildingDependencies();
};
struct Bonus {void addBuildingProvidingBonus(int){}};
struct Globals
{
	std::vector<CvBuildingInfo> buildings;std::vector<CvUnitInfo> units;std::vector<CvPromotionInfo> promotions;std::vector<PromotionLine> lines;std::vector<Bonus> bonuses;
	int getNumBuildingInfos()const{return buildings.size();}CvBuildingInfo& getBuildingInfo(int i){return buildings[i];}
	int getNumUnitInfos()const{return units.size();}CvUnitInfo& getUnitInfo(int i){return units[i];}
	int getNumPromotionInfos()const{return promotions.size();}CvPromotionInfo& getPromotionInfo(int i){return promotions[i];}
	PromotionLine& getPromotionLineInfo(int i){return lines[i];}
	int getNumBonusInfos()const{return bonuses.size();}Bonus& getBonusInfo(int i){return bonuses[i];}
} GC;

// Insert the actual current production definitions here.
/* PRODUCTION_FUNCTIONS */
#include "StartupInfoCacheReference.h"

static unsigned int state=1234567;
static unsigned int next(){state=state*1664525u+1013904223u;return state;}
static int id(int size){return (int)(next()%(size+1))-1;}
static void refs(std::vector<int>& v,int size){v.clear();for(int n=next()%5;n>0;--n)v.push_back(id(size));}
static void expr(BoolExpr& e,int buildings,int bonuses)
{
	e.references.clear();for(int n=next()%5;n>0;--n){GOMQuery q;q.GOM=next()%3;q.id=id(q.GOM==GOM_BONUS?bonuses:buildings);e.references.push_back(q);}
}

int main()
{
	GC.lines.resize(3);
	for(int trial=0;trial<1500;++trial)
	{
		GC.promotions.resize(next()%18);
		for(size_t i=0;i<GC.lines.size();++i)refs(GC.lines[i].domains,4);
		for(size_t i=0;i<GC.promotions.size();++i)
		{
			CvPromotionInfo& p=GC.promotions[i];p.prereq=id(GC.promotions.size());p.or1=id(GC.promotions.size());p.or2=id(GC.promotions.size());p.line=id(GC.lines.size());
			refs(p.qualified,4);refs(p.disqualified,4);refs(p.domains,4);
		}
		for(int mask=0;mask<16;++mask)
		{
			CvUnitInfo actual;actual.combatMask=mask;actual.m_iDomainType=next()%4;
			ReferenceUnit reference;static_cast<UnitData&>(reference)=actual;
			actual.setQualifiedPromotionTypes();reference.setQualifiedPromotionTypes();
			assert(actual.m_aiQualifiedPromotionTypes==reference.m_aiQualifiedPromotionTypes);
			for(int n=0;n<5;++n)
			{
				std::vector<int> a,b;refs(a,GC.promotions.size());b=a;int promo=id(GC.promotions.size());
				assert(actual.setQualifiedPromotionType(promo,a)==reference.setQualifiedPromotionType(promo,b));
				assert(a==b && actual.m_aiQualifiedPromotionTypes==reference.m_aiQualifiedPromotionTypes);
			}
		}
	}
	std::puts("PASS: 24000 unit/promotion graphs including cycles, OR prerequisites, domains and populated entry points");
	for(int trial=0;trial<3000;++trial)
	{
		const int buildings=next()%25,bonuses=next()%10;
		GC.buildings.assign(buildings,CvBuildingInfo());GC.units.assign(next()%18,CvUnitInfo());GC.bonuses.resize(bonuses);
		for(int i=0;i<buildings;++i)
		{
			CvBuildingInfo& b=GC.buildings[i];refs(b.inCity,buildings);refs(b.orBuildings,buildings);refs(b.bonuses,bonuses);b.bonus=id(bonuses);
			b.conditional=next()%3;expr(b.condition,buildings,bonuses);
			if(bonuses)for(int n=next()%5;n>0;--n)b.freeBonuses.push_back(BonusModifier(next()%bonuses,(int)(next()%3)-1));
		}
		for(size_t i=0;i<GC.units.size();++i)
		{
			CvUnitInfo& u=GC.units[i];refs(u.andBuildings,buildings);refs(u.orBuildings,buildings);refs(u.bonuses,bonuses);u.bonus=id(bonuses);u.conditional=next()%3;expr(u.condition,buildings,bonuses);
		}
		for(int i=0;i<buildings;++i)GC.buildings[i].referenceDependencies(i);
		const std::vector<CvBuildingInfo> reference=GC.buildings;
		CvBuildingInfo::cacheBuildingDependencies();
		for(int i=0;i<buildings;++i)
		{
			assert(GC.buildings[i].m_aEnabledBuildingsList==reference[i].m_aEnabledBuildingsList);
			assert(GC.buildings[i].m_bEnablesUnits==reference[i].m_bEnablesUnits);
			assert(GC.buildings[i].m_bEnablesOtherBuildings==reference[i].m_bEnablesOtherBuildings);
		}
		CvBuildingInfo::cacheBuildingDependencies();
		for(int i=0;i<buildings;++i)assert(GC.buildings[i].m_aEnabledBuildingsList==reference[i].m_aEnabledBuildingsList);
	}
	std::puts("PASS: 3000 dependency graphs including duplicate/self prerequisites, zero-valued bonus keys and expressions");
}
