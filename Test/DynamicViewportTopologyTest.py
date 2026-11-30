"""Production mappings on flat, cylindrical, vertical-wrap and toroidal maps."""
from NativeFixtureTest import ROOT, function, compile_and_run

cpp=(ROOT/'Sources/CvViewport.cpp').read_text()
header=(ROOT/'Sources/CvViewport.h').read_text()
for legacy in ('usesCameraSectors', 'switchForCameraSector', 'cameraSectorOrigin',
               'viewportOffsetNearEdge', 'ROLLING_CONTROL', 'ROLLING_SYNCHRONOUS',
               'C2C_ROLLING_VIEWPORT_X', 'CvViewport::panLeft', 'scriptedRollingViewportTest'):
    assert legacy not in cpp, legacy
roll=function(cpp,'bool CvViewport::rollAxis(')
assert 'const bool wraps = vertical ? m_pMap->isWrapY() : m_pMap->isWrapX();' in roll
action=function(cpp,'void CvViewport::processActionState(')
assert 'previousWrapX != isWrapX() || previousWrapY != isWrapY()' in action
assert 'CvMap::isSwitchInProgress()' in function(cpp,'void CvViewport::updateRollingFrame(')
code=r'''
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <vector>
#include <set>
#include "RollingViewport.h"
#include "DynamicViewportOptions.h"
#define FASSERT_BOUNDS(a,b,c) assert((c)>=(a)&&(c)<(b))
#define FErrorMsg(s) assert(false)
enum {INVALID_PLOT_COORD=-999,VIEWPORT_TRANSFORM_TYPE_WINDOW,VIEWPORT_TRANSFORM_TYPE_SCALE};
struct Globals {bool enabled;bool viewportsEnabled()const{return enabled;}} GC={true};
struct CvPlot {int x,y;};
struct World {
 int w,h;bool wx,wy;std::vector<CvPlot> cells;
 World(int W,int H,bool X,bool Y):w(W),h(H),wx(X),wy(Y),cells(W*H){
  for(int y=0;y<h;++y)for(int x=0;x<w;++x){cells[y*w+x].x=x;cells[y*w+x].y=y;}}
 int getGridWidth()const{return w;}int getGridHeight()const{return h;}
 bool isWrapX()const{return wx;}bool isWrapY()const{return wy;}
 CvPlot*plot(int x,int y){
  if(wx)x=RollingViewport::wrap(x,w);if(wy)y=RollingViewport::wrap(y,h);
  return x>=0&&x<w&&y>=0&&y<h?&cells[y*w+x]:NULL;}
};
struct CvViewport {
 World*m_pMap;int m_iXSize,m_iYSize,m_iXOffset,m_iYOffset,m_transformType;
 RollingViewport m_rollingX,m_rollingY;
 CvViewport(World&w):m_pMap(&w),m_iXSize(std::min(w.w,40)),m_iYSize(std::min(w.h,26)),
  m_iXOffset(0),m_iYOffset(0),m_transformType(VIEWPORT_TRANSFORM_TYPE_WINDOW),m_rollingX(m_iXSize),m_rollingY(m_iYSize){}
 int getGridWidth()const{return m_iXSize;}int getGridHeight()const{return m_iYSize;}
 bool usesRollingViewport()const;bool usesRollingX()const;bool usesRollingY()const;
 bool isWrapX()const;bool isWrapY()const;
 int getViewportXFromMapX(int)const;int getViewportYFromMapY(int)const;
 int getMapXFromViewportX(int)const;int getMapYFromViewportY(int)const;
 bool isInViewportX(int)const;bool isInViewportY(int)const;
 CvPlot*plot(int,int)const;
};
'''
code+=function(cpp,'bool rollingAtWorldEdge(')+'\n'
for sig in ('bool CvViewport::usesRollingViewport(', 'bool CvViewport::usesRollingX(',
            'bool CvViewport::usesRollingY(', 'bool CvViewport::isWrapX(',
            'bool CvViewport::isWrapY(', 'CvPlot* CvViewport::plot('):
    code+=function(cpp,sig)+'\n'
