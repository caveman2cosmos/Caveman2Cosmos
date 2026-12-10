// Included by CvViewport.cpp after the game and Win32 interface headers.
#include "CvSelectionGroup.h"
#include "CvDLLFAStarIFaceBase.h"
#include "CvMapExternal.h"
#include "OffscreenInterfacePath.h"
#include "NativeInterfacePathHook.h"

namespace OffscreenInterfacePath
{
#if defined(_M_IX86)
 static void* originalTrampoline=NULL;
 struct ResidentPlot { bool operator()(const CvPlot* plot) const { return plot && plot->isInViewport(); } };
 // The EXE uses an optimized private convention, not thiscall/fastcall.
 __declspec(naked) bool __fastcall nativeGenerate(FAStar*, int startX, int startY, int, int, bool, int, bool)
 {
  __asm mov eax,dword ptr [esp+4]
  __asm mov dword ptr [esp+4],edx
  __asm jmp dword ptr [originalTrampoline]
 }

 bool __fastcall generate(FAStar* finder, int startY, int startX, int destX, int destY,
                         bool cardinalOnly, int flags, bool reuse)
 {
  if (!GC.viewportsEnabled() || finder!=&GC.getInterfacePathFinder() || current())
   return nativeGenerate(finder,startX,startY,destX,destY,cardinalOnly,flags,reuse);
  CvDLLInterfaceIFaceBase* const ui=gDLL->getInterfaceIFace();
  CvViewport* const viewport=GC.getCurrentViewport();
  CvUnit* const selected=ui->getHeadSelectedUnit();
  CvSelectionGroup* const group=ui->getSelectionList();
  if (!selected || selected->isDead() || !selected->plot() || selected->plot()->isInViewport()
      || !group || group->getNumUnits()==0 || group->plot()!=selected->plot()
      || selected->getOwner()!=GC.getGame().getActivePlayer()
      || viewport->getTransformType()!=VIEWPORT_TRANSFORM_TYPE_WINDOW)
   return nativeGenerate(finder,startX,startY,destX,destY,cardinalOnly,flags,reuse);

  // No EXE start-coordinate substitution may leak into movement orders,
  // exported unit coordinates, selection, or the world-space path solver.
  CvDLLFAStarIFaceBase* const star=gDLL->getFAStarIFace();
  star->ForceReset(finder);
  if (viewport->hasPendingAction() || gDLL->GetWorldBuilderMode()
      || ui->isCityScreenUp() || gDLL->getEngineIFace()->isGlobeviewUp()
      || !GET_PLAYER(selected->getOwner()).isHumanPlayer()
      || !GET_PLAYER(selected->getOwner()).isTurnActive() || gDLL->GetAutorun()
      || GC.getGame().getAIAutoPlay(selected->getOwner())>0) return false;
  const CvPlot* const source=selected->plot();
  const CvPlot* const destination=GC.getMapExternal().plot(destX,destY);
  if (!destination || !destination->isInViewport()) return false;
#ifdef PATHFINDING_CACHE
  CvSelectionGroup::setGroupToCacheFor(group);
#endif
  const bool found=group->generatePath(source,destination,flags,false,NULL,MAX_INT);
  if (!found) return false;
  Route route;
  const CvPath& path=group->getPath();
  for(CvPath::const_iterator it=path.begin();it!=path.end();++it)
   route.push_back(Node(it.plot(),it.turn(),it.movementRemaining()));
  if(route.empty() || route.front().plot!=source || route.back().plot!=destination) return false;
  const unsigned int first=visibleSuffix(route,ResidentPlot());
  if(first==route.size()) return false;
  // Keep only the final contiguous resident run. A route can leave and then
  // re-enter the viewport; the artificial slot edge is never a shortcut.
  route.erase(route.begin(),route.begin()+first);
  const CvPlot* const anchor=route.front().plot;
  const int anchorX=viewport->getViewportXFromMapX(anchor->getX());
  const int anchorY=viewport->getViewportYFromMapY(anchor->getY());
  if(anchorX==INVALID_PLOT_COORD || anchorY==INVALID_PLOT_COORD) return false;
  const Context context(finder,group,route);
  const Scope scope(context);
  const bool result=nativeGenerate(finder,anchorX,anchorY,destX,destY,cardinalOnly,flags,false);
  // Opt-in bounded evidence for the manual reproduction. No mouse input,
  // selection change or game orders are produced by tracing.
  char trace[MAX_PATH];
  const DWORD length=GetEnvironmentVariableA("C2C_OFFSCREEN_PATH_TRACE",trace,sizeof(trace));
  static unsigned int lines=0;
  if(length && length<sizeof(trace) && lines++<2000)
   if(FILE* file=fopen(trace,"at"))
   {
    fprintf(file,"preview\t%d\t%d\t%d\t%d\t%d\t%d\t%u\t%d\t%d\t%d\n",
     source->getX(),source->getY(),destination->getX(),destination->getY(),anchor->getX(),anchor->getY(),
     static_cast<unsigned int>(route.size()),route.back().turns,route.back().moves,result?1:0);
    fclose(file);
   }
  return result;
 }
#endif

