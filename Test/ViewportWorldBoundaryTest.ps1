# Extract production wrap, picking and coordinate conversion functions.
# This native contract check complements the required real-engine pole test.
$ErrorActionPreference='Stop'
$taskRoot=Split-Path $PSScriptRoot
$taskGitCommon=git -C $taskRoot rev-parse --path-format=absolute --git-common-dir
if($LASTEXITCODE -ne 0){throw 'Cannot locate shared build tools'}
$taskBuildRoot=Split-Path $taskGitCommon
$taskText=Get-Content (Join-Path $taskRoot 'Sources/CvViewport.cpp') -Raw
function GetTaskFunction([string]$signature){
 $taskStart=$taskText.IndexOf($signature)
 if($taskStart -lt 0){throw ('Missing '+$signature)}
 $taskEnd=$taskText.IndexOf('{',$taskStart)+1;$taskDepth=1
 while($taskDepth -gt 0){if($taskText[$taskEnd] -eq '{'){$taskDepth++};if($taskText[$taskEnd] -eq '}'){$taskDepth--};$taskEnd++}
 $taskText.Substring($taskStart,$taskEnd-$taskStart)
}
$taskFixture=@'
#define NULL 0
#define INVALID_PLOT_COORD -999
extern "C" __declspec(dllimport) void __stdcall ExitProcess(unsigned long);
extern "C" int _fltused=0;
namespace std {inline float floor(float x){int i=static_cast<int>(x);return x<i?static_cast<float>(i-1):static_cast<float>(i);}}
#include "RollingViewport.h"
struct Engine {void GetLandscapeGameDimensions(float& w,float& h){w=180.0f*RollingViewport::Width;h=180.0f*RollingViewport::Size;}};
struct DLL {Engine engine;Engine* getEngineIFace(){return &engine;}} dll,*gDLL=&dll;
struct CvPlot { int value; };
struct World {
 int height; bool wrapY; CvPlot cell;
 int getGridHeight() const {return height;}
 bool isWrapY() const {return wrapY;}
 CvPlot* plot(int x,int y){return x>=0&&x<144&&y>=0&&y<height?&cell:NULL;}
};
struct CvViewport {
 World* m_pMap;int m_iXSize,m_iYSize,m_iYOffset;bool rolling,wx;
 bool usesRollingY()const{return rolling;}
 bool isWrapX()const{return wx;}
 int getGridHeight()const{return m_iYSize;}
 int getMapXFromViewportX(int x)const{return RollingViewport::wrap(x+75,144);}
 int getMapYFromViewportY(int y)const{return m_iYOffset+RollingViewport::wrap(y,m_iYSize);}
 bool isWrapY()const;
 int pointYToPlotY(float y)const;
 CvPlot* plot(int x,int y)const;
};
@HELPER@
@WRAP@
@PLOT@
@POINTY@
extern "C" void __cdecl mainCRTStartup() {
 World world;world.height=96;world.wrapY=false;
 const int vw=RollingViewport::Width,vh=RollingViewport::Size,last=96-vh;
 const float half=90.0f*vh;
 CvViewport view;view.m_pMap=&world;view.m_iXSize=vw;view.m_iYSize=vh;view.rolling=true;view.wx=true;
 for(int origin=0;origin<=last;++origin) {
  view.m_iYOffset=origin;
  if(view.isWrapY()!=(origin>0&&origin<last))ExitProcess(1);
  if(!view.plot(3,0)||!view.plot(3,vh-1))ExitProcess(2);
  if((origin==0||origin==last)&&(view.plot(3,-1)||view.plot(3,vh)))ExitProcess(3);
 }
 view.rolling=false;view.m_iYOffset=0;view.m_iYSize=96;
 if(view.isWrapY())ExitProcess(4);
 world.wrapY=true;if(!view.isWrapY())ExitProcess(5);
 world.wrapY=false;view.m_iYSize=vh;if(view.isWrapY())ExitProcess(6);
 if(RollingViewport::shiftOnClippedAxis(95,last,96,4,6)!=0)ExitProcess(7);
 if(RollingViewport::shiftOnClippedAxis(0,0,96,4,6)!=0)ExitProcess(8);
 if(RollingViewport::shiftOnClippedAxis(last+vh-8,last-2,96,4,6)!=2)ExitProcess(9);
 if(!rollingAtWorldEdge(last,vh,96)||!rollingAtWorldEdge(0,vh,96)||rollingAtWorldEdge(4,vh,96))ExitProcess(10);
 view.m_iYOffset=0;view.wx=false;
 if(view.plot(-1,0)||view.plot(vw,0))ExitProcess(11);
 view.wx=true;if(!view.plot(-1,0)||!view.plot(vw,0))ExitProcess(12);
 view.rolling=true;view.m_iYOffset=last;
 if(view.pointYToPlotY(half)!=vh||view.pointYToPlotY(half+0.25f)!=vh)ExitProcess(13);
 if(view.pointYToPlotY(-half-0.25f)!=INVALID_PLOT_COORD)ExitProcess(14);
 if(view.pointYToPlotY(half-90.0f)!=vh-1||view.pointYToPlotY(-half)!=0)ExitProcess(15);
 view.m_iYOffset=30;
 if(view.pointYToPlotY(half)!=0||view.pointYToPlotY(-half-0.25f)!=vh-1)ExitProcess(16);
 RollingViewport horizontal(vw),vertical(vh);
 for(int i=0;i<2*vw*vh;++i){
  horizontal.shift(4);vertical.shift(-4);
  for(int x=0;x<vw;++x)for(int y=0;y<vh;++y){
   if(horizontal.distance(horizontal.slot(x))!=x||vertical.distance(vertical.slot(y))!=y)ExitProcess(17);
   int slot=vertical.slot(y)*vw+horizontal.slot(x);
   if(slot<0||slot>=vw*vh)ExitProcess(18);
  }
 }
 ExitProcess(0);
}
'@
$taskFixture=$taskFixture.Replace('@HELPER@',(GetTaskFunction 'bool rollingAtWorldEdge(')).Replace('@WRAP@',(GetTaskFunction 'bool CvViewport::isWrapY(')).Replace('@PLOT@',(GetTaskFunction 'CvPlot* CvViewport::plot(')).Replace('@POINTY@',(GetTaskFunction 'int CvViewport::pointYToPlotY('))
$taskOut=Join-Path $taskRoot 'Build/NativeAIRegression/ViewportWorldBoundary'
New-Item -ItemType Directory -Force -Path $taskOut | Out-Null
$taskFixture | Set-Content (Join-Path $taskOut 'BoundaryContract.cpp')
$taskLlvm=Join-Path $taskBuildRoot 'Build/PerformanceFinalClang23_2026-11-25/llvm/bin'
if($env:C2C_CLANG23){$taskLlvm=Split-Path -Parent $env:C2C_CLANG23}
& (Join-Path $taskLlvm 'clang-cl.exe') --version | Select-Object -First 1
& (Join-Path $taskLlvm 'clang-cl.exe') --target=i686-pc-windows-msvc /nologo /c /O2 /GS- /Zl ('/I'+(Join-Path $taskRoot 'Sources')) (Join-Path $taskOut 'BoundaryContract.cpp') ('/Fo'+(Join-Path $taskOut 'BoundaryContract.obj'))
if($LASTEXITCODE -ne 0){throw 'Contract compile failed'}
& (Join-Path $taskLlvm 'lld-link.exe') /machine:x86 /subsystem:console /entry:mainCRTStartup /nodefaultlib ('/out:'+(Join-Path $taskOut 'BoundaryContract.exe')) (Join-Path $taskOut 'BoundaryContract.obj') (Join-Path $taskBuildRoot 'Build/deps/Microsoft SDKs/Windows/v6.0/Lib/Kernel32.Lib')
if($LASTEXITCODE -ne 0){throw 'Contract link failed'}
& (Join-Path $taskOut 'BoundaryContract.exe')
if($LASTEXITCODE -ne 0){throw ('Contract failed '+$LASTEXITCODE)}
'PASS: extracted production wrap/plot boundary contract, both poles, interior ring and whole-map wrapY false/true' | Tee-Object -FilePath (Join-Path $taskOut 'result.txt')


