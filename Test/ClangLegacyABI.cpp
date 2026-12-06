// Compile twice: a Clang DLL and a VC71 caller using the same legacy headers.
#include <windows.h>
#include <string>
#include <vector>
#include <list>
#include <stdio.h>

#ifdef ABI_PROBE_DLL
class CvMainMenuInfo
{
public:
    unsigned mode;
    __declspec(dllexport) std::string getScene() const;
};
std::string CvMainMenuInfo::getScene() const
{
    return mode ? std::string(80, 'x') : std::string("SNFR");
}
extern "C" __declspec(dllexport) void __cdecl getLayout(unsigned* values)
{
    values[0] = sizeof(std::string);
    values[1] = sizeof(std::wstring);
    values[2] = sizeof(std::vector<int>);
    values[3] = sizeof(std::list<int>);
}
#else
int main(int argc, char** argv)
{
    if (argc < 2 || argc > 3) return 1;
    HMODULE module = LoadLibraryA(argv[1]);
    if (!module) { printf("LoadLibrary error %lu\n", GetLastError()); return 2; }
    if (argc == 3 && strcmp(argv[2], "--load-only") == 0)
    {
        FreeLibrary(module);
        puts("PASS x86 DLL load and unload");
        return 0;
    }
    FARPROC scene = GetProcAddress(module,
        "?getScene@CvMainMenuInfo@@QBE?AV?$basic_string@DU?$char_traits@D@std@@V?$allocator@D@2@@std@@XZ");
    typedef void (__cdecl *Layout)(unsigned*);
    Layout layout = reinterpret_cast<Layout>(GetProcAddress(module, "getLayout"));
    if (!scene || !layout) return 3;
    unsigned sizes[4]; layout(sizes);
    if (sizes[0] != sizeof(std::string) || sizes[1] != sizeof(std::wstring)
        || sizes[2] != sizeof(std::vector<int>) || sizes[3] != sizeof(std::list<int>)) return 4;
    for (unsigned mode = 0; mode < 2; ++mode)
    {
        __declspec(align(16)) unsigned char bytes[64];
        memset(bytes, 0xCC, sizeof(bytes));
        __asm
        {
            lea ecx, mode
            lea eax, bytes
            push eax
            call scene
        }
        std::string* result = reinterpret_cast<std::string*>(bytes);
        if (*result != (mode ? std::string(80, 'x') : std::string("SNFR"))) return 5;
        // Exercise cross-module destruction, including the long heap string.
        result->~basic_string();
    }
    FreeLibrary(module);
    puts("PASS VC71 caller: STL layouts, hidden string return, short/heap strings and destruction");
    return 0;
}
#endif
