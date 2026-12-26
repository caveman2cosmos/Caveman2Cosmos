#include "CvGameCoreDLL.h"
#include "PeacekeepingMissions.h"
#include "CvGame.h"
#include "CvDeal.h"
#include "CvMap.h"
#include "CvPlot.h"
#include "CvUnit.h"
#include "CvUnitAI.h"
#include "CvPlayerAI.h"
#include "CvTeamAI.h"
#include "CvCityAI.h"
#include "CvSelectionGroupAI.h"
#include "CvPopupInfo.h"
#include "CvDLLInterfaceIFaceBase.h"
#include "CvTaggedSaveFormatWrapper.h"
#include "CvGameCoreUtils.h"
#include "CvReachablePlotSet.h"

namespace PeacekeepingMissions
{
    namespace
    {
        enum { Pending = 1, Active = 2 };
        struct Mandate
        {
            int id, state, turn;
            VoteSourceTypes source;
            TeamTypes aggressor, host;
            int votes[MAX_PLAYERS];
            int entered[MAX_PLAYERS];
            Mandate() : id(0), state(0), turn(0), source(NO_VOTESOURCE), aggressor(NO_TEAM), host(NO_TEAM)
            { std::fill_n(votes, MAX_PLAYERS, (int)NO_PLAYER_VOTE); std::fill_n(entered, MAX_PLAYERS, 0); }
        };
        std::vector<Mandate> mandates;
        std::set<int> displayed;
        int nextId = 1, aidTurn = -1;
        int aidSent[MAX_PLAYERS];

        int kind(VoteSourceTypes source)
        {
            if (source < 0 || source >= GC.getNumVoteSourceInfos()) return -1;
            const char* type = GC.getVoteSourceInfo(source).getType();
            if (!strcmp(type, "DIPLOVOTE_UN")) return 0;
            if (!strcmp(type, "DIPLOVOTE_POPE")) return 1;
            if (!strcmp(type, "DIPLOVOTE_CVIENNA")) return 2;
            return -1;
        }
        bool current(const Mandate& m)
        {
            return m.aggressor >= 0 && m.aggressor < MAX_PC_TEAMS
                && m.host >= 0 && m.host < MAX_PC_TEAMS && m.aggressor != m.host
                && kind(m.source) >= 0 && GET_TEAM(m.aggressor).isAlive()
                && GET_TEAM(m.host).isAlive() && GET_TEAM(m.aggressor).isAtWar(m.host);
        }
        bool supporter(const Mandate& m, PlayerTypes player)
        {
            if (player < 0 || player >= MAX_PC_PLAYERS || m.votes[player] != PLAYER_VOTE_YES) return false;
            const CvPlayerAI& p = GET_PLAYER(player);
            const CvTeamAI& team = GET_TEAM(p.getTeam());
            return p.isAlive() && !p.isNPC() && !p.isMinorCiv()
                && p.getTeam() != m.aggressor && p.getTeam() != m.host
                && !team.isAtWar(m.host) && !team.isVassal(m.aggressor)
                && !GET_TEAM(m.aggressor).isVassal(p.getTeam());
        }
        bool supporterTeam(const Mandate& m, TeamTypes team)
        {
            for (int i = 0; i < MAX_PC_PLAYERS; ++i)
                if (GET_PLAYER((PlayerTypes)i).getTeam() == team && supporter(m, (PlayerTypes)i)) return true;
            return false;
        }
        bool landUnit(const CvUnit& unit)
        { return !unit.isDead() && !unit.isDelayedDeath() && !unit.isNPC() && !unit.isCargo()
                && unit.getDomainType() == DOMAIN_LAND && unit.canFight(); }
        const char* missionName(VoteSourceTypes source)
        {
            switch (kind(source))
            {
                case 1: return "TXT_KEY_PEACE_MISSION_FAITH";
                case 2: return "TXT_KEY_PEACE_MISSION_CONGRESS";
                default: return "TXT_KEY_PEACE_MISSION_UN";
            }
        }
        bool ready(const Mandate& m) { return m.state == Active && current(m); }
        void dirty()
        {
            gDLL->getInterfaceIFace()->setDirty(PlotListButtons_DIRTY_BIT, true);
            gDLL->getInterfaceIFace()->setDirty(UnitInfo_DIRTY_BIT, true);
            gDLL->getInterfaceIFace()->setDirty(ColoredPlots_DIRTY_BIT, true);
            if (GC.IsGraphicsInitialized()) GC.getGame().updateUnitEnemyGlow();
            CvReachablePlotSet::ClearCache();
#ifdef PLOT_DANGER_CACHING
            CvPlayerAI::ClearPlotDangerCache();
#endif
        }
        void announce(const Mandate& m, const char* key)
        {
            const CvWString text = gDLL->getText(key, GET_TEAM(m.aggressor).getName().GetCString(),
                GET_TEAM(m.host).getName().GetCString(), GC.getVoteSourceInfo(m.source).getDescription());
            for (int i = 0; i < MAX_PC_PLAYERS; ++i)
                if (GET_PLAYER((PlayerTypes)i).isAlive() && (GET_PLAYER((PlayerTypes)i).isVotingMember(m.source)
                    || GET_PLAYER((PlayerTypes)i).getTeam() == m.aggressor))
                    AddDLLMessage((PlayerTypes)i, false, GC.getEVENT_MESSAGE_TIME(), text,
                        NULL, MESSAGE_TYPE_MAJOR_EVENT, NULL, GC.getCOLOR_HIGHLIGHT_TEXT());
        }
        int motivation(const Mandate& m, PlayerTypes player)
        {
            const CvPlayerAI& p = GET_PLAYER(player);
            const AttitudeTypes towardA = GET_TEAM(p.getTeam()).AI_getAttitude(m.aggressor);
            if (towardA >= ATTITUDE_PLEASED || p.AI_isFinancialTrouble()) return 0;
            int desire = towardA == ATTITUDE_FURIOUS ? 100 : towardA == ATTITUDE_ANNOYED ? 70 : 25;
            if (GET_TEAM(p.getTeam()).AI_getAttitude(m.host) >= ATTITUDE_PLEASED) desire += 15;
            if (GET_TEAM(p.getTeam()).isAtWar()) desire /= 2;
            const ReligionTypes religion = GC.getGame().getVoteSourceReligion(m.source);
            if (religion != NO_RELIGION && p.getStateReligion() != religion)
                desire = desire * p.getReligionPopulation(religion) / std::max(1, 2 * p.getTotalPopulation());
            return std::min(100, desire);
        }
        bool comply(const Mandate& m)
        {
            const CvTeamAI& a = GET_TEAM(m.aggressor);
            const CvTeamAI& b = GET_TEAM(m.host);
            const CvPlayerAI& leader = GET_PLAYER(a.getLeaderID());
            if (leader.AI_isFinancialTrouble()) return true;
            const int ours = a.AI_getWarSuccess(m.host), theirs = b.AI_getWarSuccess(m.aggressor);
            if (theirs > ours + 3 * GC.getWAR_SUCCESS_ATTACKING()) return true;
            int resistance = 35 + (a.AI_isChosenWar(m.host) ? 25 : 0)
                + (a.getPower(true) > b.getDefensivePower() ? 15 : -20)
                + (ours > theirs ? 15 : 0)
                - GC.getLeaderHeadInfo(leader.getPersonalityType()).getBasePeaceWeight() * 3;
            return GC.getGame().getSorenRandNum(100, "Peacekeeping mission compliance") >= range(resistance, 5, 95);
        }
    }

