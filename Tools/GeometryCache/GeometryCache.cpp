// Optional x86 bridge for the existing Civ4 renderer.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <d3d9.h>
static HMODULE systemD3D;
static FARPROC original(const char* name) {
    if (!systemD3D) {
        char path[MAX_PATH];
        UINT n=GetSystemDirectoryA(path,MAX_PATH);
        if (!n || n+10>=MAX_PATH) return 0;
        lstrcatA(path,"\\d3d9.dll");
        systemD3D=LoadLibraryA(path);
    }
    return systemD3D ? GetProcAddress(systemD3D,name) : 0;
}

#include <shellapi.h>
#include <memory>
#include <algorithm>
#include <atomic>
#include <cmath>
#include <type_traits>
#include "Forward.h"
#include "TerrainStore.h"

// BUG starts after CreateDevice. Read the previous session's options only
// when the executable and the explicit launch mod both match.
static bool settingsPath(WCHAR (&path)[MAX_PATH]) {
    DWORD len=GetModuleFileNameW(nullptr,path,MAX_PATH);
    if (!len || len>=MAX_PATH) return false;
    WCHAR* exe=wcsrchr(path,L'\\');
    if (!exe || _wcsicmp(exe+1,L"Civ4BeyondSword.exe")) return false;
    *exe=0;
    const WCHAR suffix[]=L"\\Mods\\Caveman2Cosmos\\UserSettings\\BUG Main Interface.ini";
    if (exe-path+_countof(suffix)>MAX_PATH) return false;
    lstrcatW(path,suffix);
    int argc;
    HMODULE shell=LoadLibraryExW(L"shell32.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!shell) return false;
    auto parse=reinterpret_cast<decltype(&CommandLineToArgvW)>(GetProcAddress(shell,"CommandLineToArgvW"));
    LPWSTR* argv=parse ? parse(GetCommandLineW(),&argc) : nullptr;
    FreeLibrary(shell);
    if (!argv) return false;
    bool enabled=false;
    for (int i=1;i<argc;++i) {
        if (_wcsnicmp(argv[i],L"mod=",4)) continue;
        WCHAR* mod=argv[i]+4;
        while (*mod==L' ') ++mod;
        if (!*mod && i+1<argc) mod=argv[++i];
        for (WCHAR* p=mod;*p;++p) if (*p==L'/') *p=L'\\';
        enabled=!_wcsicmp(mod,L"mods\\Caveman2Cosmos") || !_wcsicmp(mod,L"Caveman2Cosmos");
    }
    LocalFree(argv);
    return enabled;
}

static bool option(const WCHAR* path,const WCHAR* key) {
    WCHAR value[16];
    GetPrivateProfileStringW(L"Main",key,L"",value,_countof(value),path);
    return !_wcsicmp(value,L"true") || !_wcsicmp(value,L"1");
}

static IDirect3D9* nativeFactory(UINT sdk) {
    auto fn=reinterpret_cast<decltype(&Direct3DCreate9)>(original("Direct3DCreate9"));
    return fn ? fn(sdk) : nullptr;
}


// Reading the INI only decides whether to wrap the device. BUG in the mod
// DLL confirms the option and full-map mode before any buffers are paged.
static bool enabled=false;
extern "C" __declspec(dllexport) void __cdecl C2CGeometryCache1(bool requested) {
    enabled=requested;
}

template<class T,class Derived> struct Object : Forward<T> {
    LONG refs=1;
    using Forward<T>::actual;
    explicit Object(T* ptr) : Forward<T>(ptr) {}
    ~Object() { if (actual) actual->Release(); }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID id,void** out) override {
        if (!out) return E_POINTER;
        if (id==__uuidof(IUnknown) || id==__uuidof(T) ||
            (std::is_base_of_v<IDirect3DResource9,T> && id==__uuidof(IDirect3DResource9))) {
            *out=static_cast<T*>(this);
            AddRef();
            return S_OK;
        }
        return actual ? actual->QueryInterface(id,out) : E_NOINTERFACE;
    }
    ULONG STDMETHODCALLTYPE AddRef() override { return InterlockedIncrement(&refs); }
    ULONG STDMETHODCALLTYPE Release() override {
        ULONG n=InterlockedDecrement(&refs);
        if (!n) delete static_cast<Derived*>(this);
        return n;
    }
};

