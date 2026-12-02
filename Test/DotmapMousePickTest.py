from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CyMap.cpp').read_text('latin1')
actual='\n'.join(function(source,sig) for sig in ('bool viewportClientWindow(', 'bool viewportMousePosition(', 'python::tuple CyMap::getViewportMousePosition() const', 'CyPlot* CyMap::pickViewportPlot(', 'CyPlot* CyMap::getPlotUnderMouse() const'))
cpp=r'''
#include <cassert>
#include <cstdio>
#include <utility>
namespace python{typedef std::pair<int,int> tuple;inline tuple make_tuple(int x,int y){return tuple(x,y);}}
#define NULL 0
typedef unsigned long DWORD;typedef int HWND;
const int VIEWPORT_TRANSFORM_TYPE_WINDOW=0;
struct Win32{static bool ready;static bool isRenderWindowReady(){return ready;}};bool Win32::ready=true;
struct POINT{int x,y;};struct RECT{int left,top,right,bottom;};struct NiPoint3{};
struct CvPlot{bool visible=true;bool isInViewport()const{return visible;}} fresh;
struct CyPlot{CvPlot* value;explicit CyPlot(CvPlot* p):value(p){}};
struct CvMap{bool initialized=true;bool plotsInitialized()const{return initialized;}} world,other;
struct Game{bool final=true;bool isFinalInitialized()const{return final;}} game;
struct Viewport{bool pending=false;int transform=0;bool hasPendingAction()const{return pending;}int getTransformType()const{return transform;}} viewport;
struct Globals{CvMap&getMap(){return world;}Game&getGame(){return game;}Viewport*getCurrentViewport(){return &viewport;}} GC;
struct Engine{int calls=0,x=-1,y=-1;CvPlot* picked=&fresh;CvPlot*pickPlot(int a,int b,NiPoint3&){++calls;x=a;y=b;return picked;}} engine;
struct DLL{Engine*getEngineIFace(){return &engine;}} dll,*gDLL=&dll;
HWND foreground=1;DWORD focusedProcess=7;bool cursorOK=true,clientOK=true,convertOK=true;POINT mouse={500,400};
HWND GetForegroundWindow(){return foreground;}
int GetWindowThreadProcessId(HWND,DWORD*p){*p=focusedProcess;return 1;}
DWORD GetCurrentProcessId(){return 7;}
bool GetCursorPos(POINT*p){*p=mouse;return cursorOK;}
bool ScreenToClient(HWND,POINT*p){p->x-=100;p->y-=100;return convertOK;}
bool GetClientRect(HWND,RECT*p){p->left=0;p->top=0;p->right=800;p->bottom=600;return clientOK;}
struct CyMap{CvMap*m_pMap=&world;bool switching=false;bool isMidSwitch()const{return switching;}CyPlot*getPlotUnderMouse()const;python::tuple getViewportMousePosition()const;CyPlot*pickViewportPlot(int,int)const;};
'''
checks=r'''
int main(){
 CyMap map;CyPlot* p=map.getPlotUnderMouse();assert(p&&p->value==&fresh&&engine.x==400&&engine.y==300);delete p;
 python::tuple pixels=map.getViewportMousePosition();assert(pixels.first==400&&pixels.second==300);
 mouse={9999,9999};p=map.pickViewportPlot(pixels.first,pixels.second);assert(p&&engine.x==400&&engine.y==300);delete p;
 pixels=map.getViewportMousePosition();assert(pixels.first==-1&&pixels.second==-1);mouse={500,400};
 assert(!map.pickViewportPlot(-1,0)&&!map.pickViewportPlot(800,0)&&!map.pickViewportPlot(0,600));
 int calls=engine.calls;
 Win32::ready=false;assert(!map.getPlotUnderMouse());Win32::ready=true;
 map.m_pMap=0;assert(!map.getPlotUnderMouse());map.m_pMap=&other;assert(!map.getPlotUnderMouse());map.m_pMap=&world;
 world.initialized=false;assert(!map.getPlotUnderMouse());world.initialized=true;
 game.final=false;assert(!map.getPlotUnderMouse());game.final=true;
 map.switching=true;assert(!map.getPlotUnderMouse());map.switching=false;
 viewport.pending=true;assert(!map.getPlotUnderMouse());viewport.pending=false;
 viewport.transform=1;assert(!map.getPlotUnderMouse());viewport.transform=0;
 foreground=0;assert(!map.getPlotUnderMouse());foreground=1;
 focusedProcess=9;assert(!map.getPlotUnderMouse());focusedProcess=7;
 cursorOK=false;assert(!map.getPlotUnderMouse());cursorOK=true;
 convertOK=false;assert(!map.getPlotUnderMouse());convertOK=true;
 clientOK=false;assert(!map.getPlotUnderMouse());clientOK=true;
 const POINT outside[]={{99,400},{900,400},{500,99},{500,700}};
 for(const POINT&point:outside){mouse=point;assert(!map.getPlotUnderMouse());}
 assert(engine.calls==calls);mouse={500,400};
 engine.picked=0;assert(!map.getPlotUnderMouse());engine.picked=&fresh;
 fresh.visible=false;assert(!map.getPlotUnderMouse());fresh.visible=true;
 p=map.getPlotUnderMouse();assert(p&&p->value==&fresh);delete p;
 puts("PASS actual fresh mouse picker: client coordinates, canonical live plot, map/readiness/transition/globe/focus guards, outside cursor and absent/off-viewport hits");
}
'''
compile_and_run(cpp+actual+checks,'DotmapMousePickRegression')
assert '.def("getPlotUnderMouse", &CyMap::getPlotUnderMouse, python::return_value_policy<python::manage_new_object>()' in (ROOT/'Sources/CyMapInterface.cpp').read_text()
