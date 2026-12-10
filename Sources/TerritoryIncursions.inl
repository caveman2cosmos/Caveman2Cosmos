// Compiled once by CvPlayerAI.cpp, sharing the game's normal main-thread state.
namespace TerritoryIncursions
{
    bool enabled()
    { return GC.getGame().isOption(GAMEOPTION_CULTURE_FIXED_BORDERS); }

    bool fixedTeam(TeamTypes team)
    {
        if (team == NO_TEAM) return false;
        for (int i=0; i<MAX_PLAYERS; ++i)
            if (GET_PLAYER((PlayerTypes)i).isAlive() && GET_PLAYER((PlayerTypes)i).getTeam()==team
                && GET_PLAYER((PlayerTypes)i).hasFixedBorders()) return true;
        return false;
    }

    bool legalPassage(const CvUnit& unit, TeamTypes team)
    {
        if (team==NO_TEAM || team==unit.getTeam()) return true;
        const CvTeamAI& us=GET_TEAM(unit.getTeam());
        return us.isFriendlyTerritory(team) || us.isAtWar(team) || us.isOpenBorders(team)
            || (us.isLimitedBorders(team) && (unit.isOnlyDefensive() || !unit.canFight() || unit.isPassage()))
            || unit.isRivalTerritory() || unit.alwaysInvisible() || unit.isHiddenNationality()
            || PeacekeepingMissions::mayEnter(unit,team);
    }

    bool relaxedEntry(const CvUnit& unit, TeamTypes team)
    {
        return enabled() && team!=NO_TEAM && team!=unit.getTeam() && !unit.isNPC()
            && unit.getDomainType()!=DOMAIN_AIR && GET_TEAM(team).isAlive()
            && !legalPassage(unit,team) && !fixedTeam(team);
    }

    bool intruderAt(const CvUnit& unit, const CvPlot& plot)
    {
        return !unit.isDead() && !unit.isCargo() && plot.isOwned()
            && !GET_PLAYER(plot.getOwner()).isNPC()
            && relaxedEntry(unit,plot.getTeam());
    }

    bool targetFor(const CvUnit& defender, TeamTypes attackerTeam)
    {
        const CvPlot* plot=defender.plot();
        return plot && plot->getTeam()==attackerTeam && intruderAt(defender,*plot);
    }

    bool canDefendAgainst(const CvUnit& attacker, const CvUnit& defender)
    {
        return !attacker.isNPC() && !attacker.isCargo()
            && targetFor(defender,attacker.getTeam());
    }

    bool requiresWar(const CvUnit& unit, const CvPlot& plot)
    {
        if (!enabled()) return false;
        // Relaxed passage never grants entry to hostile cities or forts.
        const TeamTypes team=plot.getTeam();
        if (plot.isCity(true) && team!=NO_TEAM && GET_TEAM(team).isAlive()
            && !legalPassage(unit,team)) return true;
        if (!relaxedEntry(unit,team)) return false;
        if (!plot.isVisible(unit.getTeam(),false)) return false;
        foreach_(const CvUnit* other, plot.units())
            if (!other->isDead() && other->getTeam()==plot.getTeam()
                && !other->isInvisible(unit.getTeam(),false)) return true;
        return false;
    }

    bool localTarget(const CvUnit& unit, const CvPlot& plot)
    {
        if (!enabled() || plot.getTeam()!=unit.getTeam() || !plot.isVisible(unit.getTeam(),false)) return false;
        foreach_(const CvUnit* other, plot.units())
            if (canDefendAgainst(unit,*other) && !other->isInvisible(unit.getTeam(),false)) return true;
        return false;
    }

    bool mayLeaveGarrison(const CvUnit& unit)
    {
        const CvPlot* origin=unit.plot();
        return !origin->isCity() || origin->getTeam()!=unit.getTeam()
            || origin->plotCount(PUF_canDefend,-1,-1,NULL,unit.getOwner())>unit.getGroup()->getNumUnits();
    }

    bool localDefense(CvUnitAI& unit)
    {
        if (!enabled() || unit.isHuman() || unit.isNPC() || !unit.canAttack()
            || unit.isCargo() || !unit.canMove() || unit.getDomainType()==DOMAIN_AIR) return false;
        const CvPlot* origin=unit.plot();
        if (!mayLeaveGarrison(unit)) return false;
        CvPlot* best=NULL;
        int bestOdds=64;
        // Only the adjacent visible plots, never a remote army search or a pursuit order.
        foreach_(CvPlot* plot, origin->adjacent())
        {
            if (!localTarget(unit,*plot) || !unit.canEnterPlot(plot,MoveCheck::Attack)) continue;
            int turns=0;
            if (!unit.getGroup()->generatePath(origin,plot,0,false,&turns,1)
                || unit.getGroup()->getPathEndTurnPlot()!=plot) continue;
            const int odds=unit.AI_attackOdds(plot,false);
            if (odds>bestOdds) { bestOdds=odds; best=plot; }
        }
        if (!best) return false;
        unit.getGroup()->pushMission(MISSION_MOVE_TO,best->getX(),best->getY(),MOVE_DIRECT_ATTACK);
        return true;
    }

