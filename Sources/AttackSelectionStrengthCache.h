#pragma once
#include <map>
// Scoped to one best-attacker scan or one forecast for the same group and plot.
// Forecasts change predicted HP and attack flags. Real unit stats, commander
// assignments, stack support and the target plot stay fixed.
template<class Unit,class Plot> class AttackSelectionStrengthCache {
    struct Entry {
        int maxStrength, hp, value, modifiers;
        bool strengthValid, modifiersValid;
        Entry():maxStrength(0),hp(0),value(0),modifiers(0),strengthValid(false),modifiersValid(false){}
    };
    const Plot* m_plot;bool m_enabled;
    std::map<const Unit*,Entry> m_values;
    unsigned m_hits,m_misses,m_modifierHits,m_modifierMisses;
public:
    AttackSelectionStrengthCache(const Plot* plot,bool enabled):m_plot(plot),m_enabled(enabled),m_hits(0),m_misses(0),m_modifierHits(0),m_modifierMisses(0){}
    int get(const Unit* unit){
        if(!m_enabled){++m_misses;return unit->currEffectiveStr(m_plot,unit);}
        const int hp=unit->getHP();
        Entry& entry=m_values[unit];
        // A changed HP still hits the cached max strength.
        if (entry.strengthValid)
        {
            ++m_hits;
            if (entry.hp == hp)
            {
                return entry.value;
            }
        }
        else
        {
            entry.maxStrength = unit->maxCombatStr(m_plot, unit);
            entry.strengthValid = true;
            ++m_misses;
        }
        entry.hp = hp;
        entry.value = unit->currEffectiveStrFromMax(entry.maxStrength);
        return entry.value;
    }
    // The modifier sum does not use predicted HP.
    int modifiers(const Unit* unit,int (*calculate)(const Unit*)){
        if(!m_enabled){++m_modifierMisses;return calculate(unit);}
        Entry& entry=m_values[unit];
        if(entry.modifiersValid){++m_modifierHits;return entry.modifiers;}
        entry.modifiers=calculate(unit);entry.modifiersValid=true;++m_modifierMisses;return entry.modifiers;
    }
    void resetCounters(){m_hits=m_misses=m_modifierHits=m_modifierMisses=0;}
    unsigned hits()const{return m_hits;}unsigned misses()const{return m_misses;}
    unsigned modifierHits()const{return m_modifierHits;}unsigned modifierMisses()const{return m_modifierMisses;}
};
