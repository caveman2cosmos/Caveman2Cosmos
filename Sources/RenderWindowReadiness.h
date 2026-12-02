#pragma once
#include <stddef.h>

// GUI and scene updates wait briefly after native window activation/resize.
// This does not alter camera speed, viewport residency or gameplay state.
class RenderWindowReadiness
{
public:
	RenderWindowReadiness() : m_window(0), m_epoch(0), m_since(0), m_width(0), m_height(0), m_active(false) {}
	bool update(unsigned int now, size_t window, int width, int height, unsigned int epoch, bool active)
	{
		if (!active || !window || width <= 0 || height <= 0)
		{
			m_active = false;
			return false;
		}
		if (!m_active || window != m_window || epoch != m_epoch || width != m_width || height != m_height)
		{
			m_window = window; m_epoch = epoch; m_width = width; m_height = height;
			m_since = now; m_active = true;
		}
		return now - m_since >= 100;
	}
private:
	size_t m_window;
	unsigned int m_epoch, m_since;
	int m_width, m_height;
	bool m_active;
};
