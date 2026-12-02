"""World-source adapter, scoped route projection and native x86 call convention."""
from NativeFixtureTest import ROOT, function, compile_and_run
from pathlib import Path
import re,os,struct

source=(ROOT/'Sources/OffscreenInterfacePath.inl').read_text()
header=(ROOT/'Sources/NativeInterfacePathHook.h').read_text()
signature=bytes(int(x,16) for x in re.findall(r'0x([0-9A-F]{2})',header.split('bytes[]={',1)[1].split('};',1)[0]))
exe=os.environ.get('C2C_BTS_EXE')
if exe:
    data=Path(exe).read_bytes()
    assert len(signature)==65 and data.count(signature)==1
    nt=struct.unpack_from('<I',data,0x3c)[0]
    count=struct.unpack_from('<H',data,nt+6)[0]
    optional=struct.unpack_from('<H',data,nt+20)[0]
    imagebase=struct.unpack_from('<I',data,nt+24+28)[0]
    def offset(rva):
        for i in range(count):
            virtualsize,virtual,rawsize,raw=struct.unpack_from('<4I',data,nt+24+optional+i*40+8)
            if virtual<=rva<virtual+max(virtualsize,rawsize):return raw+rva-virtual
        raise ValueError(hex(rva))
    delay=struct.unpack_from('<I',data,nt+24+96+13*8)[0]
    descriptor=struct.unpack_from('<8I',data,offset(delay))
    relative=lambda address:address if descriptor[0]&1 else address-imagebase
    def imported(address):
        index=(address-imagebase-relative(descriptor[3]))//4
        name=struct.unpack_from('<I',data,offset(relative(descriptor[4]))+index*4)[0]
        start=offset(relative(name))+2
        return data[start:data.index(b'\0',start)].decode('ascii')
    # Independent oracle from the real EXE caller, not the adapter under test:
    # getY -> EBX, getX -> push, EBX -> EAX immediately before GeneratePath.
    assert imported(0xbc231c)=='?getY@CvUnit@@QBEHXZ'
    assert imported(0xbc2320)=='?getX@CvUnit@@QBEHXZ'
    caller=data[offset(0x4cf09a-imagebase):offset(0x4cf0c4-imagebase)]
    assert caller.startswith(bytes.fromhex('8bceff151c23bc008bce8bd8ff152023bc0050'))
    assert caller.endswith(bytes.fromhex('8bc88bc3e83c4d1c00'))
    print('PASS actual EXE fingerprint and import-resolved call convention: EAX=startY, stack=startX',flush=True)

