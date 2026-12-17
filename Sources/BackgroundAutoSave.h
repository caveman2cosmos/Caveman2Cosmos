#pragma once
namespace BackgroundAutoSave {
    void request(bool initial=false);
    void requestFile(const char* filename);
    void poll();
    void shutdown();
}
