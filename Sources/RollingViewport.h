#pragma once

// Maps distance from the first resident column to a fixed engine slot.
class RollingViewport
{
public:
	enum
	{
		Size = 26,
		Width = 40,
		Margin = 10,
		Step = 10,
		ColumnsPerUpdate = 2,
		MaxColumnsPerUpdate = 4,
		HorizontalMargin = 12,
		VerticalMargin = 6,
		HorizontalStep = 4,
		VerticalStep = 4
	};

	explicit RollingViewport(int size = Size) : m_size(size), m_firstSlot(0) {}
	void reset() { m_firstSlot = 0; }
	void resize(int size) { m_size = size > 0 ? size : 1; reset(); }
	int slot(int distance) const { return wrap(m_firstSlot + distance, m_size); }
	int distance(int slot) const { return wrap(slot - m_firstSlot, m_size); }
	void shift(int delta) { m_firstSlot = slot(delta); }

	static int shiftForCamera(int distance, int step = Step, int size = Size, int margin = Margin)
	{
		if (distance < 0 || distance >= size)
		{
			return 0;
		}
		if (distance < margin)
		{
			return -step;
		}
		return distance >= size - margin ? step : 0;
	}

	static int nextBatch(int remaining, int columnsPerUpdate)
	{
		if (remaining < -columnsPerUpdate) return -columnsPerUpdate;
		return remaining > columnsPerUpdate ? columnsPerUpdate : remaining;
	}

	// Positive values mean the projected screen still fits before that edge.
	static int screenClearance(int shift, int cameraDistance, int screenLow, int screenHigh, int size = Size)
	{
		return shift > 0 ? size - 1 - cameraDistance - screenHigh : cameraDistance + screenLow;
	}

	static int shiftOnClippedAxis(int camera, int origin, int worldSize, int step = Step, int margin = Margin, int size = Size)
	{
		const int target = origin + shiftForCamera(camera - origin, step, size, margin);
		const int lastOrigin = worldSize - size;
		if (target < 0) return -origin;
		return target > lastOrigin ? lastOrigin - origin : target - origin;
	}

	static int shiftForAxis(int camera, int origin, int worldSize, int size, int step, int margin, bool wraps)
	{
		if (size >= worldSize) return 0;
		if (!wraps) return shiftOnClippedAxis(camera, origin, worldSize, step, margin, size);
		// An entering strip must not contain plots still in the retained overlap.
		if (step > worldSize - size) step = worldSize - size;
		return shiftForCamera(wrap(camera - origin, worldSize), step, size, margin);
	}

	static bool needsBoundaryRebase(int origin, int shift, int size, int worldSize, bool wraps)
	{
		return !wraps && shift != 0 && (origin == 0 || origin + size == worldSize
			|| origin + shift == 0 || origin + shift + size == worldSize);
	}

	static int wrap(int coordinate, int width)
	{
		const int remainder = coordinate % width;
		return remainder < 0 ? remainder + width : remainder;
	}

private:
	int m_size;
	int m_firstSlot;
};
