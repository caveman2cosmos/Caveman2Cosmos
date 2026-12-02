"""Execute the real mask/unmask loop against native rendering observers."""
from NativeFixtureTest import ROOT, function, compile_and_run

viewport = (ROOT/'Sources/CvViewport.cpp').read_text()
plot = (ROOT/'Sources/CvPlot.cpp').read_text()
city = (ROOT/'Sources/CvCity.cpp').read_text()
code = r'''
#include <cassert>
#include <vector>
#include <algorithm>
#include <cstdio>
#include "RollingViewport.h"
#include "RollingWorldEdge.h"
#define foreach_(decl,items) for(decl : items)
enum { VIEWPORT_MODE_INITIALIZED, NO_TEAM=-1, NO_PLAYER=-1,
 CultureBorders_DIRTY_BIT=1, GlobeLayer_DIRTY_BIT, CityInfo_DIRTY_BIT,
 ColoredPlots_DIRTY_BIT, HighlightPlot_DIRTY_BIT };
typedef int TeamTypes; typedef int PlayerTypes;
namespace ECvPlotGraphics { enum type {ALL=63}; }
const unsigned char ROLLING_TERRAIN=64, ROLLING_BLACK_ART=128;
struct CvViewport;
struct CvPlot;
struct CvCity {
 CvPlot* p; bool visible=true;
 void setupGraphical(){visible=true;} void updateVisibility(){}
 CvPlot* plot()const{return p;}
 bool isRevealed(TeamTypes,bool)const{return true;}
 bool isRevealedExternal(TeamTypes,bool)const;
};
struct CvUnit { void setupGraphical(){} };
struct CvPlot {
 int id=0,fog=1,terrain=1; bool revealed=true,active=true,models=true;
 CvCity* city=NULL;std::vector<CvUnit*> list;
 void destroyGraphics(bool){models=false;}
 void setRequireGraphicsVisible(int,bool,bool){}
 CvCity* getPlotCity(){return city;}
 int getFOWIndex(){return id;}
 bool isRevealed(TeamTypes,bool)const{return revealed;}
 bool isActiveVisible(bool)const{return active;}
 PlayerTypes getOwner()const{return 3;}
 PlayerTypes getRevealedOwner(TeamTypes,bool)const{return 3;}
 PlayerTypes getOwnerExternal()const;
 PlayerTypes getRevealedOwnerExternal(TeamTypes,bool)const;
 bool isRevealedExternal(TeamTypes,bool)const;
 std::vector<CvUnit*>& units(){return list;}
 void setupGraphical(){models=true;}
};
struct World {int w=80,h=80;bool wx=false,wy=false;
 bool isWrapX(){return wx;}bool isWrapY(){return wy;}
 int getGridWidth(){return w;}int getGridHeight(){return h;}
};
struct CvViewport {
 World* m_pMap;int m_iXOffset=10,m_iYOffset=0,m_iXSize=40,m_iYSize=26;
 int m_mode=VIEWPORT_MODE_INITIALIZED,m_rollingTerrainPending=0;
 bool m_edgeCameraActive=false;
 RollingViewport m_rollingX{40},m_rollingY{26};
 std::vector<unsigned char> m_rollingWorldVoid,m_rollingPlotWork,m_rollingUnrevealedTerrain;
 std::vector<CvPlot> cells;
 CvViewport(World& w):m_pMap(&w),m_rollingWorldVoid(1040),m_rollingPlotWork(1040),
  m_rollingUnrevealedTerrain(1040),cells(1040){for(int i=0;i<1040;++i)cells[i].id=i;}
 bool usesRollingX(){return true;}bool usesRollingViewport(){return true;}bool usesRollingY(){return true;}
 int plotNum(int x,int y){return x+y*40;}
 CvPlot* plot(int x,int y){return &cells[plotNum(x,y)];}
 float plotXToPointX(int x){return float(x);}float plotYToPointY(int y){return float(y);}
 bool isRollingWorldVoid(const CvPlot& p){return m_rollingWorldVoid[p.id]!=0;}
 void updateRollingWorldEdges();
};
CvViewport* current;
struct Global {
 bool enabled=true;bool viewportsEnabled(){return enabled;}
 CvViewport* getCurrentViewport(){return current;}
 Global& getGame(){return *this;}TeamTypes getActiveTeam(){return 0;}
} GC;
struct CvDLLEngineIFaceBase {
 int borders=0,rebuilt=0;bool isGlobeviewUp(){return false;}bool isCameraLocked(){return false;}
 void GetLandscapeGameDimensions(float& w,float& h){w=7200;h=4680;}
 void BlackenVisibility(int i){current->cells[i].fog=0;}
 void LightenVisibility(int i){current->cells[i].fog=2;}
 void DarkenVisibility(int i){current->cells[i].fog=1;}
 void RebuildPlot(int x,int y,bool,bool){int i=current->plotNum(x,y);++rebuilt;
  current->cells[i].terrain=current->m_rollingWorldVoid[i]||current->m_rollingUnrevealedTerrain[i]
   ||(current->m_rollingPlotWork[i]&ROLLING_TERRAIN)?0:1;}
 void RebuildRiverPlotTile(int,int,bool,bool){}void RebuildTileArt(int,int){}
 void SetDirty(int,bool){++borders;}
} engine;
struct CvDLLInterfaceIFaceBase {
 int dirties=0;bool bare=false;bool isBareMapMode(){return bare;}bool isCityScreenUp(){return false;}
 void setDirty(int,bool){++dirties;}
} ui;
struct DLL { CvDLLEngineIFaceBase* getEngineIFace(){return &engine;}
 CvDLLInterfaceIFaceBase* getInterfaceIFace(){return &ui;}
} dll,*gDLL=&dll;
long cameraCode;
namespace Cy {struct Args {template<class T> Args& operator<<(T){return *this;}};
 template<class T> T call(const char*,const char*,Args,bool* ok){*ok=true;return T(cameraCode);}}
void hideRollingModels(CvPlot& p){p.models=false;if(p.city)p.city->visible=false;}
'''
for text, signature in (
    (viewport, 'void CvViewport::updateRollingWorldEdges()'),
    (plot, 'PlayerTypes CvPlot::getOwnerExternal()'),
    (plot, 'PlayerTypes CvPlot::getRevealedOwnerExternal('),
    (plot, 'bool CvPlot::isRevealedExternal('),
    (city, 'bool CvCity::isRevealedExternal(')):
    code += '\n' + function(text, signature)
