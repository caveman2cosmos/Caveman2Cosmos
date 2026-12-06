"""Real map methods and owner-assignment hook against an independent scan."""
from NativeFixtureTest import ROOT, function, compile_and_run

map_source = (ROOT/'Sources/CvMap.cpp').read_text(encoding='utf-8-sig')
plot_source = (ROOT/'Sources/CvPlot.cpp').read_text(encoding='utf-8-sig')
game_source = (ROOT/'Sources/CvGame.cpp').read_text(encoding='utf-8-sig')
owner = function(plot_source, 'void CvPlot::setOwner(')
start = owner.index('m_eOwner = eNewValue;')
end = owner.index('setWorkingCityOverride(NULL);', start)
assignment = owner[start:end]
final = function(game_source, 'void CvGame::onFinalInitialized(')
initialization = function(final, 'for (int map = 0; map < NUM_MAPS; ++map)')
uninit = function(map_source, 'void CvMap::uninit(')
assert uninit.index('m_ownedPlotIndex.clear();') < uninit.index('SAFE_DELETE_ARRAY(m_pMapPlots)')
assert 'uninit();' in function(map_source, 'void CvMap::reset(')
assert 'reset(&defaultMapData);' in function(map_source, 'void CvMap::read(')
assert owner.count('updateOwnedPlotIndex(') == assignment.count('updateOwnedPlotIndex(') == 1
assert owner.index('GET_PLAYER(eNewValue).acquireCity(') < start
assert final.index('m_bFinalInitialized = true;') < final.index(initialization)
assert final.index(initialization) < final.index('doPreTurn0();')
assert 'm_ownedPlotIndex' not in function(map_source, 'void CvMap::write(')
assert 'm_ownedPlotIndex' not in function(map_source, 'void CvMap::read(')

