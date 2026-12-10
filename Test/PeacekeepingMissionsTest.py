"""Execute the production mandate predicates and tagged save fields in an x86 fixture."""
from NativeRegressionTest import ROOT, function, compile_and_run
import xml.etree.ElementTree as ET
import re

source=(ROOT/'Sources/PeacekeepingMissions.cpp').read_text()
code=r'''
#include <string>
#include <vector>
#include <set>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
typedef int TeamTypes; typedef int PlayerTypes; typedef int VoteSourceTypes;
typedef int VoteTypes; typedef int PlayerVoteTypes; typedef int PromotionTypes;
typedef int ReligionTypes; typedef int AttitudeTypes;
enum {MAX_PLAYERS=50,MAX_PC_PLAYERS=50,MAX_PC_TEAMS=50,NO_TEAM=-1,NO_PLAYER=-1,NO_VOTESOURCE=-1,
 NO_PROMOTION=-1,NO_RELIGION=-1,DOMAIN_LAND,DOMAIN_SEA,DOMAIN_AIR,GAMEOPTION_PEACEKEEPING_MISSIONS,GAMEOPTION_ENABLE_UNITED_NATIONS,MEMORY_PEACEKEEPING_INTERVENTION,REMAPPED_CLASS_TYPE_VOTE_SOURCES,
 PLAYER_VOTE_NEVER=-5,PLAYER_VOTE_ABSTAIN=-4,PLAYER_VOTE_NO=-3,PLAYER_VOTE_YES=-2,NO_PLAYER_VOTE=-1};
enum {ATTITUDE_FURIOUS,ATTITUDE_ANNOYED,ATTITUDE_CAUTIOUS,ATTITUDE_PLEASED,ATTITUDE_FRIENDLY};
#define foreach_(declaration,sequence) for(declaration : (sequence))
struct CvUnit;
#define CHECK(c) if(!(c)){printf("FAIL line %d: %s\n",__LINE__,#c);exit(1);}
struct CvString:std::string {CvString(){} CvString(const std::string&s):std::string(s){} CvString(const char*s):std::string(s){}};
struct Info {const char*name; bool peace; const char*getType()const{return name;} bool isForcePeace()const{return peace;}};
struct Team {bool alive,vassal;int power,attitudes[50];bool war[50]; Team():alive(true),vassal(false),power(20){std::fill_n(war,50,false);std::fill_n(attitudes,50,ATTITUDE_CAUTIOUS);}
 bool isAlive()const{return alive;} bool isAtWar(int t)const{return t>=0&&war[t];}
 bool isAtWar()const{for(int i=0;i<50;++i)if(war[i])return true;return false;}
 int AI_getAttitude(int t)const{return attitudes[t];}int getPower(bool)const{return power;}
 bool isVassal(int)const{return false;} bool isAVassal()const{return vassal;}
 bool canChangeWarPeace(int t)const{return t>=0;}};
Team teams[50];
typedef Team CvTeamAI;
#define GET_TEAM(t) teams[t]
struct CvPlayerAI {int team,religion,religiousPopulation,population;bool alive,npc,minor,member,financial;int interventions[50]={};std::vector<const CvUnit*>army;
 CvPlayerAI():team(0),religion(-1),religiousPopulation(1),population(1),alive(true),npc(false),minor(false),member(true),financial(false){}
 int getTeam()const{return team;}bool isAlive()const{return alive;}bool isNPC()const{return npc;}
 bool AI_isFinancialTrouble()const{return financial;}int getStateReligion()const{return religion;}
 int getReligionPopulation(int)const{return religiousPopulation;}int getTotalPopulation()const{return population;}
 const std::vector<const CvUnit*>&units()const{return army;}
 int AI_getMemoryCount(int player,int)const{return interventions[player];}
 void AI_changeMemoryCount(int player,int,int change){interventions[player]+=change;}
 void AI_invalidateAttitudeCache(int){}
 bool isMinorCiv()const{return minor;}bool isVotingMember(int)const{return member;}};
CvPlayerAI players[50];
#define GET_PLAYER(p) players[p]
struct Game {bool on,un;int religions[3];Game():on(true),un(true){std::fill_n(religions,3,-1);}bool isOption(int option)const{return option==GAMEOPTION_PEACEKEEPING_MISSIONS?on:un;}
 bool isFinalInitialized()const{return true;}int getVoteSourceReligion(int s)const{return religions[s];}} game;
struct Global {Info sources[3],promotions[3],votes[1];Global(){sources[0].name="DIPLOVOTE_UN";sources[1].name="DIPLOVOTE_POPE";
 sources[2].name="DIPLOVOTE_CVIENNA";votes[0].peace=true;promotions[0].name="PROMOTION_PEACEKEEPING_UN";
 promotions[1].name="PROMOTION_DEFENDER_OF_THE_FAITH";promotions[2].name="PROMOTION_CONGRESSIONAL_INTERVENTION";}
 Game&getGame(){return game;}int getNumVoteSourceInfos()const{return 3;}int getNumVoteInfos()const{return 1;}
 const Info&getVoteSourceInfo(int i)const{return sources[i];}const Info&getVoteInfo(int i)const{return votes[i];}
 const Info&getPromotionInfo(int i)const{return promotions[i];}
 int getInfoTypeForString(const char*s,bool=true)const{for(int i=0;i<3;++i)if(std::string(s)==sources[i].name||std::string(s)==promotions[i].name)return i;return -1;}} GC;
struct CvPlot {int team;bool visible;CvPlot(int t):team(t),visible(true){}int getTeam()const{return team;}bool isVisible(int,bool)const{return visible;}};
struct UnitInfo {int power;UnitInfo():power(20){}int getPowerValue()const{return power;}};
struct CvUnit {int owner,domain,hp;bool dead,delayed,npc,cargo,fight,hidden;CvPlot*at;UnitInfo info;
 CvUnit(int p,CvPlot*x):owner(p),domain(DOMAIN_LAND),hp(100),dead(false),delayed(false),npc(false),cargo(false),fight(true),hidden(false),at(x){}
 int getOwner()const{return owner;}int getTeam()const{return GET_PLAYER(owner).getTeam();}bool isDead()const{return dead;}
 int getHP()const{return hp;}int getMaxHP()const{return 100;}bool isInvisible(int)const{return hidden;}
 const UnitInfo&getUnitInfo()const{return info;}
 bool isDelayedDeath()const{return delayed;}bool isNPC()const{return npc;}bool isCargo()const{return cargo;}
 int getDomainType()const{return domain;}bool canFight()const{return fight;}const CvPlot*plot()const{return at;}
 bool isEnemy(int team)const{return teams[getTeam()].isAtWar(team);}bool shouldShowEnemyGlow(TeamTypes)const;};
struct VoteSelectionSubData {int eVote,ePlayer,eOtherPlayer;VoteSelectionSubData():eVote(0),ePlayer(0),eOtherPlayer(1){}};
struct CvTaggedSaveFormatWrapper {
 std::vector<int> data;std::vector<std::string> sourceNames;size_t cursor=0;
 void clear(){data.clear();sourceNames.clear();cursor=0;}void rewind(){cursor=0;}
 void write(int value){data.push_back(value);}void read(int*value){if(cursor<data.size())*value=data[cursor++];}
 void writeArray(int count,const int*values){write(count);for(int i=0;i<count;++i)write(values[i]);}
 void readArray(int count,int*values){int saved=0;read(&saved);for(int i=0;i<saved;++i){int value=0;read(&value);if(i<count)values[i]=value;}}
 void writeClass(int type,int value){CHECK(type==REMAPPED_CLASS_TYPE_VOTE_SOURCES);sourceNames.push_back(GC.getVoteSourceInfo(value).getType());write((int)sourceNames.size()-1);}
 void readClass(int type,int*value){CHECK(type==REMAPPED_CLASS_TYPE_VOTE_SOURCES);int index=-1;read(&index);*value=index>=0&&index<(int)sourceNames.size()?GC.getInfoTypeForString(sourceNames[index].c_str(),true):NO_VOTESOURCE;}
 void readMarker(int expected){int marker=0;read(&marker);CHECK(marker==expected);}
};
#define WRAPPER_WRITE(w,c,n) w.write(n)
#define WRAPPER_READ(w,c,n) w.read(n)
#define WRAPPER_WRITE_ARRAY(w,c,count,n) w.writeArray(count,n)
#define WRAPPER_READ_ARRAY_ALLOW_TRUNCATE(w,c,count,n) w.readArray(count,n)
#define WRAPPER_WRITE_CLASS_ENUM(w,c,type,n) w.writeClass(type,n)
#define WRAPPER_READ_CLASS_ENUM_ALLOW_MISSING(w,c,type,n) w.readClass(type,n)
#define WRAPPER_WRITE_OBJECT_START(w) w.write(-100)
#define WRAPPER_WRITE_OBJECT_END(w) w.write(-101)
#define WRAPPER_READ_OBJECT_START(w) w.readMarker(-100)
#define WRAPPER_READ_OBJECT_END(w) w.readMarker(-101)
namespace PeacekeepingMissions {
enum {Pending=1,Active=2};
bool hostile(const CvUnit&, TeamTypes, const CvPlot&, const CvUnit* = NULL);
'''
code+=function(source,'struct Mandate')+';\n'
code+='std::vector<Mandate> mandates;std::set<int> displayed;int nextId=1,aidTurn=-1;int aidSent[MAX_PLAYERS];\n'
for signature in ['int kind(', 'bool current(', 'bool supporter(', 'bool supporterTeam(', 'bool landUnit(',
                  'bool ready(', 'bool enabled()', 'bool resolution(', 'bool valid(', 'bool mayEnter(',
                  'bool hostile(const CvUnit& unit,', 'bool hostile(const CvUnit& a,', 'bool target(', 'VoteSourceTypes unitSource(',
                  'bool derivedPromotion(', 'bool hasPromotion(', 'bool theatre(', 'int syncChecksum(',
                  'int motivation(', 'int defensivePower(', 'bool seekPeace(', 'void entered(', 'void reset()', 'void write(', 'void read(']:
    code+=function(source,signature)+'\n'
