#pragma once
#include <algorithm>
#include <vector>

// Only static candidate membership, never occupants, orders or danger.
class AIPlotCandidateIndex
{
    struct MembershipChange
    {
        int index;
        bool included;
        MembershipChange(int plot, bool member) : index(plot), included(member) {}
    };
    struct MembershipIndexLess
    {
        bool operator()(const MembershipChange& a, const MembershipChange& b) const
        {
            return a.index < b.index;
        }
    };
    int m_map;
    bool m_valid;
    mutable std::vector<int> m_indices;
    mutable std::vector<MembershipChange> m_membershipChanges;
    mutable std::size_t m_compactAt;

    void discardMembershipChanges() const
    {
        m_membershipChanges.clear();
        m_compactAt = 64;
    }
    void compactMembershipChanges() const
    {
        // Stable order makes the last notification for a plot authoritative.
        std::stable_sort(m_membershipChanges.begin(), m_membershipChanges.end(), MembershipIndexLess());
        std::size_t kept = 0;
        for (std::size_t first = 0; first < m_membershipChanges.size();)
        {
            std::size_t last = first + 1;
            while (last < m_membershipChanges.size()
                && m_membershipChanges[last].index == m_membershipChanges[first].index) ++last;
            m_membershipChanges[kept++] = m_membershipChanges[last - 1];
            first = last;
        }
        m_membershipChanges.erase(m_membershipChanges.begin() + kept, m_membershipChanges.end());
        m_compactAt = kept < 32 ? 64 : 2 * kept;
    }
public:
    AIPlotCandidateIndex() : m_map(-1), m_valid(false), m_compactAt(64) {}
    void invalidate() { m_valid = false; discardMembershipChanges(); }
    void invalidate(int map) { if (m_map == map) invalidate(); }
    bool ready(int map) const { return m_valid && m_map == map; }
    void begin(int map)
    {
        m_map = map; m_valid = false;
        m_indices.erase(m_indices.begin(), m_indices.end());
        discardMembershipChanges();
    }
    void append(int index) { m_indices.push_back(index); }
    void complete() { m_valid = true; }
    // Record changes only for an initialized map; materialize them on read.
    void setMembership(int map, int index, bool included)
    {
        if (!ready(map)) return;
        if (!m_membershipChanges.empty() && m_membershipChanges.back().index == index)
        {
            m_membershipChanges.back().included = included;
        }
        else
        {
            m_membershipChanges.push_back(MembershipChange(index, included));
        }
        // Bound duplicate history even when a warm index is left unread.
        if (m_membershipChanges.size() >= m_compactAt) compactMembershipChanges();
    }
    const std::vector<int>& get() const
    {
        if (m_membershipChanges.empty()) return m_indices;
        if (m_membershipChanges.size() > 1) compactMembershipChanges();
        if (m_membershipChanges.size() == 1)
        {
            const MembershipChange& change = m_membershipChanges.front();
            std::vector<int>::iterator position = std::lower_bound(m_indices.begin(), m_indices.end(), change.index);
            if (change.included)
            {
                if (position == m_indices.end() || *position != change.index) m_indices.insert(position, change.index);
            }
            else if (position != m_indices.end() && *position == change.index)
            {
                m_indices.erase(position);
            }
        }
        else
        {
            std::vector<int> merged;
            merged.reserve(m_indices.size() + m_membershipChanges.size());
            std::size_t old = 0, change = 0;
            while (old < m_indices.size() || change < m_membershipChanges.size())
            {
                if (change == m_membershipChanges.size()
                    || (old < m_indices.size() && m_indices[old] < m_membershipChanges[change].index))
                {
                    merged.push_back(m_indices[old++]);
                }
                else
                {
                    const MembershipChange& update = m_membershipChanges[change++];
                    if (update.included) merged.push_back(update.index);
                    if (old < m_indices.size() && m_indices[old] == update.index) ++old;
                }
            }
            m_indices.swap(merged);
        }
        discardMembershipChanges();
        return m_indices;
    }
};
