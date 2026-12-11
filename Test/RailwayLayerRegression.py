"""Exercise production railway storage, setters, migration and save fragments.

Run from a Visual Studio developer prompt, with --compiler cl or clang-cl.
The fixture uses controlled engine callbacks; it is not an in-game save replay.
"""
import argparse
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def function(source, signature):
    start = source.index(signature)
    end = source.index('{', start)
    depth = 1
    end += 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[start:end]


def fixture():
    plot = (ROOT/'Sources/CvPlot.cpp').read_text(encoding='utf-8-sig')
    world = (ROOT/'Sources/CvMap.cpp').read_text(encoding='utf-8-sig')
    start = plot.index('short roadUnderRail = -2;')
    end = plot.index('// A removed railway XML entry must not lose its road.', start)
    read = plot[start:end]
    start = plot.index('const short primaryRoute = static_cast<short>(getRouteType());')
    end = plot.index('\n\t}', start) + len('\n\t}')
    write = plot[start:end]
    source = r'''
#include "RailwayLayer.h"
#include <cassert>
#include <cstdio>
#include <string>
#include <map>
#include <vector>
#define PROFILE_EXTRA_FUNC()
#define FAssert(x) assert(x)
#define FAssertMsg(x,m) assert(x)
#define FErrorMsg(m) ++errors
#define foreach_(decl,range) for(decl : (range))
typedef int RouteTypes; typedef int BuildTypes; typedef int TeamTypes; typedef int MapTypes;
enum {NO_ROUTE=-1, NO_TEAM=-1, NO_TECH=-1, NUM_MAPS=2, MAX_TEAMS=2, DOMAIN_LAND=0, DOMAIN_SEA=1};
int errors=0, publications=0, events=0, lastEvent=-1;
struct CvPlot; struct CvMap;
struct Route {bool rail,sea;int value,move,flat; Route():rail(false),sea(false),value(0),move(100),flat(50){}
 bool isRailInfrastructure()const{return rail;}bool isSeaTunnel()const{return sea;}
 int getValue()const{return value;}unsigned getZobristValue()const{return 101u+value*31u;}
 int getMovementCost()const{return move;}int getFlatMovementCost()const{return flat;}};
struct CvRouteInfo:Route{};
struct CvBuildInfo {int route,tech,obsolete,time;bool disabled;
 int getRoute()const{return route;}int getTechPrereq()const{return tech;}
 int getObsoleteTech()const{return obsolete;}int getTime()const{return time;}
 bool isDisabled()const{return disabled;}};
struct Team {bool tech[12];Team(){std::fill_n(tech,12,false);}
 bool isHasTech(int t)const{return tech[t];}bool isAlive()const{return false;}
 bool isFriendlyTerritory(int t)const{return t==0;}bool isOpenBorders(int)const{return false;}
 int getRouteChange(int)const{return 0;}} teams[2];
typedef Team CvTeam;
#define GET_TEAM(t) teams[t]
struct Player {void startDeferredPlotGroupBonusCalculation(){}void endDeferredPlotGroupBonusCalculation(){}} player;
#define GET_PLAYER(p) player
struct CvUnit {bool enemyRoute;CvUnit():enemyRoute(false){}int getTeam()const{return 0;}
 int baseMoves()const{return 2;}bool isEnemyRoute()const{return enemyRoute;}
 int getDomainType()const{return DOMAIN_LAND;}bool isCargo()const{return false;}
 bool canMoveAllTerrain()const{return false;}void kill(bool){assert(false);}};
struct CvEventReporter {static CvEventReporter& getInstance(){static CvEventReporter r;return r;}
 void routeBuilt(int r,int,int){++events;lastEvent=r;}};
struct Wire {std::map<std::string,int> values;bool tagged;
 Wire():tagged(true){}bool isUsingTaggedFormat()const{return tagged;}
 void read(const char* n,short* p){if(values.count(n))*p=static_cast<short>(values[n]);}
 void write(const char* n,short v){values[n]=v;}};
#define WRAPPER_READ_CLASS_ENUM_DECORATED_ALLOW_MISSING(w,c,t,p,n) (w).read(n,p)
#define WRAPPER_WRITE_CLASS_ENUM_DECORATED(w,c,t,v,n) (w).write(n,static_cast<short>(v))
struct CvPlot {
 short m_eRouteType;unsigned m_movementCharacteristicsHash;int x,y,team;bool water;
 CvPlot():m_eRouteType(-1),m_movementCharacteristicsHash(0),x(0),y(0),team(0),water(false){}
 int getX()const{return x;}int getY()const{return y;}int getTeam()const{return team;}
 int getOwner()const{return team;}bool isOwned()const{return true;}
 RouteTypes getRoadRouteType()const{return static_cast<RouteTypes>(m_eRouteType);}
 RouteTypes getRailRouteType()const;RouteTypes getRouteType()const;
 void setRouteLayers(RouteTypes,RouteTypes,bool);void setRouteType(RouteTypes,bool);
 void migrateLegacyRailway();bool isSeaTunnel()const;
 bool isWater()const{return water;}void clearWaterRoutes();
 bool isRoute()const{return getRouteType()!=NO_ROUTE;}bool isValidRoute(const CvUnit*)const;
 RouteTypes getRouteTypeForBuild(RouteTypes)const;int routeMovementCost(const CvUnit*,const CvPlot*)const;
 void updatePlotGroupBonus(bool){++publications;}void updatePlotGroup(){}
 void setRevealedRouteType(int,int){}void updateYield(){}void updateRouteSymbol(bool,bool){}
 bool isVisible(int,bool)const{return false;}std::vector<CvUnit*> units()const{return {};}
 void readLayer(Wire& wrapper);
 void writeLayer(Wire& wrapper)const;
};
struct CvMap {
 RailwayLayer m_railways;bool m_legacyRailways;CvPlot* m_pMapPlots;int width,height,id;
 static int m_railwayMaps;
 CvMap(int i):m_legacyRailways(false),m_pMapPlots(new CvPlot[4]),width(2),height(2),id(i){
  for(int n=0;n<4;++n){m_pMapPlots[n].x=n%2;m_pMapPlots[n].y=n/2;}}
 ~CvMap(){if(!m_railways.empty())--m_railwayMaps;delete[] m_pMapPlots;}
 int getType()const{return id;}int numPlots()const{return width*height;}
 bool isPlot(int x,int y)const{return x>=0&&y>=0&&x<width&&y<height;}
 int plotNum(int x,int y)const{return y*width+x;}
 int railwayPlotIndex(const CvPlot&)const;static CvMap* mapForPlot(const CvPlot&);
 RouteTypes getRailRouteType(const CvPlot&)const;bool setRailRouteType(const CvPlot&,RouteTypes);
 void migrateLegacyRailways();static bool hasRailways(){return m_railwayMaps!=0;}
};
int CvMap::m_railwayMaps=0;
struct Globals {CvMap* maps[2];int active;CvRouteInfo routes[12];
 std::vector<int> builds;std::vector<CvBuildInfo> infos;
 Globals():active(0){for(int i=0;i<12;++i)routes[i].value=i;routes[4].rail=true;routes[5].rail=true;}
 CvMap& getMap()const{return *maps[active];}CvMap& getMapByIndex(int i)const{return *maps[i];}
 const CvRouteInfo& getRouteInfo(int i)const{assert(i>=0&&i<12);return routes[i];}
 int getNumRouteInfos()const{return 12;}
 int getNumBuildInfos()const{return static_cast<int>(infos.size());}
 int getMOVE_DENOMINATOR()const{return 100;}
 const CvBuildInfo& getBuildInfo(int i)const{return infos[i];}
 int getInfoTypeForString(const char*,bool)const{return 3;}
 const Globals& getGame()const{return *this;}bool isDebugMode()const{return false;}
} GC;
'''
    source += 'void CvPlot::readLayer(Wire& wrapper){m_eRouteType=static_cast<short>(wrapper.values["m_eRouteType"]);' + read + '}\n'
    source += 'void CvPlot::writeLayer(Wire& wrapper)const{' + write + '}\n'
    for signature in ['int CvMap::railwayPlotIndex(', 'CvMap* CvMap::mapForPlot(',
                      'RouteTypes CvMap::getRailRouteType(', 'bool CvMap::setRailRouteType(',
                      'void CvMap::migrateLegacyRailways(']:
        source += function(world, signature) + '\n'
    for signature in ['unsigned int roadLayerHash(', 'RouteTypes legacyRailwayRoad(',
                      'void CvPlot::migrateLegacyRailway(', 'RouteTypes CvPlot::getRouteType()',
                      'RouteTypes CvPlot::getRailRouteType()', 'void CvPlot::setRouteLayers(',
                      'void CvPlot::setRouteType(', 'RouteTypes CvPlot::getRouteTypeForBuild(',
                      'bool CvPlot::isValidRoute(', 'bool CvPlot::isSeaTunnel()',
                      'int CvPlot::routeMovementCost(']:
        source += function(plot, signature) + '\n'
    start = plot.index('\t// Fix any spurious routes that are on water tiles')
    end = plot.index('\n\tunitGameStateCorrections();', start)
    source += 'void CvPlot::clearWaterRoutes(){' + plot[start:end] + '}\n'
    source += r'''
int main(){
 RailwayLayer a,b;assert(a.empty());assert(a.set(47999,-1,48000));assert(a.empty());
 assert(a.set(47999,254,48000));assert(a.get(47999)==254&&a.get(0)==-1);
 assert(!a.set(0,255,48000)&&!a.set(48000,1,48000)&&!a.set(0,1,24000));
 assert(b.empty()&&b.get(47999)==-1);assert(a.set(47999,-1,48000));assert(a.empty());
 CvMap earth(0),moon(1);GC.maps[0]=&earth;GC.maps[1]=&moon;
 CvPlot& p=earth.m_pMapPlots[1];CvPlot& q=moon.m_pMapPlots[1];
 assert(!CvMap::hasRailways());p.setRouteType(3,true);assert(!CvMap::hasRailways());
 Wire empty;p.writeLayer(empty);assert(empty.values.size()==1);assert(!empty.values.count("m_eRoadUnderRail"));
 p.setRouteType(4,true);assert(p.getRoadRouteType()==3&&p.getRailRouteType()==4&&p.getRouteType()==4);
 assert(CvMap::hasRailways()&&CvMap::m_railwayMaps==1);
 q.setRouteType(5,true);assert(q.getRailRouteType()==5&&p.getRailRouteType()==4&&CvMap::m_railwayMaps==2);
 GC.active=1;assert(CvMap::mapForPlot(p)==&earth&&CvMap::mapForPlot(q)==&moon);
 p.setRouteType(6,true);assert(p.getRailRouteType()==4&&p.getRoadRouteType()==6);
 Wire saved;p.writeLayer(saved);assert(saved.values.size()==2&&saved.values["m_eRouteType"]==4);
 assert(saved.values["m_eRoadUnderRail"]==6);
 p.setRouteType(NO_ROUTE,true);assert(p.getRouteType()==6&&p.getRailRouteType()==NO_ROUTE);
 p.setRouteType(NO_ROUTE,true);assert(p.getRouteType()==NO_ROUTE);
 p.readLayer(saved);assert(p.getRailRouteType()==4&&p.getRoadRouteType()==6&&!earth.m_legacyRailways);
 p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);p.setRouteType(4,true);
 Wire railOnly;p.writeLayer(railOnly);assert(railOnly.values["m_eRoadUnderRail"]==-1);
 p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);p.readLayer(railOnly);
 assert(p.getRailRouteType()==4&&p.getRoadRouteType()==NO_ROUTE&&!earth.m_legacyRailways);
 p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);
 Wire removed=saved;removed.values["m_eRouteType"]=-1;p.readLayer(removed);
 assert(p.getRoadRouteType()==6&&p.getRailRouteType()==NO_ROUTE);
 // Controlled build definitions exercise the actual technology-based migration.
 GC.infos={{0,-1,-1,1,false},{3,1,-1,1,false},{6,2,-1,1,false},
           {7,-1,-1,1,true},{8,-1,-1,-1,false},{4,-1,-1,1,false}};
 for(int i=0;i<6;++i)GC.builds.push_back(i);
 teams[0].tech[1]=true;assert(legacyRailwayRoad(0)==3);
 teams[0].tech[2]=true;assert(legacyRailwayRoad(0)==6);
 assert(legacyRailwayRoad(NO_TEAM)==0);
 GC.infos[0].disabled=true;assert(legacyRailwayRoad(NO_TEAM)==3);
 GC.infos[0].disabled=false;
 Wire legacy;legacy.values["m_eRouteType"]=4;p.readLayer(legacy);assert(earth.m_legacyRailways);
 int before=events;earth.migrateLegacyRailways();assert(events==before);
 assert(p.getRoadRouteType()==6&&p.getRailRouteType()==4&&!earth.m_legacyRailways);
 p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);q.setRouteLayers(NO_ROUTE,NO_ROUTE,true);
 assert(!CvMap::hasRailways()&&earth.m_railways.empty()&&moon.m_railways.empty());
 CvUnit unit;CvPlot& to=earth.m_pMapPlots[0];GC.routes[3].move=70;GC.routes[4].move=30;GC.routes[5].move=10;GC.routes[6].move=20;
 p.setRouteLayers(3,4,true);to.setRouteLayers(3,4,true);assert(to.routeMovementCost(&unit,&p)==30);
 p.setRouteLayers(6,4,true);to.setRouteLayers(6,4,true);assert(to.routeMovementCost(&unit,&p)==20);
 assert(p.getRouteTypeForBuild(6)==6&&p.getRouteTypeForBuild(4)==4);
 to.setRouteLayers(3,NO_ROUTE,true);assert(to.routeMovementCost(&unit,&p)==70);
 p.setRouteLayers(3,NO_ROUTE,true);to.setRouteLayers(NO_ROUTE,4,true);assert(to.routeMovementCost(&unit,&p)==-1);
 p.setRouteLayers(3,4,true);to.setRouteLayers(NO_ROUTE,5,true);assert(to.routeMovementCost(&unit,&p)==30);
 p.team=to.team=1;assert(to.routeMovementCost(&unit,&p)==-1);unit.enemyRoute=true;
 assert(to.routeMovementCost(&unit,&p)==30);p.team=to.team=0;
 p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);to.setRouteLayers(NO_ROUTE,NO_ROUTE,true);
 assert(!CvMap::hasRailways());
 p.water=true;p.setRouteLayers(3,4,true);p.clearWaterRoutes();
 assert(p.getRoadRouteType()==NO_ROUTE&&p.getRailRouteType()==NO_ROUTE&&!CvMap::hasRailways());
 GC.routes[11].sea=true;p.setRouteLayers(11,4,true);p.clearWaterRoutes();
 assert(p.isSeaTunnel()&&p.getRoadRouteType()==11&&p.getRailRouteType()==4);
 p.water=false;p.setRouteLayers(3,4,true);p.clearWaterRoutes();
 assert(p.getRoadRouteType()==3&&p.getRailRouteType()==4);p.setRouteLayers(NO_ROUTE,NO_ROUTE,true);
 assert(!CvMap::hasRailways());
 assert(errors==0);puts("PASS lazy byte storage, maps, setters, sparse save fragments, legacy migration, layer targets, native-access movement and both-layer water cleanup");
}
'''
    return source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='cl')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = ET.parse(ROOT/'Assets/XML/Misc/CIV4RouteInfos.xml').getroot()
    rows = [{c.tag.split('}')[-1]: c.text for c in node}
            for node in root.iter() if node.tag.split('}')[-1] == 'RouteInfo']
    expected = {'ROUTE_RAILROAD', 'ROUTE_ELECTRIC_RAILROAD', 'ROUTE_MAGLEV',
                'ROUTE_VACTRAIN', 'ROUTE_GRAVITY_TRAIN', 'ROUTE_JUMPLANE'}
    assert {r['Type'] for r in rows if r.get('bRailInfrastructure') == '1'} == expected
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cpp, exe = out/'railway-layer.cpp', out/'railway-layer.exe'
    cpp.write_text(fixture(), encoding='utf-8')
    subprocess.run([args.compiler, '/nologo', '/EHsc', '/std:c++14',
                    '/I'+str(ROOT/'Sources'), str(cpp), '/Fe:'+str(exe)], cwd=out, check=True)
    subprocess.run([str(exe)], cwd=out, check=True)


if __name__ == '__main__':
    main()
