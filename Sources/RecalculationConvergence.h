#pragma once

#include <set>

// Revisit consumers after a later producer changes. Detect contradictory
// dependency cycles instead of hanging the modifier rebuild.
template<class World>
bool settleRecalculationBuildings(World& world)
{
	typename World::State before;
	world.capture(before);
	std::set<typename World::State> seen;
	while (seen.insert(before).second)
	{
		world.update();
		typename World::State after;
		world.capture(after);
		if (before == after) return true;
		before.swap(after);
	}
	return false;
}