# Execute the production bridge and its return adapter with a synthetic native
# function using the EXE convention EAX=startY, ECX=finder and 24-byte stack cleanup.
fixture=r'''
#include <vector>
#include <cassert>
#include <cstdio>
#include <climits>
#include <windows.h>
#include "OffscreenInterfacePath.h"
#include "NativeInterfacePathHook.h"
#include "RollingViewport.h"
#undef assert
#define assert(c) do {if(!(c))return __LINE__;}while(0)
enum{VIEWPORT_TRANSFORM_TYPE_WINDOW,MAX_INT=INT_MAX,INVALID_PLOT_COORD=-INT_MAX};
struct CvPlot{int x,y;bool resident;int getX()const{return x;}int getY()const{return y;}bool isInViewport()const{return resident;}};
struct CvPath{
 struct const_iterator{int i;const std::vector<OffscreenInterfacePath::Node>*r;
  bool operator!=(const const_iterator& b)const{return i!=b.i;}void operator++(){++i;}
  const CvPlot* plot()const{return (*r)[i].plot;}int turn()const{return (*r)[i].turns;}
  int movementRemaining()const{return (*r)[i].moves;}};
 OffscreenInterfacePath::Route route;
 const_iterator begin()const{return {0,&route};}const_iterator end()const{return {int(route.size()),&route};}
};
struct CvSelectionGroup{
 CvPlot* source;mutable CvPath path;bool allowed=true;mutable int queries=0;mutable int flags=0;
 int getNumUnits()const{return 1;}CvPlot* plot()const{return source;}
 bool generatePath(const CvPlot* from,const CvPlot* to,int f,bool,void*,int)const{
  ++queries;flags=f;return allowed && from==source && !path.route.empty() && path.route.back().plot==to;}
 const CvPath& getPath()const{return path;}
};
struct CvUnit{CvPlot* source;bool dead=false;bool isDead()const{return dead;}CvPlot* plot()const{return source;}int getOwner()const{return 0;}};
struct FAStar{} finder,otherFinder;
struct CvViewport{int x=75,y=46,w=40,h=26;bool busy=false;int transform=0;RollingViewport rx{40},ry{26};
 int getTransformType()const{return transform;}bool isRollingGraphicsBusy()const{return busy;}
 int getViewportXFromMapX(int a)const{return rx.slot(a-x);}int getViewportYFromMapY(int a)const{return ry.slot(a-y);}
} viewport;
struct CvDLLInterfaceIFaceBase{CvUnit* selected;CvSelectionGroup* group;bool city=false;
 CvUnit* getHeadSelectedUnit(){return selected;}CvSelectionGroup* getSelectionList(){return group;}bool isCityScreenUp(){return city;}}ui;
struct CvDLLFAStarIFaceBase{int resets=0;void ForceReset(FAStar*){++resets;}}star;
struct Engine{bool globe=false;bool isGlobeviewUp(){return globe;}}engine;
struct Player{bool human=true,active=true;bool isHumanPlayer(){return human;}bool isTurnActive(){return active;}}player;
#define GET_PLAYER(x) player
namespace WorldTurn{bool pending(){return false;}}
CvPlot* destination;
struct Map{const CvPlot* plot(int x,int y){return x==23&&y==4?destination:NULL;}}map;
struct Game{int getActivePlayer(){return 0;}int getAIAutoPlay(int){return 0;}}game;
struct Globals{bool enabled=true;bool viewportsEnabled(){return enabled;}FAStar& getInterfacePathFinder(){return finder;}
 CvViewport* getCurrentViewport(){return &viewport;}Game& getGame(){return game;}Map& getMapExternal(){return map;}}GC;
struct DLL{bool wb=false,autorun=false;CvDLLInterfaceIFaceBase* getInterfaceIFace(){return &ui;}
 CvDLLFAStarIFaceBase* getFAStarIFace(){return &star;}Engine* getEngineIFace(){return &engine;}
 bool GetWorldBuilderMode(){return wb;}bool GetAutorun(){return autorun;}}dll,*gDLL=&dll;
namespace OffscreenInterfacePath{void* originalTrampoline=NULL;
struct ResidentPlot {bool operator()(const CvPlot* p)const{return p && p->isInViewport();}};
NATIVE_ADAPTER
BRIDGE
}
int seen[8],calls=0,scoped=0;
// Raw native convention. Preserve all registers required by either convention.
__declspec(naked) void capture(){__asm{
 mov dword ptr [seen],ecx
 mov dword ptr [seen+4],eax
 mov edx,[esp+4]
 mov dword ptr [seen+8],edx
 mov edx,[esp+8]
 mov dword ptr [seen+12],edx
 mov edx,[esp+12]
 mov dword ptr [seen+16],edx
 mov edx,[esp+16]
 mov dword ptr [seen+20],edx
 mov edx,[esp+20]
 mov dword ptr [seen+24],edx
 mov edx,[esp+24]
 mov dword ptr [seen+28],edx
 inc dword ptr [calls]
 mov eax,1
 ret 24
}}
// A function pointer obtained opaquely avoids undefined cross-convention casts
// being devirtualized by the fixture optimizer.
void* entry;
__declspec(naked) bool __fastcall callEntry(FAStar*,int,int,int,int,bool,int,bool){__asm{
 mov eax,dword ptr [esp+4]
 mov dword ptr [esp+4],edx
 jmp dword ptr [entry]
}}
int main(){
 using namespace OffscreenInterfacePath;
 unsigned char fingerprint[NativeInterfacePathHook::SignatureSize];
 memcpy(fingerprint,NativeInterfacePathHook::signature(),sizeof(fingerprint));
 assert(NativeInterfacePathHook::matches(fingerprint));
 for(unsigned int i=0;i<sizeof(fingerprint);++i){fingerprint[i]^=1;assert(!NativeInterfacePathHook::matches(fingerprint));fingerprint[i]^=1;}
 // Exercise the exact entry bytes, including EAX -> EDX and stack preservation.
 entry=VirtualAlloc(NULL,64,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE);assert(entry);
 void* trampoline=VirtualAlloc(NULL,32,MEM_COMMIT|MEM_RESERVE,PAGE_EXECUTE_READWRITE);assert(trampoline);
 auto patch=NativeInterfacePathHook::plan(0x693e00,0x10000000,reinterpret_cast<unsigned int>(&generate));
 assert(patch.entry.size()==9&&patch.trampoline.size()==14);
 unsigned int displacement;memcpy(&displacement,&patch.trampoline[10],4);
 assert(0x10000000+14+displacement==0x693e09);
 // Construct a native body after the exact stolen prefix. Undo the prefix's
 // saved registers and restore EAX=startY before entering the capture body.
 unsigned char body[]={0x8B,0xC7,0x5F,0x5E,0x5B,0x68,0,0,0,0,0xC3};
 void* volatile captureAddress=reinterpret_cast<void*>(&capture);
 unsigned int captureWord=reinterpret_cast<unsigned int>(captureAddress);memcpy(body+6,&captureWord,4);
 memcpy(entry,NativeInterfacePathHook::signature(),9);
 memcpy(static_cast<unsigned char*>(entry)+9,body,sizeof(body));
 auto live=NativeInterfacePathHook::plan(reinterpret_cast<unsigned int>(entry),reinterpret_cast<unsigned int>(trampoline),reinterpret_cast<unsigned int>(&generate));
 memcpy(trampoline,&live.trampoline[0],live.trampoline.size());
 memcpy(entry,&live.entry[0],live.entry.size());
 originalTrampoline=trampoline;
 // Unrelated finder / disabled viewport are forwarded byte-for-byte.
 assert(callEntry(&otherFinder,17,19,23,4,true,0x12345678,true));
 assert(seen[0]==reinterpret_cast<int>(&otherFinder)&&seen[1]==19&&seen[2]==17&&seen[3]==23&&seen[4]==4);
 assert((seen[5]&255)==1&&seen[6]==0x12345678&&(seen[7]&255)==1);
 CvPlot plots[24];for(int i=0;i<24;++i)plots[i]={95,43+i,i>=3};
 CvSelectionGroup group;group.source=&plots[0];CvUnit unit{&plots[0]};ui.selected=&unit;ui.group=&group;
 for(int i=0;i<24;++i)group.path.route.push_back(Node(&plots[i],1+i/3,120-i));
 destination=&plots[23];
 viewport.rx.shift(8);viewport.ry.shift(16);
 for(int pass=0;pass<30;++pass){
  // valid -> forbidden -> same previously valid, without viewport movement.
  group.allowed=true;int before=calls;
  assert(callEntry(&finder,INVALID_PLOT_COORD,INVALID_PLOT_COORD,23,4,false,8,true));
  assert(calls==before+1&&group.queries==pass*3+1&&group.flags==8);
  assert(seen[2]==viewport.getViewportXFromMapX(95)&&seen[1]==viewport.getViewportYFromMapY(46));
  assert((seen[7]&255)==0&&seen[6]==8&&unit.source==&plots[0]&&ui.selected==&unit&&!current());
  group.allowed=false;assert(!callEntry(&finder,INVALID_PLOT_COORD,INVALID_PLOT_COORD,23,4,false,8,true));
  assert(calls==before+1&&!current());
  group.allowed=true;assert(callEntry(&finder,INVALID_PLOT_COORD,INVALID_PLOT_COORD,23,4,false,8,true));
  assert(calls==before+2&&!current());
 }
 Context context(&finder,&group,group.path.route);
 {Scope scope(context);assert(active(&finder,&group)==&context&&!active(&otherFinder,&group));
  assert(context.edge(&plots[4],&plots[5])&&!context.edge(&plots[4],&plots[8]));
  assert(context.find(&plots[9])->turns==4&&context.find(&plots[9])->moves==111);
  Context nested(&otherFinder,&group,group.path.route);{Scope s(nested);assert(current()==&nested);}assert(current()==&context);}
 assert(!current());
 // Leave and re-enter: use only final resident run, no artificial shortcut.
 plots[15].resident=false;assert(visibleSuffix(group.path.route,[](const CvPlot*p){return p->resident;})==16);
 int before=calls;assert(callEntry(&finder,INVALID_PLOT_COORD,INVALID_PLOT_COORD,23,4,false,8,true));
 assert(seen[1]==viewport.getViewportYFromMapY(59)&&calls==before+1);
 viewport.busy=true;before=calls;assert(!callEntry(&finder,-1,-1,23,4,false,8,true)&&calls==before);viewport.busy=false;
 // Resident source takes exactly the original path (no extra global solve).
 plots[0].resident=true;int queries=group.queries;
 assert(callEntry(&finder,20,13,23,4,false,8,true)&&group.queries==queries&&seen[1]==13&&seen[2]==20);
 assert(!current());VirtualFree(entry,0,MEM_RELEASE);VirtualFree(trampoline,0,MEM_RELEASE);
 puts("PASS actual production x86 entry bridge: all eight arguments, stack cleanup, forwarding, global source, valid/invalid/valid recovery, scopes, suffix and movement metadata");
}
'''
fixture=fixture.replace('NATIVE_ADAPTER',function(source,'__declspec(naked) bool __fastcall nativeGenerate(')).replace('BRIDGE',function(source,'bool __fastcall generate('))
compile_and_run(fixture,'offscreen_path_preview',architecture='x86')
