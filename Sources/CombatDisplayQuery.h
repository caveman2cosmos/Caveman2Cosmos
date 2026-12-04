#ifndef COMBAT_DISPLAY_QUERY_H
#define COMBAT_DISPLAY_QUERY_H

// A display query can use combat rules without updating gameplay caches or bindings.
class CombatDisplayQuery
{
public:
	CombatDisplayQuery() : m_previous(s_active) { s_active = true; }
	~CombatDisplayQuery() { s_active = m_previous; }
	static bool active() { return s_active; }

private:
	CombatDisplayQuery(const CombatDisplayQuery&);
	CombatDisplayQuery& operator=(const CombatDisplayQuery&);
	static __declspec(thread) bool s_active;
	const bool m_previous;
};

#endif
