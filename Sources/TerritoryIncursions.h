#pragma once

class CvUnit;
class CvUnitAI;
class CvPlot;
class CvSelectionGroup;

namespace TerritoryIncursions
{
    enum { BorderDecisionMessage = 0x46425244 };
    // Fixed-size, version-independent history. Serialized as an optional int array.
    struct State
    {
        int penalty, active, presentTurns, absentTurns;
        State() : penalty(0), active(0), presentTurns(0), absentTurns(0) {}
        void observe(bool present, bool advance, int stayInterval, int decayInterval)
        {
            if (present)
            {
                absentTurns = 0;
                if (!active)
                {
                    if (penalty < 4) ++penalty;
                    active = 1;
                    presentTurns = 0;
                    return; // Entry is an incident, not a completed turn of occupation.
                }
                if (advance && ++presentTurns >= stayInterval)
                {
                    if (penalty < 4) ++penalty;
                    presentTurns = 0;
                }
            }
            else
            {
                active = presentTurns = 0;
                if (advance && penalty > 0 && ++absentTurns >= decayInterval)
                {
                    --penalty;
                    absentTurns = 0;
                }
                if (!penalty) absentTurns = 0;
            }
        }
        void store(int* data) const
        { data[0]=penalty; data[1]=active; data[2]=presentTurns; data[3]=absentTurns; }
        void load(const int* data)
        {
            penalty = data[0] < 0 ? 0 : data[0] > 4 ? 4 : data[0];
            active = data[1] != 0;
            presentTurns = data[2] > 0 ? data[2] : 0;
            absentTurns = data[3] > 0 ? data[3] : 0;
        }
    };

    bool enabled();
    bool fixedTeam(TeamTypes team);
    bool legalPassage(const CvUnit& unit, TeamTypes team);
    bool relaxedEntry(const CvUnit& unit, TeamTypes team);
    bool intruderAt(const CvUnit& unit, const CvPlot& plot);
    bool targetFor(const CvUnit& defender, TeamTypes attackerTeam);
    bool canDefendAgainst(const CvUnit& attacker, const CvUnit& defender);
    bool requiresWar(const CvUnit& unit, const CvPlot& plot);
    bool localTarget(const CvUnit& unit, const CvPlot& plot);
    bool mayLeaveGarrison(const CvUnit& unit);
    bool localDefense(CvUnitAI& unit);
    bool warnMove(const CvSelectionGroup& group, const CvPlot& destination, int flags, bool shift);
    bool pendingBorderDecision(TeamTypes visitor, TeamTypes host);
    void bordersChanged(PlayerTypes host);
    void restoreBorderDecisions();
    void resolveBorderDecision(PlayerTypes player, PlayerTypes host, bool declareWar);
}
