from pathlib import Path
import os, subprocess
ROOT=Path(__file__).resolve().parents[1]
def function(text,signature):
 a=text.index(signature);b=text.index('{',a)+1;depth=1
 while depth:depth+=(text[b]=='{')-(text[b]=='}');b+=1
 return text[a:b]
def compile_and_run(source,name):
 common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
 if not common.is_absolute():common=ROOT/common
 sdk=common.resolve().parent/'Build/deps/Microsoft Visual C++ Toolkit 2003'
 out=ROOT/'Build'/name;out.mkdir(parents=True,exist_ok=True)
 (out/(name+'.cpp')).write_text(source,encoding='ascii')
 env=dict(os.environ);env['PATH']=str(sdk/'bin')+os.pathsep+env['PATH']
 subprocess.run([str(sdk/'bin/cl.exe'),'/nologo','/O2','/MT','/EHsc','/Zc:forScope',
  '/I'+str(sdk/'include'),'/I'+str(ROOT/'Sources'),'/Fe'+name+'.exe',name+'.cpp',
  '/link','/LIBPATH:'+str(sdk/'lib')],cwd=out,env=env,check=True)
 subprocess.run([str(out/(name+'.exe'))],cwd=out,env=env,check=True)

source=r'''

#include <cassert>
#include <cstdio>
#include <vector>
#include <map>
#include <algorithm>

typedef int PlayerTypes;typedef int TeamTypes;typedef int BonusTypes;typedef int MapTypes;
typedef int ImprovementTypes;typedef int BuildTypes;
typedef unsigned __int64 uint64_t;
enum { MAX_PLAYERS=8, MAX_TEAMS=6, NO_PLAYER=-1, NO_TEAM=-1, NO_BONUS=-1, NO_FEATURE=-1, NO_IMPROVEMENT=-1, MAPS=3 };
#define PROFILE_FUNC() ((void)0)
#define FASSERT_BOUNDS(lo,hi,x) assert((x)>=(lo)&&(x)<(hi))
#define FAssert(x) assert(x)
#define SAFE_DELETE(p) do{delete(p);(p)=NULL;}while(0)
#include "OwnedPlotIndex.h"

struct PlayerInfo {int id;int getTeam()const{return id%MAX_TEAMS;}};
PlayerInfo playerInfo(int id){PlayerInfo p;p.id=id;return p;}
#define GET_PLAYER(p) playerInfo(p)
struct CvMap;
struct CvArea {int id;};
CvArea areas[2];
struct CvPlot {
 CvMap* map;int index,owner,bonus,improvement,feature,builds,cityMask,areaId;
 bool water,city,reachable;
 int getOwner()const{return owner;}
 int getTeam()const{return owner<0?-1:owner%MAX_TEAMS;}
 bool isWater()const{return water;}
 bool isCity()const{return city;}
 int getX()const;int getY()const;
 int getNonObsoleteBonusType(int)const{return bonus;}
 int getImprovementType()const{return improvement;}
 int getFeatureType()const{return feature;}
 bool isPlayerCityRadius(int p)const{return (cityMask&(1<<p))!=0;}
 const CvArea* area()const{return &areas[areaId];}
 typedef std::vector<const CvPlot*> adjacent_range;
 adjacent_range adjacent()const;
 bool isAdjacentPlayer(int p,bool land)const;
};
struct CvMap {
 OwnedPlotIndex m_ownedPlotIndex;
 int width,height;bool wrapX,wrapY;mutable long reads;
 std::vector<CvPlot> plots;
 CvMap():width(0),height(0),wrapX(false),wrapY(false),reads(0){}
 int getType()const{return 0;}
 bool plotsInitialized()const{return !plots.empty();}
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
 void invalidateAdjacentLandPlots(int){}
 void invalidatePlayerBorders(const CvPlot&,int);
 void rebuildPlayerBorders(int)const;
 int adjacentPlayerLandPlots(int,int)const;
 const std::vector<int>& getUnownedBorderPlotIndices(int,bool)const;
};
int CvPlot::getX()const{return index%map->width;}int CvPlot::getY()const{return index/map->width;}
CvPlot::adjacent_range CvPlot::adjacent()const{
 adjacent_range result;
 for(int y=-1;y<=1;++y)for(int x=-1;x<=1;++x)if(x||y){const CvPlot*p=map->plot(getX()+x,getY()+y);if(p)result.push_back(p);}
 return result;
}
bool CvPlot::isAdjacentPlayer(int p,bool land)const{
 adjacent_range a=adjacent();for(size_t i=0;i<a.size();++i)if(a[i]->owner==p&&(!land||!a[i]->water))return true;return false;
}
void forgetAdjacencyMap(const CvMap*){}
int guardableResourceBonus(const CvPlot&){return NO_BONUS;}
CvMap worlds[MAPS];int currentMap=0;
struct Info {
 int id;
 int getImprovement()const{return id%3;}
 bool isRequiresFeature()const{return id%2==0;}
 bool isImprovementBonusTrade(int b)const{return (id+b)%3==0;}
};
struct Globals {
 CvMap&getMap()const{return worlds[currentMap];}
 int getNumBuildInfos()const{return 5;}
 Info getBuildInfo(int i)const{Info v;v.id=i;return v;}
 Info getImprovementInfo(int i)const{Info v;v.id=i;return v;}
 int getBorderFinder()const{return 1;}
} GC;
// Original code takes the address of the finder.
int finder=0;
std::vector<int> pathCalls;
struct Pathfinder {
 void ForceReset(int*){pathCalls.clear();}
 bool GeneratePath(int*,int,int,int x,int y,bool,int,bool){int i=GC.getMap().plotNum(x,y);pathCalls.push_back(i);return GC.getMap().plots[i].reachable;}
} pathfinder;
struct Dll {Pathfinder*getFAStarIFace(){return &pathfinder;}} dll,*gDLL=&dll;
struct CvPlayer {
 int id;int getID()const{return id;}int getTeam()const{return id%MAX_TEAMS;}
 const std::vector<int>&getOwnedPlotIndices()const{return GC.getMap().getOwnedPlotIndices(id);}
 bool canBuild(const CvPlot*p,int b)const{return (p->builds&(1<<b))!=0;}
 int countUnimprovedBonuses(const CvArea*,const CvPlot*)const;
 int countUnimprovedBonusesReference(const CvArea*,const CvPlot*)const;
};
struct CvPlayerAI {
 int id;int getID()const{return id;}
 int AI_calculateStolenCityRadiusPlots(int)const;
 int stolenReference(int)const;
};
'''
mapText=(ROOT/"Sources/CvMap.cpp").read_text("utf-8-sig")
source+="\n".join(function(mapText,s)for s in ("void CvMap::rebuildOwnedPlotIndex()","const std::vector<int>& CvMap::getOwnedPlotIndices(","void CvMap::updateOwnedPlotIndex("))
source+="\n"+function((ROOT/"Sources/CvPlayer.cpp").read_text("utf-8-sig"),'int CvPlayer::countUnimprovedBonuses(').replace("&GC.getBorderFinder()","&finder")
source+="\n"+r'''
int CvPlayer::countUnimprovedBonusesReference(const CvArea* pArea, const CvPlot* pFromPlot) const
{
	PROFILE_FUNC();

	if (pFromPlot)
	{
		gDLL->getFAStarIFace()->ForceReset(&finder);
	}
	int iCount = 0;

	for (int iI = 0; iI < GC.getMap().numPlots(); iI++)
	{
		const CvPlot* pLoopPlot = GC.getMap().plotByIndex(iI);

		if (pLoopPlot->area() != pArea || pLoopPlot->getOwner() != getID() || pLoopPlot->isCity())
		{
			continue;
		}
		const BonusTypes eNonObsoleteBonus = pLoopPlot->getNonObsoleteBonusType(getTeam());

		if (eNonObsoleteBonus == NO_BONUS)
		{
			// No bonus here, but a feature-only improvement (e.g. harvesting kelp/sea grass)
			// can still be worth sending a worker for - otherwise water tiles that never carry
			// a bonus resource would never register any need for sea workers at all.
			if (pLoopPlot->isWater() && pLoopPlot->getFeatureType() != NO_FEATURE && pLoopPlot->getImprovementType() == NO_IMPROVEMENT
			&& (!pFromPlot || gDLL->getFAStarIFace()->GeneratePath(&finder, pFromPlot->getX(), pFromPlot->getY(), pLoopPlot->getX(), pLoopPlot->getY(), false, getID(), true)))
			{
				for (int iJ = 0; iJ < GC.getNumBuildInfos(); iJ++)
				{
					const BuildTypes eBuild = (BuildTypes) iJ;
					const ImprovementTypes eBuildImprovement = GC.getBuildInfo(eBuild).getImprovement();
					if (eBuildImprovement != NO_IMPROVEMENT
					&& GC.getImprovementInfo(eBuildImprovement).isRequiresFeature()
					&& canBuild(pLoopPlot, eBuild))
					{
						iCount++;
					}
				}
			}
			continue;
		}
		const ImprovementTypes eImprovement = pLoopPlot->getImprovementType();

		if (
			// Already improved correctly?
			eImprovement != NO_IMPROVEMENT
			&&
			GC.getImprovementInfo(eImprovement).isImprovementBonusTrade(eNonObsoleteBonus)
		|| // Unreachable?
			pFromPlot
			&&
			!gDLL->getFAStarIFace()->GeneratePath(&finder, pFromPlot->getX(), pFromPlot->getY(), pLoopPlot->getX(), pLoopPlot->getY(), false, getID(), true))
		{
			continue;
		}
		for (int iJ = 0; iJ < GC.getNumBuildInfos(); iJ++)
		{
			const BuildTypes eBuild = (BuildTypes) iJ;

			if (GC.getBuildInfo(eBuild).getImprovement() != NO_IMPROVEMENT
			&& GC.getImprovementInfo(GC.getBuildInfo(eBuild).getImprovement()).isImprovementBonusTrade(eNonObsoleteBonus)
			&& canBuild(pLoopPlot, eBuild))
			{
				iCount++;
			}
		}
	}
	return iCount;
}'''
source+=r'''

unsigned seed=1771;unsigned randomInt(unsigned n){seed=seed*1664525U+1013904223U;return(seed>>8)%n;}
void populate(CvMap&m,int w,int h){
 m.m_ownedPlotIndex.clear();m.width=w;m.height=h;m.plots.resize(w*h);
 for(int i=0;i<w*h;++i){CvPlot&p=m.plots[i];p.map=&m;p.index=i;p.owner=(int)randomInt(MAX_PLAYERS+1)-1;p.water=randomInt(4)==0;
 p.bonus=(int)randomInt(4)-1;p.improvement=(int)randomInt(4)-1;p.feature=(int)randomInt(3)-1;p.builds=randomInt(32);p.cityMask=randomInt(1<<MAX_PLAYERS);p.areaId=randomInt(2);p.city=randomInt(10)==0;p.reachable=randomInt(2)!=0;}
}
int main(){
 for(int k=0;k<MAPS;++k)populate(worlds[k],7+k,5+k);
 long checks=0;
 for(int event=0;event<1200;++event){currentMap=event%MAPS;CvMap&m=worlds[currentMap];int index=randomInt(m.numPlots());
  CvPlot&p=m.plots[index];int oldOwner=p.owner;p.owner=(int)randomInt(MAX_PLAYERS+1)-1;m.updateOwnedPlotIndex(p,oldOwner);
  p.cityMask=randomInt(1<<MAX_PLAYERS);p.bonus=(int)randomInt(4)-1;p.feature=(int)randomInt(3)-1;p.improvement=(int)randomInt(4)-1;p.builds=randomInt(32);p.reachable=randomInt(2)!=0;p.city=randomInt(6)==0;p.water=randomInt(3)==0;
  if(event%31==0)m.rebuildOwnedPlotIndex();
  for(int a=0;a<MAX_PLAYERS;++a){CvPlayer player;player.id=a;for(int area=0;area<2;++area)for(int from=0;from<2;++from){const CvPlot*start=from?&m.plots[0]:NULL;pathCalls.clear();int expected=player.countUnimprovedBonusesReference(&areas[area],start);std::vector<int>calls=pathCalls;pathCalls.clear();assert(player.countUnimprovedBonuses(&areas[area],start)==expected);assert(calls==pathCalls);++checks;}}
 }
 printf("PASS %ld consumer comparisons; ownership, resources, features, improvements, city radius, area, path-call order and three maps.\n",checks);
}
'''
compile_and_run(source,"UnimprovedBonusesOwnedPlotsTest")