fixture = r'''
#include <cassert>
#include <cstdio>
#include <vector>
#include <algorithm>
typedef int PlayerTypes;
enum { NO_PLAYER=-1, MAX_PLAYERS=8, NUM_MAPS=3 };
typedef int MapTypes;
#define FASSERT_BOUNDS(lo, hi, value) assert((value)>=(lo) && (value)<(hi))
#include "OwnedPlotIndex.h"
struct CvPlot {
 int m_eOwner, index;
 CvPlot() : m_eOwner(NO_PLAYER), index(0) {}
 int getOwner() const { return m_eOwner; }
 int getX() const { return index; }
 int getY() const { return 0; }
 void setOwner(int owner);
};
struct CvMap {
 OwnedPlotIndex m_ownedPlotIndex;
 std::vector<CvPlot> plots;
 int id;
 bool initialized;
 mutable long visits;
 CvMap() : id(0), initialized(false), visits(0) {}
 bool plotsInitialized() const { return initialized; }
 int getType() const { return id; }
 int numPlots() const { return (int)plots.size(); }
 int plotNum(int x, int y) const { assert(y==0); return x; }
 const CvPlot* plotByIndex(int i) const { ++visits; return &plots[i]; }
 void rebuildOwnedPlotIndex();
 const std::vector<int>& getOwnedPlotIndices(PlayerTypes player) const;
 void updateOwnedPlotIndex(const CvPlot&, PlayerTypes);
};
struct Globals {
 CvMap maps[NUM_MAPS];
 int active;
 Globals() : active(0) {}
 CvMap& getMap() { return maps[active]; }
 CvMap& getMapByIndex(int map) { return maps[map]; }
} GC;
void finishLoading() {
''' + initialization + r'''
}
void CvPlot::setOwner(int eNewValue) {
 if (m_eOwner == eNewValue) return;
 const int eOldOwner=m_eOwner;
''' + assignment + r'''
}
''' + '\n'.join(function(map_source, signature) for signature in (
    'void CvMap::rebuildOwnedPlotIndex(',
    'const std::vector<int>& CvMap::getOwnedPlotIndices(',
    'void CvMap::updateOwnedPlotIndex(')) + r'''
unsigned seed=7729;
int randomInt(int n) { seed=seed*1664525U+1013904223U; return (seed>>8)%n; }
long comparisons=0;
std::vector<int> reference(const CvMap& map, int player) {
 std::vector<int> result;
 for (int i=0; i<map.numPlots(); ++i)
  if (map.plots[i].getOwner()==player) result.push_back(i);
 return result;
}
void check(const CvMap& map) {
 const long before=map.visits;
 for (int player=0; player<MAX_PLAYERS; ++player) {
  if (map.getOwnedPlotIndices(player)!=reference(map, player)) {
   printf("Mismatch: map=%d player=%d comparison=%ld\n", map.id, player, comparisons);
   fflush(stdout);
   assert(false);
  }
  ++comparisons;
 }
 assert(map.visits==before); // Neither delta merging nor warm reads scan the map.
}
void populate(CvMap& map, int size) {
 map.plots.resize(size);
 for (int i=0; i<size; ++i) {
  map.plots[i].index=i;
  map.plots[i].m_eOwner=randomInt(MAX_PLAYERS+1)-1;
 }
 map.initialized=true;
}
int main() {
 for (int m=0; m<NUM_MAPS; ++m) GC.maps[m].id=m;
 // A query before map allocation does not make an empty cache authoritative.
 assert(GC.maps[2].getOwnedPlotIndices(0).empty());
 assert(!GC.maps[2].m_ownedPlotIndex.ready());
 for (int m=0; m<NUM_MAPS-1; ++m) populate(GC.maps[m], 1000);
 GC.active=0;
 GC.getMap().plots[0].setOwner(3); // Cold notifications do not build the index.
 assert(GC.getMap().visits==0 && !GC.getMap().m_ownedPlotIndex.ready());
 finishLoading();
 for (int m=0; m<NUM_MAPS-1; ++m) {
  assert(GC.maps[m].visits==1000); // One shared pass, not one scan per player.
  check(GC.maps[m]);
 }
 assert(!GC.maps[2].m_ownedPlotIndex.ready());
 // A newly initialized secondary map gets the same single-pass lazy build.
 populate(GC.maps[2], 1000);
 GC.maps[2].getOwnedPlotIndices(7);
 assert(GC.maps[2].visits==1000);
 check(GC.maps[2]);
 // Queue transfers, cancellations and neutral claims without mutating a
 // borrowed result before its next read. The final assignment wins.
 GC.active=0;
 CvMap& map=GC.getMap();
 const std::vector<int>& borrowed=map.getOwnedPlotIndices(0);
 const std::vector<int> snapshot=borrowed;
 for (int i=0; i<16000; ++i) {
  CvPlot& plot=map.plots[i%64];
  plot.setOwner(0); plot.setOwner(1); plot.setOwner(NO_PLAYER);
  plot.setOwner(i%MAX_PLAYERS);
 }
 assert(borrowed==snapshot);
 check(map);
 // Real assignment notification publishes before later callbacks read it.
 map.plots[0].setOwner(7);
 check(map);
 map.plots[0].setOwner(7); // A repeated assignment is harmless.
 check(map);
 for (int step=0; step<1800; ++step) {
  GC.active=randomInt(NUM_MAPS);
  CvMap& changed=GC.getMap();
  for (int n=0; n<1+step%13; ++n)
   changed.plots[randomInt(1000)].setOwner(randomInt(MAX_PLAYERS+1)-1);
  for (int m=0; m<NUM_MAPS; ++m) check(GC.maps[m]);
 }
 // A map reset/load discards pending deltas, without invalidating other maps.
 GC.active=0;
 map.plots[0].setOwner(2);
 map.m_ownedPlotIndex.clear();
 populate(map, 137);
 const long before=map.visits;
 map.getOwnedPlotIndices(0);
 assert(map.visits==before+137);
 for (int m=0; m<NUM_MAPS; ++m) check(GC.maps[m]);
 // Simulate early partial-load queries followed by raw serialized owner reads.
 map.plots[0].m_eOwner=6;
 finishLoading();
 for (int m=0; m<NUM_MAPS; ++m) check(GC.maps[m]);
 // Empty allocated maps and players without territory remain valid results.
 map.m_ownedPlotIndex.clear(); map.plots.clear();
 map.getOwnedPlotIndices(0);
 check(map);
 printf("PASS %ld player/map comparisons: shared initialization, actual owner hook, "
        "batched transfers, cancellation, neutral plots, all players, three maps, "
        "reset/load, empty maps and zero warm map visits.\n", comparisons);
}
'''

if __name__ == '__main__':
    compile_and_run(fixture, 'OwnedPlotIndexRegressionTest')
