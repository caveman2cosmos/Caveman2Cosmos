#pragma once

#include <set>
#include <vector>

// Presentation-only history for the explicit W cycle. It never marks a unit
// moved, changes its activity, or removes it from the normal ready-unit list.
namespace ViewportUnitCycle
{
// At a map boundary, only recenter if the viewport can move farther.
inline bool needsRecenter(int position, int origin, int span, int worldSize, bool wraps, int margin)
{
	if (margin <= 0 || span >= worldSize) return false;
	int offset = position - origin;
	if (wraps) offset = (offset % worldSize + worldSize) % worldSize;
	return (offset < margin && (wraps || origin > 0))
		|| (offset >= span - margin && (wraps || origin + span < worldSize));
}

struct Candidate
{
	int group;
	bool local;
	Candidate(int id, bool inViewport) : group(id), local(inViewport) {}
};

class Round
{
	int m_owner, m_turn, m_map;
	std::set<int> m_visited;

	int nextUnseen(const std::vector<Candidate>& candidates, bool local) const
	{
		for (size_t i = 0; i < candidates.size(); ++i)
		{
			if (candidates[i].local == local && m_visited.count(candidates[i].group) == 0)
				return candidates[i].group;
		}
		return -1;
	}

public:
	Round() : m_owner(-1), m_turn(-1), m_map(-1) {}
	void reset()
	{
		m_owner = m_turn = m_map = -1;
		m_visited.clear();
	}

	// Candidates retain normal cycle order, starting after the selected group.
	int choose(int owner, int turn, int map, int current,
		const std::vector<Candidate>& candidates, bool& wrapped)
	{
		wrapped = false;
		if (owner != m_owner || turn != m_turn || map != m_map)
		{
			m_visited.clear();
			m_owner = owner; m_turn = turn; m_map = map;
		}
		if (candidates.empty()) return -1;
		if (current >= 0) m_visited.insert(current);
		int next = nextUnseen(candidates, true);
		if (next < 0) next = nextUnseen(candidates, false);
		if (next < 0)
		{
			// All currently eligible groups have been visited. Start another
			// round, skipping the current group unless it is the only one left.
			wrapped = true;
			m_visited.clear();
			if (current >= 0) m_visited.insert(current);
			next = nextUnseen(candidates, true);
			if (next < 0) next = nextUnseen(candidates, false);
			if (next < 0) next = candidates.front().group;
		}
		m_visited.insert(next);
		return next;
	}
};

Round& state();
}
