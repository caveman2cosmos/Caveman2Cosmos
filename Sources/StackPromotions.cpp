#include "CvGameCoreDLL.h"
#include "StackPromotions.h"
#include "StackPromotionMath.h"
#include "CvInfos.h"
#include "CvUnit.h"
#include "CvPlot.h"
#include "CvCity.h"
#include "CvTeam.h"
#include "CvTeamAI.h"
#include "CvGame.h"
#include "CvGameAI.h"
#include "CvMap.h"
#include "CvArea.h"
#include <sstream>
#include "CvSelectionGroup.h"
#include "CvDLLUtilityIFaceBase.h"
#include <map>

namespace StackPromotions
{
    Effects::Effects() : count(0) { std::fill(stats, stats + NUM_STATS, 0); }

    namespace
    {
        static __declspec(thread) bool detailedEvaluation = true, planningEvaluation = false;
        static __declspec(thread) int mechanicsDepth = 0;
        static __declspec(thread) unsigned long long planningQueries = 0, phaseCalls[NUM_PHASES] = { 0 };
        static __declspec(thread) double phaseMs[NUM_PHASES] = { 0 }, traceFrequency = 0;
        static __declspec(thread) unsigned long long roleCalls[NUM_UNITAI_TYPES] = { 0 };
        static __declspec(thread) double roleMs[NUM_UNITAI_TYPES] = { 0 };
#ifdef C2C_RECALCULATED_BENCHMARK
        const bool tracing = true;
#else
        const bool tracing = getenv("C2C_STACK_SUPPORT_TRACE") != NULL;
#endif
        volatile LONG generation = 1;
        volatile LONG teamGeneration[MAX_TEAMS] = { 0 };
        struct Profile { PromotionTypes levels[3]; std::vector<UnitTypes> units; Profile() { std::fill(levels, levels + 3, NO_PROMOTION); } };
        struct Pool
        {
            const CvPlot* plot;
            unsigned revision;
            int count[2];
            std::vector<long long> strength;
            const CvPlot* formationPlot;
            unsigned formationRevision;
            int formationCount[2];
            std::vector<unsigned char> donors, recipients;
            Pool() : plot(NULL), revision(0), formationPlot(NULL), formationRevision(0)
            { count[0] = count[1] = formationCount[0] = formationCount[1] = 0; }
        };
        struct UnitResult
        {
            const CvUnit* unit;
            const CvPlot* plot;
            unsigned revision, sourceRevision, teamRevision;
            int owner, id;
            Effects result;
            UnitResult() : unit(NULL), plot(NULL), revision(0), sourceRevision(0), teamRevision(0), owner(-1), id(-1) {}
        };
        struct Runtime
        {
            unsigned generation;
            int combatant, navalCombatant;
            std::vector<Profile> profiles;
            std::vector<unsigned char> versusTargets, featureTargets, recipientClasses;
            PromotionTypes crowded[4];
            std::vector<std::pair<TechTypes, int> > technologies;
            int teamLimits[MAX_TEAMS];
            unsigned teamVersions[MAX_TEAMS];
            std::map<int, Pool> pools;
            UnitResult results[512];
            unsigned long long queries, hits, poolBuilds, poolUnits, unitBuilds, mergeQueries, productionQueries;
            double frequency, unitMs, poolMs;
            // Immutable type/XML roles; transient formation membership is separate.
            std::vector<unsigned char> planningProviders, planningRecipients, planningHasRole, excludedAnimalTypes;
            unsigned long long excludedAnimalQueries, excludedAnimalScans;
            unsigned long long formationBuilds, formationHits, formationUnits, formationChecks;
            double formationMs;
            Runtime() : generation(0), combatant(-1), navalCombatant(-1), queries(0), hits(0), poolBuilds(0),
                poolUnits(0), unitBuilds(0), mergeQueries(0), productionQueries(0), frequency(0), unitMs(0), poolMs(0), formationBuilds(0), formationHits(0), formationUnits(0), formationChecks(0), formationMs(0), excludedAnimalQueries(0), excludedAnimalScans(0)
            {
                LARGE_INTEGER hz;
                if (QueryPerformanceFrequency(&hz)) frequency = double(hz.QuadPart);
                std::fill(crowded, crowded + 4, NO_PROMOTION);
                std::fill(teamLimits, teamLimits + MAX_TEAMS, 1);
                std::fill(teamVersions, teamVersions + MAX_TEAMS, ~0u);
            }
        };
        void buildPlanningRoles(Runtime& r);

        // Conservative union across every derived promotion, including congestion
        // and future XML definitions. Irrelevant combat/feature queries need no
        // per-unit result lookup, plot pool or unit scan.
        void recordTargets(Runtime& r, const CvPromotionInfo& info)
        {
            if (info.getStackSupportKind() == 0) return;
            for (int i = 0; i < GC.getNumUnitCombatInfos(); ++i)
                if (info.getUnitCombatModifierPercent((UnitCombatTypes)i)) r.versusTargets[i] = 1;
            for (int i = 0; i < GC.getNumFeatureInfos(); ++i)
                if (info.getFeatureAttackPercent((FeatureTypes)i)) r.featureTargets[i] = 1;
        }

