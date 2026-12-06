"""Exercise the actual map cache methods against an independent full-map oracle."""
from pathlib import Path
import argparse,os,subprocess
ROOT=Path(__file__).resolve().parents[1]
def function(text,signature):
 a=text.index(signature);b=text.index('{',a)+1;depth=1
 while depth:
  depth+=(text[b]=='{')-(text[b]=='}');b+=1
 return text[a:b]
def fixture(source):
 read=lambda name:(source/name).read_text('latin1')
 m=read('CvMap.cpp');plot=read('CvPlot.cpp');init=read('CvInitCore.cpp')
 owner=function(plot,'void CvPlot::setOwner(')
 assert owner.index('m_eOwner = eNewValue;')<owner.index('updateOwnedPlotIndex(*this, eOldOwner)')<owner.index('setWorkingCityOverride(NULL)')
 water=function(plot,'void CvPlot::setPlotType(')
 waterHook='invalidateAdjacentLandPlots(adjacencyOldTeam)' if 'invalidateAdjacentLandPlots(adjacencyOldTeam)' in water else 'invalidateAdjacentLandPlotsForTeams(adjacencyOldTeam, getTeam())'
 assert water.index('m_ePlotType = eNewValue;')<water.index(waterHook)<water.index('updateSeeFromSight(true, true)')
 team=function(init,'void CvInitCore::setTeam(')
 assert team.index('m_aeTeam[eID] = eTeam;')<team.index('updateTeamType()')<team.index('invalidateAdjacentLandPlotsForTeams(oldTeam, eTeam)')
 assert 'forgetAdjacencyMap(this)' in function(m,'void CvMap::uninit()')
 assert 'forgetAdjacencyMap(this)' in function(m,'void CvMap::rebuildOwnedPlotIndex()')
 methods=read('TeamAdjacencyCache.inl')+'\n'+'\n'.join(function(m,s) for s in ['void CvMap::rebuildOwnedPlotIndex()','const std::vector<int>& CvMap::getOwnedPlotIndices(','void CvMap::updateOwnedPlotIndex('])
 wrapper=function(read('CvTeamAI.cpp'),'int CvTeamAI::AI_calculateAdjacentLandPlots(')+'\n'+function(read('CvTeamAI.cpp'),'bool CvTeamAI::AI_hasAdjacentLandPlots(')
 return r'''

#include <cassert>
#include <cstdio>
#include <vector>
#include <map>
#include <algorithm>
typedef int TeamTypes; typedef int PlayerTypes; typedef int BonusTypes; typedef int MapTypes;
typedef unsigned __int64 uint64_t;
enum {MAX_TEAMS=6,MAX_PLAYERS=8,NO_PLAYER=-1,NO_TEAM=-1,NO_BONUS=-1,NUM_MAPS=3,MAPS=NUM_MAPS};
#define PROFILE_FUNC() ((void)0)
#define FASSERT_BOUNDS(lo,hi,x) assert((x)>=(lo)&&(x)<(hi))
#define FAssertMsg(a,b) assert(a)
#define SAFE_DELETE(p) do {delete (p);(p)=NULL;} while(0)
#include "OwnedPlotIndex.h"
#include "TeamAdjacencyCache.h"


struct Player { int team; int getTeam()const{return team;} } players[MAX_PLAYERS];
#define GET_PLAYER(p) players[p]
struct CvMap;
struct CvPlot {
 CvMap* map;int index,owner;bool water;
 int getOwner()const{return owner;}
 int getTeam()const{return owner<0?NO_TEAM:GET_PLAYER(owner).getTeam();}
 bool isWater()const{return water;}
 int getX()const;int getY()const;
 typedef std::vector<const CvPlot*> adjacent_range;
 adjacent_range adjacent()const;
 bool isAdjacentTeam(int team,bool landOnly)const;
};
struct CvMap {
 OwnedPlotIndex m_ownedPlotIndex;
 int width,height;bool wrapX,wrapY;mutable long reads;
 std::vector<CvPlot> plots;
 CvMap():width(0),height(0),wrapX(false),wrapY(false),reads(0){}
 int getType()const{return 0;} // Same map type deliberately; identities differ.
 bool plotsInitialized()const{return !plots.empty();}
 bool isPlot(int x,int y)const{return x>=0&&y>=0&&x<width&&y<height;}
 int numPlots()const{return (int)plots.size();}
 int plotNum(int x,int y)const{return y*width+x;}
 const CvPlot* plotByIndex(int i)const{++reads;return &plots[i];}
 const CvPlot* plot(int x,int y)const{
  if(wrapX){x%=width;if(x<0)x+=width;}if(wrapY){y%=height;if(y<0)y+=height;}
  return x<0||y<0||x>=width||y>=height?NULL:plotByIndex(plotNum(x,y));
 }
 void rebuildOwnedPlotIndex();
 const std::vector<int>& getOwnedPlotIndices(int)const;
 void updateOwnedPlotIndex(const CvPlot&,int);
 void invalidatePlayerBorders(const CvPlot&,int){}
 void invalidateAdjacentLandPlots(int);
 static void invalidateAdjacentLandPlotsForTeams(int,int);
 int AI_adjacentLandPlots(int,int)const;
};
int CvPlot::getX()const{return index%map->width;}
int CvPlot::getY()const{return index/map->width;}
CvPlot::adjacent_range CvPlot::adjacent()const{
 adjacent_range result;
 for(int y=-1;y<=1;++y)for(int x=-1;x<=1;++x)if(x||y){const CvPlot*p=map->plot(getX()+x,getY()+y);if(p)result.push_back(p);}
 return result;
}
bool CvPlot::isAdjacentTeam(int team,bool landOnly)const{
 adjacent_range a=adjacent();for(size_t i=0;i<a.size();++i)if(a[i]->getTeam()==team&&(!landOnly||!a[i]->water))return true;return false;
}
int guardableResourceBonus(const CvPlot&){return NO_BONUS;}
void forgetPlayerBorderMap(const CvMap*){}
extern CvMap worlds[MAPS];
struct Globals {int current;Globals():current(0){}CvMap&getMap()const{return worlds[current];}CvMap&getMapByIndex(int i)const{return worlds[i];}} GC;
struct CvTeamAI {int team;int getID()const{return team;}int AI_calculateAdjacentLandPlots(int)const;bool AI_hasAdjacentLandPlots(int)const;};
''' + methods + '\n' + wrapper + r'''

CvMap worlds[MAPS];long comparisons=0;
unsigned seed=71491;
unsigned randomInt(unsigned n){seed=seed*1664525U+1013904223U;return (seed>>8)%n;}
int reference(const CvMap& m,int a,int b){
 int count=0;for(size_t i=0;i<m.plots.size();++i){const CvPlot&p=m.plots[i];if(!p.water&&p.getTeam()==b&&p.isAdjacentTeam(a,true))++count;}return count;
}
void populate(CvMap&m,int w,int h,bool wx,bool wy){
 forgetAdjacencyMap(&m);m.m_ownedPlotIndex.clear();m.width=w;m.height=h;m.wrapX=wx;m.wrapY=wy;m.plots.resize(w*h);
 for(int i=0;i<w*h;++i){CvPlot&p=m.plots[i];p.map=&m;p.index=i;p.owner=(int)randomInt(MAX_PLAYERS+1)-1;p.water=randomInt(4)==0;}
}
void owner(CvMap&m,int i,int value){int old=m.plots[i].owner;m.plots[i].owner=value;m.updateOwnedPlotIndex(m.plots[i],old);}
void water(CvMap&m,int i){CvPlot&p=m.plots[i];int old=p.getTeam();p.water=!p.water;m.invalidateAdjacentLandPlots(old);m.invalidateAdjacentLandPlots(p.getTeam());}
void check(){
 for(int k=0;k<MAPS;++k)for(int a=0;a<MAX_TEAMS;++a)for(int b=0;b<MAX_TEAMS;++b){
  CvMap&m=worlds[k];int expected=reference(m,a,b);assert(m.AI_adjacentLandPlots(a,b)==expected);
  long before=m.reads;assert(m.AI_adjacentLandPlots(a,b)==expected);assert(m.reads==before);++comparisons;
 }
 for(int k=0;k<MAPS;++k){GC.current=k;for(int a=0;a<MAX_TEAMS;++a){CvTeamAI team;team.team=a;assert(team.AI_calculateAdjacentLandPlots(NO_TEAM)==reference(worlds[k],a,NO_TEAM));for(int b=NO_TEAM;b<MAX_TEAMS;++b)if(a!=b)assert(team.AI_hasAdjacentLandPlots(b)==(reference(worlds[k],a,b)>0));}}
}
int main(){
 for(int p=0;p<MAX_PLAYERS;++p)players[p].team=p%MAX_TEAMS;
 // One source tile touches three target tiles: reverse counts must differ.
 CvMap&m=worlds[0];populate(m,6,4,false,false);
 for(size_t i=0;i<m.plots.size();++i){m.plots[i].owner=NO_PLAYER;m.plots[i].water=false;}
 m.plots[7].owner=0;m.plots[2].owner=1;m.plots[8].owner=1;m.plots[14].owner=1;
 assert(m.AI_adjacentLandPlots(0,1)==3);long before=m.reads;
 assert(m.AI_adjacentLandPlots(1,0)==1);assert(m.reads==before);
 assert(m.AI_adjacentLandPlots(4,0)==0);assert(m.AI_adjacentLandPlots(0,4)==0);assert(m.reads==before);
 populate(worlds[1],13,9,true,false);populate(worlds[2],1,2,true,true);check();
 // Hundreds of turn boundaries alone perform no reads or invalidations.
 for(int turn=0;turn<200;++turn)for(int k=0;k<MAPS;++k)for(int a=0;a<MAX_TEAMS;++a)for(int b=0;b<MAX_TEAMS;++b){before=worlds[k].reads;worlds[k].AI_adjacentLandPlots(a,b);assert(worlds[k].reads==before);}
 // A single tile suffices to invalidate both directed endpoint pairs.
 int untouched=reference(m,3,4);owner(m,8,2);before=m.reads;
 assert(m.AI_adjacentLandPlots(3,4)==untouched);assert(m.reads==before);check();
 water(m,7);check();water(m,7);check();
 // Water ownership cannot change land adjacency and must retain warm entries.
 m.plots[0].water=true;m.invalidateAdjacentLandPlots(m.plots[0].getTeam());check();owner(m,0,3);
 before=m.reads;m.AI_adjacentLandPlots(0,1);assert(m.reads==before);check();
 (*adjacencyResults)[&m].generation=~0U;m.invalidateAdjacentLandPlots(0);check();
 for(int event=0;event<2000;++event){
  int k=randomInt(MAPS);CvMap&w=worlds[k];int i=randomInt(w.numPlots());
  switch(randomInt(5)){
   case 0:case 1:owner(w,i,(int)randomInt(MAX_PLAYERS+1)-1);break;
   case 2:water(w,i);break;
   case 3:{int p=randomInt(MAX_PLAYERS),old=players[p].team,next=randomInt(MAX_TEAMS);players[p].team=next;CvMap::invalidateAdjacentLandPlotsForTeams(old,next);break;}
   case 4:w.rebuildOwnedPlotIndex();break;
  }
  check();
 }
 // Loading/regeneration at the same address must discard old results.
 for(int cycle=0;cycle<5;++cycle){for(int k=0;k<MAPS;++k)populate(worlds[k],5+cycle,3+k,true,k%2!=0);check();}
 TeamAdjacencyCache<3,unsigned char> rollover;
 rollover.store(0,1,17);int value;assert(rollover.lookup(0,1,value)&&value==17);
 for(int i=0;i<255;++i)rollover.invalidate(0);
 assert(!rollover.lookup(0,1,value));rollover.invalidate(-1);rollover.invalidate(3);
 printf("PASS %ld directed comparisons against independent full-map oracle, 2000 mutations, 3 maps\n",comparisons);
 printf("PASS one scan fills both directions/zeros, 200 unchanged turns, single-tile/water/team changes, shared teams, wrap, reload and revision overflow\n");
 printf("PASS actual AI wrapper preserves neutral-land NO_TEAM queries\n");
 for(int k=0;k<MAPS;++k)forgetAdjacencyMap(&worlds[k]);assert(!adjacencyResults);
}
'''
def main():
 p=argparse.ArgumentParser();p.add_argument('--output-directory',type=Path,default=ROOT/'Build/NativeAIRegression/TeamAdjacencyCache');p.add_argument('--dependency-root',type=Path);a=p.parse_args()
 if a.dependency_root is None:
  common=Path(subprocess.check_output(['git','-C',str(ROOT),'rev-parse','--git-common-dir'],text=True).strip())
  if not common.is_absolute():common=ROOT/common
  a.dependency_root=common.resolve().parent/'Build/deps'
 out=a.output_directory.resolve();out.mkdir(parents=True,exist_ok=True);(out/'adjacency.cpp').write_text(fixture(ROOT/'Sources'),encoding='ascii')
 sdk=a.dependency_root/'Microsoft Visual C++ Toolkit 2003';env=dict(os.environ);env['PATH']=str(sdk/'bin')+os.pathsep+env['PATH']
 subprocess.run([str(sdk/'bin/cl.exe'),'/nologo','/O2','/MD','/EHsc','/Zc:forScope','/I'+str(sdk/'include'),'/I'+str(ROOT/'Sources'),'/Feadjacency.exe','adjacency.cpp','/link','/LIBPATH:'+str(sdk/'lib')],cwd=out,env=env,check=True)
 subprocess.run([str(out/'adjacency.exe')],cwd=out,env=env,check=True)
if __name__=='__main__':main()