code+='}\n'+function((ROOT/'Sources/CvUnit.cpp').read_text(),'bool CvUnit::shouldShowEnemyGlow(')+'\n'
code+=r'''
int main(){using namespace PeacekeepingMissions;
 for(int i=0;i<50;++i)players[i].team=i;
 teams[0].war[1]=teams[1].war[0]=true;
 CvPlot host(1),outside(4),captured(0);CvUnit aggressor(0,&host),yes(2,&host),no(3,&host),abstain(4,&host),outsider(5,&host);
 Mandate m;m.id=7;m.state=Active;m.source=0;m.aggressor=0;m.host=1;
 m.votes[1]=m.votes[2]=PLAYER_VOTE_YES;m.votes[3]=PLAYER_VOTE_NO;m.votes[4]=PLAYER_VOTE_ABSTAIN;
 mandates.push_back(m);nextId=8;
 CHECK(yes.shouldShowEnemyGlow(0));CHECK(aggressor.shouldShowEnemyGlow(2));
 CHECK(!no.shouldShowEnemyGlow(0));CHECK(!abstain.shouldShowEnemyGlow(0));
 CHECK(!yes.shouldShowEnemyGlow(NO_TEAM));CHECK(!yes.shouldShowEnemyGlow(2));
 yes.at=&outside;CHECK(!yes.shouldShowEnemyGlow(0));yes.at=&captured;CHECK(!yes.shouldShowEnemyGlow(0));yes.at=&host;
 yes.domain=DOMAIN_AIR;CHECK(!yes.shouldShowEnemyGlow(0));yes.domain=DOMAIN_LAND;
 yes.cargo=true;CHECK(!yes.shouldShowEnemyGlow(0));yes.cargo=false;
 yes.delayed=true;CHECK(!yes.shouldShowEnemyGlow(0));yes.delayed=false;
 yes.fight=false;CHECK(!yes.shouldShowEnemyGlow(0));yes.fight=true;
 yes.at=NULL;CHECK(!yes.shouldShowEnemyGlow(0));yes.at=&host;
 mandates[0].state=Pending;CHECK(!yes.shouldShowEnemyGlow(0));mandates[0].state=Active;
 game.on=false;CHECK(!yes.shouldShowEnemyGlow(0));game.on=true;
 CHECK(aggressor.shouldShowEnemyGlow(1)); // Existing formal-war warning on B's land.
 CHECK(theatre(1,0)&&theatre(1,2)&&!theatre(1,3)&&!theatre(0,2));
 const int checksum=syncChecksum();mandates[0].votes[3]=PLAYER_VOTE_YES;CHECK(syncChecksum()!=checksum);mandates[0].votes[3]=PLAYER_VOTE_NO;
 teams[2].attitudes[0]=ATTITUDE_FURIOUS;CHECK(motivation(m,2)==100);
 teams[2].attitudes[0]=ATTITUDE_PLEASED;CHECK(motivation(m,2)==0);
 teams[2].attitudes[0]=ATTITUDE_CAUTIOUS;teams[2].attitudes[1]=ATTITUDE_FRIENDLY;CHECK(motivation(m,2)==40);
 game.religions[0]=7;players[2].religion=8;players[2].population=4;CHECK(motivation(m,2)==5);
 players[2].religion=7;CHECK(motivation(m,2)==40);players[2].financial=true;CHECK(motivation(m,2)==0);
 players[2].financial=false;game.religions[0]=-1;teams[2].war[3]=true;CHECK(motivation(m,2)==20);teams[2].war[3]=false;
 CvUnit unseen(2,&host),away(2,&outside),unplaced(2,NULL);unseen.hidden=true;yes.hp=50;
 CHECK(unitSource(unplaced)==NO_VOTESOURCE);CHECK(!hasPromotion(unplaced,0));
 players[2].army.push_back(&yes);players[2].army.push_back(&unseen);players[2].army.push_back(&away);players[2].army.push_back(&unplaced);players[3].army.push_back(&no);
 CHECK(defensivePower(1,0)==10);Mandate overlap=m;overlap.id=8;overlap.source=1;mandates.push_back(overlap);
 CHECK(defensivePower(1,0)==10);mandates.pop_back();host.visible=false;CHECK(defensivePower(1,0)==0);host.visible=true;
 teams[0].power=1;teams[1].power=1;CHECK(seekPeace(0,1));teams[0].power=100;CHECK(!seekPeace(0,1));
 CHECK(hostile(yes,aggressor,host));CHECK(hostile(aggressor,yes,host));
 CHECK(!hostile(no,aggressor,host));CHECK(!hostile(aggressor,no,host));
 CHECK(!hostile(abstain,aggressor,host));CHECK(!hostile(outsider,aggressor,host));
 CHECK(target(aggressor,2,host));CHECK(!target(aggressor,3,host));
 players[3].team=2;CHECK(!hostile(aggressor,no,host));CHECK(!target(aggressor,3,host));players[3].team=3;
 CHECK(!hostile(yes,no,host));CHECK(!hostile(yes,aggressor,outside));CHECK(!hostile(yes,aggressor,captured));
 CHECK(mayEnter(yes,1));CHECK(!mayEnter(no,1));CHECK(!mayEnter(yes,0));
 CHECK(hasPromotion(yes,0));CHECK(!hasPromotion(yes,1));CHECK(!hasPromotion(no,0));
 yes.at=&outside;CHECK(unitSource(yes)==NO_VOTESOURCE);yes.at=&host;
 for(int source=0;source<3;++source){mandates[0].source=source;CHECK(unitSource(yes)==source);CHECK(hasPromotion(yes,source));}
 mandates[0].source=0;yes.domain=DOMAIN_AIR;CHECK(!hostile(yes,aggressor,host));CHECK(unitSource(yes)==NO_VOTESOURCE);
 yes.domain=DOMAIN_SEA;CHECK(!hostile(yes,aggressor,host));yes.domain=DOMAIN_LAND;
 yes.cargo=true;CHECK(!hostile(yes,aggressor,host));yes.cargo=false;
 mandates[0].state=Pending;CHECK(!hostile(yes,aggressor,host));mandates[0].state=Active;
 teams[0].war[1]=false;CHECK(!hostile(yes,aggressor,host));teams[0].war[1]=true;
 teams[2].war[1]=true;CHECK(!hostile(yes,aggressor,host));teams[2].war[1]=false;
 game.on=false;CHECK(!hostile(yes,aggressor,host));CHECK(!mayEnter(yes,1));game.on=true;
 game.un=false;CHECK(!enabled());CHECK(!hostile(yes,aggressor,host));CHECK(!mayEnter(yes,1));CHECK(syncChecksum()==0);game.un=true;
 CvTaggedSaveFormatWrapper save;write(save);reset();CHECK(mandates.empty());read(save);
 CHECK(syncChecksum()==checksum);
 CHECK(mandates.size()==1&&nextId==8);CHECK(hostile(yes,aggressor,host));CHECK(!hostile(no,aggressor,host));
 CHECK(mandates[0].votes[3]==PLAYER_VOTE_NO&&mandates[0].votes[4]==PLAYER_VOTE_ABSTAIN);
 // Only an actual eligible entry starts participation and creates the penalty.
 yes.at=&outside;entered(yes);CHECK(!mandates[0].entered[2]);CHECK(players[0].interventions[2]==0);yes.at=&host;
 game.on=false;entered(yes);CHECK(!mandates[0].entered[2]);game.on=true;
 yes.cargo=true;entered(yes);CHECK(!mandates[0].entered[2]);yes.cargo=false;
 entered(no);CHECK(!mandates[0].entered[3]);CHECK(players[0].interventions[3]==0);
 entered(yes);CHECK(mandates[0].entered[2]);CHECK(players[0].interventions[2]==1);
 entered(yes);entered(unseen);CHECK(players[0].interventions[2]==1);
 CHECK(syncChecksum()!=checksum);const int enteredChecksum=syncChecksum();
 save.clear();write(save);reset();read(save);CHECK(mandates[0].entered[2]);CHECK(syncChecksum()==enteredChecksum);
 mandates.push_back(overlap);entered(yes);CHECK(mandates[1].entered[2]);CHECK(players[0].interventions[2]==1);mandates.pop_back();
 // Vote sources are remapped by their XML names, not stored numeric IDs.
 std::swap(GC.sources[0].name,GC.sources[2].name);save.rewind();read(save);CHECK(mandates[0].source==2);
 std::swap(GC.sources[0].name,GC.sources[2].name);save.rewind();read(save);CHECK(mandates[0].source==0);
 game.on=false;save.rewind();read(save);CHECK(mandates.empty());game.on=true;
 CvTaggedSaveFormatWrapper old;read(old);CHECK(mandates.empty());
 CvTaggedSaveFormatWrapper invalid=save;invalid.data[0]=0;invalid.rewind();read(invalid);CHECK(mandates.empty());
 invalid=save;invalid.data[1]=MAX_PC_TEAMS*MAX_PC_TEAMS*3+1;invalid.rewind();read(invalid);CHECK(mandates.empty());
 invalid=save;invalid.data[invalid.data.size()-2]=2;invalid.rewind();read(invalid);CHECK(mandates.empty());
 puts("PASS peace mandates: supporter votes, reciprocal local hostility, current borders, domains, derived badges, save roundtrip and old saves");
}
'''
compile_and_run(code,'peacekeeping_missions')

