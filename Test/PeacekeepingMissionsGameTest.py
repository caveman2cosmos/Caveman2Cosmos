from CvPythonExtensions import *
import os,time,traceback
OUT=os.environ['C2C_PEACE_TEST_OUT'];gc=CyGlobalContext();last='';born=time.clock();ids={}

def status(s):
 f=open(os.path.join(OUT,'status.txt'),'w');f.write(s+'\n');f.close()
def log(s):
 f=open(os.path.join(OUT,'results.txt'),'a');f.write(s+'\n');f.close()
def unit(owner,x,y):
 if owner in ids:
  u=gc.getPlayer(owner).getUnit(ids[owner])
  if u is not None:u.setXY(x,y,False,True,False);return u
 for u in gc.getPlayer(owner).units():
  if u.getUnitType()==gc.getInfoTypeForString('UNIT_CLUBMAN') and not u.isDead():
   ids[owner]=u.getID();u.setXY(x,y,False,True,False);return u
 u=gc.getPlayer(owner).initUnit(gc.getInfoTypeForString('UNIT_CLUBMAN'),x,y,UnitAITypes.NO_UNITAI,DirectionTypes.NO_DIRECTION)
 ids[owner]=u.getID();return u
def setup():
 # The private profile enables chipotle. No renderer rebuild is needed to use
 # the developer-only vote API, including immediately after loading a save.
 CyGame().setOption(GameOptionTypes.GAMEOPTION_ENABLE_UNITED_NATIONS,True)
 CyGame().setOption(GameOptionTypes.GAMEOPTION_PEACEKEEPING_MISSIONS,True)
 for i,leader,civ,x in ((1,'LEADER_CYRUS','CIVILIZATION_PERSIA',15),(2,'LEADER_JULIUS_CAESAR','CIVILIZATION_ROME',25),(3,'LEADER_BISMARCK','CIVILIZATION_GERMANY',35),(4,'LEADER_CYRUS','CIVILIZATION_PERSIA',40)):
  p=gc.getPlayer(i)
  if not p.isAlive():CyGame().addPlayer(i,gc.getInfoTypeForString(leader),gc.getInfoTypeForString(civ),True)
  if p.getNumCities()==0:p.initCity(x,12)
 for i in range(5):
  p=gc.getPlayer(i);p.getCapitalCity().setPopulation(i in (1,2) and 25 or 2)
  p.setGold(100000);p.getCapitalCity().setCulture(i,100000,True)
  p.setCivics(gc.getInfoTypeForString('CIVICOPTION_GOVERNMENT'),gc.getInfoTypeForString('CIVIC_ANARCHISM'))
  for j in range(5):
   if i!=j:gc.getTeam(p.getTeam()).meet(gc.getPlayer(j).getTeam(),False)
 for x in range(44):
  for y in range(28):
   for i in range(5):CyMap().plot(x,y).setRevealed(gc.getPlayer(i).getTeam(),True,False,-1)
 for i in range(5):unit(i,13+i,12)
 for x in range(12,20):
  plot=CyMap().plot(x,12);plot.setCulture(1,100,True);plot.setOwner(1)
 a=gc.getTeam(gc.getPlayer(0).getTeam());b=gc.getPlayer(1).getTeam()
 if not a.isAtWarWith(b):a.declareWar(b,False,WarPlanTypes.WARPLAN_TOTAL)
 for i in range(5):unit(i,13+i,12)
 log('SETUP '+repr([(i,gc.getPlayer(i).getTeam(),gc.getPlayer(i).getNumCities()) for i in range(5)]))
def ballot(source,hostyes=True):
 yes=int(PlayerVoteTypes.PLAYER_VOTE_YES);no=int(PlayerVoteTypes.PLAYER_VOTE_NO);abstain=int(PlayerVoteTypes.PLAYER_VOTE_ABSTAIN)
 votes='0 %d 1 %d 2 %d 3 %d 4 %d'%(no,hostyes and yes or no,yes,no,abstain)
 result=CyGame().debugPeacekeepingMissionVote(gc.getInfoTypeForString(source),0,1,votes)
 log('BALLOT '+source+' result '+repr(result)+' count '+repr(CyGame().getPeacekeepingMissionCount()))
 assert result>=0,'invalid ballot'
def verify(source):
 a=gc.getPlayer(0).getTeam();c=gc.getPlayer(2).getTeam()
 units=[unit(i,13+i,12) for i in range(5)]
 expected=gc.getInfoTypeForString(source)
 assert units[2].getPeacekeepingMissionSource()==expected,repr(units[2].getPeacekeepingMissionSource())
 assert units[3].getPeacekeepingMissionSource()==-1 and units[4].getPeacekeepingMissionSource()==-1
 assert units[2].isLocalPeaceEnemy(a) and units[0].isLocalPeaceEnemy(c)
 assert not units[3].isLocalPeaceEnemy(a) and not units[4].isLocalPeaceEnemy(a)
 assert not gc.getTeam(a).isAtWarWith(c)
 memory=MemoryTypes.MEMORY_DEFIED_PEACE_RESOLUTION
 assert gc.getPlayer(2).AI_getMemoryCount(0,memory)==1
 assert gc.getPlayer(3).AI_getMemoryCount(0,memory)==0
 assert gc.getPlayer(4).AI_getMemoryCount(0,memory)==0
 units[2].setXY(18,12,False,True,False)
 plot=units[2].plot();plot.setOwner(0)
 units[2].setXY(18,12,False,True,False)
 assert units[2].getPeacekeepingMissionSource()==-1 and not units[2].isLocalPeaceEnemy(a)
 plot.setOwner(1)
 units[2].setXY(18,12,False,True,False)
 assert units[2].getPeacekeepingMissionSource()==expected
 log('PASS '+source+' snapshot, local hostility, NO/ABSTAIN neutrality, -1 memory, current borders, no global war')
def onUpdate():
 global last
 if not CyGame().isFinalInitialized() or time.clock()-born<3:return
 try:
  path=os.path.join(OUT,'command.txt')
  if not os.path.exists(path):return
  f=open(path);command=f.read().strip();f.close()
  if not command or command==last:return
  last=command;action=command.split(':',1)[-1]
  if action=='setup':setup();status('SETUP')
  elif action.startswith('vote,'):
   source=action.split(',')[1];ballot(source);status('VOTED '+source)
  elif action=='refuse':CyGame().debugResolvePeacekeepingMission(0,False);status('REFUSED')
  elif action.startswith('verify,'):verify(action.split(',')[1]);status('PASS '+action)
  elif action=='save':CyGame().saveGame(os.path.join(OUT,'active.CivBeyondSwordSave'));status('SAVED')
  elif action=='snapshot':log('SNAPSHOT '+repr((CyGame().getPeacekeepingMissionCount(),CyGame().getPeacekeepingMissionState(0))));status('SNAPSHOT')
  elif action.startswith('exec,'):
   filename=os.path.join(OUT,os.path.basename(action.split(',')[1]));execfile(filename,globals());status('PASS '+action)
 except:
  status('ERROR '+traceback.format_exc());raise
