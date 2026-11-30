"""Exercise actual unpaged strip queue/drain functions against native engine stubs."""
from NativeFixtureTest import ROOT,function,compile_and_run
t=(ROOT/'Sources/CvViewport.cpp').read_text()
code=r'''
#include <vector>
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <cstdlib>
namespace ECvPlotGraphics {enum {ALL=63};}
std::vector<int> drawn;double elapsed=0,cost=0;
struct CvPlot {int x,y,priority,requests=0;int getX()const{return x;}int getY()const{return y;}
 void setRequireGraphicsVisible(int mask,bool visible,bool apply){assert(mask==63&&visible&&!apply);++requests;}
 void showRequiredGraphics(){drawn.push_back(y*12+x);elapsed+=cost;}
};
struct CvMap {CvPlot plots[96];CvMap(){for(int i=0;i<96;++i){plots[i].x=i%12;plots[i].y=i/12;plots[i].priority=0;}}
 CvPlot* plot(int x,int y){if(y<0||y>=8)return NULL;return &plots[y*12+(x%12+12)%12];}
};
struct CvViewport {int x=0,y=0;bool pending=false;void getMapOffset(int&a,int&b){a=x;b=y;}int getGridWidth(){return 4;}int getGridHeight(){return 4;}
 bool hasPendingAction(){return pending;}bool isInViewport(int a,int b){return (a-x+12)%12<4&&b>=y&&b<y+4;}
};
struct Globals {bool paging=false;CvMap map;bool isGraphicalPaging(){return paging;}CvMap& getMap(){return map;}} GC;
struct Interface {CvPlot* camera=NULL;const CvPlot* getLookAtPlot(){return camera;}} iface;
struct DLL {Interface* getInterfaceIFace(){return &iface;}} dll,*gDLL=&dll;
struct CvPlotPaging {enum {TERRAIN_BACKGROUND=0,TERRAIN_AHEAD=1,TERRAIN_SCREEN=2};static bool limited,valid;
 struct TerrainView {int priority(const CvMap&m,int x,int y)const{return valid?m.plots[y*12+x].priority:TERRAIN_SCREEN;}};
 static bool landmarksOnly(){return limited;}static TerrainView measureTerrainView(const CvMap&,const CvViewport&,const CvPlot&,int,int,int,int=-1){return TerrainView();}
};bool CvPlotPaging::limited=false;bool CvPlotPaging::valid=true;
namespace win32 {struct Stopwatch {void Start(){elapsed=0;}double ElapsedMilliseconds(){return elapsed;}};}
int rollingTerrainAheadTiles(bool=false){return 2;}
const CvViewport* unpagedRollingViewport=NULL;
std::vector<CvPlot*> unpagedRollingGraphics;
'''
for signature in ('void clearUnpagedRollingGraphics(', 'void queueUnpagedRollingGraphics(', 'void updateUnpagedRollingGraphics('):code+='\n'+function(t,signature)
code+=r'''
void reset(){GC=Globals();drawn.clear();unpagedRollingGraphics.clear();unpagedRollingViewport=NULL;elapsed=cost=0;CvPlotPaging::limited=false;CvPlotPaging::valid=true;iface.camera=GC.map.plot(1,1);}
void finish(CvViewport&v){for(int i=0;i<25&&unpagedRollingViewport;++i)updateUnpagedRollingGraphics(v);assert(!unpagedRollingViewport&&unpagedRollingGraphics.empty());}
int main(){
 reset();{CvViewport v;v.x=8;queueUnpagedRollingGraphics(v,false,2);assert(unpagedRollingGraphics.size()==8);
  GC.map.plot(11,0)->priority=2;GC.map.plot(10,2)->priority=2;GC.map.plot(11,1)->priority=1;GC.map.plot(10,3)->priority=1;
  updateUnpagedRollingGraphics(v);assert(drawn.size()==6);assert(GC.map.plots[drawn[0]].priority==2&&GC.map.plots[drawn[1]].priority==2);
  assert(GC.map.plots[drawn[2]].priority==1&&GC.map.plots[drawn[3]].priority==1);finish(v);assert(drawn.size()==8);
 }
 reset();{CvViewport v;v.x=1;queueUnpagedRollingGraphics(v,false,-2);queueUnpagedRollingGraphics(v,false,-2);assert(unpagedRollingGraphics.size()==8);finish(v);for(int i:drawn)assert(i%12==1||i%12==2);}
 reset();{CvViewport v;v.y=3;queueUnpagedRollingGraphics(v,true,2);finish(v);assert(drawn.size()==8);for(int i:drawn)assert(i/12==5||i/12==6);}
 reset();{CvViewport v;v.y=1;queueUnpagedRollingGraphics(v,true,-2);finish(v);for(int i:drawn)assert(i/12==1||i/12==2);}
 reset();{CvViewport v;v.x=10;queueUnpagedRollingGraphics(v,false,2);finish(v);for(int i:drawn)assert(i%12==0||i%12==1);}
 reset();{CvViewport v;GC.paging=true;queueUnpagedRollingGraphics(v,false,2);assert(unpagedRollingGraphics.empty());GC.paging=false;queueUnpagedRollingGraphics(v,false,2);GC.paging=true;updateUnpagedRollingGraphics(v);assert(drawn.empty()&&unpagedRollingGraphics.empty());}
 reset();{CvViewport v;queueUnpagedRollingGraphics(v,false,2);v.pending=true;updateUnpagedRollingGraphics(v);assert(drawn.empty());v.pending=false;CvPlotPaging::limited=true;updateUnpagedRollingGraphics(v);assert(drawn.empty());CvPlotPaging::limited=false;finish(v);}
 reset();{CvViewport v;queueUnpagedRollingGraphics(v,false,2);iface.camera=NULL;updateUnpagedRollingGraphics(v);assert(drawn.empty());iface.camera=GC.map.plot(1,1);v.x=8;finish(v);assert(drawn.empty());}
 reset();{CvViewport v;queueUnpagedRollingGraphics(v,false,2);CvPlotPaging::valid=false;cost=2;updateUnpagedRollingGraphics(v);assert(drawn.size()==8&&unpagedRollingGraphics.empty());}
 reset();{CvViewport v;queueUnpagedRollingGraphics(v,false,2);cost=2;updateUnpagedRollingGraphics(v);assert(drawn.size()==2&&unpagedRollingGraphics.size()==6);finish(v);}
 reset();{CvViewport a,b;queueUnpagedRollingGraphics(a,false,2);queueUnpagedRollingGraphics(b,true,2);clearUnpagedRollingGraphics(a);assert(unpagedRollingViewport==&b);clearUnpagedRollingGraphics(b);assert(!unpagedRollingViewport&&unpagedRollingGraphics.empty());}
 puts("PASS: actual unpaged rolling queue: screen before ahead/background, frame budgets, X/Y directions, wrap, deduplication, stale plots, mode changes and lifetime");
}
'''
compile_and_run(code,'UnpagedRollingPriority')
