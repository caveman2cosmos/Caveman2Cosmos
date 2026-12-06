namespace
{
    struct AdjacencyResults
    {
        TeamAdjacencyCache<MAX_TEAMS> counts;
        std::vector<unsigned int> seen;
        unsigned int generation;
        AdjacencyResults() : generation(0) {}
    };
    typedef std::map<const CvMap*, AdjacencyResults> AdjacencyResultMaps;
    AdjacencyResultMaps* adjacencyResults = NULL;

    void forgetAdjacencyMap(const CvMap* map)
    {
        if (!adjacencyResults) return;
        adjacencyResults->erase(map);
        if (adjacencyResults->empty()) SAFE_DELETE(adjacencyResults);
    }
}

void CvMap::invalidateAdjacentLandPlots(TeamTypes team)
{
    if (!adjacencyResults) return;
    AdjacencyResultMaps::iterator entry = adjacencyResults->find(this);
    if (entry != adjacencyResults->end()) entry->second.counts.invalidate(team);
}

void CvMap::invalidateAdjacentLandPlotsForTeams(TeamTypes oldTeam, TeamTypes newTeam)
{
    if (!adjacencyResults || oldTeam == newTeam) return;
    for (AdjacencyResultMaps::iterator entry = adjacencyResults->begin(); entry != adjacencyResults->end(); ++entry)
    {
        entry->second.counts.invalidate(oldTeam);
        entry->second.counts.invalidate(newTeam);
    }
}

int CvMap::AI_adjacentLandPlots(TeamTypes team, TeamTypes otherTeam) const
{
    int count;
    if (adjacencyResults)
    {
        AdjacencyResultMaps::const_iterator entry = adjacencyResults->find(this);
        if (entry != adjacencyResults->end() && entry->second.counts.lookup(team, otherTeam, count))
        {
            return count;
        }
    }
    // A cold ownership rebuild also forgets adjacency results. Complete it
    // before taking a reference into the transient map table.
    if (!m_ownedPlotIndex.ready()) const_cast<CvMap*>(this)->rebuildOwnedPlotIndex();
    if (!adjacencyResults) adjacencyResults = new AdjacencyResultMaps;
    AdjacencyResults& cache = (*adjacencyResults)[this];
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
    int row[MAX_TEAMS] = {};
    int column[MAX_TEAMS] = {};
    for (int player = 0; player < MAX_PLAYERS; ++player)
    {
        if (GET_PLAYER((PlayerTypes)player).getTeam() != team) continue;
        const std::vector<int>& owned = getOwnedPlotIndices((PlayerTypes)player);
        for (size_t i = 0; i < owned.size(); ++i)
        {
            const CvPlot* source = plotByIndex(owned[i]);
            if (source->isWater() || source->getTeam() != team) continue;
            uint64_t neighbors = 0;
            CvPlot::adjacent_range adjacent = source->adjacent();
            for (CvPlot::adjacent_range::const_iterator it = adjacent.begin(); it != adjacent.end(); ++it)
            {
                const CvPlot* target = *it;
                const TeamTypes neighbor = target->getTeam();
                if (target->isWater() || neighbor == NO_TEAM) continue;
                const int index = plotNum(target->getX(), target->getY());
                // Count each target tile once even if it touches several
                // source tiles; count each source tile once per neighbor team.
                if (cache.seen[index] != cache.generation)
                {
                    cache.seen[index] = cache.generation;
                    ++row[neighbor];
                }
                const uint64_t bit = uint64_t(1) << neighbor;
                if (!(neighbors & bit)) { neighbors |= bit; ++column[neighbor]; }
            }
        }
    }
    // A->B and B->A have different tile counts. This one source scan computes
    // both directions for every team, including all non-neighbor zero results.
    cache.counts.storeRowAndColumn(team, row, column);
    return row[otherTeam];
}
