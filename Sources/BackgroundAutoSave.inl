#include "CvGameCoreDLL.h"
#include "BackgroundAutoSave.h"
#include "AutoSaveCapture.h"
#include "AutoSaveWorker.h"
#include "CvGameAI.h"
#include "CvGameTextMgr.h"
#include "CvDLLPythonIFaceBase.h"
#include "CvDLLEngineIFaceBase.h"
#include "CvDLLUtilityIFaceBase.h"
#include "CvDLLInterfaceIFaceBase.h"

namespace BackgroundAutoSave {
namespace {
    AutoSaveWorker worker;
    bool pending=false,result=false,unavailable=false;
    void report(const char* text){
        gDLL->logMsg("BackgroundAutoSave.log",text,false,false);
        CvWString message(text);
        if(GC.getGame().getActivePlayer()!=NO_PLAYER)
            gDLL->getInterfaceIFace()->addMessage(GC.getGame().getActivePlayer(),true,10,message);
    }
    void run(void*){result=AutoSaveWriter::write(AutoSaveCapture::snapshot,AutoSaveCapture::codec);}
    void collect(){
        if(!pending)return;
        worker.wait();pending=false;
        if(!result){
            unavailable=true;
            report("Background autosave failed. Previous save preserved; snapshot files retained in the Windows TEMP folder. Future autosaves use native saving.");
        }
        AutoSaveCapture::release(result);
    }
    bool directory(const WCHAR* path){return CreateDirectoryW(path,NULL)||GetLastError()==ERROR_ALREADY_EXISTS;}
    bool enabled(){return !unavailable&&!GC.getGame().isGameMultiPlayer()&&getBugOptionBOOL("AutoSave__UseBackgroundSaves",false);}
    bool target(bool initial,WCHAR* output,DWORD& keep,bool& skip){
        using namespace AutoSaveWriter;
        // Reuse the existing UTF-8 profile locator; all file IO/settings are native.
        static CvString user;
        CvDLLPythonIFaceBase* py=gDLL->getPythonIFace();
        if(user.empty()&&(!py||!py->isInitialized()||!py->callFunction("CvAppInterface","getAutoSaveUserDirectory",NULL,&user)))return false;
        if(user.empty())return false;
        WCHAR root[MAX_PATH_CHARS],path[MAX_PATH_CHARS];
        if(!MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,user.c_str(),-1,root,MAX_PATH_CHARS)||
           !add_suffix(path,root,L"\\CivilizationIV.ini"))return false;
        int interval=(int)GetPrivateProfileIntW(L"CONFIG",L"AutoSaveInterval",-1,path);
        int retention=(int)GetPrivateProfileIntW(L"CONFIG",L"MaxAutoSaves",-1,path);
        if(interval<0||retention<0)return false;
        int turn=GC.getGame().getGameTurn();
        skip=!interval||!retention||(!initial&&turn%interval);if(skip)return true;
        if(!add_suffix(path,root,L"\\Saves")||!directory(path)||
           !add_suffix(path,root,L"\\Saves\\single")||!directory(path)||
           !add_suffix(path,root,L"\\Saves\\single\\auto")||!directory(path))return false;
        CvWString date;GAMETEXT.setTimeStr(date,turn,true);
        WCHAR name[MAX_PATH_CHARS];
        int n=_snwprintf(name,MAX_PATH_CHARS,initial?L"\\AutoSave_Initial_%d - %s.CivBeyondSwordSave":L"\\AutoSave_%d - %s.CivBeyondSwordSave",turn,date.c_str());
        if(n<0||n>=MAX_PATH_CHARS)return false;
        keep=initial?0:retention;return add_suffix(output,path,name)!=0;
    }
    bool submit(const WCHAR* output,DWORD keep){
        if(AutoSaveCapture::install()&&worker.prepare()&&AutoSaveCapture::begin(output,keep)){
            // Only this synchronous call reads live game objects. Capture hooks
            // forward ordinary/manual saves and every other thread unchanged.
            CvString shellPath;
            char utf8[AutoSaveWriter::MAX_PATH_CHARS*3];
            if(WideCharToMultiByte(CP_UTF8,0,AutoSaveCapture::shell_path,-1,utf8,sizeof(utf8),NULL,NULL)){
                shellPath=utf8;gDLL->getEngineIFace()->SaveGame(shellPath,SAVEGAME_NORMAL);
                if(AutoSaveCapture::finish()){
                    if(worker.start(run,NULL)){pending=true;return true;}
                }
            }
            AutoSaveCapture::release(true);
        }
        unavailable=true;report("Background autosave unavailable; using native autosaves.");
        return false;
    }
}
AutoSaveUnitCombat::Metadata* unitCombatCapture(const void* stream,int seq,int rows){
    return AutoSaveCapture::unit_combat(stream,seq,rows);
}
void poll(){if(pending&&worker.complete())collect();}
void request(bool initial){
    collect();
    WCHAR output[AutoSaveWriter::MAX_PATH_CHARS];DWORD keep=0;bool skip=false;
    if(enabled()&&target(initial,output,keep,skip)){
        if(skip||submit(output,keep))return;
    }
    gDLL->getEngineIFace()->AutoSave(initial);
}
void requestFile(const char* filename){
    collect();
    WCHAR output[AutoSaveWriter::MAX_PATH_CHARS],parent[AutoSaveWriter::MAX_PATH_CHARS];
    if(enabled()&&MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,filename,-1,output,AutoSaveWriter::MAX_PATH_CHARS)){
        wcscpy(parent,output);WCHAR* slash=wcsrchr(parent,L'\\');
        if(slash){*slash=0;if(directory(parent)&&submit(output,0))return;}
    }
    CvString path=filename;gDLL->getEngineIFace()->SaveGame(path,SAVEGAME_NORMAL);
}
void shutdown(){
    collect();worker.shutdown();AutoSaveCapture::shutdown();
    // A worker write failure remains disabled for this process, preventing
    // repeated snapshots on a full/inaccessible destination.
}
} // namespace BackgroundAutoSave
