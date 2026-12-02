"""Production preview adapter on shifted rolling grids and refresh boundaries.

The search here is an eight-neighbour BFS, not the proprietary EXE FAStar.
Run the native in-game integration check as well when changing this adapter.
"""
from pathlib import Path
import os
from NativeFixtureTest import ROOT, function, compile_and_run

utils = (ROOT/'Sources/CvGameCoreUtils.cpp').read_text(encoding='latin1')
viewport = (ROOT/'Sources/CvViewport.cpp').read_text(encoding='latin1')
if os.environ.get('C2C_VIEWPORT_REFRESH_BASELINE'):
    import subprocess
    revision = os.environ['C2C_VIEWPORT_REFRESH_BASELINE']
    if revision == '1': revision = '6f8ba734d'
    viewport = subprocess.check_output(
        ['git', 'show', revision+':Sources/CvViewport.cpp'], cwd=ROOT).decode('latin1')
mapping = (ROOT/'Sources/CvViewport.h').read_text(encoding='latin1')
body = function(utils, 'int pathValid(')
heuristic = function(utils, 'int interfacePathHeuristic(')
methods = '\n'.join(function(viewport, signature) for signature in (
    'void CvViewport::setupInterfacePathFinder(',
    'void CvViewport::invalidatePathPreview(',
    'void CvViewport::refreshPathPreview('))
conversion = '\n'.join(function(mapping, signature) for signature in (
    'inline int\tgetMapXFromViewportX(', 'inline int\tgetMapYFromViewportY('))

