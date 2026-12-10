// Transient map-owned geometry, independent of teams, visibility and units.
// Counts are directional target tiles, not the number of touching edges.
namespace
{
    struct PlayerBorderResults
    {
        TeamAdjacencyCache<MAX_PLAYERS> counts;
        std::vector<unsigned int> seen;
        unsigned int generation;
        bool neutralReady[MAX_PLAYERS];
        std::vector<int> neutral[MAX_PLAYERS][2];
        PlayerBorderResults() : generation(0)
        {
            std::fill(neutralReady, neutralReady + MAX_PLAYERS, false);
        }
        void invalidateNeutral(PlayerTypes player)
        {
            if (player != NO_PLAYER) neutralReady[player] = false;
        }
    };
    typedef std::map<const CvMap*, PlayerBorderResults> PlayerBorderMaps;
    PlayerBorderMaps* playerBorderResults = NULL;

    void forgetPlayerBorderMap(const CvMap* map)
    {
        if (!playerBorderResults) return;
        playerBorderResults->erase(map);
        if (playerBorderResults->empty()) SAFE_DELETE(playerBorderResults);
    }
}

void CvMap::invalidatePlayerBorders(const CvPlot& plot, PlayerTypes oldOwner)
{
    if (!playerBorderResults) return;
    PlayerBorderMaps::iterator entry = playerBorderResults->find(this);
    if (entry == playerBorderResults->end()) return;
    PlayerBorderResults& cache = entry->second;
    if (!plot.isWater())
    {
        cache.counts.invalidate(oldOwner);
        cache.counts.invalidate(plot.getOwner());
    }
    cache.invalidateNeutral(oldOwner);
    cache.invalidateNeutral(plot.getOwner());
    // A neutral target can be claimed by a third player without changing its
    // neighbor's territory. Forget that neighbor's candidate list as well.
    CvPlot::adjacent_range adjacent = plot.adjacent();
    for (CvPlot::adjacent_range::const_iterator it = adjacent.begin(); it != adjacent.end(); ++it)
    {
        if (!(*it)->isWater()) cache.invalidateNeutral((*it)->getOwner());
    }
}

void CvMap::rebuildPlayerBorders(PlayerTypes player) const
{
    // A cold ownership build forgets border results. Finish it before holding
    // references into the transient table, just as the team cache does.
    const std::vector<int>& owned = getOwnedPlotIndices(player);
    if (!playerBorderResults) playerBorderResults = new PlayerBorderMaps;
    PlayerBorderResults& cache = (*playerBorderResults)[this];
    if (cache.seen.size() != (size_t)numPlots())
    {
        cache.seen.assign(numPlots(), 0);
        cache.generation = 0;
    }
    if (++cache.generation == 0)
    {
        std::fill(cache.seen.begin(), cache.seen.end(), 0);
        cache.generation = 1;
    }
    int row[MAX_PLAYERS] = {};
    int column[MAX_PLAYERS] = {};
    cache.neutral[player][0].clear();
    cache.neutral[player][1].clear();
    for (size_t i = 0; i < owned.size(); ++i)
    {
        const CvPlot* source = plotByIndex(owned[i]);
        if (source->isWater() || source->getOwner() != player) continue;
        uint64_t neighbors = 0;
        CvPlot::adjacent_range adjacent = source->adjacent();
        for (CvPlot::adjacent_range::const_iterator it = adjacent.begin(); it != adjacent.end(); ++it)
        {
            const CvPlot* target = *it;
            const PlayerTypes neighbor = target->getOwner();
            const int index = plotNum(target->getX(), target->getY());
            if (cache.seen[index] != cache.generation)
            {
                cache.seen[index] = cache.generation;
                if (neighbor == NO_PLAYER)
                    cache.neutral[player][target->isWater() ? 1 : 0].push_back(index);
                else if (!target->isWater()) ++row[neighbor];
            }
            if (neighbor != NO_PLAYER && !target->isWater())
            {
                const uint64_t bit = uint64_t(1) << neighbor;
                if (!(neighbors & bit)) { neighbors |= bit; ++column[neighbor]; }
            }
        }
    }
    cache.counts.storeRowAndColumn(player, row, column);
    // Match the former ascending whole-map enumeration, including RNG picks.
    for (int water = 0; water < 2; ++water)
        std::sort(cache.neutral[player][water].begin(), cache.neutral[player][water].end());
    cache.neutralReady[player] = true;
}

int CvMap::adjacentPlayerLandPlots(PlayerTypes player, PlayerTypes otherPlayer) const
{
    if (player < 0 || player >= MAX_PLAYERS || otherPlayer < 0 || otherPlayer >= MAX_PLAYERS) return 0;
    int count;
    if (playerBorderResults)
    {
        PlayerBorderMaps::const_iterator entry = playerBorderResults->find(this);
        if (entry != playerBorderResults->end() && entry->second.counts.lookup(player, otherPlayer, count)) return count;
    }
    rebuildPlayerBorders(player);
    (*playerBorderResults)[this].counts.lookup(player, otherPlayer, count);
    return count;
}

const std::vector<int>& CvMap::getUnownedBorderPlotIndices(PlayerTypes player, bool water) const
{
    static const std::vector<int> empty;
    if (player < 0 || player >= MAX_PLAYERS) return empty;
    if (playerBorderResults)
    {
        PlayerBorderMaps::const_iterator entry = playerBorderResults->find(this);
        if (entry != playerBorderResults->end() && entry->second.neutralReady[player]) return entry->second.neutral[player][water ? 1 : 0];
    }
    rebuildPlayerBorders(player);
    return (*playerBorderResults)[this].neutral[player][water ? 1 : 0];
}
