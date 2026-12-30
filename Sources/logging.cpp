#include "CvGameCoreDLL.h"
#include "CvGlobals.h"
#include "logging.h"

namespace logging
{
	void logMsg(const char* file, const char* msg, ...)
	{
		static char buf[2048];
		va_list args;
		va_start(args, msg);
		_vsnprintf(buf, 2048 -4, msg, args);
		buf[2048 -4] = '\0'; // _vsnprintf does not null-terminate on truncation. Re-pin the terminator here so logMsg
		// reads correct content, and the _DEBUG strcat below can't creep it one byte rightward per truncating call
		// across this shared static buffer (which would overrun the array on the 4th such call).
		va_end(args);
		gDLL->logMsg(file, buf, false, false);
#ifdef _DEBUG
		strcat(buf, "\n");
		OutputDebugString(buf);
#endif
	}

	void logMsgW(const char* file, const wchar_t* msg, ...)
	{
		static wchar_t buf[2048];
		va_list args;
		va_start(args, msg);
		_vsnwprintf(buf, 2048 -4, msg, args);
		buf[2048 -4] = L'\0'; // _vsnwprintf does not null-terminate on truncation
		va_end(args);
		static char buf2[2048];
		wcstombs(buf2, buf, 2048 -4);
		buf2[2048 -4] = '\0'; // wcstombs does not null-terminate if it fills the buffer
		gDLL->logMsg(file, buf2, false, false);
#ifdef _DEBUG
		strcat(buf2, "\n");
		OutputDebugString(buf2);
#endif
	}
}
