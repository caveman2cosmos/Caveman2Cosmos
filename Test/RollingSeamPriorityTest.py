"""Execute production seam queues: visible readiness and recycled-slot safety."""
from NativeFixtureTest import ROOT, function, compile_and_run

source = (ROOT/'Sources/CvViewport.cpp').read_text()
code = r'''
#include <vector>
#include <algorithm>
#include <cassert>
#include <cstdio>
#define FAssert(value) assert(value)
const int ROLLING_TERRAIN=64;
double elapsed=0,cost=1;
namespace win32 {struct Stopwatch {void Start(){elapsed=0;}double ElapsedMilliseconds(){return elapsed;}};}
struct CvPlot {int x,y,version=1,priority=0;int getX()const{return x;}int getY()const{return y;}};
struct CvViewport;
struct World {CvViewport* viewport;};
struct CvPlotPaging {
 enum {TERRAIN_BACKGROUND,TERRAIN_AHEAD,TERRAIN_SCREEN};
 struct TerrainView {bool valid=true;int priority(const World&,int,int)const;};
};
struct CvViewport {
 World world;World* m_pMap=&world;int m_iXSize=40;
 int m_rollingSeamCount=0;bool m_rollingXInProgress=false;
 std::vector<short> m_rollingSeamSlots;
 std::vector<int> m_rollingPlotWork,m_rollingUnrevealedTerrain;
 std::vector<CvPlot> plots;
 CvViewport():m_rollingSeamSlots(1040),m_rollingPlotWork(1040),m_rollingUnrevealedTerrain(1040),plots(1040){
  world.viewport=this;for(int i=0;i<1040;++i){plots[i].x=i%40;plots[i].y=i/40;}}
 CvPlot* plotByIndex(int index){return &plots[index];}
 void queueRollingSeam(int index);void cancelRollingSeam(int index);
 void finishRollingSeam(const CvPlotPaging::TerrainView&);
};
int CvPlotPaging::TerrainView::priority(const World& w,int x,int y)const{
 return valid?w.viewport->plots[x+40*y].priority:TERRAIN_SCREEN;
}
CvViewport* current;
struct Draw {int index,version,priority;};std::vector<Draw> drawn;
struct CvDLLEngineIFaceBase {
 void RebuildPlot(int x,int y,bool,bool){CvPlot& p=current->plots[x+40*y];drawn.push_back({x+40*y,p.version,p.priority});elapsed+=cost;}
} engine;
struct DLL {CvDLLEngineIFaceBase* getEngineIFace(){return &engine;}} dll,*gDLL=&dll;
'''
for signature in ('void CvViewport::queueRollingSeam(', 'void CvViewport::cancelRollingSeam(',
                  'void CvViewport::finishRollingSeam('):
    code += '\n' + function(source, signature)
code += r'''
int main(){
 CvViewport view;current=&view;CvPlotPaging::TerrainView screen;
 // Queue background first, then ahead and screen. Only the screen must finish
 // synchronously; visible work may exhaust the entire background time budget.
 for(int i=0;i<34;++i){view.plots[i].priority=i<10?0:i<30?1:2;view.queueRollingSeam(i);view.queueRollingSeam(i);}
 assert(view.m_rollingSeamCount==34);cost=2;view.finishRollingSeam(screen);
 assert(drawn.size()==4&&view.m_rollingSeamCount==30);
 for(const Draw& d:drawn)assert(d.priority==2);
 drawn.clear();cost=1;view.finishRollingSeam(screen);
 assert(drawn.size()==8&&view.m_rollingSeamCount==22);
 for(const Draw& d:drawn)assert(d.priority==1);
 // Drop an old slot task before its world occupant changes. A later drain
 // must not replay that old task over newly admitted terrain.
 view.queueRollingSeam(100);view.cancelRollingSeam(100);view.plots[100].version=2;
 while(view.m_rollingSeamCount)view.finishRollingSeam(screen);
 for(const Draw& d:drawn)assert(d.index!=100);
 drawn.clear();view.queueRollingSeam(100);view.plots[100].priority=2;
 view.finishRollingSeam(screen);assert(drawn.size()==1&&drawn[0].index==100&&drawn[0].version==2);
 // Pending tasks may accumulate across strips and axes, but never duplicate
 // or overflow the resident-slot capacity. Cancellation preserves other work.
 for(int i=0;i<1040;++i){view.queueRollingSeam(i);view.queueRollingSeam(i);}
 assert(view.m_rollingSeamCount==1040);
 for(int i=0;i<1040;i+=2)view.cancelRollingSeam(i);
 assert(view.m_rollingSeamCount==520);
 drawn.clear();screen.valid=false;view.finishRollingSeam(screen);
 assert(!view.m_rollingSeamCount&&drawn.size()==520);
 for(const Draw& d:drawn)assert(d.index%2==1);
 puts("PASS production seams: screen completes first, ahead/background budgeted, deduplication across strips/axes, recycled-slot cancellation, full capacity and conservative invalid projection");
}
'''
compile_and_run(code, 'RollingSeamPriority')
