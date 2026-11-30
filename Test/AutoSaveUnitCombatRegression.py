"""Compare extracted old/current unit serialization, including dictionary order."""
from pathlib import Path
import argparse
import subprocess

ROOT=Path(__file__).resolve().parents[1]
def block(source,start):
    at=source.index('{',start)+1;end=at;depth=1
    while depth:
        depth+=(source[end]=='{')-(source[end]=='}');end+=1
    return source[start:end]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    args.output.mkdir(parents=True,exist_ok=True)
    old=subprocess.check_output(['git','show','a74934e76:Sources/CvUnit.cpp'],cwd=ROOT).decode('latin1')
    new=(ROOT/'Sources/CvUnit.cpp').read_text()
    end=old.index('\n\tWRAPPER_WRITE_DECORATED(wrapper, "CvUnit", isCommander()',old.index('void CvUnit::write('))
    start=old.rfind('\n\tfor (int iI = GC.getNumUnitCombatInfos() - 1',0,end)
    original=block(old,start)
    start=new.index('\n\t{\n\t\tstatic const char* names[C2C_COMBAT_FIELDS]',new.index('void CvUnit::write('))
    current=block(new,start)
    header=(ROOT/'Sources/AutoSaveUnitCombat.h').read_text().split('#ifdef __cplusplus')[0]+'\n#endif\n'
    cpp=r'''
#include <map>
#include <vector>
#include <string>
#include <cstring>
#include <cassert>
#include <cstdio>
#include <climits>
'''+header+r'''
typedef int UnitCombatTypes;
struct UnitCombatKeyedInfo {
 int m_iHealUnitCombatTypeVolume,m_iHealUnitCombatTypeAdjacentVolume,m_iTrapImmunityUnitCombatCount,
     m_iTargetUnitCombatCount,m_iExtraTrapDisableUnitCombatType,m_iExtraTrapAvoidanceUnitCombatType,m_iExtraTrapTriggerUnitCombatType;
 UnitCombatKeyedInfo(){std::memset(this,0,sizeof(*this));}
};
struct Globals{int count;int getNumUnitCombatInfos(){return count;}}GC;
int generation=0;
struct Wrapper {
 bool tagged;int seq;std::map<std::string,int> ids;std::string bytes;
 Wrapper(bool t,int offset):tagged(t),seq(++generation){for(int i=0;i<offset;++i)ids[std::string(i+1,'x')]=i;}
 bool isUsingTaggedFormat(){return tagged;}
 void integer(int v){bytes.append(reinterpret_cast<const char*>(&v),4);}
 void Write(const char* name,int& hint,int& saved,int value){
  if(tagged){
   if(saved!=seq){
    if(!ids.count(name)){int id=(int)ids.size();ids[name]=id;integer(-1);integer(id);integer((int)std::strlen(name));bytes+=name;}
    hint=ids[name];saved=seq;
   }
   integer(hint);
  }
  integer(value);
 }
};
struct FDataStreamBase{Wrapper* wrapper;bool enabled;};
namespace BackgroundAutoSaveTransport {
 int calls=0;
 bool active(const void* p){return static_cast<const FDataStreamBase*>(p)->enabled;}
 void write(const void* p,int rows,const int* ids,const C2CUnitCombatEntry* entries,unsigned count){
  ++calls;Wrapper& out=*static_cast<const FDataStreamBase*>(p)->wrapper;unsigned at=0;
  for(int row=rows-1;row>=0;--row){
   int values[7]={0};
   if(at<count&&entries[at].combat==row){for(int f=0;f<7;++f)if(entries[at].mask&(1u<<f))values[f]=entries[at].values[f];++at;}
   for(int f=0;f<7;++f){out.integer(ids[f]);out.integer(values[f]);}
  }
  assert(at==count);
 }
}
#define WRAPPER_WRITE_DECORATED(w,c,v,n) {static int hint=0,seq=-1;(w).Write(c "::" n,hint,seq,v);}
struct Unit {
 std::map<UnitCombatTypes,UnitCombatKeyedInfo> m_unitCombatKeyedInfo;int lookups;
 Unit():lookups(0){}
 const UnitCombatKeyedInfo* findUnitCombatKeyedInfo(int combat){++lookups;std::map<int,UnitCombatKeyedInfo>::iterator it=m_unitCombatKeyedInfo.find(combat);return it==m_unitCombatKeyedInfo.end()?NULL:&it->second;}
 void baseline(Wrapper& wrapper,FDataStreamBase* pStream){
'''+original+r'''
 }
 void candidate(Wrapper& wrapper,FDataStreamBase* pStream){
'''+current+r'''
 }
};
int main(){
 const int counts[]={0,1,2,7,513,65537};int cases=0;
 for(int c=0;c<6;++c)for(int tagged=0;tagged<2;++tagged)for(int enabled=0;enabled<2;++enabled)for(int offset=0;offset<2;++offset){
  GC.count=counts[c];Wrapper a(tagged,offset*13),b(tagged,offset*13);
  FDataStreamBase sa={&a,false},sb={&b,enabled!=0};Unit u;
  UnitCombatKeyedInfo values;values.m_iHealUnitCombatTypeVolume=INT_MIN;values.m_iHealUnitCombatTypeAdjacentVolume=INT_MAX;
  values.m_iTrapImmunityUnitCombatCount=-1;values.m_iTargetUnitCombatCount=17;values.m_iExtraTrapDisableUnitCombatType=-700;
  values.m_iExtraTrapAvoidanceUnitCombatType=0;values.m_iExtraTrapTriggerUnitCombatType=INT_MAX;
  u.m_unitCombatKeyedInfo[-1]=values;u.m_unitCombatKeyedInfo[GC.count+5]=values;
  if(GC.count){u.m_unitCombatKeyedInfo[0]=values;u.m_unitCombatKeyedInfo[GC.count-1]=values;u.m_unitCombatKeyedInfo[GC.count/2]=values;}
  Unit v=u;BackgroundAutoSaveTransport::calls=0;
  for(int repeat=0;repeat<2;++repeat){u.baseline(a,&sa);v.candidate(b,&sb);}
  assert(a.bytes==b.bytes);
  bool compact=tagged&&enabled&&GC.count>1&&GC.count<=C2C_MAX_COMBAT_ROWS;
  assert(BackgroundAutoSaveTransport::calls==(compact?2:0));
  assert(v.lookups==(compact?2:2*GC.count));
  ++cases;
 }
 std::printf("PASS %d extracted unit-writer comparisons: dense fallback, dictionary IDs/order, empty/single/large tables, all modifiers and one-lookup compact capture\n",cases);
}
'''
    source=args.output/'unit-combat.cpp';source.write_text(cpp)
    cc=ROOT/'Build/PerformanceFinalClang23_2026-11-25/llvm/bin/clang-cl.exe'
    assert 'clang version 23.1.6' in subprocess.check_output([str(cc),'--version'],text=True)
    vc=ROOT/'Build/OpenCiv4/deps/msvc/VC/Tools/MSVC/14.44.35207';kits=ROOT/'Build/OpenCiv4/deps/msvc/Windows Kits/10';ver='10.0.26100.0'
    exe=args.output/'unit-combat.exe'
    command=[str(cc),'/nologo','/W0','/O2','/MT','/EHsc','/std:c++14','/clang:-fuse-ld=lld','/I'+str(vc/'include')]
    command+=['/I'+str(kits/'Include'/ver/p) for p in ('ucrt','shared','um')]
    command += [str(source.resolve()),'/Fe'+str(exe.resolve()),'/Fo'+str((args.output/'unit-combat.obj').resolve()),'/link','/LIBPATH:'+str(vc/'lib/x64')]
    command+=['/LIBPATH:'+str(kits/'Lib'/ver/p/'x64') for p in ('ucrt','um')]
    subprocess.run(command,cwd=ROOT,check=True);subprocess.run([str(exe.resolve())],check=True)

if __name__=='__main__':main()
