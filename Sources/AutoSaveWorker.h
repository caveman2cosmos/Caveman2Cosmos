#pragma once
#include <windows.h>
#include <process.h>
#include <assert.h>

// A single sleeping worker, based on the fork's value-only task lifecycle.
// Main-thread owner only. Submitted context stays alive until wait() returns.
// No queue: start() waits for the previous accepted callback to complete.
class AutoSaveWorker {
    HANDLE thread,wake,done;
    bool busy,stopping;
    void (*callback)(void*);
    void* context;
    AutoSaveWorker(const AutoSaveWorker&);
    AutoSaveWorker& operator=(const AutoSaveWorker&);
    static unsigned __stdcall entry(void* p) {
        AutoSaveWorker& w=*static_cast<AutoSaveWorker*>(p);
        while(WaitForSingleObject(w.wake,INFINITE)==WAIT_OBJECT_0){
            if(w.stopping)break;
            w.callback(w.context);
            SetEvent(w.done);
        }
        return 0;
    }
public:
    AutoSaveWorker():thread(NULL),wake(NULL),done(NULL),busy(false),stopping(false),callback(NULL),context(NULL){}
    // Never join under the DLL loader lock. Game/global teardown must shutdown.
    ~AutoSaveWorker(){assert(!thread);}
    bool prepare() {
        if(thread)return true;
        wake=CreateEvent(NULL,FALSE,FALSE,NULL);
        done=CreateEvent(NULL,TRUE,TRUE,NULL);
        if(wake&&done)thread=reinterpret_cast<HANDLE>(_beginthreadex(NULL,0,entry,this,0,NULL));
        if(thread)return true;
        if(wake)CloseHandle(wake);if(done)CloseHandle(done);wake=done=NULL;
        return false;
    }
    bool complete()const{return !busy||WaitForSingleObject(done,0)==WAIT_OBJECT_0;}
    void wait() {
        if(busy){WaitForSingleObject(done,INFINITE);busy=false;callback=NULL;context=NULL;}
    }
    bool start(void (*f)(void*),void* p) {
        wait();
        if(!f||!prepare())return false;
        callback=f;context=p;ResetEvent(done);busy=true;
        if(SetEvent(wake))return true;
        busy=false;callback=NULL;context=NULL;SetEvent(done);return false;
    }
    void shutdown() {
        wait();
        if(thread){stopping=true;SetEvent(wake);WaitForSingleObject(thread,INFINITE);CloseHandle(thread);}
        if(wake)CloseHandle(wake);if(done)CloseHandle(done);
        thread=wake=done=NULL;stopping=false;
    }
};