        // XML definitions are immutable in play; each reader owns its derived caches.
        // Match the engine's existing TLS mechanism and VC++ 2003 toolchain.
        static __declspec(thread) Runtime* local = NULL;

        struct BuildTimer
        {
            LARGE_INTEGER start;
            double& value;
            double frequency;
            BuildTimer(double& ms, double hz) : value(ms), frequency(hz) { if (frequency > 0) QueryPerformanceCounter(&start); }
            ~BuildTimer() { if (frequency > 0) { LARGE_INTEGER end; QueryPerformanceCounter(&end); value += 1000.0 * double(end.QuadPart - start.QuadPart) / frequency; } }
        };

        Runtime& runtime()
        {
            const unsigned epoch = generation;
            if (!local || local->generation != epoch)
            {
                delete local;
                local = new Runtime();
                local->generation = epoch;
                local->combatant = GC.getInfoTypeForString("UNITCOMBAT_COMBATANT", true);
                local->navalCombatant = GC.getInfoTypeForString("UNITCOMBAT_NAVAL_COMBATANT", true);
                local->versusTargets.assign(GC.getNumUnitCombatInfos(), 0);
                local->featureTargets.assign(GC.getNumFeatureInfos(), 0);
                local->recipientClasses.assign(GC.getNumUnitCombatInfos(), 0);
                std::map<int, size_t> profileIds;
                for (int i = 0; i < GC.getNumPromotionInfos(); ++i)
                {
                    const CvPromotionInfo& info = GC.getPromotionInfo((PromotionTypes)i);
                    recordTargets(*local, info);
                    const int tier = info.getStackSupportTier();
                    if (info.getStackSupportKind() == 2 && tier >= 1 && tier <= 4)
                        local->crowded[tier - 1] = (PromotionTypes)i;
                    if (info.getStackSupportKind() != 1 || tier < 1 || tier > 3) continue;
                    const int profile = info.getStackSupportProfile();
                    if (!profileIds.count(profile))
                    {
                        profileIds[profile] = local->profiles.size();
                        local->profiles.push_back(Profile());
                    }
                    local->profiles[profileIds[profile]].levels[tier - 1] = (PromotionTypes)i;
                }
                for (size_t i = 0; i < local->profiles.size(); ++i)
                {
                    Profile& p = local->profiles[i];
                    if (p.levels[0] == NO_PROMOTION) continue;
                    const CvPromotionInfo& rule = GC.getPromotionInfo(p.levels[0]);
                    const std::vector<UnitCombatTypes>& recipients = rule.getStackSupportRecipientAll().empty()
                        ? rule.getStackSupportRecipients() : rule.getStackSupportRecipientAll();
                    for (size_t j = 0; j < recipients.size(); ++j)
                        if (recipients[j] >= 0 && (size_t)recipients[j] < local->recipientClasses.size())
                            local->recipientClasses[recipients[j]] = 1;
                    std::istringstream input(rule.getStackSupportProviderUnits());
                    std::string name;
                    while (input >> name)
                    {
                        const int id = GC.getInfoTypeForString(name.c_str(), true);
                        if (id >= 0 && id < GC.getNumUnitInfos()) p.units.push_back((UnitTypes)id);
                        else FAssertMsg(false, "Unknown StackSupportProviderUnits entry");
                    }
                }
                for (int i = 0; i < GC.getNumTechInfos(); ++i)
                    if (GC.getTechInfo((TechTypes)i).getStackSupportLimitChange() != 0)
                        local->technologies.push_back(std::make_pair((TechTypes)i, GC.getTechInfo((TechTypes)i).getStackSupportLimitChange()));
                buildPlanningRoles(*local);
            }
            return *local;
        }

        bool military(const CvUnit& u, const Runtime& r)
        {
            if (u.isAnimal() || r.excludedAnimalTypes[u.getUnitType()]) return false;
            if (u.isCargo() || u.isDead() || u.isDelayedDeath()) return false;
            return u.getDomainType() == DOMAIN_LAND
                ? r.combatant >= 0 && u.isHasUnitCombat((UnitCombatTypes)r.combatant)
                : u.getDomainType() == DOMAIN_SEA && r.navalCombatant >= 0 && u.isHasUnitCombat((UnitCombatTypes)r.navalCombatant);
        }

        int unaidedInterception(const CvUnit& u)
        {
            // The ship needs its own interception ability (including promotions).
            // Neither borrowed AA aid nor commander auras may create a new interceptor.
            return u.getUnitInfo().getInterceptionProbability() + u.getExtraIntercept(true, true, true);
        }

