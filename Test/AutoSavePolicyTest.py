"""Run production dispatch/poll/teardown with a fake game and real Win32 IO."""
from NativeRegressionTest import compile_and_run, ROOT

production=(ROOT/'Sources/BackgroundAutoSave.inl').read_text()
production=production[production.index('namespace BackgroundAutoSave {'):]
stubs=r'''#include "AutoSaveCapture.h"
#include "BackgroundAutoSave.h"
#include "AutoSaveWorker.h"
#include <string>
#include <stdio.h>
typedef std::string CvString;
struct CvWString:std::wstring {CvWString(){} CvWString(const char* t){while(*t)push_back(*t++);}};
struct GameText {void setTimeStr(CvWString& text,int,bool save){assert(save);text.assign(L"February 3, AD-1312");}} GAMETEXT;
enum {NO_PLAYER=-1,SAVEGAME_NORMAL=0};
struct Game {int turn;bool mp;int getGameTurn(){return turn;}bool isGameMultiPlayer(){return mp;}int getActivePlayer(){return 0;}};
struct Globals {Game game;Game& getGame(){return game;}} GC;
static int nativeSaves,messages,pythonCalls;
static bool backgroundEnabled;
bool getBugOptionBOOL(const char* id,bool fallback){
    assert(!strcmp(id,"AutoSave__UseBackgroundSaves")&&!fallback);
    return backgroundEnabled;
}
static std::string profile;
static std::string namedSave;
static int namedSaves;
struct CvDLLPythonIFaceBase {
    bool isInitialized(){return true;}
    bool callFunction(const char* module,const char* function,void*,CvString* value){
        assert(!strcmp(module,"CvAppInterface")&&!strcmp(function,"getAutoSaveUserDirectory"));
        ++pythonCalls;*value=profile;return true;
    }
};
struct Engine {void AutoSave(bool){++nativeSaves;}void SaveGame(CvString& path,int){namedSave=path;++namedSaves;}};
struct Interface {void addMessage(int,bool,int,CvWString){++messages;}};
struct DLL {
    CvDLLPythonIFaceBase py;Engine engine;Interface face;
    CvDLLPythonIFaceBase* getPythonIFace(){return &py;}
    Engine* getEngineIFace(){return &engine;}Interface* getInterfaceIFace(){return &face;}
    void logMsg(const char*,const char*,bool,bool){}
} dll,*gDLL=&dll;
'''
checks=r'''
static volatile LONG acceptedDone;
static void finishAccepted(void*){Sleep(50);InterlockedExchange(&acceptedDone,1);BackgroundAutoSave::result=true;}
int main(){
    using namespace BackgroundAutoSave;
    WCHAR root[2048],ini[2048];assert(GetCurrentDirectoryW(2048,root));
    assert(AutoSaveWriter::add_suffix(ini,root,L"\\CivilizationIV.ini"));
    char utf8[6144];assert(WideCharToMultiByte(CP_UTF8,0,root,-1,utf8,sizeof(utf8),NULL,NULL));profile=utf8;
    assert(WritePrivateProfileStringW(L"CONFIG",L"AutoSaveInterval",L"2",ini));
    assert(WritePrivateProfileStringW(L"CONFIG",L"MaxAutoSaves",L"3",ini));
    // Default-off requests must not prepare a worker, patch the EXE or read INI.
    request(true);assert(nativeSaves==1&&pythonCalls==0&&!unavailable);
    assert(!AutoSaveCapture::original_md5&&!pending);
    nativeSaves=0;backgroundEnabled=true;
    GC.game.mp=true;request();assert(nativeSaves==1&&pythonCalls==0);
    GC.game.mp=false;GC.game.turn=3;request();assert(nativeSaves==1&&pythonCalls==1);
    WCHAR output[2048];DWORD keep;bool skip;
    assert(target(true,output,keep,skip)&&!skip&&keep==0);assert(wcsstr(output,L"AutoSave_Initial_3 - February 3, AD-1312.CivBeyondSwordSave"));
    GC.game.turn=4;assert(target(false,output,keep,skip)&&!skip&&keep==3);
    assert(wcsstr(output,L"AutoSave_4 - February 3, AD-1312.CivBeyondSwordSave"));assert(pythonCalls==1);
    assert(WritePrivateProfileStringW(L"CONFIG",L"AutoSaveInterval",L"0",ini));
    request(true);assert(nativeSaves==1);
    assert(WritePrivateProfileStringW(L"CONFIG",L"AutoSaveInterval",L"2",ini));
    // Unsupported executable falls back, and avoids repeated failed captures.
    request();assert(nativeSaves==2&&messages==1&&unavailable);
    request();assert(nativeSaves==3&&messages==1);shutdown();shutdown();
    // A delayed write failure is reported on the main thread during poll.
    unavailable=false;memset(&AutoSaveCapture::snapshot,0,sizeof(AutoSaveCapture::snapshot));
    assert(worker.start(run,NULL));pending=true;worker.wait();poll();
    assert(!pending&&unavailable&&messages==2);shutdown();
    // Disabling during a save drains it before reusing the native save path.
    unavailable=false;backgroundEnabled=false;
    int before=nativeSaves;
    assert(worker.start(finishAccepted,NULL));pending=true;
    request();assert(acceptedDone==1&&!pending&&nativeSaves==before+1&&!unavailable);
    backgroundEnabled=true;GC.game.turn=3;
    request();assert(nativeSaves==before+1&&!unavailable);shutdown();
    assert(namedSaves==0);
    // BUG chooses its own name/settings; native fallback must keep that path.
    const char* bugName="[Late]'#4-Player-Renaissance.CivBeyondSwordSave";
    backgroundEnabled=false;requestFile(bugName);
    assert(namedSaves==1&&namedSave==bugName&&!unavailable);
    backgroundEnabled=true;GC.game.mp=true;requestFile(bugName);
    assert(namedSaves==2&&namedSave==bugName&&!unavailable);
    GC.game.mp=false;
    std::string absolute=profile+"\\"+bugName;
    requestFile(absolute.c_str());
    assert(namedSaves==3&&namedSave==absolute&&unavailable);shutdown();
    DeleteFileW(ini);
    puts("PASS: default-off, live toggling and in-flight drain; native multiplayer fallback, interval, initial saves, retention settings, profile caching, unsupported EXE fallback, delayed error polling and teardown");
}'''
compile_and_run(stubs+production+checks,'AutoSavePolicyTest')
