#pragma once

namespace DynamicViewportOptions
{
	enum { DefaultWidth = 40, DefaultHeight = 26, MinWidth = 24, MinHeight = 18,
		MaxSize = 128, MaxAhead = 16 };

	inline int clamp(int value, int low, int high)
	{ return value < low ? low : value > high ? high : value; }

	struct Settings
	{
		bool enabled;
		int width, height, aheadX, aheadY;
		Settings(bool on = true, int x = DefaultWidth, int y = DefaultHeight, int leadX = 4, int leadY = 4)
			: enabled(on), width(clamp(x, MinWidth, MaxSize)), height(clamp(y, MinHeight, MaxSize)),
			  aheadX(clamp(leadX, 0, MaxAhead)), aheadY(clamp(leadY, 0, MaxAhead)) {}
	};

	// BUG changes are saved immediately, but geometry stays fixed until DLL restart.
	struct Startup
	{
		bool captured;
		Settings settings;
		Startup() : captured(false) {}
		void capture(const Settings& requested)
		{ if (!captured) { settings = requested; captured = true; } }
	};

	inline float cameraScale(int width, int height)
	{
		const float x = float(width) / DefaultWidth, y = float(height) / DefaultHeight;
		const float scale = x < y ? x : y;
		return scale < 1.0f ? scale : 1.0f;
	}

	const Settings& get();
}
