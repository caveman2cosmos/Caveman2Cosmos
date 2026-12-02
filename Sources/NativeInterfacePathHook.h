#pragma once
#include <vector>

namespace NativeInterfacePathHook
{
 const unsigned int PrefixSize=9, SignatureSize=65;
 inline const unsigned char* signature()
 {
  static const unsigned char bytes[]={
   0x53,0x56,0x57,0x8B,0xF8,0x8B,0x44,0x24,0x10,0x33,0xDB,0x3B,0xC3,0x8B,0xF1,
   0x0F,0x8C,0x16,0x02,0x00,0x00,0x3B,0x46,0x1C,0x0F,0x8D,0x0D,0x02,0x00,0x00,
   0x3B,0xFB,0x0F,0x8C,0x05,0x02,0x00,0x00,0x3B,0x7E,0x20,0x0F,0x8D,0xFC,0x01,0x00,0x00,
   0x38,0x5C,0x24,0x24,0x8B,0x4C,0x24,0x14,0x8B,0x54,0x24,0x18,0x89,0x4E,0x2C,0x89,0x56,0x30
  };
  return bytes;
 }
 inline bool matches(const unsigned char* p)
 {
  for (unsigned int i=0; i<SignatureSize; ++i) if(p[i]!=signature()[i]) return false;
  return true;
 }
 inline void word(std::vector<unsigned char>& out, unsigned int n)
 { for (unsigned int i=0;i<4;++i) out.push_back(static_cast<unsigned char>(n>>(8*i))); }
 struct Plan { std::vector<unsigned char> entry, trampoline; };
 inline Plan plan(unsigned int function, unsigned int trampoline, unsigned int bridge)
 {
  Plan p;
  // Native: ECX=finder, EAX=startY, stack starts with startX, callee pops 24.
  // fastcall bridge: ECX=finder, EDX=startY, identical stack arguments.
  p.entry.push_back(0x8B);p.entry.push_back(0xD0); // mov edx,eax
  p.entry.push_back(0xB8);word(p.entry,bridge); // mov eax,bridge
  p.entry.push_back(0xFF);p.entry.push_back(0xE0); // jmp eax
  for(unsigned int i=0;i<PrefixSize;++i)p.trampoline.push_back(signature()[i]);
  p.trampoline.push_back(0xE9);word(p.trampoline,function+PrefixSize-(trampoline+PrefixSize+5));
  return p;
 }
}