for sig in ('inline int\tgetViewportXFromMapX(', 'inline int\tgetViewportYFromMapY(',
            'inline int\tgetMapXFromViewportX(', 'inline int\tgetMapYFromViewportY(',
            'inline bool isInViewportX(', 'inline bool isInViewportY('):
    method=function(header,sig).replace('inline int\t','int CvViewport::').replace('inline bool ','bool CvViewport::')
    code+=method+'\n'
code+=r'''
unsigned checks=0;
void verify(CvViewport&v){
 World&w=*v.m_pMap;
 assert(v.usesRollingX()==(w.w>v.m_iXSize));assert(v.usesRollingY()==(w.h>v.m_iYSize));
 std::set<CvPlot*> resident;
 for(int y=0;y<v.m_iYSize;++y)for(int x=0;x<v.m_iXSize;++x){
  int wx=v.getMapXFromViewportX(x),wy=v.getMapYFromViewportY(y);
  assert(wx>=0&&wx<w.w&&wy>=0&&wy<w.h);
  assert(v.getViewportXFromMapX(wx)==x&&v.getViewportYFromMapY(wy)==y);
  assert(v.plot(x,y)==w.plot(wx,wy));resident.insert(v.plot(x,y));++checks;
 }
 assert(resident.size()==unsigned(v.m_iXSize*v.m_iYSize));
 if(!w.wx)assert(v.m_iXOffset>=0&&v.m_iXOffset+v.m_iXSize<=w.w);
 if(!w.wy)assert(v.m_iYOffset>=0&&v.m_iYOffset+v.m_iYSize<=w.h);
 assert(v.isWrapX()==(w.wx||(v.usesRollingX()&&!rollingAtWorldEdge(v.m_iXOffset,v.m_iXSize,w.w))));
 assert(v.isWrapY()==(w.wy||(v.usesRollingY()&&!rollingAtWorldEdge(v.m_iYOffset,v.m_iYSize,w.h))));
 assert((v.plot(-1,0)!=NULL)==v.isWrapX());assert((v.plot(0,-1)!=NULL)==v.isWrapY());
}
int main(){
 int shapes[][2]={{96,72},{24,72},{96,18},{24,18},{41,27},{44,30}};
 for(int shape=0;shape<6;++shape)for(int flags=0;flags<4;++flags){
  World world(shapes[shape][0],shapes[shape][1],flags&1,flags&2);CvViewport v(world);verify(v);
  for(int turn=0;turn<300;++turn){
   bool vertical=turn%2;int size=vertical?v.m_iYSize:v.m_iXSize;
   int&origin=vertical?v.m_iYOffset:v.m_iXOffset;
   int worldSize=vertical?world.h:world.w;bool wraps=vertical?world.wy:world.wx;
   int direction=(turn/35)%2?1:-1;
   int camera=origin+(direction>0?size-1:0);if(wraps)camera=RollingViewport::wrap(camera,worldSize);
   int delta=RollingViewport::shiftForAxis(camera,origin,worldSize,size,4,std::min(6,(size-4)/2),wraps);
   if(!delta)continue;
   std::vector<CvPlot*> before(v.m_iXSize*v.m_iYSize);
   for(int y=0;y<v.m_iYSize;++y)for(int x=0;x<v.m_iXSize;++x)before[y*v.m_iXSize+x]=v.plot(x,y);
   bool rebase=RollingViewport::needsBoundaryRebase(origin,delta,size,worldSize,wraps);
   origin=wraps?RollingViewport::wrap(origin+delta,worldSize):origin+delta;
   if(rebase){v.m_rollingX.reset();v.m_rollingY.reset();}
   else (vertical?v.m_rollingY:v.m_rollingX).shift(delta);
   verify(v);
   if(!rebase)for(int y=0;y<v.m_iYSize;++y)for(int x=0;x<v.m_iXSize;++x){
    CvPlot*p=before[y*v.m_iXSize+x];
    if(v.isInViewportX(p->x)&&v.isInViewportY(p->y))assert(v.plot(x,y)==p);
   }
  }
 }
 puts("PASS production flat/cylindrical/vertical/toroidal mappings, independent axes, tiny overlaps, finite boundaries and retained native slots");
 printf("%u plot coordinate checks\n",checks);
}
'''
compile_and_run(code,'DynamicViewportTopologyTest')
