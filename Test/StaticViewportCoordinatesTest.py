"""Check production membership against world-coordinate window geometry."""
from NativeFixtureTest import ROOT, function, compile_and_run
header = (ROOT/'Sources/CvViewport.h').read_text()
methods = '\n'.join(function(header, s) for s in ('inline bool isInViewportX(', 'inline bool isInViewportY('))
code = r'''
#include <cassert>
#include <cstdio>
#define FErrorMsg(message) assert(false)
enum { VIEWPORT_TRANSFORM_TYPE_WINDOW, VIEWPORT_TRANSFORM_TYPE_SCALE };
struct Map {
 int width, height; bool wrapX, wrapY;
 int getGridWidth() const { return width; }
 int getGridHeight() const { return height; }
 bool isWrapX() const { return wrapX; }
 bool isWrapY() const { return wrapY; }
};
struct View {
 Map* m_pMap; int m_iXOffset,m_iYOffset,m_iXSize,m_iYSize,m_transformType;
 int getMapXFromViewportX(int x) const { return x; }
 int getMapYFromViewportY(int y) const { return y; }
 int getViewportXFromMapX(int x) const { return x; }
 int getViewportYFromMapY(int y) const { return y; }
 METHODS
};
bool expected(int point,int origin,int size,int world,bool wrap) {
 int distance = point-origin;
 if (wrap) distance = (distance%world+world)%world;
 return distance>=0 && distance<size;
}
int main() {
 Map map; map.width=31; map.height=23;
 View view; view.m_pMap=&map; view.m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;
 int cases=0;
 for(int wrap=0;wrap<4;++wrap) {
  map.wrapX=(wrap&1)!=0; map.wrapY=(wrap&2)!=0;
  for(int size=1;size<=23;++size) {
   view.m_iXSize=view.m_iYSize=size;
   for(int origin=-size+1;origin<31;++origin) {
    if(!map.wrapX && (origin<0 || origin+size>31)) continue;
    view.m_iXOffset=origin;
    for(int x=0;x<31;++x) {
     assert(view.isInViewportX(x)==expected(x,origin,size,31,map.wrapX)); ++cases;
    }
   }
   for(int origin=-size+1;origin<23;++origin) {
    if(!map.wrapY && (origin<0 || origin+size>23)) continue;
    view.m_iYOffset=origin;
    for(int y=0;y<23;++y) {
     assert(view.isInViewportY(y)==expected(y,origin,size,23,map.wrapY)); ++cases;
    }
   }
  }
 }
 view.m_transformType=VIEWPORT_TRANSFORM_TYPE_SCALE;
 assert(view.isInViewportX(5) && view.isInViewportY(5));
 printf("PASS %d production static viewport coordinate checks: both axes, finite/wrapped worlds, positive/negative origins and full-axis windows\n",cases);
}
'''
compile_and_run(code.replace('METHODS',methods),'StaticViewportCoordinates')
