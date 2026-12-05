#pragma once

#include "AIPlotCandidateIndex.h"

// Transient, map-owned index. Build every player's sorted list in one pass;
// ownership notifications queue deltas, which are merged only on a read.
class OwnedPlotIndex
{
	bool m_ready;
	int m_map;
	std::vector<AIPlotCandidateIndex> m_players;
public:
	OwnedPlotIndex() : m_ready(false), m_map(-1) {}
	bool ready() const { return m_ready; }
	void clear()
	{
		m_ready = false;
		std::vector<AIPlotCandidateIndex>().swap(m_players);
	}
	void begin(int map, int players)
	{
		m_ready = false;
		m_map = map;
		m_players.resize(players);
		for (int player = 0; player < players; ++player) m_players[player].begin(map);
	}
	void append(int index, int owner)
	{
		if (owner != NO_PLAYER) m_players[owner].append(index);
	}
	void complete()
	{
		for (size_t player = 0; player < m_players.size(); ++player) m_players[player].complete();
		m_ready = true;
	}
	void updateOwner(int index, int oldOwner, int owner)
	{
		if (!m_ready || oldOwner == owner) return;
		if (oldOwner != NO_PLAYER) m_players[oldOwner].setMembership(m_map, index, false);
		if (owner != NO_PLAYER) m_players[owner].setMembership(m_map, index, true);
	}
	const std::vector<int>& owned(int player) const { return m_players[player].get(); }
};
