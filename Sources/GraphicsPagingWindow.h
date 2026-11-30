#pragma once

#include <algorithm>
#include <cstddef>
#include <deque>

namespace GraphicsPagingWindow
{
	inline int mapCoordinate(int coordinate, int length, bool wraps)
	{
		if (wraps)
		{
			const int remainder = coordinate % length;
			return remainder < 0 ? remainder + length : remainder;
		}
		return coordinate >= 0 && coordinate < length ? coordinate : -1;
	}

	inline int axisDistance(int from, int to, int length, bool wraps)
	{
		const int distance = from > to ? from - to : to - from;
		return wraps && distance > length / 2 ? length - distance : distance;
	}

	inline bool withinDistance(int dx, int dy, long long radius)
	{
		return radius > 0 && static_cast<long long>(dx) * dx + static_cast<long long>(dy) * dy < radius * radius;
	}

	inline int signedOffset(int from, int to, int length, bool wraps)
	{
		const int delta = to - from;
		return wraps ? mapCoordinate(delta + length / 2, length, true) - length / 2 : delta;
	}

	struct Tile
	{
		int x, y;
		Tile(int x, int y) : x(x), y(y) {}
	};

	struct ViewArea
	{
		int x, y, left, right, bottom, top;
		ViewArea(int x = 0, int y = 0, int radiusX = -1, int radiusY = -1)
			: x(x), y(y), left(-radiusX), right(radiusX), bottom(-radiusY), top(radiusY) {}

		bool contains(int dx, int dy) const
		{
			return dx >= left && dx <= right && dy >= bottom && dy <= top;
		}

		bool contains(const Tile& tile, int width, int height, bool wrapX, bool wrapY) const
		{
			return contains(signedOffset(x, tile.x, width, wrapX), signedOffset(y, tile.y, height, wrapY));
		}

		ViewArea ahead(int dx, int dy, int lead = 4) const
		{ return ahead(dx, dy, lead, lead); }

		ViewArea ahead(int dx, int dy, int leadX, int leadY) const
		{
			ViewArea result = *this;
			if (dx > 0) result.right += leadX;
			if (dx < 0) result.left -= leadX;
			if (dy > 0) result.top += leadY;
			if (dy < 0) result.bottom -= leadY;
			return result;
		}

		bool sameAs(const ViewArea& other) const
		{
			return x == other.x && y == other.y && left == other.left && right == other.right
				&& bottom == other.bottom && top == other.top;
		}
	};

	enum Mode
	{
		NORMAL,
		PAUSE_PAGE_INS,
		LANDMARKS_ONLY
	};

	inline Mode modeForTurn(bool autoplay, bool minimizeAITurnSlices, bool endTurn)
	{
		if (autoplay) return LANDMARKS_ONLY;
		return minimizeAITurnSlices && endTurn ? PAUSE_PAGE_INS : NORMAL;
	}

	inline bool keepRecentGraphics(bool pressure, unsigned int now, unsigned int lastNeeded)
	{
		return !pressure && now - lastNeeded < 1500;
	}

	inline unsigned int allowedLayers(unsigned int layers, unsigned int landmarks, bool landmarksOnly, bool revealed)
	{
		return !revealed ? 0 : landmarksOnly ? layers & landmarks : layers;
	}

	// A single bounded visit at a time, starting with the camera plot. There is
	// no list of map plots to allocate or sort when the camera moves.
	class PlotRing
	{
	public:
		PlotRing() : m_radius(0), m_index(0) {}

		void reset()
		{
			m_radius = 0;
			m_index = 0;
		}

		bool finished(int maxRadius) const { return m_radius > maxRadius; }

		bool next(int maxRadius, int& dx, int& dy)
		{
			if (m_radius > maxRadius)
			{
				return false;
			}
			if (m_radius == 0)
			{
				dx = dy = 0;
				m_radius = 1;
				return true;
			}
			const int side = m_radius * 2;
			const int offset = m_index % side;
			switch (m_index / side)
			{
			case 0: dx = offset - m_radius; dy = -m_radius; break;
			case 1: dx = m_radius; dy = offset - m_radius; break;
			case 2: dx = m_radius - offset; dy = m_radius; break;
			default: dx = -m_radius; dy = m_radius - offset; break;
			}
			if (++m_index == side * 4)
			{
				++m_radius;
				m_index = 0;
			}
			return true;
		}

	private:
		int m_radius;
		int m_index;
	};

	// Keep pending work in the overlap. Only the newly exposed strip is appended.
	inline void updateViewQueue(std::deque<Tile>& queue, const ViewArea& before, const ViewArea& beforeExcluded,
		const ViewArea& next, const ViewArea& excluded, int width, int height, bool wrapX, bool wrapY)
	{
		const std::size_t pending = queue.size();
		for (std::size_t i = 0; i < pending; ++i)
		{
			const Tile tile = queue.front();
			queue.pop_front();
			if (next.contains(tile, width, height, wrapX, wrapY) && !excluded.contains(tile, width, height, wrapX, wrapY))
			{
				queue.push_back(tile);
			}
		}
		const int left = wrapX ? std::max(next.left, -width / 2) : std::max(next.left, -next.x);
		const int right = wrapX ? std::min(next.right, (width - 1) / 2) : std::min(next.right, width - next.x - 1);
		const int bottom = wrapY ? std::max(next.bottom, -height / 2) : std::max(next.bottom, -next.y);
		const int top = wrapY ? std::min(next.top, (height - 1) / 2) : std::min(next.top, height - next.y - 1);
		if (left > right || bottom > top)
		{
			return;
		}
		PlotRing scan;
		const int radius = std::max(std::max(-left, right), std::max(-bottom, top));
		int dx, dy;
		while (scan.next(radius, dx, dy))
		{
			if (dx < left || dx > right || dy < bottom || dy > top)
			{
				continue;
			}
			const Tile tile(mapCoordinate(next.x + dx, width, wrapX), mapCoordinate(next.y + dy, height, wrapY));
			if (!excluded.contains(tile, width, height, wrapX, wrapY)
				&& (!before.contains(tile, width, height, wrapX, wrapY) || beforeExcluded.contains(tile, width, height, wrapX, wrapY)))
			{
				queue.push_back(tile);
			}
		}
	}

	inline bool underPressure(bool previous, unsigned long long workingSet, unsigned long long workingSetLimit,
		bool addressSpaceKnown, unsigned long long freeAddressSpace, unsigned long long largestFreeRegion)
	{
		const unsigned long long mib = 1024ULL * 1024;
		const unsigned long long workingSetRelief = workingSetLimit / 16 < 128 * mib
			? workingSetLimit / 16 : 128 * mib;
		if (workingSet > workingSetLimit - (previous ? workingSetRelief : 0))
		{
			return true;
		}
		return addressSpaceKnown
			&& (freeAddressSpace < (previous ? 768 : 512) * mib
				|| largestFreeRegion < (previous ? 512 : 384) * mib);
	}
}
