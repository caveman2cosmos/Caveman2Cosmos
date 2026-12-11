#pragma once

#include <algorithm>
#include <cstddef>

// Map-owned storage. Zero means no railway; other bytes store route ID + 1.
// No allocation is made before the first railway, or after the last is removed.
class RailwayLayer
{
	unsigned char* m_routes;
	std::size_t m_size, m_count;
	RailwayLayer(const RailwayLayer&);
	RailwayLayer& operator=(const RailwayLayer&);
public:
	RailwayLayer() : m_routes(NULL), m_size(0), m_count(0) {}
	~RailwayLayer() { clear(); }
	bool empty() const { return m_routes == NULL; }
	void clear()
	{
		delete[] m_routes;
		m_routes = NULL;
		m_size = m_count = 0;
	}
	int get(std::size_t index) const
	{
		return m_routes && index < m_size ? int(m_routes[index]) - 1 : -1;
	}
	bool set(std::size_t index, int route, std::size_t size)
	{
		// Validate before narrowing: never silently wrap an XML route identifier.
		if (index >= size || route < -1 || route > 254 || (m_routes && size != m_size)) return false;
		if (!m_routes)
		{
			if (route == -1) return true;
			m_routes = new unsigned char[size];
			std::fill_n(m_routes, size, static_cast<unsigned char>(0));
			m_size = size;
		}
		const unsigned char encoded = static_cast<unsigned char>(route + 1);
		if (!m_routes[index] && encoded) ++m_count;
		else if (m_routes[index] && !encoded) --m_count;
		m_routes[index] = encoded;
		if (!m_count) clear();
		return true;
	}
};