    bool pendingBorderDecision(TeamTypes visitor, TeamTypes host)
    {
        if (host == NO_TEAM || !enabled() || !fixedTeam(host)) return false;
        for (int i=0; i<MAX_PLAYERS; ++i)
            if (GET_PLAYER((PlayerTypes)i).isAlive() && GET_PLAYER((PlayerTypes)i).getTeam()==visitor
                && GET_PLAYER((PlayerTypes)i).AI_isBorderDecisionPending(host)) return true;
        return false;
    }

    bool unauthorizedAt(const CvUnit& unit, TeamTypes host)
    {
        return unit.plot() && unit.plot()->getTeam()==host && !unit.isDead()
            && !unit.isCargo() && !unit.isNPC() && unit.getDomainType()!=DOMAIN_AIR
            && !legalPassage(unit,host);
    }

    void resolveBorderDecision(PlayerTypes player, PlayerTypes host, bool declareWar)
    {
        if (player<0 || player>=MAX_PLAYERS || host<0 || host>=MAX_PLAYERS) return;
        CvPlayerAI& receiver=GET_PLAYER(player);
        const TeamTypes hostTeam=GET_PLAYER(host).getTeam();
        if (!receiver.AI_isBorderDecisionPending(hostTeam)) return;
        receiver.AI_setBorderDecisionPending(hostTeam,false);
        if (!enabled() || !receiver.isAlive() || !GET_PLAYER(host).isAlive() || !fixedTeam(hostTeam)) return;

        // Recheck current permissions: borders or treaties may have changed while queued.
        std::vector<CvUnit*> displaced;
        for (int i=0; i<MAX_PLAYERS; ++i)
            if (GET_PLAYER((PlayerTypes)i).isAlive() && GET_PLAYER((PlayerTypes)i).getTeam()==receiver.getTeam())
                foreach_(CvUnit* unit,GET_PLAYER((PlayerTypes)i).units())
                    if (unauthorizedAt(*unit,hostTeam)) displaced.push_back(unit);
        if (displaced.empty()) return;
        CvTeamAI& team=GET_TEAM(receiver.getTeam());
        if (declareWar && team.canDeclareWar(hostTeam))
        {
            WarPlanTypes plan=team.AI_getWarPlan(hostTeam);
            if (plan==WARPLAN_PREPARING_LIMITED) plan=WARPLAN_LIMITED;
            if (plan==WARPLAN_PREPARING_TOTAL) plan=WARPLAN_TOTAL;
            team.declareWar(hostTeam,true,plan);
            return; // War permits the troops to remain; declaration also validates plots.
        }
        // Use the normal expulsion policy, including transports and their cargo.
        for (size_t i=0; i<displaced.size(); ++i)
            if (unauthorizedAt(*displaced[i],hostTeam)) displaced[i]->jumpToNearestValidPlot(true);
    }

    void queueBorderDecision(PlayerTypes player, PlayerTypes host)
    {
        CvPopupInfo* info=new CvPopupInfo(BUTTONPOPUP_DECLAREWARMOVE);
        info->setText(L"FIXED_BORDER_DECISION");
        info->setData1(player); info->setData2(host);
        gDLL->getInterfaceIFace()->addPopup(info,player);
    }

    void restoreBorderDecisions()
    {
        // MP saves omit displayed popups. Recreate a missing prompt once after load.
        for (int i=0; i<MAX_PLAYERS; ++i)
        {
            CvPlayerAI& receiver=GET_PLAYER((PlayerTypes)i);
            for (int t=0; t<MAX_TEAMS; ++t)
            {
                const TeamTypes hostTeam=(TeamTypes)t;
                if (!receiver.AI_isBorderDecisionPending(hostTeam)) continue;
                if (!enabled() || !receiver.isAlive() || !fixedTeam(hostTeam))
                { receiver.AI_setBorderDecisionPending(hostTeam,false); continue; }
                const PlayerTypes host=GET_TEAM(hostTeam).getSecretaryID();
                if (host==NO_PLAYER) continue;
                if (!receiver.isHumanPlayer())
                { resolveBorderDecision((PlayerTypes)i,host,GET_TEAM(receiver.getTeam()).AI_isChosenWar(hostTeam)); continue; }
                bool queued=false;
                foreach_(const CvPopupInfo* info,receiver.getPopups())
                    if (info->getText()==L"FIXED_BORDER_DECISION" && info->getData2()>=0 && info->getData2()<MAX_PLAYERS
                        && GET_PLAYER((PlayerTypes)info->getData2()).getTeam()==hostTeam) queued=true;
                if (!queued) queueBorderDecision((PlayerTypes)i,host);
            }
        }
    }