    bool enabled() { return GC.getGame().isOption(GAMEOPTION_PEACEKEEPING_MISSIONS) && GC.getGame().isOption(GAMEOPTION_ENABLE_UNITED_NATIONS); }
    int syncChecksum()
    {
        if (!enabled()) return 0;
        unsigned int hash = 2166136261u;
        hash = (hash ^ (unsigned int)nextId) * 16777619u;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            const int values[] = { m.id, m.state, m.turn, m.source, m.aggressor, m.host };
            for (int v = 0; v < 6; ++v) hash = (hash ^ (unsigned int)values[v]) * 16777619u;
            for (int p = 0; p < MAX_PC_PLAYERS; ++p)
            {
                hash = (hash ^ (unsigned int)m.votes[p]) * 16777619u;
                hash = (hash ^ (unsigned int)m.entered[p]) * 16777619u;
            }
        }
        return (int)(hash & 0x7fffffffu);
    }
    bool theatre(TeamTypes territory, TeamTypes observer)
    {
        if (!enabled() || territory == NO_TEAM || observer == NO_TEAM) return false;
        for (size_t i = 0; i < mandates.size(); ++i)
            if (ready(mandates[i]) && mandates[i].host == territory
                && (mandates[i].aggressor == observer || supporterTeam(mandates[i], observer))) return true;
        return false;
    }
    int count() { return (int)mandates.size(); }
    int state(int index) { return index >= 0 && index < (int)mandates.size() ? mandates[index].state : 0; }
    void debugResolve(int index, bool accept)
    {
        if ((!GC.getGame().isDebugMode() && gDLL->getChtLvl() <= 0) || index < 0 || index >= (int)mandates.size()) return;
        resolve(GET_TEAM(mandates[index].aggressor).getSecretaryID(), mandates[index].id, accept);
    }
    bool resolution(VoteSourceTypes source, const VoteSelectionSubData& vote)
    { return enabled() && kind(source) >= 0 && vote.eVote >= 0 && vote.eVote < GC.getNumVoteInfos()
            && GC.getVoteInfo(vote.eVote).isForcePeace(); }

    bool valid(VoteSourceTypes source, const VoteSelectionSubData& data)
    {
        if (!resolution(source, data) || data.ePlayer < 0 || data.ePlayer >= MAX_PC_PLAYERS
            || data.eOtherPlayer < 0 || data.eOtherPlayer >= MAX_PC_PLAYERS) return false;
        const CvPlayerAI& a = GET_PLAYER(data.ePlayer);
        const CvPlayerAI& b = GET_PLAYER(data.eOtherPlayer);
        if (!a.isAlive() || !b.isAlive() || a.isNPC() || b.isNPC() || a.isMinorCiv() || b.isMinorCiv()
            || a.getTeam() == b.getTeam() || !GET_TEAM(a.getTeam()).isAtWar(b.getTeam())
            || !b.isVotingMember(source) || GET_TEAM(a.getTeam()).isAVassal()
            || GET_TEAM(b.getTeam()).isAVassal() || !GET_TEAM(a.getTeam()).canChangeWarPeace(b.getTeam())) return false;
        for (size_t i = 0; i < mandates.size(); ++i)
            if (current(mandates[i]) && mandates[i].source == source
                && mandates[i].aggressor == a.getTeam() && mandates[i].host == b.getTeam()) return false;
        return true;
    }

    PlayerVoteTypes vote(const VoteSelectionSubData& data, VoteSourceTypes source, PlayerTypes player)
    {
        if (!valid(source, data)) return PLAYER_VOTE_NO;
        const CvPlayerAI& p = GET_PLAYER(player);
        const TeamTypes a = GET_PLAYER(data.ePlayer).getTeam(), b = GET_PLAYER(data.eOtherPlayer).getTeam();
        const CvTeamAI& team = GET_TEAM(p.getTeam());
        if (p.getTeam() == a || team.isVassal(a)) return PLAYER_VOTE_NO;
        if (p.getTeam() == b)
        {
            const int lead = team.AI_getWarSuccess(a) - GET_TEAM(a).AI_getWarSuccess(b);
            return lead > 4 * GC.getWAR_SUCCESS_CITY_CAPTURING() && team.getPower(true) > GET_TEAM(a).getPower(true)
                ? PLAYER_VOTE_NO : PLAYER_VOTE_YES;
        }
        if (team.isAtWar(b)) return PLAYER_VOTE_NO;
        if (team.isVassal(b) || team.isAtWar(a)) return PLAYER_VOTE_YES;
        if (team.AI_getAttitude(a) >= ATTITUDE_PLEASED) return PLAYER_VOTE_NO;
        const int preference = team.AI_getAttitudeVal(b) - team.AI_getAttitudeVal(a);
        if (preference > 1 || team.AI_getAttitude(b) >= ATTITUDE_PLEASED) return PLAYER_VOTE_YES;
        if (preference < -1) return PLAYER_VOTE_NO;
        const int peaceWeight = GC.getLeaderHeadInfo(p.getPersonalityType()).getBasePeaceWeight();
        return peaceWeight >= 5 ? PLAYER_VOTE_YES : PLAYER_VOTE_ABSTAIN;
    }

    void passed(const VoteTriggeredData& data)
    {
        if (!valid(data.eVoteSource, data.kVoteOption)) return;
        const TeamTypes host = GET_PLAYER(data.kVoteOption.eOtherPlayer).getTeam();
        bool consent = false;
        for (int i = 0; i < MAX_PC_PLAYERS; ++i)
            if (GET_PLAYER((PlayerTypes)i).getTeam() == host
                && GC.getGame().getPlayerVote((PlayerTypes)i, data.getID()) == PLAYER_VOTE_YES) consent = true;
        if (!consent) return;
        Mandate m;
        m.id = nextId++; m.state = Pending; m.turn = GC.getGame().getGameTurn();
        m.source = data.eVoteSource; m.aggressor = GET_PLAYER(data.kVoteOption.ePlayer).getTeam(); m.host = host;
        for (int i = 0; i < MAX_PC_PLAYERS; ++i)
            m.votes[i] = GC.getGame().getPlayerVote((PlayerTypes)i, data.getID());
        mandates.push_back(m);
        const PlayerTypes receiver = GET_TEAM(m.aggressor).getSecretaryID();
        if (receiver != NO_PLAYER && !GET_PLAYER(receiver).isHumanPlayer()) resolve(receiver, m.id, comply(m));
        dirty();
    }

    void endorse(PlayerTypes player)
    {
        if (!enabled()) return;
        for (int i = 0; i < MAX_PC_PLAYERS; ++i)
        {
            CvPlayerAI& observer = GET_PLAYER((PlayerTypes)i);
            const int count = observer.AI_getMemoryCount(player, MEMORY_DEFIED_PEACE_RESOLUTION);
            if (count)
            {
                observer.AI_changeMemoryCount(player, MEMORY_DEFIED_PEACE_RESOLUTION, -count);
                observer.AI_invalidateAttitudeCache(player);
            }
        }
    }

    void resolve(PlayerTypes player, int id, bool accept)
    {
        if (!enabled() || player < 0 || player >= MAX_PC_PLAYERS) return;
        for (size_t n = 0; n < mandates.size(); ++n)
        {
            Mandate& m = mandates[n];
            if (m.id != id || m.state != Pending || !current(m)
                || GET_PLAYER(player).getTeam() != m.aggressor
                || GET_TEAM(m.aggressor).getSecretaryID() != player) continue;
            if (accept)
            {
                // A treaty with B only; never end A's unrelated wars.
                GET_PLAYER(player).forcePeace(GET_TEAM(m.host).getLeaderID());
                m.state = 0;
                announce(m, "TXT_KEY_PEACEKEEPING_MISSIONS_ACCEPTED");
            }
            else
            {
                m.state = Active;
                VoteSelectionSubData data; data.ePlayer = player;
                // Keep existing city anger/loyalty consequences, including their
                // source religion. The old veto is replaced only for peace votes.
                const VoteTypes peaceVote = (VoteTypes)GC.getInfoTypeForString(kind(m.source) == 0 ? "VOTE_UN_FORCE_PEACE"
                    : kind(m.source) == 1 ? "VOTE_FORCE_PEACE" : "VOTE_CONGVIENNA_FORCE_PEACE");
                data.eVote = peaceVote;
                for (int a = 0; a < MAX_PC_PLAYERS; ++a)
                    if (GET_PLAYER((PlayerTypes)a).isAlive() && GET_PLAYER((PlayerTypes)a).getTeam() == m.aggressor)
                    {
                        GET_PLAYER((PlayerTypes)a).setDefiedResolution(m.source, data);
                        for (int i = 0; i < MAX_PC_PLAYERS; ++i)
                            if (m.votes[i] == PLAYER_VOTE_YES && GET_PLAYER((PlayerTypes)i).isAlive()
                                && GET_PLAYER((PlayerTypes)i).getTeam() != m.aggressor)
                            {
                                CvPlayerAI& observer = GET_PLAYER((PlayerTypes)i);
                                if (!observer.AI_getMemoryCount((PlayerTypes)a, MEMORY_DEFIED_PEACE_RESOLUTION))
                                    observer.AI_changeMemoryCount((PlayerTypes)a, MEMORY_DEFIED_PEACE_RESOLUTION, 1);
                                observer.AI_invalidateAttitudeCache((PlayerTypes)a);
                                // Players who voted for peace cancel Open Borders with the aggressor after refusal.
                                foreach_(CvDeal& deal, GC.getGame().deals())
                                {
                                    const TeamTypes first = GET_PLAYER(deal.getFirstPlayer()).getTeam();
                                    const TeamTypes second = GET_PLAYER(deal.getSecondPlayer()).getTeam();
                                    if (!((first == observer.getTeam() && second == m.aggressor)
                                        || (second == observer.getTeam() && first == m.aggressor)))
                                        continue;

                                    // Open Borders can sit in either player's trade list depending on
                                    // how the deal was constructed, so scan both lists, not just the
                                    // first, and kill once afterwards (killing mid-scan frees the deal).
                                    bool bHasOpenBorders = false;
                                    for (CLLNode<TradeData>* node = deal.headFirstTradesNode();
                                        node && !bHasOpenBorders; node = deal.nextFirstTradesNode(node))
                                    {
                                        if (node->m_data.m_eItemType == TRADE_OPEN_BORDERS)
                                            bHasOpenBorders = true;
                                    }
                                    for (CLLNode<TradeData>* node = deal.headSecondTradesNode();
                                        node && !bHasOpenBorders; node = deal.nextSecondTradesNode(node))
                                    {
                                        if (node->m_data.m_eItemType == TRADE_OPEN_BORDERS)
                                            bHasOpenBorders = true;
                                    }
                                    if (bHasOpenBorders)
                                        deal.kill();
                                }
                            }
                    }
                announce(m, "TXT_KEY_PEACEKEEPING_MISSIONS_REFUSED");
            }
            dirty();
            return;
        }
    }

    bool pending(int id)
    {
        for (size_t i = 0; i < mandates.size(); ++i)
            if (mandates[i].id == id) return enabled() && mandates[i].state == Pending && current(mandates[i]);
        return false;
    }
    void postpone(int id)
    {
        // Closing the popup must not permanently suppress the decision.
        displayed.erase(id);
    }
    CvWString decisionHelp(int id)
    {
        for (size_t i = 0; i < mandates.size(); ++i)
            if (mandates[i].id == id)
                return gDLL->getText("TXT_KEY_PEACEKEEPING_MISSIONS_DECISION", GC.getVoteSourceInfo(mandates[i].source).getDescription(),
                    GET_TEAM(mandates[i].host).getName().GetCString(), GET_TEAM(mandates[i].host).getName().GetCString(),
                    GET_TEAM(mandates[i].host).getName().GetCString());
        return CvWString();
    }
    void update()
    {
        if (!enabled() || !GC.getGame().isFinalInitialized()) return;
        for (size_t i = 0; i < mandates.size();)
        {
            Mandate& m = mandates[i];
            if (!m.state || !current(m))
            {
                if (m.state == Active) announce(m, "TXT_KEY_PEACEKEEPING_MISSIONS_ENDED");
                displayed.erase(m.id); mandates.erase(mandates.begin() + i); dirty(); continue;
            }
            if (m.state == Pending && !displayed.count(m.id))
            {
                const PlayerTypes receiver = GET_TEAM(m.aggressor).getSecretaryID();
                // Non-human receivers are resolved from doTurn() instead (synced
                // once-per-turn processing), not here: this function is tied to
                // render frames, and comply() draws from the synced RNG, so its
                // call timing isn't guaranteed to line up across MP clients.
                if (receiver != NO_PLAYER && GET_PLAYER(receiver).isHumanPlayer())
                {
                    bool queued = false;
                    foreach_(const CvPopupInfo* info, GET_PLAYER(receiver).getPopups())
                        if (info->getText() == L"PEACEKEEPING_MISSIONS_DECISION" && info->getData1() == m.id) queued = true;
                    if (!queued)
                    {
                        CvPopupInfo* info = new CvPopupInfo(BUTTONPOPUP_DECLAREWARMOVE);
                        info->setText(L"PEACEKEEPING_MISSIONS_DECISION"); info->setData1(m.id);
                        gDLL->getInterfaceIFace()->addPopup(info, receiver);
                    }
                    displayed.insert(m.id);
                }
            }
            ++i;
        }
    }
    void doTurn()
    {
        if (!enabled()) return;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (m.state != Pending || !current(m)) continue;
            const PlayerTypes receiver = GET_TEAM(m.aggressor).getSecretaryID();
            if (receiver != NO_PLAYER && !GET_PLAYER(receiver).isHumanPlayer())
                resolve(receiver, m.id, comply(m));
        }
    }
    void reset()
    { mandates.clear(); displayed.clear(); nextId = 1; aidTurn = -1; std::fill_n(aidSent, MAX_PLAYERS, 0); }

    void write(CvTaggedSaveFormatWrapper& wrapper)
    {
        WRAPPER_WRITE(wrapper, "PeacekeepingMissions", nextId);
        const int count = (int)mandates.size();
        WRAPPER_WRITE(wrapper, "PeacekeepingMissions", count);
        for (int i = 0; i < count; ++i)
        {
            const Mandate& mandate = mandates[i];
            WRAPPER_WRITE_OBJECT_START(wrapper);
            WRAPPER_WRITE(wrapper, "PeacekeepingMission", mandate.id);
            WRAPPER_WRITE(wrapper, "PeacekeepingMission", mandate.state);
            WRAPPER_WRITE(wrapper, "PeacekeepingMission", mandate.turn);
            WRAPPER_WRITE_CLASS_ENUM(wrapper, "PeacekeepingMission", REMAPPED_CLASS_TYPE_VOTE_SOURCES, mandate.source);
            WRAPPER_WRITE(wrapper, "PeacekeepingMission", mandate.aggressor);
            WRAPPER_WRITE(wrapper, "PeacekeepingMission", mandate.host);
            WRAPPER_WRITE_ARRAY(wrapper, "PeacekeepingMission", MAX_PC_PLAYERS, mandate.votes);
            WRAPPER_WRITE_ARRAY(wrapper, "PeacekeepingMission", MAX_PC_PLAYERS, mandate.entered);
            WRAPPER_WRITE_OBJECT_END(wrapper);
        }
    }

    void read(CvTaggedSaveFormatWrapper& wrapper)
    {
        reset();
        int count = 0;
        WRAPPER_READ(wrapper,"PeacekeepingMissions",&nextId);
        WRAPPER_READ(wrapper,"PeacekeepingMissions",&count);
        if (nextId < 1 || count < 0 || count > MAX_PC_TEAMS * MAX_PC_TEAMS * 3)
        {
            reset();
            return;
        }
        for (int i = 0; i < count; ++i)
        {
            Mandate mandate;
            WRAPPER_READ_OBJECT_START(wrapper);
            WRAPPER_READ(wrapper,"PeacekeepingMission",&mandate.id);
            WRAPPER_READ(wrapper,"PeacekeepingMission",&mandate.state);
            WRAPPER_READ(wrapper,"PeacekeepingMission",&mandate.turn);
            WRAPPER_READ_CLASS_ENUM_ALLOW_MISSING(wrapper,"PeacekeepingMission",REMAPPED_CLASS_TYPE_VOTE_SOURCES,(int*)&mandate.source);
            WRAPPER_READ(wrapper,"PeacekeepingMission",(int*)&mandate.aggressor);
            WRAPPER_READ(wrapper,"PeacekeepingMission",(int*)&mandate.host);
            WRAPPER_READ_ARRAY_ALLOW_TRUNCATE(wrapper,"PeacekeepingMission",MAX_PC_PLAYERS,mandate.votes);
            WRAPPER_READ_ARRAY_ALLOW_TRUNCATE(wrapper,"PeacekeepingMission",MAX_PC_PLAYERS,mandate.entered);
            WRAPPER_READ_OBJECT_END(wrapper);
            for (int p = 0; p < MAX_PC_PLAYERS; ++p)
            {
                if (mandate.votes[p] < PLAYER_VOTE_NEVER || mandate.votes[p] > NO_PLAYER_VOTE)
                    mandate.votes[p] = NO_PLAYER_VOTE;
                if (mandate.entered[p] < 0 || mandate.entered[p] > 1)
                {
                    reset();
                    return;
                }
            }
            if (mandate.id > 0 && (mandate.state == Pending || mandate.state == Active) && kind(mandate.source) >= 0
                && mandate.aggressor >= 0 && mandate.aggressor < MAX_PC_TEAMS
                && mandate.host >= 0 && mandate.host < MAX_PC_TEAMS)
                mandates.push_back(mandate);
        }
        if (!enabled())
        {
            reset();
        }
    }

    bool warnMove(const CvSelectionGroup& group, const CvPlot& destination, int flags, bool shift)
    {
        if (!enabled() || (flags & MOVE_PEACEKEEPING_CONFIRMED) || !group.isHuman() || !group.getHeadUnit()) return false;
        const PlayerTypes player = group.getOwner();
        bool eligible = false;
        foreach_(const CvUnit* unit, group.units())
            if (landUnit(*unit)) { eligible = true; break; }
        if (!eligible || !group.generatePath(group.plot(), &destination, flags, false)) return false;

        CvWString text;
        bool faithOnly = true;
        std::set<std::pair<TeamTypes, TeamTypes> > listed;
        const CvPlot* previous = group.plot();
        for (CvPath::const_iterator it = group.getPath().begin(); it != group.getPath().end(); ++it)
        {
            const CvPlot* next = it.plot();
            if (next && next->isRevealed(group.getTeam(), false) && (!previous || previous->getTeam() != next->getTeam()))
                for (size_t i = 0; i < mandates.size(); ++i)
                {
                    const Mandate& m = mandates[i];
                    if (!ready(m) || m.host != next->getTeam() || !supporter(m, player) || m.entered[player]
                        || GET_TEAM(group.getTeam()).isAtWar(m.aggressor)) continue;
                    if (kind(m.source) != 1) faithOnly = false;
                    if (!listed.insert(std::make_pair(m.host, m.aggressor)).second) continue;
                    if (!text.empty()) text += L"[NEWLINE][NEWLINE]";
                    text += gDLL->getText("TXT_KEY_PEACEKEEPING_ENTER_BODY", GET_TEAM(m.host).getName().GetCString(),
                        GET_TEAM(m.aggressor).getName().GetCString(), GET_TEAM(m.aggressor).getName().GetCString());
                }
            previous = next;
        }
        if (text.empty()) return false;
        CvPopupInfo* info = new CvPopupInfo(BUTTONPOPUP_DECLAREWARMOVE);
        info->setText((CvWString(L"PEACEKEEPING_ENTRY\n") + text).c_str());
        info->setData1(group.getHeadUnit()->getID());
        info->setData2(destination.getX()); info->setData3(destination.getY());
        info->setFlags(flags | MOVE_PEACEKEEPING_CONFIRMED); info->setOption1(shift); info->setOption2(faithOnly);
        gDLL->getInterfaceIFace()->addPopup(info);
        return true;
    }

    void entered(const CvUnit& unit)
    {
        if (!enabled() || !GC.getGame().isFinalInitialized() || !landUnit(unit) || !unit.plot()) return;
        const PlayerTypes player = unit.getOwner();
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            Mandate& m = mandates[i];
            if (!ready(m) || m.host != unit.plot()->getTeam() || !supporter(m, player) || m.entered[player]
                || GET_TEAM(unit.getTeam()).isAtWar(m.aggressor)) continue;
            m.entered[player] = 1;
            for (int a = 0; a < MAX_PC_PLAYERS; ++a)
                if (GET_PLAYER((PlayerTypes)a).isAlive() && GET_PLAYER((PlayerTypes)a).getTeam() == m.aggressor)
                {
                    CvPlayerAI& aggressor = GET_PLAYER((PlayerTypes)a);
                    if (!aggressor.AI_getMemoryCount(player, MEMORY_PEACEKEEPING_INTERVENTION))
                        aggressor.AI_changeMemoryCount(player, MEMORY_PEACEKEEPING_INTERVENTION, 1);
                    aggressor.AI_invalidateAttitudeCache(player);
                }
        }
    }

    bool mayEnter(const CvUnit& unit, TeamTypes territory)
    {
        if (!enabled() || !landUnit(unit)) return false;
        for (size_t i = 0; i < mandates.size(); ++i)
            if (ready(mandates[i]) && mandates[i].host == territory && supporter(mandates[i], unit.getOwner())) return true;
        return false;
    }
    bool hostile(const CvUnit& unit, TeamTypes other, const CvPlot& at, const CvUnit* otherUnit)
    {
        if (!enabled() || other == unit.getTeam() || !landUnit(unit)) return false;
        if (otherUnit && !landUnit(*otherUnit)) return false;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (!ready(m) || at.getTeam() != m.host) continue;
            if (other == m.aggressor && supporter(m, unit.getOwner())) return true;
            if (unit.getTeam() == m.aggressor
                && (otherUnit ? supporter(m, otherUnit->getOwner()) : supporterTeam(m, other))) return true;
        }
        return false;
    }
    bool hostile(const CvUnit& a, const CvUnit& b, const CvPlot& at)
    { return hostile(a, b.getTeam(), at, &b); }
    bool target(const CvUnit& unit, PlayerTypes attacker, const CvPlot& at)
    {
        if (!enabled() || attacker < 0 || attacker >= MAX_PC_PLAYERS || !landUnit(unit)) return false;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (ready(m) && at.getTeam() == m.host
                && (unit.getTeam() == m.aggressor && supporter(m, attacker)
                    || GET_PLAYER(attacker).getTeam() == m.aggressor && supporter(m, unit.getOwner()))) return true;
        }
        return false;
    }
    VoteSourceTypes unitSource(const CvUnit& unit)
    {
        if (enabled() && landUnit(unit) && unit.plot())
            for (size_t i = 0; i < mandates.size(); ++i)
                if (ready(mandates[i]) && unit.plot()->getTeam() == mandates[i].host && supporter(mandates[i], unit.getOwner()))
                    return mandates[i].source;
        return NO_VOTESOURCE;
    }
    bool derivedPromotion(PromotionTypes promotion)
    {
        if (promotion == NO_PROMOTION) return false;
        const char* type = GC.getPromotionInfo(promotion).getType();
        return !strcmp(type, "PROMOTION_PEACEKEEPING_UN") || !strcmp(type, "PROMOTION_DEFENDER_OF_THE_FAITH") || !strcmp(type, "PROMOTION_CONGRESSIONAL_INTERVENTION");
    }
    bool hasPromotion(const CvUnit& unit, PromotionTypes promotion)
    {
        if (!enabled() || !derivedPromotion(promotion)) return false;
        const int k = kind(unitSource(unit));
        return k >= 0 && promotion == (PromotionTypes)GC.getInfoTypeForString(k == 0 ? "PROMOTION_PEACEKEEPING_UN"
            : k == 1 ? "PROMOTION_DEFENDER_OF_THE_FAITH" : "PROMOTION_CONGRESSIONAL_INTERVENTION", true);
    }
    void unitHelp(CvWStringBuffer& text, const CvUnit& unit)
    {
        if (!enabled() || !landUnit(unit) || !unit.plot()) return;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (!ready(m) || unit.plot()->getTeam() != m.host) continue;
            if (supporter(m, unit.getOwner()))
                text.append(gDLL->getText("TXT_KEY_PEACEKEEPING_MISSIONS_UNIT_HELP", gDLL->getText(missionName(m.source)).c_str(),
                    GET_TEAM(m.host).getName().GetCString(), GET_TEAM(m.aggressor).getName().GetCString(),
                    GET_TEAM(m.aggressor).getName().GetCString(), GET_TEAM(m.host).getName().GetCString()));
            else if (unit.getTeam() == m.aggressor)
                text.append(gDLL->getText(kind(m.source) == 1 ? "TXT_KEY_PEACEKEEPING_MISSIONS_CONDEMNED"
                    : "TXT_KEY_PEACEKEEPING_MISSIONS_INTERVENTION_TARGET", GC.getVoteSourceInfo(m.source).getDescription()));
        }
    }
    void battle(const CvUnit& winner, const CvUnit& loser, const CvPlot& at, bool attackingWinner)
    {
        if (!enabled() || GET_TEAM(winner.getTeam()).isAtWar(loser.getTeam())) return;
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (!ready(m) || at.getTeam() != m.host) continue;
            const TeamTypes winningSide = winner.getTeam() == m.aggressor ? m.aggressor : m.host;
            if ((winner.getTeam() == m.aggressor && supporter(m, loser.getOwner()))
                || (loser.getTeam() == m.aggressor && supporter(m, winner.getOwner())))
            {
                GET_TEAM(winningSide).AI_changeWarSuccess(winningSide == m.host ? m.aggressor : m.host,
                    attackingWinner ? GC.getWAR_SUCCESS_ATTACKING() : GC.getDefineINT("WAR_SUCCESS_DEFENDING"));
                return; // Overlapping institutional mandates must not double-count a battle.
            }
        }
    }
    int defensivePower(TeamTypes host, TeamTypes aggressor)
    {
        if (!enabled()) return 0;
        int result = 0;
        // Count each supporter once even when several organizations authorize
        // the same theatre. No global donor army is added to B's power.
        bool counted[MAX_PLAYERS] = {};
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (!ready(m) || m.host != host || m.aggressor != aggressor) continue;
            for (int p = 0; p < MAX_PC_PLAYERS; ++p)
                if (!counted[p] && supporter(m, (PlayerTypes)p))
                {
                    counted[p] = true;
                    foreach_(const CvUnit* unit, GET_PLAYER((PlayerTypes)p).units())
                        if (landUnit(*unit) && unit->plot() && unit->plot()->getTeam() == host && unit->plot()->isVisible(aggressor, false)
                            && !unit->isInvisible(aggressor))
                            result += std::max(1, unit->getUnitInfo().getPowerValue()) * unit->getHP() / std::max(1, unit->getMaxHP());
                }
        }
        return result;
    }
    bool seekPeace(TeamTypes aggressor, TeamTypes host)
    {
        if (!enabled() || aggressor == NO_TEAM || host == NO_TEAM || !GET_TEAM(aggressor).isAtWar(host)) return false;
        const int intervention = defensivePower(host, aggressor);
        return intervention > 0 && GET_TEAM(host).getPower(true) + intervention > GET_TEAM(aggressor).getPower(true) * 3 / 2;
    }

    bool AI_update(CvUnitAI& unit)
    {
        if (!enabled() || unit.isHuman() || !landUnit(unit) || !unit.canMove()
            || !unit.isGroupHead() || unit.getGroup()->isAutomated() || unit.isMadeAttack()) return false;
        if (aidTurn != GC.getGame().getGameTurn())
        { aidTurn = GC.getGame().getGameTurn(); std::fill_n(aidSent, MAX_PLAYERS, 0); }
        CvPlayerAI& player = GET_PLAYER(unit.getOwner());
        for (size_t i = 0; i < mandates.size(); ++i)
        {
            const Mandate& m = mandates[i];
            if (!ready(m) || !supporter(m, unit.getOwner()) || GET_TEAM(unit.getTeam()).isAtWar(m.aggressor)) continue;
            if (unit.plot()->getTeam() == m.host)
            {
                CvPlot* best = NULL; int bestOdds = 64;
                foreach_(CvPlot* plot, unit.plot()->adjacent())
                    if (plot->getTeam() == m.host && plot->isVisible(unit.getTeam(), false)
                        && unit.canEnterPlot(plot, MoveCheck::Attack))
                    {
                        const CvUnit* defender = plot->getBestDefender(NO_PLAYER, unit.getOwner(), &unit, true);
                        if (defender && hostile(unit, *defender, *plot))
                        {
                            const int odds = unit.AI_attackOdds(plot, false);
                            if (odds > bestOdds) { best = plot; bestOdds = odds; }
                        }
                    }
                if (best)
                { unit.getGroup()->pushMission(MISSION_MOVE_TO, best->getX(), best->getY(), MOVE_DIRECT_ATTACK); return true; }
            }
            else if (aidSent[unit.getOwner()] || motivation(m, unit.getOwner()) == 0 || unit.getHP() < unit.getMaxHP() * 3 / 4) continue;

            CvCity* origin = unit.plot()->getPlotCity();
            if (origin && unit.plot()->getTeam() == m.host)
            { unit.getGroup()->pushMission(MISSION_SKIP); return true; }
            if (unit.plot()->getTeam() == unit.getTeam()
                && (player.AI_getAnyPlotDanger(unit.plot(), 2, false)
                    || origin && unit.plot()->plotCount(PUF_canDefend, -1, -1, NULL, unit.getOwner())
                        < origin->AI_neededDefenders() + unit.getGroup()->getNumUnits())) continue;
            if (!origin && unit.plot()->getTeam() == unit.getTeam() && unit.AI_getUnitAIType() == UNITAI_EXPLORE) continue;

            int available = 0, committed = 0;
            foreach_(const CvUnit* other, player.units())
                if (landUnit(*other))
                {
                    ++available;
                    const CvPlot* destination = other->getGroup()->AI_getMissionAIPlot();
                    if (other->plot()->getTeam() == m.host || destination && destination->getTeam() == m.host) ++committed;
                }
            const int budget = available * motivation(m, unit.getOwner()) / 400;
            if (unit.plot()->getTeam() != m.host && committed + unit.getGroup()->getNumUnits() > budget)
            {
                // Once the budget is full, avoid recounting the same army for
                // every remaining group. Units already in B still defend it.
                if (committed >= budget) aidSent[unit.getOwner()] = 1;
                continue;
            }
            CvCity* bestCity = NULL; int distance = MAX_INT;
            for (int p = 0; p < MAX_PC_PLAYERS; ++p)
                if (GET_PLAYER((PlayerTypes)p).isAliveAndTeam(m.host))
                    foreach_(CvCity* city, GET_PLAYER((PlayerTypes)p).cities())
                    {
                        if (city->area() != unit.area()) continue; // First version: land routes, no overseas expedition planner.
                        const int d = plotDistance(unit.getX(), unit.getY(), city->getX(), city->getY());
                        if (d < distance) { distance = d; bestCity = city; }
                    }
            if (!bestCity) continue;
            if (unit.atPlot(bestCity->plot()))
            { unit.getGroup()->pushMission(MISSION_SKIP); return true; }
            int turns = 0;
            if (unit.getGroup()->generatePath(unit.plot(), bestCity->plot(), MOVE_NO_ENEMY_TERRITORY, false, &turns, 16))
            {
                if (unit.plot()->getTeam() != m.host) ++aidSent[unit.getOwner()];
                unit.getGroup()->pushMission(MISSION_MOVE_TO, bestCity->getX(), bestCity->getY(), MOVE_NO_ENEMY_TERRITORY,
                    false, false, MISSIONAI_GUARD_CITY, bestCity->plot());
                return true;
            }
        }
        return false;
    }
}
