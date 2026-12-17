#pragma once
namespace AutoSaveUnitCombat { struct Metadata; }
namespace BackgroundAutoSave {
    void request(bool initial=false);
    void requestFile(const char* filename);
    void poll();
    void shutdown();
    AutoSaveUnitCombat::Metadata* unitCombatCapture(const void* stream,int seq,int rows);
}