    void bordersChanged(PlayerTypes host)
    {
        if (!enabled() || !GC.getGame().isFinalInitialized()) return;
        const TeamTypes hostTeam=GET_PLAYER(host).getTeam();
        if (!fixedTeam(hostTeam))
        {
            for (int i=0; i<MAX_PLAYERS; ++i) GET_PLAYER((PlayerTypes)i).AI_setBorderDecisionPending(hostTeam,false);
            return;
        }
        // One decision for the entire visiting team; its secretary prefers a human.
        for (int i=0; i<MAX_PLAYERS; ++i)
        {
            CvPlayerAI& visitor=GET_PLAYER((PlayerTypes)i);
            if (!visitor.isAlive() || visitor.isNPC() || visitor.getTeam()==hostTeam
                || pendingBorderDecision(visitor.getTeam(),hostTeam)) continue;
            bool present=false;
            foreach_(const CvUnit* unit,visitor.units())
                if (unauthorizedAt(*unit,hostTeam)) { present=true; break; }
            if (!present) continue;
            const PlayerTypes player=GET_TEAM(visitor.getTeam()).getSecretaryID();
            if (player==NO_PLAYER) continue;
            CvPlayerAI& receiver=GET_PLAYER(player);
            receiver.AI_setBorderDecisionPending(hostTeam,true);
            if (!receiver.isHumanPlayer())
            {
                resolveBorderDecision(player,host,GET_TEAM(visitor.getTeam()).AI_isChosenWar(hostTeam));
                continue;
            }
            queueBorderDecision(player,host);
        }
    }

    bool warnMove(const CvSelectionGroup& group, const CvPlot& destination, int flags, bool shift)
    {
        if (!enabled() || (flags&MOVE_TRESPASS_CONFIRMED) || !group.isHuman()) return false;
        CvWString territories;
        bool seen[MAX_PLAYERS]={false};
        // Preflight the actual route, including countries between us and the clicked tile.
        if (!group.generatePath(group.plot(),&destination,flags,false)) return false;
        const CvPlot* previous=group.plot();
        for (CvPath::const_iterator it=group.getPath().begin(); it!=group.getPath().end(); ++it)
        {
            const CvPlot* next=it.plot();
            if (next && next->isRevealed(group.getTeam(),false) && next->isOwned()
                && (!previous || previous->getOwner()!=next->getOwner()))
            {
                foreach_(const CvUnit* unit,group.units())
                {
                    if (intruderAt(*unit,*next) && !seen[next->getOwner()])
                    {
                        if (!territories.empty()) territories+=L", ";
                        territories+=GET_PLAYER(next->getOwner()).getCivilizationShortDescription();
                        seen[next->getOwner()]=true;
                    }
                }
            }
            previous=next;
        }
        if (territories.empty()) return false;
        CvPopupInfo* info=new CvPopupInfo(BUTTONPOPUP_DECLAREWARMOVE);
        info->setText((CvWString(L"TERRITORY_INCURSION\n")+
            gDLL->getText("TXT_KEY_TRESPASS_WARNING",territories.c_str())).c_str());
        info->setData1(group.getHeadUnit()->getID());
        info->setData2(destination.getX()); info->setData3(destination.getY());
        info->setFlags(flags|MOVE_TRESPASS_CONFIRMED); info->setOption1(shift);
        gDLL->getInterfaceIFace()->addPopup(info);
        return true;
    }
}

int CvPlayerAI::AI_getTrespassAttitude(PlayerTypes other) const
{
    if (!TerritoryIncursions::enabled() || other==NO_PLAYER || other==getID()) return 0;
    return -GET_PLAYER(other).m_territoryIncursions[getID()].penalty;
}

void CvPlayerAI::AI_updateTerritoryIncursions(bool advance)
{
    if (!TerritoryIncursions::enabled() || isNPC() || !GC.getGame().isFinalInitialized()) return;
    bool present[MAX_PLAYERS]={false};
    foreach_(const CvUnit* unit,units())
        if (unit->plot() && TerritoryIncursions::intruderAt(*unit,*unit->plot())) present[unit->plot()->getOwner()]=true;
    const int speed=GC.getGameSpeedInfo(GC.getGame().getGameSpeedType()).getHammerCostPercent();
    const int stay=std::max(1,(5*speed+99)/100);
    const int decay=std::max(1,(20*speed+99)/100);
    for (int i=0;i<MAX_PLAYERS;++i)
    {
        TerritoryIncursions::State& state=m_territoryIncursions[i];
        const int old=state.penalty;
        state.observe(present[i],advance,stay,decay);
        if (old!=state.penalty) GET_PLAYER((PlayerTypes)i).AI_invalidateAttitudeCache(getID());
    }
}