code += r'''
int main(){
 World world;CvViewport view(world);current=&view;
 CvCity city;CvPlot& p=*view.plot(4,20);p.city=&city;city.p=&p;
 // At the south edge the far rows wrap below the world. Markers and borders
 // disappear through EXE exports, while gameplay queries remain unchanged.
 cameraCode=0;view.updateRollingWorldEdges();
 assert(view.isRollingWorldVoid(p)&&p.terrain==0&&p.fog==0&&!p.models&&!city.visible);
 assert(p.getOwnerExternal()==NO_PLAYER&&p.getRevealedOwnerExternal(0,true)==NO_PLAYER);
 assert(!p.isRevealedExternal(0,true)&&!city.isRevealedExternal(0,true));
 assert(p.getOwner()==3&&p.isRevealed(0,false)&&city.isRevealed(0,false));
 int before=engine.rebuilt;view.updateRollingWorldEdges();assert(engine.rebuilt==before);
 // Reverse toward real terrain: even stale deferred art must be gone before
 // rebuilding, then the native black FOW must be explicitly undone.
 view.m_rollingUnrevealedTerrain[p.id]=true;
 view.m_rollingPlotWork[p.id]=ROLLING_TERRAIN|ROLLING_BLACK_ART;
 view.m_rollingTerrainPending=1;
 cameraCode=12*256;view.updateRollingWorldEdges();
 assert(!view.isRollingWorldVoid(p)&&p.terrain==1&&p.fog==2&&p.models&&city.visible);
 assert(!view.m_rollingTerrainPending&&!view.m_rollingPlotWork[p.id]);
 assert(p.getOwnerExternal()==3&&p.isRevealedExternal(0,false)&&city.isRevealedExternal(0,false));
 // Explored but unseen plots restore dim FOW, unexplored plots stay black.
 cameraCode=0;view.updateRollingWorldEdges();p.active=false;
 cameraCode=12*256;view.updateRollingWorldEdges();assert(p.fog==1);
 cameraCode=0;view.updateRollingWorldEdges();p.revealed=false;
 cameraCode=12*256;view.updateRollingWorldEdges();assert(p.fog==0);
 // Both ends of each axis, with non-zero ring origins and repeated reversals.
 for(int axis=0;axis<2;++axis)for(int high=0;high<2;++high){
  view.m_iXOffset=axis?10:(high?40:0);view.m_iYOffset=axis?(high?54:0):10;
  view.m_rollingX.shift(6);view.m_rollingY.shift(8);
  for(int repeat=0;repeat<3;++repeat){
   int edge=high?(axis?25:39):0;
   cameraCode=axis?edge*256:edge;view.updateRollingWorldEdges();
   cameraCode=axis?13*256:20;view.updateRollingWorldEdges();
   for(int i=0;i<1040;++i)assert(!view.m_rollingWorldVoid[i]&&view.cells[i].terrain==1);
  }
 }
 assert(engine.borders>0&&ui.dirties>0);
 puts("PASS actual world-edge rendering: four edges, ring shifts, repeated reversal, terrain-before-FOW restoration, explored/unexplored fog, EXE-only city/plot visibility and ownership");
}
'''
compile_and_run(code, 'RollingWorldEdgeGraphics')
