"""Execute the native raster and verify the real XML palette, without game state."""
from NativeFixtureTest import ROOT, function, compile_and_run
import json
import struct
import xml.etree.ElementTree as ET

common = ROOT
if not (common/'Assets/XML/Interface/CIV4ColorVals.xml').exists():
    import subprocess
    xml = subprocess.check_output(['git','show','HEAD:Assets/XML/Interface/CIV4ColorVals.xml'], cwd=ROOT)
else:
    xml = (common/'Assets/XML/Interface/CIV4ColorVals.xml').read_bytes()
tree = ET.fromstring(xml)
for node in tree.iter(): node.tag = node.tag.rsplit('}',1)[-1]
palette = [(node.findtext('Type'), [float(node.findtext(c)) for c in ('fRed','fGreen','fBlue','fAlpha')])
           for node in tree.iter('ColorVal')]
colors = dict(palette)
for name in ('COLOR_CITY_BLUE','COLOR_STEELBLUE_4'):
    r,g,b,a = colors[name]
    assert 0 < r < g < b and a == 1
    print(name, 'visible RGB', (r,g,b), 'fog RGB', (r/2,g/2,b/2))

for kind,name in [('Coast','COLOR_STEELBLUE_4'),('Ocean','COLOR_CITY_BLUE')]:
    data=(ROOT/('Assets/Art/Interface/ViewportMinimap/WaterFog'+kind+'.dds')).read_bytes()
    assert data[:4]==b'DDS ' and struct.unpack_from('<I',data,4)[0]==124
    assert struct.unpack_from('<II',data,12)==(4,4) and len(data)==192
    expected=bytes([round(colors[name][2]*127.5),round(colors[name][1]*127.5),round(colors[name][0]*127.5),255])
    assert data[128:]==expected*16,'Opaque 50%-blue texels changed'

source = (ROOT/'Sources/CyMap.cpp').read_text('latin1')
memory = source[source.index('\tstruct MinimapMemory'):source.index('\tint minimapFogColor(')]
actual = memory + function(source,'int minimapFogColor(') + '\n' + function(source,'void CyMap::resetViewportMinimap()') + '\n' + function(source,'python::str CyMap::getViewportMinimapColors(int team) const')
cpp = r'''
#include <cassert>
#include <cstdint>
#include <cfloat>
#include <string>
#include <vector>
#include <map>
#include <algorithm>
#include <cstdio>
typedef int TeamTypes;typedef int ColorTypes;typedef int PlayerColorTypes;typedef int PlayerTypes;typedef int TerrainTypes;
const int NO_TEAM=-1,NO_MAP=-1,NO_TERRAIN=-1,NO_PLAYERCOLOR=-1,MAX_PLAYERS=4,NUM_MAPS=2;
#define foreach_(decl,items) for(decl:items)
namespace python {typedef std::string str;}
struct NiColorA{float r,g,b,a;};
struct Color{NiColorA color;const NiColorA&getColor()const{return color;}};
std::vector<Color> palette;std::map<std::string,int> ids;
struct CvCity{bool isRevealed(int,bool)const{return true;}} city;
struct CvPlot{bool revealed=true,visible=false,water=true,hills=false,peak=false;int terrain=0,owner=-1;CvCity*city=0;
 bool isRevealed(int,bool)const{return revealed;}bool isVisible(int,bool)const{return visible;}
 const CvCity*getPlotCity()const{return city;}int getRevealedOwner(int,bool)const{return owner;}
 int getTerrainType()const{return terrain;}bool isWater()const{return water;}bool isHills()const{return hills;}bool isPeak()const{return peak;}};
struct CvMap{std::vector<CvPlot> plots;bool initialized=true;int type=0;bool plotsInitialized()const{return initialized;}int getType()const{return type;}int numPlots()const{return plots.size();}const CvPlot*plotByIndex(int i)const{return &plots[i];}} world;
struct Game{int team=0;int getActiveTeam()const{return team;}};
struct Terrain{int distance;int getDistanceToLand()const{return distance;}} terrains[]={{1},{3}};
struct PlayerColor{int getColorTypePrimary()const{return ids["COLOR_PLAYER_BLUE"];}};
struct Globals{Game game;Game&getGame(){return game;}CvMap&getMap(){return world;}
 int getInfoTypeForString(const char*n,bool optional=false)const{auto it=ids.find(n);if(it==ids.end()){assert(optional);return -1;}return it->second;}
 int getNumColorInfos()const{return palette.size();}const Color&getColorInfo(int i)const{return palette.at(i);}
 int getNumTerrainInfos()const{return 2;}const Terrain&getTerrainInfo(int i)const{return terrains[i];}
 PlayerColor getPlayerColorInfo(int)const{return PlayerColor();}} GC;
struct Player{int getPlayerColor()const{return 0;}} player;
#define GET_PLAYER(id) player
struct CyMap{CvMap*m_pMap=&world;static void resetViewportMinimap();python::str getViewportMinimapColors(int)const;};
int pixel(const std::string&s,int i){return static_cast<unsigned char>(s[2*i])|(static_cast<unsigned char>(s[2*i+1])<<8);}
'''
setup = '\n'.join('ids[%s]=palette.size();palette.push_back(Color{{%s}});' %
                  (json.dumps(name),','.join(str(v)+'f' if '.' in str(v) else str(v)+'.0f' for v in rgba)) for name,rgba in palette)