        template<class Unit> bool anyCombat(const Unit& u, const std::vector<UnitCombatTypes>& list)
        {
            for (size_t i = 0; i < list.size(); ++i) if (u.isHasUnitCombat(list[i])) return true;
            return false;
        }
        template<class Unit> bool allCombat(const Unit& u, const std::vector<UnitCombatTypes>& list)
        {
            for (size_t i = 0; i < list.size(); ++i) if (!u.isHasUnitCombat(list[i])) return false;
            return true;
        }
        bool provider(const CvUnit& u, const Profile& profile)
        {
            const CvPromotionInfo& p = GC.getPromotionInfo(profile.levels[0]);
            if (u.isCargo() || u.isDead() || u.isDelayedDeath()) return false;
            if (u.getDomainType() != p.getStackSupportDomain()) return false;
            const std::vector<UnitCombatTypes>& any = p.getStackSupportProviders();
            const std::vector<UnitCombatTypes>& all = p.getStackSupportProviderAll();
            const std::vector<UnitTypes>& classes = profile.units;
            bool classMatch = false;
            for (size_t i = 0; i < classes.size(); ++i) classMatch |= u.getUnitType() == classes[i];
            // C2C's existing carriers may be tagged TRANSPORT, not CARRIER.
            // Air cargo capability plus real non-suicide aircraft is authoritative.
            const bool carrierMatch = p.isStackSupportCarrier() && u.getDomainCargo() == DOMAIN_AIR;
            const bool combatMatch = any.empty()
                ? classes.empty() && !p.isStackSupportCarrier() && !all.empty() : anyCombat(u, any);
            if (!classMatch && !carrierMatch && !combatMatch) return false;
            if (!allCombat(u, all) || anyCombat(u, p.getStackSupportProviderNot())) return false;
            if (p.isStackSupportProviderDefensive() && !u.isOnlyDefensive()) return false;
            if (p.isStackSupportProviderIntercept() && unaidedInterception(u) <= 0) return false;
            if (p.isStackSupportCarrier())
            {
                if (!u.hasCargo()) return false;
                bool aircraft = false;
                foreach_(const CvUnit* cargo, u.plot()->units())
                    if (cargo->getTransportUnit() == &u && !cargo->isDead() && cargo->getDomainType() == DOMAIN_AIR
                        && cargo->airBaseCombatStr() > 0 && !cargo->isSuicide()) { aircraft = true; break; }
                if (!aircraft) return false;
            }
            return true;
        }
        bool recipient(const CvUnit& u, const CvPromotionInfo& p, const Runtime& r)
        {
            return u.getDomainType() == p.getStackSupportDomain()
                && allCombat(u, p.getStackSupportRecipientAll())
                && (p.getStackSupportRecipients().empty() ? military(u, r) : anyCombat(u, p.getStackSupportRecipients()))
                && !anyCombat(u, p.getStackSupportRecipientNot())
                && (!p.isStackSupportAttackersOnly() || u.canAttack())
                && (!p.isStackSupportRecipientIntercept() || unaidedInterception(u) > 0);
        }

        bool canReceiveSupport(const CvUnit& u, const Runtime& r)
        {
            if (military(u, r)) return true;
            if (u.isCargo() || u.isDead() || u.isDelayedDeath()) return false;
            // Coarse XML filter only; recipient() applies each profile's full rules.
            const std::map<UnitCombatTypes, UnitCombatKeyedInfo>& classes = u.getUnitCombatKeyedInfo();
            for (std::map<UnitCombatTypes, UnitCombatKeyedInfo>::const_iterator i = classes.begin(); i != classes.end(); ++i)
                if (i->second.m_bHasUnitCombat && i->first >= 0 && (size_t)i->first < r.recipientClasses.size()
                    && r.recipientClasses[i->first]) return true;
            return false;
        }

        void add(Effects& result, PromotionTypes id)
        {
            if (id == NO_PROMOTION || result.count >= 32) return;
            const CvPromotionInfo& p = GC.getPromotionInfo(id);
            result.promotions[result.count++] = id;
            result.stats[COMBAT] += p.getCombatPercent();
            result.stats[ATTACK] += p.getAttackCombatModifierChange();
            result.stats[DEFENSE] += p.getDefenseCombatModifierChange();
            result.stats[CITY_ATTACK] += p.getCityAttackPercent();
            result.stats[CITY_DEFENSE] += p.getCityDefensePercent();
            result.stats[FIRST_STRIKE_CHANCES] += p.getChanceFirstStrikesChange();
            result.stats[WITHDRAWAL] += p.getWithdrawalChange();
            result.stats[INTERCEPTION] += p.getInterceptChange();
            result.stats[HEAL] += p.getFriendlyHealChange();
        }