struct Guard {
    CRITICAL_SECTION& cs;
    explicit Guard(CRITICAL_SECTION& lock):cs(lock) { EnterCriticalSection(&cs); }
    ~Guard() { LeaveCriticalSection(&cs); }
};

#include "LandscapeCache.h"
#include "TerrainBuffers.h"

static bool wrapped=false;
extern "C" __declspec(dllexport) void __cdecl C2CLandscapeCache1(bool requested,bool nativePatches,float scale) {
    enabled=requested;
    if (requested && wrapped && nativePatches && !LandscapeCache::installed) {
        LandscapeCache::installed=LandscapeCache::install(reinterpret_cast<const BYTE*>(GetModuleHandleW(nullptr)),scale);
        if (!LandscapeCache::installed)
            OutputDebugStringA("C2C: unsupported landscape layout, keeping native arrays.\n");
    }
}

struct Factory final : Object<IDirect3D9,Factory> {
    using Object::Object;
    HRESULT STDMETHODCALLTYPE CreateDevice(UINT adapter,D3DDEVTYPE type,HWND focus,DWORD flags,
        D3DPRESENT_PARAMETERS* pp,IDirect3DDevice9** out) override {
        HRESULT hr=actual->CreateDevice(adapter,type,focus,flags,pp,out);
        if (SUCCEEDED(hr) && out && *out) {
            auto* device=new(std::nothrow) Device(*out);
            if (device) { *out=device; wrapped=true; }
        }
        return hr;
    }
};

extern "C" IDirect3D9* WINAPI Direct3DCreate9(UINT sdk) {
    IDirect3D9* api=nativeFactory(sdk);
    WCHAR path[MAX_PATH];
    if (!api || !settingsPath(path) || !option(path,L"GeometryCache") ||
        option(path,L"EnableViewports")) return api;
    HMODULE self;
    if (!GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS|GET_MODULE_HANDLE_EX_FLAG_PIN,
        reinterpret_cast<LPCSTR>(&Direct3DCreate9),&self)) return api;
    auto* wrapper=new(std::nothrow) Factory(api);
    return wrapper ? wrapper : api;
}

extern "C" int WINAPI D3DPERF_BeginEvent(D3DCOLOR color,LPCWSTR name) {
    typedef int (WINAPI *Fn)(D3DCOLOR,LPCWSTR);Fn fn=reinterpret_cast<Fn>(original("D3DPERF_BeginEvent"));return fn?fn(color,name):-1;
}
extern "C" int WINAPI D3DPERF_EndEvent() {
    typedef int (WINAPI *Fn)();Fn fn=reinterpret_cast<Fn>(original("D3DPERF_EndEvent"));return fn?fn():-1;
}
extern "C" void WINAPI D3DPERF_SetMarker(D3DCOLOR color,LPCWSTR name) {
    typedef void (WINAPI *Fn)(D3DCOLOR,LPCWSTR);Fn fn=reinterpret_cast<Fn>(original("D3DPERF_SetMarker"));if(fn)fn(color,name);
}
extern "C" void WINAPI D3DPERF_SetRegion(D3DCOLOR color,LPCWSTR name) {
    typedef void (WINAPI *Fn)(D3DCOLOR,LPCWSTR);Fn fn=reinterpret_cast<Fn>(original("D3DPERF_SetRegion"));if(fn)fn(color,name);
}
extern "C" void WINAPI D3DPERF_SetOptions(DWORD options) {
    typedef void (WINAPI *Fn)(DWORD);Fn fn=reinterpret_cast<Fn>(original("D3DPERF_SetOptions"));if(fn)fn(options);
}
extern "C" DWORD WINAPI D3DPERF_GetStatus() {
    typedef DWORD (WINAPI *Fn)();Fn fn=reinterpret_cast<Fn>(original("D3DPERF_GetStatus"));return fn?fn():0;
}
extern "C" BOOL WINAPI D3DPERF_QueryRepeatFrame() {
    typedef BOOL (WINAPI *Fn)();Fn fn=reinterpret_cast<Fn>(original("D3DPERF_QueryRepeatFrame"));return fn?fn():FALSE;
}
