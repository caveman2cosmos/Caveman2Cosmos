from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CyMap.cpp').read_text('latin1')
actual=function(source,'bool viewportClientWindow(')+'\n'+function(source,'python::tuple CyMap::getMinimapCameraBounds() const')
cpp=r'''
#include <vector>
#include <algorithm>
#include <cmath>
#include <cfloat>
#include <cassert>
#include <cstdio>
typedef int HWND;typedef unsigned long DWORD;struct RECT{int left,top,right,bottom;};struct NiPoint3{float x,y,z;};
int screenW=1000,screenH=800,focus=1,pid=7;bool clientOK=true;
HWND GetForegroundWindow(){return focus;}int GetWindowThreadProcessId(HWND,DWORD*p){*p=pid;return 1;}
DWORD GetCurrentProcessId(){return 7;}bool GetClientRect(HWND,RECT*r){*r={0,0,screenW,screenH};return clientOK;}
namespace python{typedef std::vector<double> tuple;tuple make_tuple(float a,float b,float c,float d){return {a,b,c,d};}}
const int VIEWPORT_TRANSFORM_TYPE_WINDOW=0;
struct Win32{static bool ready;static bool isRenderWindowReady(){return ready;}};bool Win32::ready=true;
struct CvPlot{int x=96,y=44;bool inside=true;bool isInViewport()const{return inside;}int getX()const{return x;}int getY()const{return y;}} camera,picked;
struct CvMap{bool initialized=true,wrapX=true,wrapY=false;bool plotsInitialized()const{return initialized;}bool isWrapX()const{return wrapX;}bool isWrapY()const{return wrapY;}int getGridWidth()const{return 100;}int getGridHeight()const{return 80;}} world,other;
struct Game{bool final=true;bool isFinalInitialized()const{return final;}};
struct Viewport{bool pending=false;int transform=0;bool hasPendingAction()const{return pending;}int getTransformType()const{return transform;}int getGridWidth()const{return 40;}int getGridHeight()const{return 26;}} viewport;
typedef Viewport CvViewport;
struct Globals{Game game;CvMap&getMap(){return world;}Game&getGame(){return game;}Viewport*getCurrentViewport(){return &viewport;}} GC;
struct Engine{float left=90.25f,bottom=40.25f,spanX=12.5f,spanY=8.5f,originX=75,originY=30;int calls=0,maxHits=25;
 void GetLandscapeGameDimensions(float&x,float&y){x=400;y=260;}
 CvPlot*pickPlot(int x,int y,NiPoint3&p){if(++calls>maxHits)return 0;float wx=left+spanX*x/(screenW-1),wy=bottom+spanY*(screenH-1-y)/(screenH-1);
 p={10*(wx-originX)-200,10*(wy-originY)-130,0};picked.x=(static_cast<int>(std::floor(wx))%100+100)%100;picked.y=(static_cast<int>(std::floor(wy))%80+80)%80;return &picked;}} engine;
struct Interface{bool hasCamera=true;const CvPlot*getLookAtPlot()const{return hasCamera?&camera:0;}} ui;
struct DLL{Engine*getEngineIFace(){return &engine;}Interface*getInterfaceIFace(){return &ui;}} dll,*gDLL=&dll;
struct CyMap{CvMap*m_pMap=&world;bool switching=false;bool isMidSwitch()const{return switching;}python::tuple getMinimapCameraBounds()const;};
bool close(double x,double y){return std::abs(x-y)<0.001;}
'''
checks=r'''
int main(){CyMap map;auto a=map.getMinimapCameraBounds();assert(a.size()==4&&close(a[0],90.25)&&close(a[1],40.25)&&close(a[2],102.75)&&close(a[3],48.75));
 engine.calls=0;engine.spanX=6;engine.spanY=4;auto b=map.getMinimapCameraBounds();assert(b[2]-b[0]<a[2]-a[0]&&b[3]-b[1]<a[3]-a[1]);
 engine.calls=0;engine.left=98.25;engine.spanX=4.5;camera.x=99;a=map.getMinimapCameraBounds();assert(close(a[0],98.25)&&close(a[2],102.75));
 engine.calls=0;engine.originX=95;auto shifted=map.getMinimapCameraBounds();assert(shifted==a); // Different render slots, same canonical footprint.
 engine.calls=0;engine.spanX=10;screenW=1600;b=map.getMinimapCameraBounds();assert(close(b[2]-b[0],10));
 engine.calls=0;engine.maxHits=3;assert(map.getMinimapCameraBounds().empty());engine.maxHits=10000;
 int old=engine.calls;Win32::ready=false;assert(map.getMinimapCameraBounds().empty());Win32::ready=true;world.initialized=false;assert(map.getMinimapCameraBounds().empty());world.initialized=true;
 GC.game.final=false;assert(map.getMinimapCameraBounds().empty());GC.game.final=true;
 map.m_pMap=&other;assert(map.getMinimapCameraBounds().empty());map.m_pMap=&world;
 map.switching=true;assert(map.getMinimapCameraBounds().empty());map.switching=false;
 viewport.pending=true;assert(map.getMinimapCameraBounds().empty());viewport.pending=false;
 viewport.transform=1;assert(map.getMinimapCameraBounds().empty());viewport.transform=0;
 focus=0;assert(map.getMinimapCameraBounds().empty());focus=1;pid=9;assert(map.getMinimapCameraBounds().empty());pid=7;
 clientOK=false;assert(map.getMinimapCameraBounds().empty());clientOK=true;screenH=0;assert(map.getMinimapCameraBounds().empty());screenH=800;
 ui.hasCamera=false;assert(map.getMinimapCameraBounds().empty());ui.hasCamera=true;
 assert(engine.calls==old);
 puts("PASS actual native camera footprint: zoom, camera/viewport coordinates, wrap seam, screen dimensions, readiness/focus/globe/transition and insufficient hits");}
'''
compile_and_run(cpp+actual+checks,'MinimapCameraRegression')