        Pool& pool(Runtime& r, const CvPlot& plot, TeamTypes team)
        {
            Pool& result = r.pools[GC.getMap().plotNum(plot.getX(), plot.getY()) * MAX_TEAMS + team];
            if (result.plot == &plot && result.revision == plot.getStackSupportRevision() && result.strength.size() == r.profiles.size()) return result;
            PROFILE("StackPromotions::BuildPool");
            BuildTimer timer(r.poolMs, tracing ? r.frequency : 0);
            ++r.poolBuilds;
            result.strength.assign(r.profiles.size(), 0);
            result.count[0] = result.count[1] = 0;
            foreach_(const CvUnit* u, plot.units())
            {
                if (u->getTeam() != team || u->isCargo() || u->isDead() || u->isDelayedDeath()) continue;
                if (u->isAnimal() || r.excludedAnimalTypes[u->getUnitType()]) { ++r.excludedAnimalScans; continue; }
                const bool combatant = military(*u, r);
                ++r.poolUnits;
                if (combatant) ++result.count[u->getDomainType() == DOMAIN_SEA ? 1 : 0];
                const int strength = std::max(0, u->baseCombatStr());
                if (!strength) continue;
                for (size_t i = 0; i < r.profiles.size(); ++i)
                    if (r.profiles[i].levels[0] != NO_PROMOTION)
                    {
                        if (provider(*u, r.profiles[i])) result.strength[i] += strength;
                    }
            }
            result.plot = &plot;
            result.revision = plot.getStackSupportRevision();
            return result;
        }

        bool infoCombat(const CvUnitInfo& u, UnitCombatTypes combat)
        {
            // Metadata also contains units with no primary combat class.
            const std::vector<UnitCombatTypes>& sub = u.getSubCombatTypes();
            return u.getUnitCombatType() == combat || std::find(sub.begin(), sub.end(), combat) != sub.end();
        }
        bool anyInfo(const CvUnitInfo& u, const std::vector<UnitCombatTypes>& list)
        { for (size_t i = 0; i < list.size(); ++i) if (infoCombat(u, list[i])) return true; return false; }
        bool allInfo(const CvUnitInfo& u, const std::vector<UnitCombatTypes>& list)
        { for (size_t i = 0; i < list.size(); ++i) if (!infoCombat(u, list[i])) return false; return true; }

        void buildPlanningRoles(Runtime& r)
        {
            const size_t profiles = r.profiles.size();
            r.planningProviders.assign(GC.getNumUnitInfos() * profiles, 0);
            r.planningRecipients.assign(GC.getNumUnitInfos() * profiles, 0);
            r.planningHasRole.assign(GC.getNumUnitInfos(), 0);
            r.excludedAnimalTypes.assign(GC.getNumUnitInfos(), 0);
            // Wild and subdued XML categories bypass Aid. Trainable/tamed
            // animals keep the provider/recipient roles defined by their XML.
            const int excluded[] = { GC.getInfoTypeForString("UNITCOMBAT_WILD", true),
                GC.getInfoTypeForString("UNITCOMBAT_SUBDUED", true) };
            for (int type = 0; type < GC.getNumUnitInfos(); ++type)
            {
                const CvUnitInfo& u = GC.getUnitInfo((UnitTypes)type);
                for (int animal = 0; animal < 2; ++animal)
                    if (excluded[animal] >= 0 && infoCombat(u, (UnitCombatTypes)excluded[animal])) r.excludedAnimalTypes[type] = 1;
                if (r.excludedAnimalTypes[type]) continue;
                const bool troop = u.getDomainType() == DOMAIN_LAND ? r.combatant >= 0 && infoCombat(u, (UnitCombatTypes)r.combatant)
                    : u.getDomainType() == DOMAIN_SEA && r.navalCombatant >= 0 && infoCombat(u, (UnitCombatTypes)r.navalCombatant);
                for (size_t i = 0; i < profiles; ++i)
                {
                    const Profile& profile = r.profiles[i];
                    if (profile.levels[0] == NO_PROMOTION) continue;
                    const CvPromotionInfo& p = GC.getPromotionInfo(profile.levels[0]);
                    if (u.getDomainType() != p.getStackSupportDomain()) continue;
                    const bool unitMatch = std::find(profile.units.begin(), profile.units.end(), (UnitTypes)type) != profile.units.end();
                    const bool carrier = p.isStackSupportCarrier() && u.getDomainCargo() == DOMAIN_AIR;
                    const bool match = p.getStackSupportProviders().empty()
                        ? profile.units.empty() && !p.isStackSupportCarrier() && !p.getStackSupportProviderAll().empty()
                        : anyInfo(u, p.getStackSupportProviders());
                    const size_t slot = type * profiles + i;
                    r.planningProviders[slot] = (unitMatch || carrier || match)
                        && allInfo(u, p.getStackSupportProviderAll()) && !anyInfo(u, p.getStackSupportProviderNot());
                    r.planningRecipients[slot] = allInfo(u, p.getStackSupportRecipientAll())
                        && (p.getStackSupportRecipients().empty() ? troop : anyInfo(u, p.getStackSupportRecipients()))
                        && !anyInfo(u, p.getStackSupportRecipientNot());
                    if (r.planningProviders[slot] || r.planningRecipients[slot]) r.planningHasRole[type] = 1;
                }
            }
        }

