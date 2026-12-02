// Current AI_techBuildingValue body is inserted by AiTechBuildingValueTest.py.
#include <vadefs.h>
#undef __crt_va_start
#define __crt_va_start(ap, param) __builtin_va_start(ap, param)
#undef __crt_va_arg
#define __crt_va_arg(ap, type) __builtin_va_arg(ap, type)
#undef __crt_va_end
#define __crt_va_end(ap) __builtin_va_end(ap)
#include <algorithm>
#include <array>
#include <functional>
#include <cstdint>
#include <climits>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#define CHECK(x) do {if(!(x)){std::puts("FAIL: " #x);std::exit(1);}}while(0)
#define PROFILE_FUNC()
#define foreach_(decl,items) for(decl:items)
extern "C" void __ubsan_handle_add_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed addition overflow");std::exit(2);}
extern "C" void __ubsan_handle_sub_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed subtraction overflow");std::exit(2);}
extern "C" void __ubsan_handle_mul_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: signed multiplication overflow");std::exit(2);}
extern "C" void __ubsan_handle_divrem_overflow(void*,uintptr_t,uintptr_t) {std::puts("FAIL: invalid signed division");std::exit(2);}
using std::bind;using std::placeholders::_1;
namespace algo {template<class C,class P>int count_if(const C& items,P predicate){return int(std::count_if(items.begin(),items.end(),predicate));}}
typedef int TechTypes;typedef int BuildingTypes;typedef int CommerceTypes;typedef int YieldTypes;
enum {COMMERCE_CULTURE=2,NUM_COMMERCE_TYPES=4,NUM_YIELD_TYPES=3};
typedef std::pair<int,std::array<int,4> > TechCommerceArray;
typedef std::pair<int,std::array<int,3> > TechArray;
// @FOCUS_FLAGS@
#define BUILDING_VALUE_TO_TECH_BUILDING_VALUE_MULTIPLIER @MULTIPLIER@
struct BuildingInput {
 int ever,required,kind,maxed,constructible,culture,perPop;
 int rawCommerce[4],rawYield[3],commerceModifiers[4],yieldModifiers[3],specialists[2];
};
struct CvBuildingInfo {
 BuildingInput data;
 std::vector<TechCommerceArray> commerceChanges,commerceModifiers;
 std::vector<TechArray> yieldChanges,yieldModifiers;
 const wchar_t* getDescription()const{return L"Test";}
 int getCommerceChange(int)const{return data.culture;}
 int getCommercePerPopChange(int)const{return data.perPop;}
 const std::vector<TechCommerceArray>& getTechCommerceChanges100()const{return commerceChanges;}
 const std::vector<TechCommerceArray>& getTechCommerceModifiers()const{return commerceModifiers;}
 const std::vector<TechArray>& getTechYieldChanges100()const{return yieldChanges;}
 const std::vector<TechArray>& getTechYieldModifiers()const{return yieldModifiers;}
 int getTechSpecialistChange(int tech,int index)const{CHECK(tech==1);return data.specialists[index];}
};
std::vector<CvBuildingInfo> buildings;
bool isTechRequiredForBuilding(int tech,int b){CHECK(tech==1);return buildings[b].data.required!=0;}
bool isWorldWonder(int b){return buildings[b].data.kind==1;}
bool isTeamWonder(int b){return buildings[b].data.kind==2;}
bool isNationalWonder(int b){return buildings[b].data.kind==3;}
bool isLimitedWonder(int b){return buildings[b].data.kind!=0;}
struct Game {
 bool canEverConstruct(int b)const{return buildings[b].data.ever!=0;}
 bool isBuildingMaxedOut(int b)const{return buildings[b].data.maxed!=0;}
};
struct Tech {const wchar_t* getDescription()const{return L"Test tech";}};
struct Globals {
 Game getGame()const{return Game();}
 int getNumBuildingInfos()const{return int(buildings.size());}
 int getNumSpecialistInfos()const{return 2;}
 const CvBuildingInfo& getBuildingInfo(int b)const{return buildings[b];}
 Tech getTechInfo(int)const{return Tech();}
} GC;
struct CvCity {
 std::vector<int> canBuild,probability,owned,score;
 int cacheCalls,evaluations;
 CvCity():cacheCalls(0),evaluations(0){}
 bool canConstruct(int b,bool,bool,bool,bool,bool,int tech,int* chance){CHECK(tech==1);*chance=probability[b];return canBuild[b]!=0;}
 void populateCanTrainCache(bool async){CHECK(!async);++cacheCalls;}
 int AI_buildingValue(int b,int flags,bool forTech){CHECK(flags!=0 && forTech);++evaluations;return score[b];}
 bool hasBuilding(int b)const{return owned[b]!=0;}
};
int gPlayerLogLevel=0;
void logBBAI(const char* format,...) {
 if(std::strstr(format,"is modified"))CHECK(std::strstr(format,"%I64d")!=NULL);
}
void logAiEvaluations(int,const char* format,...) {CHECK(std::strstr(format,"%I64d")!=NULL);}
struct CvPlayerAI {
 std::vector<CvCity*> cityList;int commerce[4],yields[3];
 const std::vector<CvCity*>& cities()const{return cityList;}
 int getID()const{return 0;}
 const wchar_t* getCivilizationDescription(int)const{return L"Test player";}
 int getNumCities()const{return int(cityList.size());}
 bool canConstruct(int b)const{return buildings[b].data.constructible!=0;}
 int getCommerceRate(int type)const{return commerce[type];}
 int calculateTotalYield(int type)const{return yields[type];}
 int AI_techBuildingValue(TechTypes,int,bool&);
};
// @PRODUCTION_FUNCTION@
struct Header {int cities,buildings,commerce[4],yields[3],expected,wonder,evaluations;};
template<size_t N>std::vector<std::pair<int,std::array<int,N> > > changes(const int* values) {
 std::array<int,N> first,other,duplicate;
 for(size_t i=0;i<N;++i){first[i]=values[i];other[i]=12345;duplicate[i]=-54321;}
 // Ignore unrelated technologies and stop after the first matching entry.
 return {{2,other},{1,first},{1,duplicate}};
}
void readVector(FILE* file,std::vector<int>& values,int count) {
 values.resize(count);CHECK(std::fread(values.data(),sizeof(int),count,file)==size_t(count));
}
int wmain(int argc,wchar_t** argv) {
 static_assert(sizeof(void*)==4,"x86 tests required");
 static_assert(sizeof(Header)==48,"Header packing");
 static_assert(sizeof(BuildingInput)==92,"Building packing");
 CHECK(argc==2);FILE* file=_wfopen(argv[1],L"rb");CHECK(file!=NULL);
 Header h;unsigned count=0;
 while(std::fread(&h,sizeof(h),1,file)==1) {
  CHECK(h.cities>=0 && h.cities<=64 && h.buildings>=0 && h.buildings<=8);
  buildings.clear();buildings.resize(h.buildings);
  for(auto& b:buildings) {
   CHECK(std::fread(&b.data,sizeof(b.data),1,file)==1);
   b.commerceChanges=changes<4>(b.data.rawCommerce);b.yieldChanges=changes<3>(b.data.rawYield);
   b.commerceModifiers=changes<4>(b.data.commerceModifiers);b.yieldModifiers=changes<3>(b.data.yieldModifiers);
  }
  std::vector<CvCity> cities(h.cities);CvPlayerAI player;
  std::memcpy(player.commerce,h.commerce,sizeof(h.commerce));std::memcpy(player.yields,h.yields,sizeof(h.yields));
  for(auto& city:cities) {
   readVector(file,city.canBuild,h.buildings);readVector(file,city.probability,h.buildings);
   readVector(file,city.owned,h.buildings);readVector(file,city.score,h.buildings);
   player.cityList.push_back(&city);
  }
  for(int logging:{0,4}) {
   gPlayerLogLevel=logging;
   for(auto& city:cities){city.evaluations=city.cacheCalls=0;}
   bool wonder=true;
   int result=player.AI_techBuildingValue(1,1,wonder);
   if(result!=h.expected || wonder!=(h.wonder!=0)) {
    std::fprintf(stderr,"FAIL: scenario %u logging %d: score %d expected %d; wonder %d expected %d\n",count,logging,result,h.expected,int(wonder),h.wonder);
    std::exit(1);
   }
   int evaluations=0,caches=0;
   for(auto& city:cities){evaluations+=city.evaluations;caches+=city.cacheCalls;}
   CHECK(evaluations==h.evaluations && caches==h.evaluations);
  }
  ++count;
 }
 CHECK(!std::ferror(file) && count==@SCENARIOS@);std::fclose(file);
 std::puts("PASS full current x86 AI_techBuildingValue: exact scores, wonder flags, representative evaluations and logging modes without signed overflow");
}