def entries(path,tag):
    root=ET.parse(ROOT/path).getroot()
    for e in root.iter():e.tag=e.tag.split('}')[-1]
    return list(root.iter(tag))
options=entries('Assets/XML/GameInfo/CIV4GameOptionInfos.xml','GameOptionInfo')
assert options[-1].findtext('Type')=='GAMEOPTION_PEACEKEEPING_MISSIONS'
assert options[-1].findtext('bDefault')=='0'
memories=entries('Assets/XML/BasicInfos/CIV4MemoryInfos.xml','MemoryInfo')
assert memories[-2].findtext('Type')=='MEMORY_DEFIED_PEACE_RESOLUTION'
assert memories[-1].findtext('Type')=='MEMORY_PEACEKEEPING_INTERVENTION'
keys={e.findtext('Tag') for e in entries('Assets/XML/GameText/PeacekeepingMissions_CIV4GameText.xml','TEXT')}
assert len(keys)==23
for text in entries('Assets/XML/GameText/PeacekeepingMissions_CIV4GameText.xml','TEXT'):
    for language in ('English','Polish'):
        tokens=re.findall(r'%[sd]\d+',text.findtext(language) or '')
        assert len(tokens)==len(set(tokens)),(text.findtext('Tag'),language,tokens)
for p in entries('Assets/XML/Units/CIV4PromotionInfos.xml','PromotionInfo')[-3:]:
    assert p.findtext('Description') in keys
print('PASS XML enum append compatibility and derived badge localization')