        // Deliberately approximate: static XML classes, no tier/strength/family
        // evaluation. Promotions that change a live class remain exact in combat.
        Pool& formation(Runtime& r, const CvPlot& plot, TeamTypes team)
        {
            Pool& result = r.pools[GC.getMap().plotNum(plot.getX(), plot.getY()) * MAX_TEAMS + team];
            if (result.formationPlot == &plot && result.formationRevision == plot.getStackSupportRevision())
            { ++r.formationHits; return result; }
            BuildTimer timer(r.formationMs, tracing ? r.frequency : 0);
            ++r.formationBuilds;
            result.formationCount[0] = result.formationCount[1] = 0;
            result.donors.assign(r.profiles.size(), 0); result.recipients.assign(r.profiles.size(), 0);
            foreach_(const CvUnit* u, plot.units())
            {
                if (u->getTeam() != team || u->isCargo() || u->isDead() || u->isDelayedDeath()) continue;
                if (u->isAnimal() || r.excludedAnimalTypes[u->getUnitType()]) { ++r.excludedAnimalScans; continue; }
                ++r.formationUnits;
                if (military(*u, r)) ++result.formationCount[u->getDomainType() == DOMAIN_SEA ? 1 : 0];
                if (!r.planningHasRole[u->getUnitType()]) continue;
                const size_t offset = u->getUnitType() * r.profiles.size();
                for (size_t i = 0; i < r.profiles.size(); ++i)
                {
                    if (!r.planningProviders[offset + i] && !r.planningRecipients[offset + i]) continue;
                    ++r.formationChecks;
                    const CvPromotionInfo& p = GC.getPromotionInfo(r.profiles[i].levels[0]);
                    // Immutable class matching is cached; these conditions are live.
                    if (r.planningProviders[offset + i] && u->baseCombatStr() > 0
                        && (!p.isStackSupportProviderDefensive() || u->isOnlyDefensive())
                        && (!p.isStackSupportProviderIntercept() || unaidedInterception(*u) > 0)
                        && (!p.isStackSupportCarrier() || provider(*u, r.profiles[i]))) result.donors[i] = 1;
                    if (r.planningRecipients[offset + i] && (!p.isStackSupportAttackersOnly() || u->canAttack())
                        && (!p.isStackSupportRecipientIntercept() || unaidedInterception(*u) > 0)) result.recipients[i] = 1;
                }
            }
            result.formationPlot = &plot; result.formationRevision = plot.getStackSupportRevision();
            return result;
        }

        bool unlocked(const Profile& profile, TeamTypes team)
        {
            for (int tier = 0; tier < 3; ++tier)
                if (profile.levels[tier] != NO_PROMOTION)
                {
                    const TechTypes tech = GC.getPromotionInfo(profile.levels[tier]).getTechPrereq();
                    if (tech == NO_TECH || GET_TEAM(team).isHasTech(tech)) return true;
                }
            return false;
        }

        int complement(Runtime& r, UnitTypes type, const Pool& destination, TeamTypes team)
        {
            const size_t offset = type * r.profiles.size();
            for (size_t i = 0; i < r.profiles.size(); ++i)
                if ((r.planningProviders[offset + i] && destination.recipients[i] && !destination.donors[i]
                    || r.planningRecipients[offset + i] && destination.donors[i]) && unlocked(r.profiles[i], team)) return 5;
            return 0;
        }

        int weight(const CvPromotionInfo& p)
        {
            return p.getCombatPercent() + p.getAttackCombatModifierChange() + p.getDefenseCombatModifierChange()
                + p.getCityAttackPercent() + p.getChanceFirstStrikesChange() * 5 + p.getWithdrawalChange()
                + p.getInterceptChange() + p.getStackSupportWeight();
        }