fixture = r'''
#include <cassert>
#include <cstdio>
#include <queue>
#include <utility>
#include <set>
#include <algorithm>
#include <cstdlib>
#include "RollingViewport.h"
#include "OffscreenInterfacePath.h"
#define PROFILE_FUNC()
#define TRUE 1
#define FALSE 0
#define PATH_MOVEMENT_WEIGHT 1000
#define INVALID_PLOT_COORD -999
#define FErrorMsg(x) assert(false)
#define NO_PLAYER -1
typedef int PlayerTypes;
enum { VIEWPORT_ACTION_STATE_NONE, BUSY, VIEWPORT_TRANSFORM_TYPE_WINDOW, SCALE,
 VIEWPORT_TRANSFORM_TYPE_SCALE=SCALE, ColoredPlots_DIRTY_BIT, HighlightPlot_DIRTY_BIT };
int coordDistance(int a,int b,int size,bool wrap) {
 int d=std::abs(a-b);return wrap?std::min(d,size-d):d;
}
struct IDInfo {int owner,id;IDInfo(int o=-1,int i=-1):owner(o),id(i){}
 bool operator==(const IDInfo& b)const{return owner==b.owner&&id==b.id;}};
struct CvPlot {int x,y;bool resident;CvPlot():resident(true){}
 int getX()const{return x;}int getY()const{return y;}bool isInViewport()const{return resident;}};
struct World {
 int w,h;bool wx,wy;CvPlot plots[136*82];
 World():w(136),h(82),wx(true),wy(false) {
  for(int y=0;y<h;++y)for(int x=0;x<w;++x){plots[x+y*w].x=x;plots[x+y*w].y=y;}
 }
 int getType()const{return 0;}int getGridWidth()const{return w;}int getGridHeight()const{return h;}
 bool isWrapX()const{return wx;}bool isWrapY()const{return wy;}
 CvPlot* plot(int x,int y){return x<0||y<0||x>=w||y>=h?NULL:&plots[x+y*w];}
} world;
int stepDistance(int ax,int ay,int bx,int by) {
 return std::max(coordDistance(ax,bx,world.w,world.wx),coordDistance(ay,by,world.h,world.wy));
}
struct CvViewport {
 World* m_pMap;int m_iXOffset,m_iYOffset,m_iXSize,m_iYSize;
 RollingViewport m_rollingX,m_rollingY;bool rollingX,rollingY;
 bool m_pathPreviewPending,m_rollingXInProgress,m_inhibitSelection;
 IDInfo m_pathPreviewSelection;int m_pathPreviewTurn;bool m_pathPreviewInteractive;
 int m_state,m_transformType;
 CvViewport():m_pMap(&world),m_iXOffset(64),m_iYOffset(34),m_iXSize(40),m_iYSize(26),
  m_rollingX(40),m_rollingY(26),rollingX(true),rollingY(true),m_pathPreviewPending(false),
  m_rollingXInProgress(false),m_inhibitSelection(false),m_state(VIEWPORT_ACTION_STATE_NONE),
  m_transformType(VIEWPORT_TRANSFORM_TYPE_WINDOW),m_pathPreviewTurn(-1),m_pathPreviewInteractive(false)
  {m_rollingX.shift(4);m_rollingY.shift(4);}
 bool usesRollingX()const{return rollingX;}bool usesRollingY()const{return rollingY;}
 bool isWrapX()const{return rollingX || m_iXSize==world.w&&world.wx;}
 bool isWrapY()const{return rollingY || m_iYSize==world.h&&world.wy;}
 int getGridWidth()const{return m_iXSize;}int getGridHeight()const{return m_iYSize;}
 CONVERSION
 CvPlot* plot(int x,int y){return world.plot(getMapXFromViewportX(x),getMapYFromViewportY(y));}
 void setupInterfacePathFinder();void invalidatePathPreview();void refreshPathPreview();
} view;
typedef CvViewport CvMapExternal;
struct FAStar {int w,h,resets,initializations;bool wx,wy;
 FAStar():w(0),h(0),resets(0),initializations(0),wx(false),wy(false){} } native;
struct FAStarNode {int m_iX,m_iY;};
struct Path {const CvPlot *a,*b;bool containsNode(const CvPlot* p)const{return p==a||p==b;}};
struct CvSelectionGroup {Path path;const Path& getPath()const{return path;}bool AI_isControlled()const{return false;}};
struct CvGame {int active,autoplay,turn;CvGame():active(0),autoplay(0),turn(1){}
 int getActivePlayer()const{return active;}int getAIAutoPlay(int)const{return autoplay;}
 int getGameTurn(){return turn;}};
struct Player {bool human,active,ended;Player():human(true),active(true),ended(false){}
 bool isHumanPlayer()const{return human;}bool isTurnActive()const{return active;}bool isEndTurn()const{return ended;}} player;
#define GET_PLAYER(x) ::player
struct Globals {CvGame game;CvGame& getGame(){return game;}
 CvMapExternal& getMapExternal(){return view;}FAStar& getInterfacePathFinder(int=0){return native;}} GC;
namespace NavigableRivers {struct PathScope {};bool rules=false,open=true;int calls=0;
 bool pathNeedsRules(){return rules;}
 bool groupStep(const CvSelectionGroup&,const CvPlot&,const CvPlot&){++calls;return open;}}
struct Star {
 void Initialize(FAStar* f,int w,int h,bool wx,bool wy,...) {f->w=w;f->h=h;f->wx=wx;f->wy=wy;++f->initializations;}
 void ForceReset(FAStar* f){++f->resets;}
} star;
struct CvUnit {IDInfo id;bool dead;CvPlot* position;
 CvUnit(int i):id(0,i),dead(false),position(&world.plots[0]){}
 bool isDead()const{return dead;}int getOwner()const{return id.owner;}
 CvPlot* plot()const{return position;}IDInfo getIDInfo()const{return id;}} unit1(1),unit2(2);
struct UI {int dirty,cursor,selectionDirty;CvUnit* head;
 UI():dirty(0),cursor(0),selectionDirty(0),head(&unit1){}void setDirty(int,bool){++dirty;}
 CvUnit* getHeadSelectedUnit(){return head;}void makeSelectionListDirty(){++selectionDirty;}
 bool updateCursorType(){assert(!view.m_pathPreviewPending);++cursor;return true;}} ui;
struct DLL {bool autorun,wb;DLL():autorun(false),wb(false){}bool GetAutorun(){return autorun;}
 bool GetWorldBuilderMode(){return wb;}
 Star* getFAStarIFace(){return &star;}UI* getInterfaceIFace(){return &ui;}} dll,*gDLL=&dll;
int pathDestValid(){return 1;}int pathCost(){return 1;}int pathAdd(){return 1;}
CALLBACK
HEURISTIC
METHODS

bool search(int ax,int ay,int bx,int by,bool legacy=false) {
 CvSelectionGroup group;group.path.a=view.plot(ax,ay);group.path.b=view.plot(bx,by);
 assert(group.path.a&&group.path.b);
 std::queue<std::pair<int,int> > pending;std::set<std::pair<int,int> > visited;
 pending.push(std::make_pair(ax,ay));visited.insert(std::make_pair(ax,ay));
 FAStar other;FAStar* f=legacy?&other:&native;
 while(!pending.empty()) {
  std::pair<int,int> p=pending.front();pending.pop();
  if(p.first==bx&&p.second==by)return true;
  FAStarNode from={p.first,p.second};
  for(int dy=-1;dy<=1;++dy)for(int dx=-1;dx<=1;++dx) {
   if(!dx&&!dy)continue;
   int x=p.first+dx,y=p.second+dy;
   if(native.wx)x=RollingViewport::wrap(x,native.w);
   if(native.wy)y=RollingViewport::wrap(y,native.h);
   if(x<0||x>=native.w||y<0||y>=native.h)continue;
   std::pair<int,int> key=std::make_pair(x,y);if(visited.count(key))continue;
   FAStarNode to={x,y};if(!pathValid(&from,&to,0,&group,f))continue;
   visited.insert(key);pending.push(key);
  }
 }
 return false;
}
int main() {
 view.setupInterfacePathFinder();assert(native.w==40&&native.h==26&&native.wx&&native.wy);
 // The scoped offscreen suffix permits only forward edges from the real
 // world route, even when other nearby nodes appear in that same route.
 {
  CvSelectionGroup group;
  OffscreenInterfacePath::Route route;
  route.push_back(OffscreenInterfacePath::Node(view.plot(39,12),4,60));
  route.push_back(OffscreenInterfacePath::Node(view.plot(0,12),4,0));
  route.push_back(OffscreenInterfacePath::Node(view.plot(1,12),5,120));
  OffscreenInterfacePath::Context context(&native,&group,route);
  OffscreenInterfacePath::Scope scope(context);
  FAStarNode a={39,12},b={0,12},c={1,12};
  assert(pathValid(&a,&b,0,&group,&native));
  assert(pathValid(&b,&c,0,&group,&native));
  assert(!pathValid(&b,&a,0,&group,&native));
  assert(!pathValid(&a,&c,0,&group,&native));
 }
 assert(!OffscreenInterfacePath::current());
 BASELINE
 assert(search(38,12,39,12));
 assert(search(39,12,0,12));assert(search(0,12,39,12));
 assert(search(12,25,12,0));assert(search(12,0,12,25));
 assert(search(39,25,0,0));assert(search(0,0,39,25));
 assert(search(12,25,13,0));
 assert(interfacePathHeuristic(39,25,0,0)==1000);
 assert(interfacePathHeuristic(39,12,0,12)==1000);
 assert(interfacePathHeuristic(12,25,12,0)==1000);
 // Opposite resident edges also have adjacent slot numbers. They are NOT
 // world neighbours, even if both happen to belong to a canonical path.
 CvSelectionGroup g;g.path.a=view.plot(3,12);g.path.b=view.plot(4,12);
 FAStarNode a={3,12},b={4,12};assert(!pathValid(&a,&b,0,&g,&native));
 assert(!search(3,12,4,12));assert(!search(12,3,12,4));
 assert(!search(3,3,4,4));
 // The non-interface legacy adapter keeps its original edge policy.
 assert(search(3,12,4,12,true));
 // NULL/out-of-window nodes must be rejected before river rules dereference.
 view.rollingX=view.rollingY=false;view.m_iXOffset=60;view.m_iYOffset=30;
 g.path.a=view.plot(0,0);g.path.b=view.plot(1,0);a.m_iX=-1;a.m_iY=0;b.m_iX=0;b.m_iY=0;
 NavigableRivers::rules=true;int calls=NavigableRivers::calls;
 assert(!pathValid(&a,&b,0,&g,&native));assert(calls==NavigableRivers::calls);
 // Nonrolling viewport retains clipped edges; small/full maps keep real wrap.
 NavigableRivers::rules=false;view.setupInterfacePathFinder();assert(!native.wx&&!native.wy);
 assert(search(0,0,1,1));assert(interfacePathHeuristic(0,0,39,0)==39000);
 view.m_iXSize=world.w;view.m_iYSize=world.h;view.m_iXOffset=view.m_iYOffset=0;
 view.setupInterfacePathFinder();assert(native.w==136&&native.h==82&&native.wx&&!native.wy);
 assert(search(135,42,0,42));assert(!search(72,81,72,0));
 world.wy=true;view.setupInterfacePathFinder();assert(native.wy);assert(search(72,81,72,0));world.wy=false;
 // Reconfigure back to a shifted rolling viewport. Closed river edges stay closed.
 view.m_iXSize=40;view.m_iYSize=26;view.m_iXOffset=64;view.m_iYOffset=34;
 view.rollingX=view.rollingY=true;view.setupInterfacePathFinder();
 if (HAS_RIVER_RULES) {
  NavigableRivers::rules=true;NavigableRivers::open=false;assert(!search(39,12,0,12));
 NavigableRivers::open=true;assert(search(39,12,0,12));NavigableRivers::rules=false;
 }
 // Invalidation is immediate; cursor reentry is delayed and coalesced.
 view.m_pathPreviewPending=false;int resets=native.resets,cursors=ui.cursor;
 view.m_rollingXInProgress=true;view.invalidatePathPreview();view.invalidatePathPreview();
 assert(native.resets==resets+2);view.refreshPathPreview();assert(ui.cursor==cursors);
 view.m_rollingXInProgress=false;view.m_state=BUSY;view.refreshPathPreview();assert(ui.cursor==cursors);
 view.m_state=VIEWPORT_ACTION_STATE_NONE;view.m_inhibitSelection=true;
 view.refreshPathPreview();assert(ui.cursor==cursors);view.m_inhibitSelection=false;
 view.m_transformType=SCALE;view.refreshPathPreview();assert(ui.cursor==cursors);
 view.m_transformType=VIEWPORT_TRANSFORM_TYPE_WINDOW;view.refreshPathPreview();assert(ui.cursor==cursors+1);
 int dirty=ui.dirty;view.refreshPathPreview();assert(ui.cursor==cursors+1&&ui.dirty==dirty);
 // No UI work for AI control, inactive human turns, autoplay or autorun.
 // None of these paths consumes the queued refresh or resets another tree.
 view.m_pathPreviewPending=true;resets=native.resets;
 GC.game.active=NO_PLAYER;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);GC.game.active=0;
 player.human=false;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);player.human=true;
 player.active=false;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);player.active=true;
 player.ended=true;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);player.ended=false;
 GC.game.autoplay=1;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);GC.game.autoplay=0;
 dll.autorun=true;view.refreshPathPreview();assert(ui.cursor==cursors+1&&view.m_pathPreviewPending);dll.autorun=false;
 assert(ui.dirty==dirty&&native.resets==resets);
 view.refreshPathPreview();assert(ui.cursor==cursors+2&&!view.m_pathPreviewPending);
 // Replacing a slot with a different canonical plot invalidates that same slot.
 const CvPlot* old=view.plot(4,12);view.m_iXOffset+=4;view.m_rollingX.shift(4);
 assert(view.plot(4,12)!=old);view.invalidatePathPreview();assert(view.m_pathPreviewPending);
 view.refreshPathPreview();assert(ui.cursor==cursors+3);
 // Automatic selection happens after the viewport's update in CvGame::update.
 // No mouse movement or remap may be needed to reach the new unit.
 cursors=ui.cursor;resets=native.resets;dirty=ui.selectionDirty;
 ui.head=&unit2;view.refreshPathPreview();
 if(ui.cursor!=cursors+1 || native.resets!=resets+1 || ui.selectionDirty!=dirty+1) {
  puts("FAIL automatic unit selection retained the old preview");return 2;
 }
 cursors=ui.cursor;resets=native.resets;
 view.refreshPathPreview();assert(ui.cursor==cursors&&native.resets==resets);
 ++GC.game.turn;view.refreshPathPreview();assert(ui.cursor==++cursors);
 // Same unit when human control returns; no queued remap is required.
 player.active=false;view.refreshPathPreview();assert(ui.cursor==cursors);
 player.active=true;view.refreshPathPreview();assert(ui.cursor==++cursors);
 // A request must survive the transient empty list and invalid heads.
 view.invalidatePathPreview();resets=native.resets;ui.head=NULL;view.refreshPathPreview();
 assert(view.m_pathPreviewPending&&ui.cursor==cursors);
 ui.head=&unit2;unit2.dead=true;view.refreshPathPreview();unit2.dead=false;
 unit2.id.owner=1;view.refreshPathPreview();unit2.id.owner=0;
 unit2.position=NULL;view.refreshPathPreview();unit2.position=&world.plots[0];
 dll.wb=true;view.refreshPathPreview();dll.wb=false;
 assert(view.m_pathPreviewPending&&ui.cursor==cursors&&native.resets==resets);
 view.refreshPathPreview();assert(!view.m_pathPreviewPending&&ui.cursor==++cursors);
 // Scrolling away from the selected source must retain the old remap refresh,
 // without updating selection or pulling the camera back to that source.
 CvUnit* source=ui.head;CvPlot* origin=source->position;
 source->position->resident=false;dirty=ui.selectionDirty;
 view.invalidatePathPreview();resets=native.resets;
 view.refreshPathPreview();
 if(view.m_pathPreviewPending||ui.cursor!=cursors+1) {
  puts("FAIL offscreen source suppressed the remap cursor refresh");return 3;
 }
 ++cursors;
 assert(native.resets==resets&&ui.selectionDirty==dirty&&ui.head==source&&source->position==origin);
 for(int i=0;i<100;++i)view.refreshPathPreview();
 assert(ui.cursor==cursors&&native.resets==resets&&ui.selectionDirty==dirty);
 // A full distant jump reinitializes native topology and temporarily clears
 // selection; restore the same offscreen source before refreshing the cursor.
 view.setupInterfacePathFinder();ui.head=NULL;view.refreshPathPreview();
 assert(view.m_pathPreviewPending&&ui.cursor==cursors);
 ui.head=source;view.refreshPathPreview();
 assert(!view.m_pathPreviewPending&&ui.cursor==++cursors&&ui.selectionDirty==dirty);
 assert(ui.head==source&&source->position==origin&&native.resets==resets);
 source->position->resident=true;view.refreshPathPreview();assert(ui.cursor==++cursors);
 resets=native.resets;dirty=ui.selectionDirty;
 for(int i=0;i<100;++i)view.refreshPathPreview();
 assert(ui.cursor==cursors&&native.resets==resets&&ui.selectionDirty==dirty);
 puts("PASS automatic selection, new turn, human handoff, deferred invalid selection, offscreen source during scroll/full jump, WB gating, idle frames");
 puts("PASS production mapping/callback/heuristic/setup: X/Y/diagonal seams, false resident seams, bounds, rivers, clipped/full maps, real world wrap, deferred/coalesced refresh and slot reuse");
}
'''
fixture = fixture.replace('CONVERSION', conversion).replace('CALLBACK', body)
fixture = fixture.replace('HEURISTIC', heuristic).replace('METHODS', methods)
# performanceFinal does not include RouteRev's optional river-edge adapter.
fixture = fixture.replace('HAS_RIVER_RULES', 'true' if 'NavigableRivers::pathNeedsRules()' in body else 'false')
# This negative control reconstructs the pre-fix initializer's world topology.
baseline = 'native.w=136;native.h=82;native.wx=true;native.wy=false;' if os.environ.get('C2C_VIEWPORT_PATH_WORLD_GRID') else ''
fixture = fixture.replace('BASELINE', baseline)
compile_and_run(fixture, 'viewport_path_preview')
if 'NavigableRivers::pathNeedsRules()' not in body:
    print('INFO river-specific checks skipped: this branch has no optional river-edge adapter')

map_source = (ROOT/'Sources/CvMap.cpp').read_text(encoding='latin1')
assert 'getCurrentViewport()->setupInterfacePathFinder();' in function(map_source, 'void CvMap::setup(')
roll = function(viewport, 'bool CvViewport::rollAxis(')
assert roll.index('ring.shift(delta);') < roll.index('invalidatePathPreview();') < roll.index('// Rebuild the changed columns')
assert 'setupInterfacePathFinder();' in function(viewport, 'void CvViewport::afterSwitch(')
assert 'refreshPathPreview();' in function(viewport, 'void CvViewport::processActionState(')
print('PASS initialization, full-switch, rolling-remap and settled-update integration sites')
