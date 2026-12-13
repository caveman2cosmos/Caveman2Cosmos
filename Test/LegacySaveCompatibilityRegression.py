"""Exercise production tagged readers/writers with old and new serialized fixtures.

These are native x86 serialization fixtures, not complete Civ4 save containers.
Full save/load checks belong to the separate in-game verification.
"""
import re
import subprocess
import sys

import NativeRegression as nr


def run(research_only=False, negative=False):
    root = nr.ROOT
    src = root / 'Sources'
    wrapper = (src / 'CvTaggedSaveFormatWrapper.cpp').read_text('utf-8')
    header = (src / 'CvTaggedSaveFormatWrapper.h').read_text('utf-8')
    old = subprocess.check_output(['git', 'show', '8772eab2e:Sources/CvTaggedSaveFormatWrapper.cpp'], cwd=root).decode('utf-8')
    enums = header[header.index('typedef enum'):header.index('#define SAVE_VALUE_ANY')]
    enums += '\n#define SAVE_VALUE_ANY ((SaveValueType)-1)\n'
    packed = wrapper[wrapper.index('#define VAR 2'):wrapper.index('#pragma pack(pop)') + len('#pragma pack(pop)')]
    functions = [
        'bool\nCvTaggedSaveFormatWrapper::Expect(',
        'bool CvTaggedSaveFormatWrapper::hasElement(',
        'void CvTaggedSaveFormatWrapper::ReadClassEnum(const char* name, RemappedClassType classType, int* value',
        'void CvTaggedSaveFormatWrapper::ReadClassArray(const char* name, RemappedClassType classType, int count, int values[]',
        'void CvTaggedSaveFormatWrapper::ReadClassArray(const char* name, RemappedClassType classType, int count, uint64_t values[]',
        'void CvTaggedSaveFormatWrapper::ReadClassArray(const char* name, RemappedClassType classType, int count, bool values[]',
        'void\nCvTaggedSaveFormatWrapper::WriteClassArray(const char* name, int& idHint, int& idSeq, RemappedClassType classType, int count, const int values[]',
        'void CvTaggedSaveFormatWrapper::WriteClassArray(const char* name, int& idHint, int& idSeq, RemappedClassType classType, int count, const uint64_t values[]',
        'void\nCvTaggedSaveFormatWrapper::WriteClassArray(const char* name, int& idHint, int& idSeq, RemappedClassType classType, int count, const bool values[]',
        'void\nCvTaggedSaveFormatWrapper::SkipElement(const char* name',
        'void\nCvTaggedSaveFormatWrapper::SkipElement()',
        'void CvTaggedSaveFormatWrapper::ConsumeBytes(',
        'char*\nCvTaggedSaveFormatWrapper::NormalizeName(',
        'void\nCvTaggedSaveFormatWrapper::RemoveArrayIndices(',
        'void CvTaggedSaveFormatWrapper::ReadStartObject(',
        'void CvTaggedSaveFormatWrapper::ReadEndObject(',
        'void\nCvTaggedSaveFormatWrapper::ReadObjectDelimiter(',
    ]
    actual = '\n'.join(nr.function(wrapper, signature) for signature in functions)
    baseline = nr.function(old, functions[4]).replace('CvTaggedSaveFormatWrapper::', 'BaselineWrapper::', 1)
    macro_names = ('WRAPPER_READ_CLASS_ARRAY_DECORATED', 'WRAPPER_WRITE_CLASS_ARRAY_DECORATED',
                   'WRAPPER_READ_DECORATED', 'WRAPPER_READ', 'WRAPPER_SKIP_ELEMENT',
                   'WRAPPER_READ_ARRAY_DECORATED', 'WRAPPER_READ_CLASS_ARRAY_ALLOW_MISSING',
                   'WRAPPER_READ_OBJECT_START', 'WRAPPER_READ_OBJECT_END',
                   'WRAPPER_READ_CLASS_ENUM_DECORATED_ALLOW_MISSING')
    macros = '\n'.join(line for line in header.splitlines()
                       if re.match(r'#define\s+(?:' + '|'.join(macro_names) + r')\(', line))
    team = (src / 'CvTeam.cpp').read_text('utf-8')
    read_a = team.index('\tif (wrapper.isUsingTaggedFormat())', team.index('GC.getNumBuildingInfos(), m_paiObsoleteBuildingCount);', team.index('void CvTeam::read(')))
    read_b = team.index('\n\tWRAPPER_READ_CLASS_ARRAY(wrapper, "CvTeam", REMAPPED_CLASS_TYPE_TECHS, GC.getNumTechInfos(), m_paiTechCount);', read_a)
    research_read = team[read_a:read_b]
    write_a = team.index('\tWRAPPER_WRITE_CLASS_ARRAY_DECORATED(wrapper, "CvTeam", REMAPPED_CLASS_TYPE_TECHS, GC.getNumTechInfos(), reinterpret_cast<uint64_t*>(m_paiResearchProgress), "m_paiResearchProgress");')
    research_write = team[write_a:team.index('\n', write_a)]
    city = (src / 'CvCity.cpp').read_text('utf-8')
    a = city.index('\tm_vReligiouslyDisabledBuildings.clear();\n\tif (wrapper.hasElement(')
    city_read = city[a:city.index('\n\tWRAPPER_READ(wrapper, "CvCity", &m_iPrioritySpecialist);', a)]
    player = (src / 'CvPlayer.cpp').read_text('utf-8')
    a = player.index('\t\tif (wrapper.isUsingTaggedFormat())', player.index('WRAPPER_READ(wrapper, "CvPlayer", &m_iNumCivicsSwitched);'))
    obsolete_rows = player[a:player.index('\n\t\tWRAPPER_READ_CLASS_ARRAY_ALLOW_MISSING', a)]
    a = player.index('\t\tif (wrapper.isUsingTaggedFormat())', player.index('WRAPPER_READ(wrapper, "CvPlayer", &m_iCorporationSpreadModifier);'))
    tax_read = player[a:player.index('\n\t\tWRAPPER_READ(wrapper, "CvPlayer", &m_iCityLimit);', a)]
    tax_read += '\n\t\tWRAPPER_READ(wrapper, "CvPlayer", &m_iCorporateMaintenance);\n\t\tm_iCorporateMaintenance += legacyCorporateTaxIncome;'
    game = (src / 'CvGame.cpp').read_text('utf-8')
    a = game.index('\tm_aPlotExtraYields.clear();', game.index('void CvGame::read('))
    game_read = game[a:game.index('\n\t{\n\t\tunsigned int iSize;\n\t\tm_mapVoteSourceReligions.clear();', a)]
    a = game.index('\n\t{\n\t\tunsigned int iSize;\n\t\tm_aeInactiveTriggers.clear();', a)
    trigger_read = game[a:game.index('\n\t// Get the active player information', a)]
    extra_header = (src / 'CvStructs.h').read_text('utf-8')
    a = extra_header.index('struct PlotExtraYield')
    extra_struct = extra_header[a:extra_header.index('\n};', a) + 3]
    extra_read = nr.function((src / 'CvStructs.cpp').read_text('utf-8'), 'void PlotExtraYield::read(')
    extra_get = nr.function(game, 'int CvGame::getPlotExtraYield(').replace('CvGame::', 'Game::', 1)
    ai = (src / 'CvPlayerAI.cpp').read_text('utf-8')
    a = ai.index('\t\tfor (int i = 0; i < MAX_PC_PLAYERS; i++)', ai.index('void CvPlayerAI::read('))
    # The first MAX_PC_PLAYERS loop reads the memory rows after all contact rows.
    b = ai.index('\n\t\t}', ai.index('while (wrapper.hasElement("CvPlayerAI::m_aaiMemoryCount[i]"', a)) + len('\n\t\t}')
    memory_read = ai[a:b]
    a = ai.index('\n\t\t{\n\t\t\tfor (int iMap = 0; iMap < NUM_MAPS; iMap++)', b)
    city_sites_read = ai[a:ai.index('\n\t\tWRAPPER_READ_CLASS_ARRAY(wrapper, "CvPlayerAI", REMAPPED_CLASS_TYPE_UNITS', a)]
    plot = (src / 'CvPlot.cpp').read_text('utf-8')
    a = plot.index('\t// @SAVEBREAK EVALUATE', plot.index('void CvPlot::read('))
    progress_read = plot[a:plot.index('\n\t// SAVEBREAK@', a)]
    code = r'''
// MSVC's address-based x86 va_start is not portable to Clang's optimizer.
// The DLL's legacy header overlay applies the same compiler-backed definition.
#include <vadefs.h>
#undef __crt_va_start_a
#define __crt_va_start_a(ap,v) __builtin_va_start(ap,v)
#include <algorithm>
#include <climits>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <memory>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>
#define PROFILE_FUNC()
#define PROFILE_EXTRA_FUNC()
#define DEBUG_TRACE2(...)
#define DEBUG_TRACE3(...)
#define DEBUG_TRACE4(...)
#define CHECK(x) do {if(!(x))throw std::runtime_error(#x);}while(0)
#define FAssert(x) CHECK(x)
#define MAX_INT INT_MAX
#define MIN_INT INT_MIN
#define SAFE_DELETE(p) do{delete p;p=NULL;}while(0)
#define SAFE_DELETE_ARRAY(p) do{delete[]p;p=NULL;}while(0)
namespace bst {template<class T>using scoped_array=std::unique_ptr<T[]>;}
struct CvString:std::string {
 using std::string::string;
 static CvString format(const char*,const char*){return CvString("incompatible class");}
};
typedef std::wstring CvWString;
''' + enums + packed + r'''
struct DictionaryEntry {std::string m_name;SaveValueType m_type;};
struct EnumInfo {int m_id;bool m_lookedUp;std::string m_szType;};
struct Globals {
 int techs=0,buildings=0,builds=0;
 int getNumTechInfos()const{return techs;}
 int getNumBuildingInfos()const{return buildings;}
 int getNumBuildInfos()const{return builds;}
 int getInfoTypeForString(const std::string&,bool){return -1;}
} GC;
struct Stream {
 std::vector<uint8_t> bytes;size_t pos=0;
 template<class T>void append(T value){const uint8_t*p=reinterpret_cast<const uint8_t*>(&value);bytes.insert(bytes.end(),p,p+sizeof(T));}
 template<class T>void Read(T*p){Read(sizeof(T),reinterpret_cast<uint8_t*>(p));}
 template<class T>void Read(int n,T*p){CHECK(n>=0);Read(n*sizeof(T),reinterpret_cast<uint8_t*>(p));}
 void Read(int n,uint8_t*p){CHECK(n>=0&&pos+size_t(n)<=bytes.size());if(n)memcpy(p,&bytes[pos],n);pos+=n;}
 template<class T>void Write(T value){append(value);}
 template<class T>void Write(int n,const T*p){CHECK(n>=0);for(int i=0;i<n;++i)append(p[i]);}
 void Write(int n,const uint8_t*p){CHECK(n>=0);if(n)bytes.insert(bytes.end(),p,p+n);}
 char*ReadString(){throw std::runtime_error("unexpected string");}
 wchar_t*ReadWideString(){throw std::runtime_error("unexpected wide string");}
 template<class T>void ReadString(T&){throw std::runtime_error("unexpected string");}
};
struct CvTaggedSaveFormatWrapper {
 Stream*m_stream;bool m_useTaggedFormat=true,m_bReadNextElementHeader=false,m_delimiterIsStart=false;
 int m_iNextElementNameId=0,m_iNextElementType=0,m_nestingDepth=0,m_streamNestingDepth=0;
 bool m_inUse=false;CvString m_delimiterName;
 static CvTaggedSaveFormatWrapper*current;
 static CvTaggedSaveFormatWrapper&getSaveFormatWrapper(){return *current;}
 std::vector<DictionaryEntry>m_idDictionary;
 std::vector<EnumInfo>m_enumMaps[NUM_REMAPPED_TYPES];
 explicit CvTaggedSaveFormatWrapper(Stream&s):m_stream(&s){current=this;}
 void AttachToStream(Stream*s){m_stream=s;}
 bool isUsingTaggedFormat()const{return m_useTaggedFormat;}
 void mapping(RemappedClassType type,const std::vector<int>&ids){m_enumMaps[type].clear();for(int id:ids)m_enumMaps[type].push_back({id,true,"fixture"});}
 int getNumClassEnumValues(RemappedClassType type)const{return int(m_enumMaps[type].size());}
 int getNewClassEnumValue(RemappedClassType type,int old,bool allowMissing=false){if(old==-1)return -1;CHECK(old>=0&&old<int(m_enumMaps[type].size()));int id=m_enumMaps[type][old].m_id;CHECK(allowMissing||id!=-1);return id;}
 char*NormalizeName(const char*name);
 void RemoveArrayIndices(char*,char*);
 int getId(const char*name,int&,int&,SaveValueType type,bool){
  std::string canonical=NormalizeName(name);
  for(size_t i=0;i<m_idDictionary.size();++i)if(m_idDictionary[i].m_name==canonical&&m_idDictionary[i].m_type==type)return int(i);
  m_idDictionary.push_back({canonical,type});return int(m_idDictionary.size()-1);
 }
 template<class T>void scalar(const char*name,T value,SaveValueType type){int hint=0,seq=0;m_stream->append(getId(name,hint,seq,type,true));m_stream->append(value);}
 template<class T>void array(const char*name,const std::vector<T>&values,SaveValueType type){int hint=0,seq=0;m_stream->append(getId(name,hint,seq,type,true));m_stream->append(int(values.size()));for(T v:values)m_stream->append(v);}
 template<class T>void classArray(const char*name,RemappedClassType type,const std::vector<T>&values){int hint=0,seq=0;WriteClassArray(name,hint,seq,type,int(values.size()),values.empty()?nullptr:values.data());}
 void Read(const char*name,int*p){if(!m_useTaggedFormat||Expect(name,SAVE_VALUE_TYPE_INT))m_stream->Read(p);}
 void Read(const char*name,unsigned int*p){if(!m_useTaggedFormat||Expect(name,SAVE_VALUE_TYPE_UNSIGNED_INT))m_stream->Read(p);}
 void Read(const char*name,short*p){if(!m_useTaggedFormat||Expect(name,SAVE_VALUE_TYPE_SHORT))m_stream->Read(p);}
 void Read(const char*name,int64_t*p){if(!m_useTaggedFormat||Expect(name,SAVE_VALUE_TYPE_LONG_LONG))m_stream->Read(p);}
 void Read(const char*name,int n,short*p){if(!m_useTaggedFormat)m_stream->Read(n,p);else if(Expect(name,SAVE_VALUE_TYPE_SHORT_ARRAY)){int count;m_stream->Read(&count);CHECK(count==n);m_stream->Read(n,p);}}
 void ReadArray(const char*name,int n,int*p){if(!m_useTaggedFormat)m_stream->Read(n,p);else if(Expect(name,SAVE_VALUE_TYPE_INT_ARRAY)){int count;m_stream->Read(&count);CHECK(count<=n&&count>=0);m_stream->Read(count,p);}}
 void ReadDictionaryElement(){throw std::runtime_error("unexpected dictionary entry");}
 void ReadClassMap(){throw std::runtime_error("unexpected class map");}
 void ReadObjectDelimiter();
 void ReadStartObject(const char*);void ReadEndObject();
 void delimiter(bool start){m_stream->append(int(SAVE_ELEMENT_ID_OBJECT_DELIMITER));m_stream->append(start);m_stream->append(uint8_t(0));}
 void HandleIncompatibleSave(const char*){throw std::runtime_error("incompatible save");}
 void HandleRecoverableIncompatibleSave(const char*){throw std::runtime_error("missing class");}
 bool Expect(const char*,SaveValueType);
 bool hasElement(const char*,SaveValueType);
 void ReadClassEnum(const char*,RemappedClassType,int*,bool=false);
 void ReadClassArray(const char*,RemappedClassType,int,int[],bool=false,bool=false);
 void ReadClassArray(const char*,RemappedClassType,int,uint64_t[]);
 void ReadClassArray(const char*,RemappedClassType,int,bool[],bool=false,bool=false);
 void WriteClassArray(const char*,int&,int&,RemappedClassType,int,const int[]);
 void WriteClassArray(const char*,int&,int&,RemappedClassType,int,const uint64_t[]);
 void WriteClassArray(const char*,int&,int&,RemappedClassType,int,const bool[]);
 void SkipElement(const char*,SaveValueType);
 void SkipElement();void ConsumeBytes(int)const;
};
''' + actual + r'''
CvTaggedSaveFormatWrapper*CvTaggedSaveFormatWrapper::current=nullptr;
struct BaselineWrapper:CvTaggedSaveFormatWrapper {
 using CvTaggedSaveFormatWrapper::CvTaggedSaveFormatWrapper;
 using CvTaggedSaveFormatWrapper::ReadClassArray;
 void ReadClassArray(const char*,RemappedClassType,int,uint64_t[]);
};
''' + baseline + '\n' + macros + r'''
#define WRAPPER_READ_ARRAY_ALLOW_TRUNCATE(w,c,n,p) w.ReadArray(c "::" #p,n,p)
struct Team {
 std::vector<int64_t>values;int64_t*m_paiResearchProgress;
 Team(int n):values(n,0),m_paiResearchProgress(n?values.data():nullptr){GC.techs=n;}
 void read(CvTaggedSaveFormatWrapper&wrapper){
''' + research_read + r'''
 }
 void write(CvTaggedSaveFormatWrapper&wrapper){
''' + research_write + r'''
 }
};
struct City {
 std::vector<short>m_vReligiouslyDisabledBuildings;
 void read(CvTaggedSaveFormatWrapper&wrapper){
''' + city_read + r'''
 }
};
void readObsoleteRows(CvTaggedSaveFormatWrapper&wrapper){
''' + obsolete_rows + r'''
}
enum {MAX_PC_PLAYERS=3,NUM_MEMORY_TYPES=2};
struct PlayerAI {
 int m_aaiMemoryCount[MAX_PC_PLAYERS][NUM_MEMORY_TYPES]={{0}};
 void read(CvTaggedSaveFormatWrapper&wrapper){
''' + memory_read + r'''
 }
};
struct Plot {
 int*m_paiBuildProgress=nullptr;
 ~Plot(){delete[]m_paiBuildProgress;}
 void read(CvTaggedSaveFormatWrapper&wrapper){int iCount=0;
''' + progress_read + r'''
 }
};
struct TaxPlayer {
 int64_t m_iCorporateMaintenance=0;
 void read(CvTaggedSaveFormatWrapper&wrapper){int legacyCorporateTaxIncome=0;
''' + tax_read + r'''
 }
};
typedef Stream FDataStreamBase;
typedef int YieldTypes;
enum {NUM_YIELD_TYPES=3};
#define foreach_(decl,range) for(decl:range)
''' + extra_struct + '\n' + extra_read + r'''
struct Game {
 std::vector<PlotExtraYield>m_aPlotExtraYields;
 std::vector<int>m_aeInactiveTriggers;
 typedef int EventTriggerTypes;
 void read(FDataStreamBase*pStream){CvTaggedSaveFormatWrapper&wrapper=CvTaggedSaveFormatWrapper::getSaveFormatWrapper();
''' + game_read + r'''
 }
 int getPlotExtraYield(int,int,YieldTypes)const;
 void readTriggers(CvTaggedSaveFormatWrapper&wrapper){
''' + trigger_read + r'''
 }
};
''' + extra_get + r'''
int cases=0,baselineRejected=0;
void sentinel(CvTaggedSaveFormatWrapper&w){w.scalar("next",713,SAVE_VALUE_TYPE_INT);}
void end(CvTaggedSaveFormatWrapper&w){int next=0;w.Read("next",&next);if(next!=713)std::cout<<"case="<<cases<<" pos="<<w.m_stream->pos<<" next-id="<<w.m_iNextElementNameId<<" type="<<w.m_iNextElementType<<std::endl;CHECK(next==713);CHECK(w.m_stream->pos==w.m_stream->bytes.size());++cases;}
void research(){
 for(int mode=0;mode<3;++mode){
  Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_TECHS,{2,0});
  const char*name=mode==1?"CvTeam::paiResearchProgress32":"CvTeam::m_paiResearchProgress";
  if(mode==2)w.classArray(name,REMAPPED_CLASS_TYPE_TECHS,std::vector<uint64_t>{(uint64_t(1)<<48)+7,UINT64_C(2147483648)});
  else w.classArray(name,REMAPPED_CLASS_TYPE_TECHS,std::vector<int>{INT_MAX,123});
  sentinel(w);
  Stream before=s;BaselineWrapper broken(before);broken.m_idDictionary=w.m_idDictionary;broken.mapping(REMAPPED_CLASS_TYPE_TECHS,{2,0});uint64_t wrong[4]={0};
  broken.ReadClassArray(name,REMAPPED_CLASS_TYPE_TECHS,4,wrong);CHECK(wrong[2]==0&&before.pos<before.bytes.size());++baselineRejected;
  Team t(4);t.read(w);CHECK(t.values[0]==(mode==2?INT64_C(2147483648):123));CHECK(t.values[1]==0&&t.values[3]==0);CHECK(t.values[2]==(mode==2?(INT64_C(1)<<48)+7:INT_MAX));end(w);
  // A new save uses the actual current writer and reloads with no legacy field.
  Stream saved;CvTaggedSaveFormatWrapper now(saved);now.mapping(REMAPPED_CLASS_TYPE_TECHS,{0,1,2,3});t.write(now);sentinel(now);
  CHECK(now.m_idDictionary[0].m_type==SAVE_VALUE_TYPE_CLASS_UNSIGNED_LONG_LONG_ARRAY);
  Team reloaded(4);reloaded.read(now);CHECK(reloaded.values==t.values);end(now);
 }
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_TECHS,{0,1});sentinel(w);Team t(2);t.read(w);CHECK(t.values==std::vector<int64_t>({0,0}));end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_TECHS,{});w.classArray("CvTeam::m_paiResearchProgress",REMAPPED_CLASS_TYPE_TECHS,std::vector<uint64_t>{});sentinel(w);Team t(0);t.read(w);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.m_useTaggedFormat=false;s.append(uint64_t(17));s.append((uint64_t(1)<<48)+1);Team t(2);t.read(w);CHECK(t.values==std::vector<int64_t>({17,(INT64_C(1)<<48)+1}));CHECK(s.pos==s.bytes.size());++cases;}
}
void other(){
 for(bool absent:{false,true}){Stream s;CvTaggedSaveFormatWrapper w(s);if(!absent)w.scalar("CvCity::ReligiouslyDisabledBuildingsSize",short(0),SAVE_VALUE_TYPE_SHORT);sentinel(w);City c;c.m_vReligiouslyDisabledBuildings.push_back(3);c.read(w);CHECK(c.m_vReligiouslyDisabledBuildings.empty());end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);GC.buildings=2;w.mapping(REMAPPED_CLASS_TYPE_BUILDINGS,{-1,1});bool flags[]={true,true};int h=0,q=0;w.WriteClassArray("CvCity::m_pabReligiouslyDisabledBuilding",h,q,REMAPPED_CLASS_TYPE_BUILDINGS,2,flags);sentinel(w);City c;c.read(w);CHECK(c.m_vReligiouslyDisabledBuildings==std::vector<short>({1}));end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);sentinel(w);readObsoleteRows(w);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);GC.builds=4;w.mapping(REMAPPED_CLASS_TYPE_BUILDS,{2,0});w.array("CvPlot::m_paiBuildProgress",std::vector<short>{19,-3},SAVE_VALUE_TYPE_SHORT_ARRAY);sentinel(w);Plot p;p.read(w);CHECK(p.m_paiBuildProgress&&p.m_paiBuildProgress[2]==19);CHECK(p.m_paiBuildProgress[0]==0&&p.m_paiBuildProgress[1]==0&&p.m_paiBuildProgress[3]==0);end(w);}
 for(unsigned lists:{0u,1u,3u}){Stream s;CvTaggedSaveFormatWrapper w(s);for(unsigned m=0;m<lists;++m){w.scalar("CvPlayerAI::iSize",unsigned(1),SAVE_VALUE_TYPE_UNSIGNED_INT);w.scalar("CvPlayerAI::iCitySite",int(35+m),SAVE_VALUE_TYPE_INT);}sentinel(w);struct Sites{enum{NUM_MAPS=3};typedef unsigned uint;std::vector<int>m_aiAICitySites[NUM_MAPS];void read(CvTaggedSaveFormatWrapper&wrapper){
''' + city_sites_read + r'''
 }}sites;sites.read(w);for(unsigned m=0;m<3;++m)CHECK(sites.m_aiAICitySites[m]==(m<lists?std::vector<int>({int(35+m)}):std::vector<int>()));end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_EVENT_TRIGGERS,{-1,7});w.scalar("CvGame::InactiveTriggersCount",unsigned(2),SAVE_VALUE_TYPE_UNSIGNED_INT);for(int id:{0,1}){int h=0,q=0;s.append(w.getId("CvGame::InactiveTrigger",h,q,SAVE_VALUE_TYPE_CLASS_ENUM,true));s.append(int(REMAPPED_CLASS_TYPE_EVENT_TRIGGERS));s.append(id);}sentinel(w);Game g;g.readTriggers(w);CHECK(g.m_aeInactiveTriggers==std::vector<int>({7}));end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_LEADERHEADS,{2,0});w.scalar("personality",1,SAVE_VALUE_TYPE_INT);sentinel(w);int v=-1;w.ReadClassEnum("personality",REMAPPED_CLASS_TYPE_LEADERHEADS,&v);CHECK(v==0);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.scalar("personality",-1,SAVE_VALUE_TYPE_INT);sentinel(w);int v=7;w.ReadClassEnum("personality",REMAPPED_CLASS_TYPE_LEADERHEADS,&v);CHECK(v==-1);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_LEADERHEADS,{-1});w.scalar("personality",0,SAVE_VALUE_TYPE_INT);sentinel(w);int v=7;w.ReadClassEnum("personality",REMAPPED_CLASS_TYPE_LEADERHEADS,&v,true);CHECK(v==-1);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_LEADERHEADS,{1});int h=0,q=0;s.append(w.getId("personality",h,q,SAVE_VALUE_TYPE_CLASS_ENUM,true));s.append(int(REMAPPED_CLASS_TYPE_LEADERHEADS));s.append(0);sentinel(w);int v=-1;w.ReadClassEnum("personality",REMAPPED_CLASS_TYPE_LEADERHEADS,&v);CHECK(v==1);end(w);}
 for(int modern=0;modern<2;++modern){
  Stream s;CvTaggedSaveFormatWrapper w(s);GC.buildings=4;w.mapping(REMAPPED_CLASS_TYPE_BUILDINGS,{2,0});
  if(modern){w.scalar("CvCity::ReligiouslyDisabledBuildingsSize",short(1),SAVE_VALUE_TYPE_SHORT);w.scalar("CvCity::ReligiouslyDisabledBuildingsIndex",short(0),SAVE_VALUE_TYPE_SHORT);}
  else{int h=0,q=0;bool flags[]={true,false};w.WriteClassArray("CvCity::m_pabReligiouslyDisabledBuilding",h,q,REMAPPED_CLASS_TYPE_BUILDINGS,2,flags);}
  sentinel(w);City c;c.read(w);CHECK(c.m_vReligiouslyDisabledBuildings==std::vector<short>({2}));end(w);
 }
 {Stream s;CvTaggedSaveFormatWrapper w(s);GC.buildings=4;w.array("CvCity::m_pabReligiouslyDisabledBuilding",std::vector<bool>{false,true,false},SAVE_VALUE_TYPE_BOOL_ARRAY);sentinel(w);City c;c.read(w);CHECK(c.m_vReligiouslyDisabledBuildings==std::vector<short>({1}));end(w);}
 for(int tax:{0,17}){Stream s;CvTaggedSaveFormatWrapper w(s);if(tax)w.scalar("CvPlayer::m_iCorporateTaxIncome",tax,SAVE_VALUE_TYPE_INT);w.scalar("CvPlayer::m_iCorporateMaintenance",int64_t(20000),SAVE_VALUE_TYPE_LONG_LONG);sentinel(w);TaxPlayer p;p.read(w);CHECK(p.m_iCorporateMaintenance==20000+tax);end(w);}
 for(int rows=0;rows<4;++rows){Stream s;CvTaggedSaveFormatWrapper w(s);w.scalar("CvPlayer::iNumBuildingTypes",rows,SAVE_VALUE_TYPE_INT);for(int i=0;i<rows;++i){w.scalar("CvPlayer::eBuilding",i,SAVE_VALUE_TYPE_INT);w.scalar("CvPlayer::iConstructionCount",17+i,SAVE_VALUE_TYPE_INT);}sentinel(w);readObsoleteRows(w);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.array("CvPlayer::m_aiFreeCityCommerce",std::vector<int>{1,2,3,4},SAVE_VALUE_TYPE_INT_ARRAY);w.scalar("CvPlayer::m_iTraitDisplayCount",61,SAVE_VALUE_TYPE_INT);w.scalar("CvPlayer::m_iArrestingUnit",72,SAVE_VALUE_TYPE_INT);sentinel(w);w.SkipElement("CvPlayer::m_aiFreeCityCommerce",SAVE_VALUE_ANY);w.SkipElement("CvPlayer::m_iTraitDisplayCount",SAVE_VALUE_ANY);w.SkipElement("CvPlayer::m_iArrestingUnit",SAVE_VALUE_ANY);end(w);}
 for(int rows=MAX_PC_PLAYERS;rows<MAX_PC_PLAYERS+3;++rows){Stream s;CvTaggedSaveFormatWrapper w(s);for(int i=0;i<rows;++i)w.array("CvPlayerAI::m_aaiMemoryCount[i]",std::vector<int>{i+10,i+20},SAVE_VALUE_TYPE_INT_ARRAY);sentinel(w);PlayerAI p;p.read(w);for(int i=0;i<MAX_PC_PLAYERS;++i)CHECK(p.m_aaiMemoryCount[i][0]==i+10&&p.m_aaiMemoryCount[i][1]==i+20);end(w);}
 for(int mode=0;mode<4;++mode){Stream s;CvTaggedSaveFormatWrapper w(s);GC.builds=4;w.mapping(REMAPPED_CLASS_TYPE_BUILDS,{2,0});if(mode!=2)w.scalar("CvPlot::iConditional",2,SAVE_VALUE_TYPE_INT);if(mode==0)w.array("CvPlot::m_paiBuildProgress",std::vector<short>{17,-2},SAVE_VALUE_TYPE_SHORT_ARRAY);else if(mode!=3)w.classArray("CvPlot::m_paiBuildProgress",REMAPPED_CLASS_TYPE_BUILDS,std::vector<int>{17,-2});sentinel(w);Plot p;p.read(w);CHECK((p.m_paiBuildProgress?p.m_paiBuildProgress[2]:0)==(mode==3?0:17));for(int i:{0,1,3})CHECK(!p.m_paiBuildProgress||p.m_paiBuildProgress[i]==0);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);w.mapping(REMAPPED_CLASS_TYPE_TECHS,{0});w.classArray("unknown64",REMAPPED_CLASS_TYPE_TECHS,std::vector<uint64_t>{UINT64_MAX});sentinel(w);CHECK(w.hasElement("unknown64",SAVE_VALUE_TYPE_CLASS_UNSIGNED_LONG_LONG_ARRAY));CHECK(w.hasElement("unknown64",SAVE_VALUE_TYPE_CLASS_UNSIGNED_LONG_LONG_ARRAY));w.SkipElement("unknown64",SAVE_VALUE_ANY);end(w);}
 for(int count:{0,1,2}){Stream s;CvTaggedSaveFormatWrapper w(s);w.scalar("CvGame::PlotYieldCount",unsigned(count),SAVE_VALUE_TYPE_UNSIGNED_INT);for(int i=0;i<count;++i){w.delimiter(true);w.scalar("PlotExtraYield::m_iX",63+i,SAVE_VALUE_TYPE_INT);w.scalar("PlotExtraYield::m_iY",21,SAVE_VALUE_TYPE_INT);for(int v:{5,-2,7})w.scalar("PlotExtraYield::iYield",v+i,SAVE_VALUE_TYPE_INT);w.delimiter(false);}sentinel(w);Game g;g.read(&s);CHECK(int(g.m_aPlotExtraYields.size())==count);CHECK(g.getPlotExtraYield(63,21,0)==(count?5:0));if(count==2)CHECK(g.getPlotExtraYield(64,21,2)==8);end(w);}
 {Stream s;CvTaggedSaveFormatWrapper w(s);sentinel(w);Game g;g.m_aPlotExtraYields.push_back(PlotExtraYield());g.read(&s);CHECK(g.m_aPlotExtraYields.empty());end(w);}
}
int main(){try{research();if(!RESEARCH_ONLY)other();CHECK(baselineRejected==3);puts("PASS legacy/new tagged fixtures; actual enum IDs, packed layouts and production readers/writers");std::cout<<"cases="<<cases<<" baseline_rejected="<<baselineRejected<<std::endl;return 0;}catch(const std::exception&e){std::cout<<"FAILED: "<<e.what()<<std::endl;return 1;}}
'''
    code = '#define RESEARCH_ONLY ' + str(int(research_only)) + '\n' + code
    if negative:
        code = code.replace('else if (Expect(name, SAVE_VALUE_TYPE_CLASS_UNSIGNED_LONG_LONG_ARRAY))',
                            'else if (Expect("deliberately_wrong_tag", SAVE_VALUE_TYPE_CLASS_UNSIGNED_LONG_LONG_ARRAY))', 1)
    name = 'LegacySaveResearch' if research_only else 'LegacySaveCompatibility'
    if negative:
        name += 'Negative'
    try:
        nr.compile_and_run(code, name, architecture='x86')
    except subprocess.CalledProcessError as error:
        if negative and error.returncode == 1 and len(error.cmd) == 1:
            print('PASS: deliberately broken current-format reader rejected by the fixture.')
            return
        raise
    if negative:
        raise AssertionError('Negative control unexpectedly passed')


if __name__ == '__main__':
    run(negative='--negative-control' in sys.argv)