        Effects calculate(Runtime& r, const CvUnit& u, const CvPlot& plot)
        {
            PROFILE("StackPromotions::BuildUnit");
            BuildTimer timer(r.unitMs, tracing ? r.frequency : 0);
            ++r.unitBuilds;
            Effects result;
            if (!canReceiveSupport(u, r)) return result;
            const bool combatant = military(u, r);
            Pool& totals = pool(r, plot, u.getTeam());
            // At most one promotion from each XML family, including cross-era replacements.
            // Small ordered buffer: one family per profile at most. Keep the
            // old ascending family order and first-wins ties, without allocating
            // a tree node for every active family of every evaluated unit.
            typedef std::pair<int, PromotionTypes> Family;
            Family smallFamilies[32];
            std::vector<Family> largeFamilies;
            Family* families = smallFamilies;
            if (r.profiles.size() > 32)
            {
                largeFamilies.resize(r.profiles.size());
                families = &largeFamilies[0];
            }
            size_t familyCount = 0;
            for (size_t i = 0; i < r.profiles.size(); ++i)
            {
                const Profile& profile = r.profiles[i];
                if (profile.levels[0] == NO_PROMOTION) continue;
                if (totals.strength[i] <= 0) continue;
                const CvPromotionInfo& rule = GC.getPromotionInfo(profile.levels[0]);
                if (!recipient(u, rule, r)) continue;
                long long strength = totals.strength[i];
                if (u.plot() == &plot && provider(u, profile)) strength -= std::max(0, u.baseCombatStr());
                int tier = StackPromotionMath::aidTier(strength, u.baseCombatStr());
                // Keep unlocked lower tiers when a stronger tier needs a later technology.
                while (tier > 0)
                {
                    const PromotionTypes level = profile.levels[tier - 1];
                    if (level != NO_PROMOTION)
                    {
                        const TechTypes tech = GC.getPromotionInfo(level).getTechPrereq();
                        if (tech == NO_TECH || GET_TEAM(u.getTeam()).isHasTech(tech)) break;
                    }
                    --tier;
                }
                if (!tier) continue;
                PromotionTypes id = profile.levels[tier - 1];
                const CvPromotionInfo& promo = GC.getPromotionInfo(id);
                const int family = rule.getStackSupportFamily();
                size_t found = 0;
                while (found < familyCount && families[found].first < family) ++found;
                if (found < familyCount && families[found].first == family)
                {
                    if (weight(promo) > weight(GC.getPromotionInfo(families[found].second))) families[found].second = id;
                }
                else
                {
                    for (size_t j = familyCount; j > found; --j) families[j] = families[j - 1];
                    families[found] = std::make_pair(family, id);
                    ++familyCount;
                }
            }
            for (size_t i = 0; i < familyCount; ++i) add(result, families[i].second);
            // Nonmilitary aid recipients do not count as troops or suffer crowding.
            if (combatant)
            {
                const int count = totals.count[u.getDomainType() == DOMAIN_SEA ? 1 : 0] + (u.plot() != &plot ? 1 : 0);
                const int tier = StackPromotionMath::overcrowdedTier(count, limit(u.getTeam(), plot, u.getDomainType()));
                if (tier) add(result, r.crowded[tier - 1]);
            }
            return result;
        }
    }

    EvaluationScope::EvaluationScope(bool exact, EvaluationPhase timedPhase, int timedRole)
        : previous(detailedEvaluation), previousPlanning(planningEvaluation), phase(timedPhase), unitRole(timedRole), started(0)
    {
        detailedEvaluation = exact; planningEvaluation = planningEvaluation || !exact;
        if (tracing && phase != NO_PHASE)
        {
            LARGE_INTEGER ticks;
            if (!traceFrequency && QueryPerformanceFrequency(&ticks)) traceFrequency = double(ticks.QuadPart);
            QueryPerformanceCounter(&ticks); started = ticks.QuadPart;
        }
    }
    EvaluationScope::~EvaluationScope()
    {
        if (started && traceFrequency > 0)
        {
            LARGE_INTEGER ticks; QueryPerformanceCounter(&ticks);
            const double ms = 1000.0 * double(ticks.QuadPart - started) / traceFrequency;
            ++phaseCalls[phase]; phaseMs[phase] += ms;
            if (unitRole >= 0 && unitRole < NUM_UNITAI_TYPES) { ++roleCalls[unitRole]; roleMs[unitRole] += ms; }
        }
        detailedEvaluation = previous; planningEvaluation = previousPlanning;
    }
    MechanicsScope::MechanicsScope() { ++mechanicsDepth; }
    MechanicsScope::~MechanicsScope() { --mechanicsDepth; }
    bool detailed() { return mechanicsDepth > 0 || (detailedEvaluation && !planningEvaluation); }
    bool detailedForCombat(bool opponent) { return mechanicsDepth > 0 || (!planningEvaluation && (detailedEvaluation || opponent)); }
    void initialize() { if (enabled()) runtime(); }

    bool enabled() { return GC.getGame().isOption(GAMEOPTION_COMBAT_STACK_PROMOTIONS); }
    bool eligible(const CvUnit& unit) { return enabled() && military(unit, runtime()); }
    void reset() { InterlockedIncrement(&generation); }
    void releaseThreadCache() { delete local; local = NULL; }
    void invalidateTeam(TeamTypes team) { if (team >= 0 && team < MAX_TEAMS) InterlockedIncrement(&teamGeneration[team]); }

    int limit(TeamTypes team, const CvPlot& plot, DomainTypes)
    {
        // The DomainTypes argument is unused here: the crowding cap is the same for land and sea.
        // Callers count formations per domain separately (see formationCount[]) but share this one
        // numeric cap. The param stays in the signature so the caps could diverge per domain later
        // without touching call sites; change this body, not the callers, if that is ever wanted.
        Runtime& r = runtime();
        const unsigned version = teamGeneration[team];
        if (r.teamVersions[team] != version)
        {
            r.teamLimits[team] = 1;
            for (size_t i = 0; i < r.technologies.size(); ++i)
                if (GET_TEAM(team).isHasTech(r.technologies[i].first)) r.teamLimits[team] += r.technologies[i].second;
            r.teamVersions[team] = version;
        }
        return std::max(1, r.teamLimits[team]) + (plot.isCity() ? 2 : plot.isCity(true, team) ? 1 : 0);
    }

