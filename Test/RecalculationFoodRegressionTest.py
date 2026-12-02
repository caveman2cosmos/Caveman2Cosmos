"""Exercise the production city-event prefix with ordinary and replay events."""
import subprocess
from NativeRegressionTest import ROOT, function, compile_and_run

text=(ROOT/'Sources/CvCity.cpp').read_text('latin1')
method=function(text,'void CvCity::applyEvent(')
# Keep the actual dispatch, modifier-only flag, event registration and food
# branch. Later unrelated effects require the full game and are covered there.
prefix=method[:method.index('\n\t\tif (kEvent.getPopulationChange()')]+ '\n\t}\n}\n'
fixture=r'''
#include <cassert>
#include <cstdio>
#define PROFILE_EXTRA_FUNC()
typedef int EventTypes;
struct EventTriggeredData {};
struct CvEventInfo {
 int food,percent;
 bool isCityEffect()const{return true;}
 bool isOtherPlayerCityEffect()const{return false;}
 int getHappy()const{return 2;}
 int getHealth()const{return 3;}
 int getHurryAnger()const{return 4;}
 int getHappyTurns()const{return 5;}
 int getFood()const{return food;}
 int getFoodPercent()const{return percent;}
};
struct Globals {CvEventInfo event;const CvEventInfo& getEventInfo(int)const{return event;}} GC;
struct CvCity {
 int food,happy,health,anger,timer,registered;
 bool allowed;
 CvCity(int initial):food(initial),happy(0),health(0),anger(0),timer(0),registered(0),allowed(true){}
 bool canApplyEvent(int,const EventTriggeredData&)const{return allowed;}
 void setEventOccured(int,bool){++registered;}
 int flatHurryAngerLength()const{return 1;}
 void changeExtraHappiness(int n){happy+=n;}
 void changeExtraHealth(int n){health+=n;}
 void changeHurryAngerTimer(int n){anger+=n;}
 void changeHappinessTimer(int n){timer+=n;}
 int getFood()const{return food;}
 void changeFood(int n){food+=n;}
 void applyEvent(EventTypes,const EventTriggeredData*);
};
'''
checks=r'''
int main(){
 EventTriggeredData data;
 const int values[]={0,1,64,247,4049};
 const int amounts[]={0,40,100,-100,-200};
 const int percents[]={0,25,-30,-50,-100};
 int cases=0;
 for(int value:values)for(int amount:amounts)for(int percent:percents){
  GC.event.food=amount;GC.event.percent=percent;
  CvCity normal(value);normal.applyEvent(0,&data);
  assert(normal.food==value+amount+percent*value/100);
  assert(normal.registered==1&&normal.happy==2&&normal.health==3&&normal.anger==4&&normal.timer==5);
  CvCity replay(value);
  replay.applyEvent(0,NULL);replay.applyEvent(0,NULL);
  assert(replay.food==value);
  assert(replay.registered==0&&replay.happy==4&&replay.health==6&&replay.anger==0&&replay.timer==0);
  CvCity rejected(value);rejected.allowed=false;rejected.applyEvent(0,&data);
  assert(rejected.food==value&&rejected.registered==0&&rejected.happy==0);
  ++cases;
 }
 printf("PASS %d city event combinations: ordinary food effects preserved, two modifier replays leave food unchanged, persistent happiness/health restored, one-shot timers suppressed\n",cases);
}
'''
compile_and_run(fixture+prefix+checks,'RecalculationFoodRegressionTest')
