#pragma once
#ifndef CV_ENGINE_PATCH_H
#define CV_ENGINE_PATCH_H

#include "logging.h"

// Changes the closed BtS 3.19 EXE makes necessary, written into its code in memory only.
// The file on disk is never touched, and a non-matching EXE is left untouched.
//
// Header-only and included from CvGlobals.cpp alone, matching FpkRamStore: a standalone .cpp would
// be globbed into the FASTBuild unity bundles and reshuffle them, which tips the boost::python
// loader bundle over the 65,279-section COFF limit (fatal error C1128) on the VC7.1 toolkit.
namespace CvEnginePatch
{
#if defined(_WIN32) && defined(_M_IX86)
	//	Addresses in the only EXE build this applies to, which always loads at its preferred base.
	static const DWORD ENGINE_BASE = 0x00400000;
	static const DWORD BLUR_FUNCTION = 0x004C4D40;
	static const DWORD BLUR_CALL = 0x006105BF;

	//	The first instructions of the blur function: its exception frame, then "sub esp, 24h".
	static const BYTE BLUR_FUNCTION_BYTES[] =
	{
		0x6A, 0xFF,
		0x68, 0x4F, 0xB5, 0xA3, 0x00,
		0x64, 0xA1, 0x00, 0x00, 0x00, 0x00,
		0x50,
		0x64, 0x89, 0x25, 0x00, 0x00, 0x00, 0x00,
		0x83, 0xEC, 0x24
	};

	//	Its only caller: "call 004C4D40", then "mov eax, [edi+0B8h]", which reads the trail holder back. The caller
	//	created the holder empty, and it deletes a holder that is still empty.
	static const BYTE BLUR_CALL_BYTES[] =
	{
		0xE8, 0x7C, 0x47, 0xEB, 0xFF,
		0x8B, 0x87, 0xB8, 0x00, 0x00, 0x00
	};

	//	"ret 8": return at once, dropping the two arguments as the function itself does.
	static const BYTE RETURN_AT_ONCE[] = { 0xC2, 0x08, 0x00 };

	static bool engineBytesMatch(DWORD address, const BYTE* expected, SIZE_T size)
	{
		BYTE actual[32];
		SIZE_T bytesRead = 0;
		if (size > sizeof(actual))
		{
			return false;
		}
		//	ReadProcessMemory fails on an address that is not mapped, where a plain read would fault.
		if (!ReadProcessMemory(GetCurrentProcess(), (LPCVOID)address, actual, size, &bytesRead) || bytesRead != size)
		{
			return false;
		}
		return memcmp(actual, expected, size) == 0;
	}

	static const char* applyBlurPatch()
	{
		if ((DWORD)GetModuleHandle(NULL) != ENGINE_BASE
		|| !engineBytesMatch(BLUR_FUNCTION, BLUR_FUNCTION_BYTES, sizeof(BLUR_FUNCTION_BYTES))
		|| !engineBytesMatch(BLUR_CALL, BLUR_CALL_BYTES, sizeof(BLUR_CALL_BYTES)))
		{
			return "unknownEngine";
		}

		void* target = (void*)BLUR_FUNCTION;
		DWORD oldProtection = 0;
		if (!VirtualProtect(target, sizeof(RETURN_AT_ONCE), PAGE_EXECUTE_READWRITE, &oldProtection))
		{
			return "protectFailed";
		}
		memcpy(target, RETURN_AT_ONCE, sizeof(RETURN_AT_ONCE));

		DWORD ignoredProtection = 0;
		VirtualProtect(target, sizeof(RETURN_AT_ONCE), oldProtection, &ignoredProtection);
		FlushInstructionCache(GetCurrentProcess(), target, sizeof(RETURN_AT_ONCE));
		return "applied";
	}
#endif

	// Stops the EXE building the motion blur behind fast-moving units: its blur function unpacks one
	// copy of the unit's texture per call and never frees it, which with Quick Moves on bleeds the
	// 32-bit address space turn after turn (a primary cause of late-game Memory Allocation Failures).
	// Runs once per process; later calls do nothing.
	static void disableMotionBlur()
	{
#if defined(_WIN32) && defined(_M_IX86)
		static bool s_bAttempted = false;
		if (s_bAttempted)
		{
			return;
		}
		s_bAttempted = true;

		logging::logMsg("Graphics.log", "[GFX] enginePatch patch=motionBlur outcome=%s", applyBlurPatch());
#endif
	}
}

#endif // CV_ENGINE_PATCH_H