    const Effects& effects(const CvUnit& unit, const CvPlot* at)
    {
        static const Effects empty;
        if (!detailed()) { ++planningQueries; return empty; }
        if (!enabled() || !unit.plot() || unit.isCargo() || unit.isDead() || unit.isDelayedDeath()) return empty;
        Runtime& r = runtime();
        if (unit.isAnimal() || r.excludedAnimalTypes[unit.getUnitType()]) { ++r.excludedAnimalQueries; return empty; }
        if (!at) at = unit.plot();
        ++r.queries;
        const unsigned version = teamGeneration[unit.getTeam()];
        const unsigned slot = (unsigned(unit.getID()) * 31u + unsigned(unit.getOwner()) * 17u + unsigned(GC.getMap().plotNum(at->getX(), at->getY()))) & 511u;
        UnitResult& cache = r.results[slot];
        if (cache.unit == &unit && cache.owner == unit.getOwner() && cache.id == unit.getID() && cache.plot == at
            && cache.revision == at->getStackSupportRevision() && cache.sourceRevision == unit.plot()->getStackSupportRevision()
            && cache.teamRevision == version)
        { ++r.hits; return cache.result; }
        cache.result = calculate(r, unit, *at);
        cache.unit = &unit; cache.owner = unit.getOwner(); cache.id = unit.getID(); cache.plot = at;
        cache.revision = at->getStackSupportRevision(); cache.sourceRevision = unit.plot()->getStackSupportRevision(); cache.teamRevision = version;
        return cache.result;
    }

    int value(const CvUnit& unit, Stat stat) { return effects(unit).stats[stat]; }
    bool has(const CvUnit& unit, PromotionTypes p)
    {
        if (p < 0 || p >= GC.getNumPromotionInfos() || !GC.getPromotionInfo(p).getStackSupportKind()) return false;
        const Effects& e = effects(unit);
        for (int i = 0; i < e.count; ++i) if (e.promotions[i] == p) return true;
        return false;
    }
    int versus(const CvUnit& unit, UnitCombatTypes combat)
    {
        if (!detailed()) { ++planningQueries; return 0; }
        if (!enabled()) return 0;
        Runtime& r = runtime();
        if (unit.isAnimal() || r.excludedAnimalTypes[unit.getUnitType()]) { ++r.excludedAnimalQueries; return 0; }
        if (combat < 0 || (size_t)combat >= r.versusTargets.size() || !r.versusTargets[combat]) return 0;
        const Effects& e = effects(unit); int total = 0;
        for (int i = 0; i < e.count; ++i) total += GC.getPromotionInfo(e.promotions[i]).getUnitCombatModifierPercent(combat);
        return total;
    }
    int featureAttack(const CvUnit& unit, FeatureTypes feature)
    {
        if (!detailed()) { ++planningQueries; return 0; }
        if (!enabled()) return 0;
        Runtime& r = runtime();
        if (unit.isAnimal() || r.excludedAnimalTypes[unit.getUnitType()]) { ++r.excludedAnimalQueries; return 0; }
        if (feature < 0 || (size_t)feature >= r.featureTargets.size() || !r.featureTargets[feature]) return 0;
        const Effects& e = effects(unit); int total = 0;
        for (int i = 0; i < e.count; ++i) total += GC.getPromotionInfo(e.promotions[i]).getFeatureAttackPercent(feature);
        return total;
    }
    int healingRate(const CvUnit& unit, const CvPlot* at, int otherwise)
    { return enabled() ? StackPromotionMath::healWithCongestion(otherwise, effects(unit, at).stats[HEAL]) : std::max(0, otherwise); }

    int mergePreference(const CvUnit& joining, const CvSelectionGroup& target, bool wholeGroup)
    {
        if (!enabled() || !target.getHeadUnit() || !target.plot() || !joining.plot()
            || target.getHeadUnit()->getTeam() != joining.getTeam() || joining.plot() == target.plot()
            || joining.isCargo() || joining.isDead() || joining.isDelayedDeath()) return 0;
        const DomainTypes domain = joining.getDomainType();
        if (domain != DOMAIN_LAND && domain != DOMAIN_SEA || target.getHeadUnit()->getDomainType() != domain) return 0;
        const AreaAITypes posture = joining.area()->getAreaAIType(joining.getTeam());
        if (posture == NO_AREAAI || posture == AREAAI_NEUTRAL) return 0;
        Runtime& r = runtime();
        if (joining.isAnimal() || r.excludedAnimalTypes[joining.getUnitType()]) return 0;
        ++r.mergeQueries;
        if (!r.planningHasRole[joining.getUnitType()] && !military(joining, r)) return 0;
        const Pool& destination = formation(r, *target.plot(), joining.getTeam());
        const int initialCount = destination.formationCount[domain == DOMAIN_SEA ? 1 : 0];
        int count = initialCount;
        if (wholeGroup)
        {
            foreach_(const CvUnit* u, joining.getGroup()->units())
                if (military(*u, r) && u->getDomainType() == domain) ++count;
        }
        else if (military(joining, r)) ++count;
        const int tier = count > initialCount ? StackPromotionMath::overcrowdedTier(count, limit(joining.getTeam(), *target.plot(), domain)) : 0;
        return std::max(-30, complement(r, joining.getUnitType(), destination, joining.getTeam()) - tier * 10);
    }

