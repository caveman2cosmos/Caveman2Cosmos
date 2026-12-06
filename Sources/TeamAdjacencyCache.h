#pragma once

// Exact, directional counts. Team revisions survive turns; only changes to
// either endpoint invalidate a pair. No game turn, diplomacy, units or RNG.
template<int Teams, class Revision = unsigned int>
class TeamAdjacencyCache
{
    struct Entry { Revision source, target; int count; };
    Revision m_revision[Teams];
    Entry m_entries[Teams][Teams];
    bool valid(int team) const { return team >= 0 && team < Teams; }
public:
    TeamAdjacencyCache() { clear(); }
    void clear()
    {
        for (int a = 0; a < Teams; ++a)
        {
            m_revision[a] = 1;
            for (int b = 0; b < Teams; ++b)
            {
                m_entries[a][b].source = m_entries[a][b].target = 0;
                m_entries[a][b].count = 0;
            }
        }
    }
    void invalidate(int team)
    {
        if (!valid(team)) return;
        m_revision[team] = Revision(m_revision[team] + 1);
        if (!m_revision[team]) clear(); // Do not resurrect entries on wraparound.
    }
    bool lookup(int source, int target, int& count) const
    {
        if (!valid(source) || !valid(target)) return false;
        const Entry& e = m_entries[source][target];
        if (e.source != m_revision[source] || e.target != m_revision[target]) return false;
        count = e.count;
        return true;
    }
    void store(int source, int target, int count)
    {
        if (!valid(source) || !valid(target)) return;
        Entry& e = m_entries[source][target];
        e.source = m_revision[source]; e.target = m_revision[target]; e.count = count;
    }
    void storeRowAndColumn(int source, const int* row, const int* column)
    {
        for (int target = 0; target < Teams; ++target)
        {
            store(source, target, row[target]);
            if (target != source) store(target, source, column[target]);
        }
    }
};
