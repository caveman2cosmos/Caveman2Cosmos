"""Exercise the production activation gate, including missed polling and tick wrap."""
from NativeFixtureTest import compile_and_run

compile_and_run(r'''
#include "RenderWindowReadiness.h"
#include <cassert>
#include <cstdio>
int main() {
 RenderWindowReadiness r;
 assert(!r.update(1000,0,0,0,0,false));
 assert(!r.update(1100,1,3440,1440,1,true));
 assert(!r.update(1199,1,3440,1440,1,true));
 assert(r.update(1200,1,3440,1440,1,true));
 assert(r.update(9000,1,3440,1440,1,true));
 // Activation epoch detects an entire Alt+Tab cycle even without inactive polls.
 assert(!r.update(9010,1,3440,1440,3,true));
 assert(r.update(9110,1,3440,1440,3,true));
 assert(!r.update(9120,1,3440,1440,3,false));
 assert(!r.update(9300,1,3440,1440,3,true));
 assert(r.update(9400,1,3440,1440,3,true));
 assert(!r.update(9410,1,1920,1080,3,true));
 assert(r.update(9510,1,1920,1080,3,true));
 assert(!r.update(9520,2,1920,1080,3,true));
 assert(r.update(9620,2,1920,1080,3,true));
 assert(!r.update(9630,2,0,0,3,true));
 assert(!r.update(9640,2,1920,1080,3,true));
 assert(r.update(9740,2,1920,1080,3,true));
 RenderWindowReadiness wrapped;
 assert(!wrapped.update(0xffffffd0u,1,800,600,1,true));
 assert(!wrapped.update(0x33u,1,800,600,1,true));
 assert(wrapped.update(0x34u,1,800,600,1,true));
 puts("PASS actual render readiness: activation/resize/window/epoch, 100ms recovery, unsigned tick wrap");
}
''', 'RenderWindowReadiness')
