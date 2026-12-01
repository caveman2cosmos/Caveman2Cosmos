"""Check the exact x86 trampoline, relocation and native function fingerprint."""
from NativeFixtureTest import ROOT,compile_and_run
from pathlib import Path
import os,re,subprocess
header=(ROOT/'Sources/ViewportUnitIndicatorGuard.h').read_text()
block=header.split('static const unsigned char bytes[] = {',1)[1].split('};',1)[0]
signature=bytes(int(x,16) for x in re.findall(r'0x([0-9A-Fa-f]{2})',block))
common=Path(subprocess.check_output(['git','rev-parse','--git-common-dir'],cwd=ROOT,text=True).strip())
if not common.is_absolute():common=ROOT/common
shared=common.resolve().parent
exe=Path(os.environ.get('C2C_BTS_EXE',str(shared/'Build/PF28Game/Civ4/Beyond the Sword/Civ4BeyondSword.exe')))
if exe.exists():
    binary=exe.read_bytes();assert binary.count(signature)==1
    offset=binary.index(signature);assert binary[offset+92:offset+96]==bytes.fromhex('83c414c3')
    print('PASS actual EXE has a unique matching indicator accessor',flush=True)
else:print('SKIP actual EXE fingerprint: set C2C_BTS_EXE to a local BtS executable',flush=True)
code=r'''
#include "ViewportUnitIndicatorGuard.h"
#include <cassert>
#include <cstdio>
#include <cstring>
using namespace ViewportUnitIndicatorGuard;
unsigned int wordAt(const std::vector<unsigned char>&b,int p){unsigned int v=0;for(int i=0;i<4;++i)v|=static_cast<unsigned int>(b[p+i])<<(8*i);return v;}
int main(){
 unsigned char original[96]={};memcpy(original,signature(),40);
 original[92]=0x83;original[93]=0xC4;original[94]=0x14;original[95]=0xC3;
 assert(matches(original));
 for(int i=0;i<40;++i){original[i]^=1;assert(!matches(original));original[i]^=1;}
 original[95]^=1;assert(!matches(original));original[95]^=1;
 const unsigned int function=0x00498A90;
 const unsigned int stubs[]={0x01001000,0x90001000,0xFF001000};
 for(unsigned int stub:stubs){
  Plan p=plan(function,stub);assert(p.entry.size()==5&&p.code.size()==18);
  assert(p.entry[0]==0xE9&&function+HookOffset+5+wordAt(p.entry,1)==stub);
  assert(p.code[0]==0x85&&p.code[1]==0xC0&&p.code[2]==0x0F&&p.code[3]==0x84);
  assert(stub+8+wordAt(p.code,4)==function+ExitOffset);
  for(int i=0;i<5;++i)assert(p.code[8+i]==signature()[HookOffset+i]);
  assert(p.code[13]==0xE9&&stub+18+wordAt(p.code,14)==function+ResumeOffset);
  // Execute the tiny emitted instruction sequence symbolically. NULL must
  // reach the original epilogue with no memory read; normal/fallback models
  // must keep the original add+load and resume address unchanged.
  const unsigned int values[]={0,0x1030,0x2000};
  for(unsigned int eax:values){
   unsigned int reads=0,target;
   if(!eax)target=stub+8+wordAt(p.code,4);
   else{eax+=0x24;++reads;target=stub+18+wordAt(p.code,14);}
   if(!eax)assert(reads==0&&target==function+ExitOffset);
   else assert(reads==1&&target==function+ResumeOffset&&(eax==0x1054||eax==0x2024));
  }
 }
 puts("PASS native indicator guard: reject altered instructions/epilogue, exact x86 opcodes, high/low rel32 relocation, NULL no-read return, normal position-load preservation");
}
'''
compile_and_run(code,'ViewportUnitIndicatorGuard')
