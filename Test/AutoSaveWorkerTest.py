"""Exercise the actual persistent native worker and its lifetime fences."""
from NativeRegressionTest import compile_and_run

compile_and_run(r'''#include "AutoSaveWorker.h"
#include <stdio.h>
struct Packet {HANDLE entered,release;DWORD thread;volatile LONG value;};
static void run(void* p){
    Packet& v=*static_cast<Packet*>(p);v.thread=GetCurrentThreadId();
    SetEvent(v.entered);WaitForSingleObject(v.release,INFINITE);InterlockedIncrement(&v.value);
}
static unsigned __stdcall releaseLater(void* p){Sleep(50);SetEvent((HANDLE)p);return 0;}
int main(){
    AutoSaveWorker w;Packet a={CreateEvent(NULL,TRUE,FALSE,NULL),CreateEvent(NULL,TRUE,FALSE,NULL),0,0};
    Packet b={CreateEvent(NULL,TRUE,FALSE,NULL),CreateEvent(NULL,TRUE,TRUE,NULL),0,0};
    assert(w.prepare()&&w.complete());assert(w.start(run,&a));
    assert(WaitForSingleObject(a.entered,5000)==WAIT_OBJECT_0);assert(!w.complete()&&a.value==0);
    HANDLE releaser=(HANDLE)_beginthreadex(NULL,0,releaseLater,a.release,0,NULL);assert(releaser);
    // Submitting again waits rather than dropping/replacing a or queuing b.
    assert(w.start(run,&b));assert(a.value==1);w.wait();assert(b.value==1);
    assert(a.thread==b.thread&&a.thread!=GetCurrentThreadId());
    WaitForSingleObject(releaser,INFINITE);CloseHandle(releaser);
    ResetEvent(a.release);ResetEvent(a.entered);assert(w.start(run,&a));
    assert(WaitForSingleObject(a.entered,5000)==WAIT_OBJECT_0);
    releaser=(HANDLE)_beginthreadex(NULL,0,releaseLater,a.release,0,NULL);assert(releaser);
    w.shutdown();assert(a.value==2&&w.complete());
    WaitForSingleObject(releaser,INFINITE);CloseHandle(releaser);
    w.shutdown();assert(!w.start(NULL,NULL));assert(w.start(run,&b));w.shutdown();assert(b.value==2);
    CloseHandle(a.entered);CloseHandle(a.release);CloseHandle(b.entered);CloseHandle(b.release);
    puts("PASS: asynchronous execution, one persistent thread, backpressure, wait, drain, restart and repeated shutdown");
}''','AutoSaveWorkerTest')