 inline bool install()
 {
#if defined(_M_IX86)
  BYTE* const image=reinterpret_cast<BYTE*>(GetModuleHandleA(NULL));
  if(!image) return false;
  const IMAGE_DOS_HEADER* const dos=reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
  if(dos->e_magic!=IMAGE_DOS_SIGNATURE) return false;
  const IMAGE_NT_HEADERS32* const nt=reinterpret_cast<const IMAGE_NT_HEADERS32*>(image+dos->e_lfanew);
  if(nt->Signature!=IMAGE_NT_SIGNATURE || nt->OptionalHeader.Magic!=IMAGE_NT_OPTIONAL_HDR32_MAGIC) return false;
  const IMAGE_SECTION_HEADER* const sections=IMAGE_FIRST_SECTION(nt);
  BYTE* function=NULL;
  for(unsigned int i=0;i<nt->FileHeader.NumberOfSections;++i)
  {
   const unsigned int start=sections[i].VirtualAddress,size=sections[i].Misc.VirtualSize;
   if(start>nt->OptionalHeader.SizeOfImage || size>nt->OptionalHeader.SizeOfImage-start) return false;
   if(!(sections[i].Characteristics&IMAGE_SCN_MEM_EXECUTE)) continue;
   for(unsigned int j=0;j+NativeInterfacePathHook::SignatureSize<=size;++j)
    if(NativeInterfacePathHook::matches(image+start+j))
    {
     if(function) return false;
     function=image+start+j;
    }
  }
  if(!function) return false; // Unsupported/ambiguous EXE: do not patch it.
  BYTE* const trampoline=static_cast<BYTE*>(VirtualAlloc(NULL,32,MEM_RESERVE|MEM_COMMIT,PAGE_READWRITE));
  if(!trampoline) return false;
  const NativeInterfacePathHook::Plan patch=NativeInterfacePathHook::plan(
   reinterpret_cast<unsigned int>(function),reinterpret_cast<unsigned int>(trampoline),reinterpret_cast<unsigned int>(&generate));
  memcpy(trampoline,&patch.trampoline[0],patch.trampoline.size());
  DWORD previous;
  if(!VirtualProtect(trampoline,patch.trampoline.size(),PAGE_EXECUTE_READ,&previous)
     || !FlushInstructionCache(GetCurrentProcess(),trampoline,patch.trampoline.size()))
  {VirtualFree(trampoline,0,MEM_RELEASE);return false;}
  if(!VirtualProtect(function,patch.entry.size(),PAGE_EXECUTE_READWRITE,&previous))
  {VirtualFree(trampoline,0,MEM_RELEASE);return false;}
  originalTrampoline=trampoline;
  memcpy(function,&patch.entry[0],patch.entry.size());
  DWORD ignored;
  VirtualProtect(function,patch.entry.size(),previous,&ignored);
  FlushInstructionCache(GetCurrentProcess(),function,patch.entry.size());
  char trace[MAX_PATH];
  const DWORD length=GetEnvironmentVariableA("C2C_OFFSCREEN_PATH_TRACE",trace,sizeof(trace));
  if(length && length<sizeof(trace))
   if(FILE* file=fopen(trace,"at")){fprintf(file,"installed\t%p\t%p\n",function,trampoline);fclose(file);}
  return true;
#else
  return false;
#endif
 }
}
