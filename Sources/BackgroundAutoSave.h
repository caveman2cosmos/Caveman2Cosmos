#pragma once
namespace BackgroundAutoSave {
    void request(bool initial=false);
    void poll();
    void shutdown();
}