    int productionPreference(const CvCity& city, UnitTypes type)
    {
        if (!enabled()) return 0;
        const AreaAITypes posture = city.area()->getAreaAIType(city.getTeam());
        if (posture == NO_AREAAI || posture == AREAAI_NEUTRAL) return 0;
        Runtime& r = runtime(); ++r.productionQueries;
        if (!r.planningHasRole[type]) return 0;
        const CvUnitInfo& u = GC.getUnitInfo(type);
        const DomainTypes domain = (DomainTypes)u.getDomainType();
        if (domain != DOMAIN_LAND && domain != DOMAIN_SEA) return 0;
        const Pool& p = formation(r, *city.plot(), city.getTeam());
        const int troop = domain == DOMAIN_SEA ? r.navalCombatant : r.combatant;
        if (troop >= 0 && infoCombat(u, (UnitCombatTypes)troop)
            && p.formationCount[domain == DOMAIN_SEA ? 1 : 0] >= limit(city.getTeam(), *city.plot(), domain)) return 0;
        return complement(r, type, p, city.getTeam());
    }
    int techValue(TechTypes tech) { return enabled() ? GC.getTechInfo(tech).getStackSupportLimitChange() * 10 : 0; }

    void writeStats()
    {
        if (!tracing) return;
        const char* phases[NUM_PHASES] = { "playerUpdate", "groupUpdate", "unitUpdate", "upgrade", "promote", "promotionValue" };
        for (int phase = 0; phase < NUM_PHASES; ++phase)
        {
            if (phaseCalls[phase])
            {
                CvString text = CvString::format("turn=%d phase=%s calls=%I64u wallMs=%.3f thread=%u nested=1",
                    GC.getGame().getGameTurn(), phases[phase], phaseCalls[phase], phaseMs[phase], GetCurrentThreadId());
                gDLL->logMsg("FastAid.log", text.c_str(), false, false);
            }
            phaseCalls[phase] = 0; phaseMs[phase] = 0;
        }
        for (int role = 0; role < NUM_UNITAI_TYPES; ++role)
        {
            if (roleCalls[role])
            {
                CvString text = CvString::format("turn=%d unitAIRole=%d calls=%I64u wallMs=%.3f thread=%u nested=1",
                    GC.getGame().getGameTurn(), role, roleCalls[role], roleMs[role], GetCurrentThreadId());
                gDLL->logMsg("FastAid.log", text.c_str(), false, false);
            }
            roleCalls[role] = 0; roleMs[role] = 0;
        }
        if (!enabled() || !local) return;
        Runtime& r = *local;
        size_t payload = sizeof(r.results) + r.versusTargets.capacity() + r.featureTargets.capacity() + r.recipientClasses.capacity();
        for (std::map<int, Pool>::const_iterator i = r.pools.begin(); i != r.pools.end(); ++i)
            payload += sizeof(Pool) + i->second.strength.capacity() * sizeof(long long) + i->second.donors.capacity() + i->second.recipients.capacity();
        payload += r.planningProviders.capacity() + r.planningRecipients.capacity() + r.planningHasRole.capacity() + r.excludedAnimalTypes.capacity();
        CvString text = CvString::format("turn=%d queries=%I64u hits=%I64u poolBuilds=%I64u poolUnits=%I64u unitBuilds=%I64u mergeQueries=%I64u productionQueries=%I64u activePools=%u cachePayloadBytes=%u unitMs=%.3f poolMs=%.3f planningSkipped=%I64u formationBuilds=%I64u formationHits=%I64u formationUnits=%I64u formationChecks=%I64u formationMs=%.3f planningRoleBytes=%u thread=%u policy=xml-fast-wild-subdued-excluded excludedAnimalQueries=%I64u excludedAnimalScans=%I64u",
            GC.getGame().getGameTurn(), r.queries, r.hits, r.poolBuilds, r.poolUnits, r.unitBuilds, r.mergeQueries,
            r.productionQueries, (unsigned)r.pools.size(), (unsigned)payload, r.unitMs, r.poolMs, planningQueries, r.formationBuilds, r.formationHits,
            r.formationUnits, r.formationChecks, r.formationMs,
            (unsigned)(r.planningProviders.capacity() + r.planningRecipients.capacity() + r.planningHasRole.capacity()), GetCurrentThreadId(), r.excludedAnimalQueries, r.excludedAnimalScans);
        gDLL->logMsg("StackPromotions.log", text.c_str(), false, false);
        r.queries = r.hits = r.poolBuilds = r.poolUnits = r.unitBuilds = r.mergeQueries = r.productionQueries = 0;
        r.unitMs = r.poolMs = r.formationMs = 0;
        planningQueries = r.formationBuilds = r.formationHits = r.formationUnits = r.formationChecks = 0;
        r.excludedAnimalQueries = r.excludedAnimalScans = 0;
    }
}
