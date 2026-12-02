"""Run the production indicator builder without a resident unit model."""
from NativeFixtureTest import ROOT,function,compile_and_run
source=(ROOT/'Sources/CvPlayer.cpp').read_text()
code=r'''
#include <vector>
#include <string>
#include <algorithm>
#include <cassert>
#include <cstdio>
#define PROFILE_EXTRA_FUNC()
#define foreach_(declaration,range) for(declaration:range)
typedef int PlayerTypes;typedef int PlayerColorTypes;typedef int ColorTypes;
const int MAX_PLAYERS=2,NO_PLAYER=-1;
enum GlobeLayerUnitOptionTypes{SHOW_ALL_MILITARY,SHOW_TEAM_MILITARY,SHOW_ENEMIES,SHOW_ENEMIES_IN_TERRITORY,SHOW_PLAYER_DOMESTICS};
enum {PLOT_INDICATOR_VISIBLE_ALWAYS,PLOT_INDICATOR_VISIBLE_ONSCREEN_ONLY};
struct NiPoint2 {float x,y;NiPoint2(float a=-999,float b=-999):x(a),y(b){}};
struct NiColorA {float r,g,b,a;NiColorA(float R=0,float G=0,float B=0,float A=0):r(R),g(G),b(B),a(A){}};
struct CvUnit {int owner=1,combat=10;bool hidden=false,model=false;int getVisualOwner()const{return owner;}bool isInvisible(int,bool)const{return hidden;}int baseCombatStr()const{return combat;}bool isEnemy(int team)const{return owner!=team;}int getTeam()const{return owner;}int getHP()const{return 100;}int getMaxHP()const{return 100;}const char*getButton()const{return "unit.dds";}} unit;
struct CvPlot {bool visible=true;float px=120,py=240;std::vector<CvUnit*> members;int getNumUnits()const{return (int)members.size();}bool isVisible(int,bool)const{return visible;}const std::vector<CvUnit*>&units()const{return members;}CvUnit*getBestDefender(int){return members.empty()?0:members.front();}float getPointX()const{return px;}float getPointY()const{return py;}} plot;
struct CvPlotIndicatorData {const CvUnit*m_pUnit=0;NiPoint2 m_Target;std::string m_strLabel,m_strIcon,m_strHelpText;NiColorA m_kColor;int m_eVisibility=0;bool m_bTestEnemyVisibility=false;};
struct CvWStringBuffer {void clear(){}const char*getCString()const{return "unit tooltip";}};
struct Text {void setPlotListHelp(CvWStringBuffer&,CvPlot*,bool,bool){}}GAMETEXT;
struct Viewport {bool isRollingWorldVoid(const CvPlot&)const{return false;}int numPlots()const{return 1;}CvPlot*plotByIndex(int i)const{assert(i==0);return &plot;}} viewport;
struct ColorInfo {NiColorA color;const NiColorA&getColor()const{return color;}}colorInfo;
struct PlayerColorInfo {int getColorTypePrimary()const{return 0;}}playerColorInfo;
struct Game {bool isDebugMode()const{return false;}}game;
struct Globals {Viewport*getCurrentViewport()const{return &viewport;}Game&getGame()const{return game;}ColorInfo&getColorInfo(int)const{return colorInfo;}PlayerColorInfo&getPlayerColorInfo(int)const{return playerColorInfo;}}GC;
struct CvPlayer {int team=0;bool isAlive()const{return true;}int getTeam()const{return team;}int getPlayerColor()const{return 0;}void getUnitLayerColors(GlobeLayerUnitOptionTypes,std::vector<NiColorA>&,std::vector<CvPlotIndicatorData>&)const;} players[2];
#define GET_PLAYER(i) players[i]
'''+function(source,'void CvPlayer::getUnitLayerColors(')+r'''
int main(){
 plot.members.push_back(&unit);colorInfo.color=NiColorA(.2f,.3f,.4f,1);
 std::vector<NiColorA>colors;std::vector<CvPlotIndicatorData>indicators;
 players[0].getUnitLayerColors(SHOW_ENEMIES_IN_TERRITORY,colors,indicators);
 assert(indicators.size()==1&&!unit.model);
 const CvPlotIndicatorData first=indicators.front();
 assert(first.m_pUnit==&unit&&first.m_Target.x==120&&first.m_Target.y==240);
 assert(first.m_bTestEnemyVisibility&&first.m_eVisibility==PLOT_INDICATOR_VISIBLE_ALWAYS);
 assert(first.m_kColor.r==1&&first.m_kColor.g==0&&first.m_kColor.b==0);
 assert(first.m_strIcon=="unit.dds"&&first.m_strHelpText=="unit tooltip");
 // Recycling a render slot must rebuild the fallback, not retain its old point.
 plot.px=-360;plot.py=480;
 players[0].getUnitLayerColors(SHOW_ENEMIES,colors,indicators);
 assert(indicators.size()==1&&indicators[0].m_Target.x==-360&&indicators[0].m_Target.y==480);
 assert(!indicators[0].m_bTestEnemyVisibility&&indicators[0].m_pUnit==&unit);
 plot.visible=false;players[0].getUnitLayerColors(SHOW_ENEMIES,colors,indicators);assert(indicators.empty());
 plot.visible=true;unit.hidden=true;players[0].getUnitLayerColors(SHOW_ENEMIES,colors,indicators);assert(indicators.empty());
 unit.hidden=false;unit.combat=0;players[0].getUnitLayerColors(SHOW_ENEMIES,colors,indicators);assert(indicators.empty());
 players[0].getUnitLayerColors(SHOW_PLAYER_DOMESTICS,colors,indicators);assert(indicators.size()==1);
 puts("PASS production unit indicators: plot fallback without 3D model, recycled-slot target refresh, original unit pointer, enemy visibility policy, red enemy ring, tooltip and fog/invisibility filters");
}
'''
compile_and_run(code,'ViewportUnitIndicator')
