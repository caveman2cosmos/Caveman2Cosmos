/* Private snapshot transport. The worker expands these records to native V4. */
#ifndef C2C_AUTOSAVE_UNIT_COMBAT
#define C2C_AUTOSAVE_UNIT_COMBAT
enum {
    C2C_COMBAT_FIELDS = 7,
    C2C_MAX_COMBAT_ROWS = 65536,
    C2C_TRANSPORT_BYTES = 0,
    C2C_TRANSPORT_COMBAT_TEMPLATE = 1,
    C2C_TRANSPORT_UNIT_COMBAT = 2
};
typedef struct C2CUnitCombatEntry {
    int combat;
    unsigned mask;
    int values[C2C_COMBAT_FIELDS];
} C2CUnitCombatEntry;

#ifdef __cplusplus
#include <windows.h>
namespace BackgroundAutoSaveTransport {
    typedef int (__cdecl *WriteCombat)(const void*, int, const int*, const C2CUnitCombatEntry*, unsigned);
    inline WriteCombat writer()
    {
        static HMODULE module = NULL;
        static WriteCombat function = NULL;
        if (!module) {
            module = GetModuleHandleA("_c2c_background_save.pyd");
            if (module) function = reinterpret_cast<WriteCombat>(GetProcAddress(module, "c2c_unit_combat"));
        }
        return function;
    }
    inline bool active(const void* stream)
    {
        WriteCombat function = writer();
        return function && function(stream, 0, NULL, NULL, 0) > 0;
    }
    inline void write(const void* stream, int rows, const int* ids,
                      const C2CUnitCombatEntry* entries, unsigned count)
    {
        writer()(stream, rows, ids, entries, count);
        // Transport errors invalidate capture; the controller retries natively.
    }
}
#endif
#endif
