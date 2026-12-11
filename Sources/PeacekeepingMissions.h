#pragma once

class CvUnit;
class CvUnitAI;
class CvSelectionGroup;
class CvPlot;
class CvTaggedSaveFormatWrapper;
struct VoteSelectionSubData;
struct VoteTriggeredData;

// Mandates are persistent. Unit membership, hostility and promotion badges are
// read-only queries of a mandate and the current plot; never unit save fields.
namespace PeacekeepingMissions
{
    enum { DecisionMessage = 0x50454143 };
    bool enabled();
    int syncChecksum();
    bool theatre(TeamTypes territory, TeamTypes observer);
    bool resolution(VoteSourceTypes source, const VoteSelectionSubData& vote);
    bool valid(VoteSourceTypes source, const VoteSelectionSubData& vote);
    PlayerVoteTypes vote(const VoteSelectionSubData& data, VoteSourceTypes source, PlayerTypes player);
    void passed(const VoteTriggeredData& data);
    void endorse(PlayerTypes player);
    void resolve(PlayerTypes player, int mandate, bool accept);
    bool pending(int mandate);
    void postpone(int mandate);
    CvWString decisionHelp(int mandate);
    void update();
    // Synced, once-per-turn AI compliance resolution. Must be called from
    // CvGame::doTurn(), not the frame-tied update() - see definition.
    void doTurn();
    void reset();
    void read(CvTaggedSaveFormatWrapper& wrapper);
    void write(CvTaggedSaveFormatWrapper& wrapper);

    bool warnMove(const CvSelectionGroup& group, const CvPlot& destination, int flags, bool shift);
    void entered(const CvUnit& unit);
    bool mayEnter(const CvUnit& unit, TeamTypes territory);
    bool hostile(const CvUnit& unit, TeamTypes other, const CvPlot& at, const CvUnit* otherUnit = NULL);
    bool hostile(const CvUnit& first, const CvUnit& second, const CvPlot& at);
    bool target(const CvUnit& unit, PlayerTypes attacker, const CvPlot& at);
    VoteSourceTypes unitSource(const CvUnit& unit);
    bool hasPromotion(const CvUnit& unit, PromotionTypes promotion);
    bool derivedPromotion(PromotionTypes promotion);
    void unitHelp(CvWStringBuffer& text, const CvUnit& unit);
    void battle(const CvUnit& winner, const CvUnit& loser, const CvPlot& at, bool attackingWinner);
    bool AI_update(CvUnitAI& unit);
    int defensivePower(TeamTypes host, TeamTypes aggressor);
    bool seekPeace(TeamTypes aggressor, TeamTypes host);
    int count();
    int state(int index);
    void debugResolve(int index, bool accept);
}
