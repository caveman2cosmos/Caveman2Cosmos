#pragma once

// The engine queries getPlayerColor() synchronously for both unit and HUD flags.
// Restore the usual color before it draws borders or updates the minimap.
class FlagColorScope
{
public:
	FlagColorScope() : m_previous(s_active) { s_active = true; }
	~FlagColorScope() { s_active = m_previous; }
	static bool active() { return s_active; }

private:
	static __declspec(thread) bool s_active;
	const bool m_previous;
};
