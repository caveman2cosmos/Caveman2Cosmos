"""Execute the real Win32 adapter with fake window events, before any advisor."""
from NativeFixtureTest import ROOT, function, compile_and_run
body = function((ROOT/'Sources/Win32.cpp').read_text(), 'bool Win32::isRenderWindowReady()')
code = r'''
#include "RenderWindowReadiness.h"
#include <cassert>
#include <cstdio>
#include <cstring>
typedef void* HWND;typedef void* HANDLE;typedef unsigned long DWORD;
struct RECT{long left,top,right,bottom;};
enum {GA_ROOT,MAX_PATH=260};
unsigned int renderWindowEpoch=0;DWORD tick=1000;
HWND foreground=(HWND)1;DWORD owner=4;bool iconic=false;
int hooks=0;HWND hooked=0;
void WndProcWrapper(){}
HWND GetForegroundWindow(){return foreground;}
HWND GetAncestor(HWND w,int){return w;}
DWORD GetWindowThreadProcessId(HWND,DWORD* p){*p=owner;return 7;}
DWORD GetCurrentProcessId(){return 4;}
bool IsIconic(HWND){return iconic;}
bool GetClientRect(HWND,RECT* r){r->right=3440;r->bottom=1440;return true;}
DWORD GetTickCount(){return tick;}
DWORD GetEnvironmentVariableA(const char*,char*,unsigned long){return 0;}
HANDLE GetPropA(HWND w,const char* name){
 assert(!strcmp(name,"C2C.WorldView.WndProcIdentity.v1"));
 return w==hooked?(HANDLE)&WndProcWrapper:0;
}
struct Win32{
 static void update_hooks(){++hooks;hooked=foreground;}
 static bool isRenderWindowReady();
};
'''+body+r'''
int main(){
 owner=8;assert(!Win32::isRenderWindowReady()&&hooks==0);
 owner=4;assert(!Win32::isRenderWindowReady()&&hooks==1);
 tick+=100;assert(Win32::isRenderWindowReady()&&hooks==1);
 ++renderWindowEpoch;assert(!Win32::isRenderWindowReady()&&hooks==1);
 tick+=100;assert(Win32::isRenderWindowReady());
 iconic=true;assert(!Win32::isRenderWindowReady()&&hooks==1);
 iconic=false;assert(!Win32::isRenderWindowReady());
 tick+=100;assert(Win32::isRenderWindowReady());
 foreground=(HWND)2;assert(!Win32::isRenderWindowReady()&&hooks==2);
 tick+=100;assert(Win32::isRenderWindowReady()&&hooks==2);
 puts("PASS actual Win32 adapter: hook installed before any advisor, once per live window, inactive/restore and event epoch gate");
}
'''
compile_and_run(code, 'RenderWindowHook')
