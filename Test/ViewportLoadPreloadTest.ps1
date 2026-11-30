# Production preload and lifetime policy, with native model/visibility stubs.
$ErrorActionPreference='Stop'
$taskRoot=Split-Path $PSScriptRoot
$taskCommon=git -C $taskRoot rev-parse --path-format=absolute --git-common-dir
$taskBuildRoot=Split-Path $taskCommon
$taskText=Get-Content (Join-Path $taskRoot 'Sources/CvViewport.cpp') -Raw
function GetTaskFunction([string]$signature){
 $taskStart=$taskText.IndexOf($signature);if($taskStart -lt 0){throw ('Missing '+$signature)}
 $taskEnd=$taskText.IndexOf('{',$taskStart)+1;$taskDepth=1
 while($taskDepth){if($taskText[$taskEnd] -eq '{'){$taskDepth++};if($taskText[$taskEnd] -eq '}'){$taskDepth--};$taskEnd++}
 $taskText.Substring($taskStart,$taskEnd-$taskStart)
}
$taskFixture=@'
#define NULL 0
extern "C" __declspec(dllimport) void __stdcall ExitProcess(unsigned long);
typedef int TeamTypes;
enum {NO_TEAM=-1,VIEWPORT_TRANSFORM_TYPE_WINDOW=0,SCALE=1};
namespace ECvPlotGraphics {enum {ALL=63};}
struct CvUnit {
 bool dead,invisible,real;int setups;
 void* getEntity(){return real?this:NULL;}static bool isRealEntity(void* p){return p!=NULL;}
 bool isDead(){return dead;}bool isInvisible(int,bool){return invisible;}
 void setupGraphical(){++setups;}
};
struct Units {CvUnit* one;};
#define foreach_(decl,range) for(decl=(range).one;unit;unit=NULL)
struct CvCity {bool revealed;int setups;bool isRevealed(int,bool){return revealed;}void setupGraphical(){++setups;}};
struct CvPlot {
 bool visible,limited;int requested;CvCity* city;CvUnit* unit;
 void setPagingGraphicsLimited(bool a,bool){limited=a;}
 void setRequireGraphicsVisible(int mask,bool show){if(show)requested|=mask;}
 CvCity* getPlotCity(){return city;}bool isVisible(int,bool){return visible;}
 Units units(){Units u={unit};return u;}
};
struct CvViewport {
 int x,y,w,h,transform;CvPlot* plots[4];
 void getMapOffset(int& a,int& b)const{a=x;b=y;}
 int getGridWidth()const{return w;}int getGridHeight()const{return h;}
 int getTransformType()const{return transform;}
 int numPlots(){return 4;}CvPlot* plotByIndex(int i){return plots[i];}
};
struct Game {int team;int getActiveTeam(){return team;}};
struct Globals {
 bool viewports,paging,graphics;Game game;
 bool viewportsEnabled(){return viewports;}bool isGraphicalPaging(){return paging;}
 bool IsGraphicsInitialized(){return graphics;}Game& getGame(){return game;}
} GC;
struct CvPlotPaging {static bool paused,limited;static bool deferPageIns(){return paused;}static bool landmarksOnly(){return limited;}};
bool CvPlotPaging::paused=false;bool CvPlotPaging::limited=false;
const CvViewport* pendingLoadedViewport=NULL;
const CvViewport* loadedViewport=NULL;
int loadedViewportX,loadedViewportY,loadedViewportWidth,loadedViewportHeight;
TeamTypes loadedViewportTeam=NO_TEAM;
@PRELOAD@
@RESET@
@RETAIN@
void check(bool ok,int code){if(!ok)ExitProcess(code);}
extern "C" void __cdecl mainCRTStartup(){
 GC.viewports=GC.paging=GC.graphics=true;GC.game.team=1;
 CvUnit shown={false,false,true,0},hidden={false,true,true,0},dead={true,false,true,0};
 CvCity known={true,0},unknown={false,0};
 CvPlot a={true,true,0,&known,&shown},b={false,true,0,&unknown,&hidden},c={true,true,0,NULL,&dead};
 CvViewport view={75,30,40,26,0,{&a,&b,&c,NULL}};
 preloadLoadedViewport(view);
 check(a.requested==63&&b.requested==63&&c.requested==63,1);
 check(!a.limited&&!b.limited&&!c.limited,2);
 check(known.setups==1&&unknown.setups==0,3);
 check(shown.setups==1&&hidden.setups==0&&dead.setups==0,4);
 check(retainLoadedViewportGraphics(view,false),5);
 view.x+=2;check(!retainLoadedViewportGraphics(view,false),6);
 view.x-=2;check(!retainLoadedViewportGraphics(view,false),7);
 preloadLoadedViewport(view);check(!retainLoadedViewportGraphics(view,true),8);
 check(!retainLoadedViewportGraphics(view,false),9);
 preloadLoadedViewport(view);GC.game.team=2;check(!retainLoadedViewportGraphics(view,false),10);GC.game.team=1;
 preloadLoadedViewport(view);view.transform=SCALE;check(!retainLoadedViewportGraphics(view,false),11);view.transform=0;
 preloadLoadedViewport(view);view.h=20;check(!retainLoadedViewportGraphics(view,false),12);view.h=26;
 preloadLoadedViewport(view);view.y+=4;check(!retainLoadedViewportGraphics(view,false),13);view.y-=4;
 pendingLoadedViewport=&view;resetLoadedViewportGraphics();check(!pendingLoadedViewport&&!loadedViewport,14);
 GC.paging=false;preloadLoadedViewport(view);check(!loadedViewport,15);GC.paging=true;
 CvPlotPaging::paused=true;preloadLoadedViewport(view);check(!loadedViewport,16);CvPlotPaging::paused=false;
 CvPlotPaging::limited=true;preloadLoadedViewport(view);check(!loadedViewport,17);CvPlotPaging::limited=false;
 GC.game.team=NO_TEAM;preloadLoadedViewport(view);check(!loadedViewport,18);
 ExitProcess(0);
}
'@
$taskFixture=$taskFixture.Replace('@PRELOAD@',(GetTaskFunction 'void preloadLoadedViewport(')).Replace('@RESET@',(GetTaskFunction 'void resetLoadedViewportGraphics(')).Replace('@RETAIN@',(GetTaskFunction 'bool retainLoadedViewportGraphics('))
$taskOut=Join-Path $taskRoot 'Build/NativeAIRegression/ViewportLoadPreload'
New-Item -ItemType Directory -Force -Path $taskOut | Out-Null
$taskFixture|Set-Content (Join-Path $taskOut 'Preload.cpp')
$taskLlvm=Join-Path $taskBuildRoot 'Build/PerformanceFinalClang23_2026-11-25/llvm/bin'
if($env:C2C_CLANG23){$taskLlvm=Split-Path -Parent $env:C2C_CLANG23}
& (Join-Path $taskLlvm 'clang-cl.exe') --version | Select-Object -First 1
& (Join-Path $taskLlvm 'clang-cl.exe') --target=i686-pc-windows-msvc /nologo /c /O2 /GS- /Zl (Join-Path $taskOut 'Preload.cpp') ('/Fo'+(Join-Path $taskOut 'Preload.obj'))
if($LASTEXITCODE -ne 0){throw 'Preload contract compile failed'}
& (Join-Path $taskLlvm 'lld-link.exe') /machine:x86 /subsystem:console /entry:mainCRTStartup /nodefaultlib ('/out:'+(Join-Path $taskOut 'Preload.exe')) (Join-Path $taskOut 'Preload.obj') (Join-Path $taskBuildRoot 'Build/deps/Microsoft SDKs/Windows/v6.0/Lib/Kernel32.Lib')
if($LASTEXITCODE -ne 0){throw 'Preload contract link failed'}
& (Join-Path $taskOut 'Preload.exe')
if($LASTEXITCODE -ne 0){throw ('Preload contract failed '+$LASTEXITCODE)}
'PASS: full viewport requests, visibility, first-shift expiry, no relatching, pressure/mode/team/geometry guards'|Tee-Object -FilePath (Join-Path $taskOut 'result.txt')