# The native camera cache has a separate lifecycle from the DLL's logical wrap
# query. Verify the actual full-switch integration does not suppress its refresh.
$taskAction=GetTaskFunction 'void CvViewport::processActionState('
if(!$taskAction.Contains('preserveCamera && (previousWrapX != isWrapX() || previousWrapY != isWrapY())')){throw 'Missing native bounds refresh when the pole wrap mode changes'}
$taskMap=Get-Content (Join-Path $taskRoot 'Sources/CvMap.cpp') -Raw
$taskStart=$taskMap.IndexOf('void CvMap::afterSwitch(')
$taskScene=$taskMap.Substring($taskStart,$taskMap.IndexOf('RebuildAllPlots();',$taskStart)-$taskStart)
if(!$taskScene.Contains('if (!preserveCamera || refreshCameraBounds)')){throw 'Preserving the camera suppresses the required native bounds refresh'}
if(!($taskScene.IndexOf('"cacheViewportCamera"') -lt $taskScene.IndexOf('InitGraphics();') -and $taskScene.IndexOf('InitGraphics();') -lt $taskScene.IndexOf('"restoreViewportCamera"'))){throw 'Camera restoration is not ordered around native bounds initialization'}
'PASS: actual full-switch integration refreshes changed native wrap bounds between camera capture and restore'
