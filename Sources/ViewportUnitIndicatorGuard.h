#pragma once
#include <vector>

// Verified x86 native indicator accessor. Both an absent unit/entity and an
// absent model must take the accessor's existing clean return path.
namespace ViewportUnitIndicatorGuard
{
	const unsigned int HookOffset = 35, ResumeOffset = 40, ExitOffset = 92;
	inline const unsigned char* signature()
	{
		static const unsigned char bytes[] = {
			0x8B,0x82,0x10,0x02,0x00,0x00,0x83,0xEC,0x14,0x85,0xC0,0x74,0x4F,
			0x8B,0x40,0x04,0x85,0xC0,0x74,0x48,0x8B,0x48,0x0C,0x85,0xC9,0x74,
			0x05,0x8D,0x41,0x30,0xEB,0x03,0x8B,0x40,0x70,0x83,0xC0,0x24,0x8B,0x08
		};
		return bytes;
	}
	inline bool matches(const unsigned char* p)
	{
		for (unsigned int i=0;i<ResumeOffset;++i) if(p[i]!=signature()[i]) return false;
		return p[ExitOffset]==0x83 && p[ExitOffset+1]==0xC4 && p[ExitOffset+2]==0x14 && p[ExitOffset+3]==0xC3;
	}
	inline void word(std::vector<unsigned char>& bytes, unsigned int value)
	{
		for(unsigned int i=0;i<4;++i)bytes.push_back(static_cast<unsigned char>(value>>(8*i)));
	}
	struct Plan {std::vector<unsigned char> entry, code;};
	inline Plan plan(unsigned int function, unsigned int stub)
	{
		Plan p;
		p.entry.push_back(0xE9);word(p.entry,stub-(function+HookOffset+5));
		p.code.push_back(0x85);p.code.push_back(0xC0); // test eax,eax
		p.code.push_back(0x0F);p.code.push_back(0x84);word(p.code,function+ExitOffset-(stub+8));
		for(unsigned int i=HookOffset;i<ResumeOffset;++i)p.code.push_back(signature()[i]);
		p.code.push_back(0xE9);word(p.code,function+ResumeOffset-(stub+18));
		return p;
	}
}