checks = r'''
world.plots.resize(12);CyMap map;
for(int i=0;i<12;++i)world.plots[i].terrain=i%2;
auto fog=map.getViewportMinimapColors(0);
for(int i=0;i<12;++i)assert(pixel(fog,i)==(((i%2?ids["COLOR_CITY_BLUE"]:ids["COLOR_STEELBLUE_4"])|0x8000)));
// Every row has the same shade; repeated reads retain known fog, without stripes.
assert(map.getViewportMinimapColors(0)==fog);
for(auto&p:world.plots)p.visible=true;
auto visible=map.getViewportMinimapColors(0);
for(int i=0;i<12;++i)assert(pixel(visible,i)==(pixel(fog,i)&0x7fff));
for(auto&p:world.plots)p.visible=false;
assert(map.getViewportMinimapColors(0)==fog);
world.plots[0].revealed=false;assert(pixel(map.getViewportMinimapColors(0),0)==ids["COLOR_BLACK"]);
world.plots[1].visible=true;world.plots[1].water=false;world.plots[1].owner=0;
assert(pixel(map.getViewportMinimapColors(0),1)==ids["COLOR_PLAYER_BLUE"]);
world.plots[1].visible=false;assert((pixel(map.getViewportMinimapColors(0),1)&0x8000)==0);
world.plots[2].city=&city;world.plots[2].visible=true;
assert(pixel(map.getViewportMinimapColors(0),2)==ids["COLOR_WHITE"]);
world.plots[2].visible=false;assert(pixel(map.getViewportMinimapColors(0),2)==ids["COLOR_LIGHT_GREY"]);
assert(map.getViewportMinimapColors(1).empty());
world.initialized=false;assert(map.getViewportMinimapColors(0).empty());world.initialized=true;
CyMap::resetViewportMinimap();assert(pixel(map.getViewportMinimapColors(0),2)==ids["COLOR_LIGHT_GREY"]);
world.plots[2].city=0;
assert(pixel(map.getViewportMinimapColors(0),2)==ids["COLOR_LIGHT_GREY"]);
CyMap::resetViewportMinimap();
assert(pixel(map.getViewportMinimapColors(0),2)!=ids["COLOR_LIGHT_GREY"]);
world.plots[3].visible=true;world.plots[3].city=&city;
assert(pixel(map.getViewportMinimapColors(0),3)==ids["COLOR_WHITE"]);
world.plots[3].visible=false;world.plots[3].city=0;GC.game.team=1;
assert(pixel(map.getViewportMinimapColors(1),3)!=ids["COLOR_LIGHT_GREY"]);
GC.game.team=0;
assert(pixel(map.getViewportMinimapColors(0),3)!=ids["COLOR_LIGHT_GREY"]);
puts("PASS actual native world raster: coast/ocean visible/fog, all rows uniform, cache, reveal boundaries, unchanged owner/city colors and reset");
}
'''
compile_and_run(cpp+actual+'\nint main(){\n'+setup+checks,'ViewportMinimapRaster')
