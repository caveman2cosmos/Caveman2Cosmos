#pragma once

namespace RollingWorldEdge
{
	inline int cameraGuard(int resident, int margin, int step)
	{
		const int maximum = (resident - step) / 2;
		const int guard = (margin < maximum ? margin : maximum) - 1;
		return guard > 0 ? guard : 0;
	}

	inline bool cameraFits(int distance, int resident, int guard, int edge)
	{
		return guard < 0 || (distance >= (edge < 0 ? 0 : guard)
			&& distance <= (edge > 0 ? resident - 1 : resident - 1 - guard));
	}

	inline int side(bool wraps, int origin, int resident, int world)
	{
		if (wraps || world <= resident) return 0;
		return origin == 0 ? -1 : origin + resident == world ? 1 : 0;
	}

	// The nearest periodic copy of this slot lies outside the physical world.
	inline bool isVoid(int distance, int camera, int resident, int edge)
	{
		return edge < 0 ? distance > camera + resident / 2
			: edge > 0 && distance < camera - resident / 2;
	}
}
