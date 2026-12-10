
#include "CvGameCoreDLL.h"
#include "Win32.h"
#include "RenderWindowReadiness.h"

int g_nextHandle = 0;

struct MouseWheelInfo
{
	MouseWheelInfo(int handle = -1) : handle(handle), cumulative(0) {}

	int handle;
	float cumulative;
};

std::vector<MouseWheelInfo> g_mouse_wheel_cumulative;

namespace {
	unsigned int renderWindowEpoch = 0;
	struct EnumWindowsCallbackArgs {
		EnumWindowsCallbackArgs(DWORD p) : pid(p) { }
		const DWORD pid;
		std::vector<HWND> handles;
	};

	static BOOL CALLBACK EnumWindowsCallback(HWND hnd, LPARAM lParam)
	{
		EnumWindowsCallbackArgs* args = (EnumWindowsCallbackArgs*)lParam;

		DWORD windowPID;
		(void)::GetWindowThreadProcessId(hnd, &windowPID);
		if (windowPID == args->pid) {
			args->handles.push_back(hnd);
		}

		return TRUE;
	}
}

stdext::hash_map<HWND, WNDPROC> g_prev_wnd_proc;

LRESULT CALLBACK WndProcWrapper(HWND hwnd, UINT uMsg, WPARAM wParam, LPARAM lParam)
{
	switch (uMsg)
	{
	case WM_ACTIVATEAPP:
	case WM_SIZE:
	case WM_DISPLAYCHANGE:
		// Do not call Python or manipulate graphics inside the native WndProc.
		++renderWindowEpoch;
		break;
	case WM_MOUSEWHEEL:
		float wheelDelta = GET_WHEEL_DELTA_WPARAM(wParam) / static_cast<float>(WHEEL_DELTA);
		for (size_t i = 0; i < g_mouse_wheel_cumulative.size(); ++i)
		{
			g_mouse_wheel_cumulative[i].cumulative += wheelDelta;
		}
		break;
	}

	return CallWindowProc(g_prev_wnd_proc[hwnd], hwnd, uMsg, wParam, lParam);
}

extern HANDLE dllModule;

void Win32::update_hooks()
{
	// Wrap the message handler functions for any windows we find
	EnumWindowsCallbackArgs args(::GetCurrentProcessId());
	if (::EnumWindows(&EnumWindowsCallback, (LPARAM)&args))
	{
		foreach_(HWND& hwnd, args.handles)
		{
			if(g_prev_wnd_proc.find(hwnd) == g_prev_wnd_proc.end())
			{
				g_prev_wnd_proc[hwnd] = (WNDPROC)SetWindowLongPtr(hwnd, GWL_WNDPROC, (LONG_PTR)&WndProcWrapper);
				// Mark the window as hooked so isRenderWindowReady()'s GetPropA fast-path can
				// actually skip calling back in here; without this, nothing ever set the prop,
				// so that check was always false and EnumWindows() ran on every single tick.
				SetPropA(hwnd, "C2C.WorldView.WndProcIdentity.v1", reinterpret_cast<HANDLE>(&WndProcWrapper));
				OutputDebugString(CvString::format("Win32::update_hooks() wrapped new HWND 0x%08X\n", hwnd).c_str());
			}
		}
	}
}

HWND Win32::getToplevelWindow()
{
	EnumWindowsCallbackArgs args(::GetCurrentProcessId());
	if (::EnumWindows(&EnumWindowsCallback, (LPARAM)&args) == FALSE || args.handles.empty())
	{
		return NULL;
	}
	return args.handles[0];
}

bool Win32::isFocused()
{
	EnumWindowsCallbackArgs args(::GetCurrentProcessId());
	if (::EnumWindows(&EnumWindowsCallback, (LPARAM)&args) == FALSE)
	{
		return NULL;
	}
	return algo::any_of_equal(args.handles, GetFocus());
}

unsigned int Win32::getRenderWindowEpoch()
{
	return renderWindowEpoch;
}

bool Win32::isRenderWindowReady()
{
	static RenderWindowReadiness readiness;
	HWND window = GetForegroundWindow();
	if (window) window = GetAncestor(window, GA_ROOT);
	DWORD process = 0;
	RECT client = { 0, 0, 0, 0 };
	const bool active = window && GetWindowThreadProcessId(window, &process)
		&& process == GetCurrentProcessId() && !IsIconic(window) && GetClientRect(window, &client);
	// A normal HUD may never register a technology-screen wheel listener.
	// Install the existing native hook on the render window itself so an entire
	// focus-loss/reset cycle is observed even when no frame callback runs in it.
	if (active && GetPropA(window, "C2C.WorldView.WndProcIdentity.v1") != reinterpret_cast<HANDLE>(&WndProcWrapper))
		update_hooks();
	const bool ready = readiness.update(GetTickCount(), reinterpret_cast<size_t>(window),
		client.right - client.left, client.bottom - client.top, renderWindowEpoch, active);
	static int previous = -1;
	static unsigned int previousEpoch = ~0u;
	const int state = ready ? 2 : active ? 1 : 0;
	if (state != previous || renderWindowEpoch != previousEpoch)
	{
		previous = state; previousEpoch = renderWindowEpoch;
		char path[MAX_PATH];
		const DWORD length = GetEnvironmentVariableA("C2C_RENDER_WINDOW_TRACE", path, sizeof(path));
		if (length && length < sizeof(path))
			if (FILE* file = fopen(path, "at"))
			{
				fprintf(file, "%lu\t%u\t%d\t%p\t%ld\t%ld\n", GetTickCount(), renderWindowEpoch,
					state, window, client.right - client.left, client.bottom - client.top);
				fclose(file);
			}
	}
	return ready;
}

POINT Win32::getCursorPos()
{
	POINT p;
	// Just assume these work, if they don't then we have bigger problems than mouse pos not being correct
	::GetCursorPos(&p);
	::ScreenToClient(getToplevelWindow(), &p);
	return p;
}

POINT Win32::getCursorPosInRenderArea(int width, int height)
{
	const HWND window = getToplevelWindow();
	POINT cursor;
	RECT client;
	if (!window || width <= 0 || height <= 0 || !::GetCursorPos(&cursor)
		|| !::ScreenToClient(window, &cursor) || !::GetClientRect(window, &client)
		|| client.right <= 0 || client.bottom <= 0 || !::PtInRect(&client, cursor))
	{
		const POINT invalid = { -1, -1 };
		return invalid;
	}
	// The back buffer can be stretched to a different client area in windowed mode.
	cursor.x = static_cast<LONG>(static_cast<long long>(cursor.x) * width / client.right);
	cursor.y = static_cast<LONG>(static_cast<long long>(cursor.y) * height / client.bottom);
	return cursor;
}

bool Win32::isLMB()
{
	return ::GetAsyncKeyState(VK_LBUTTON) != 0;
}

bool Win32::isRMB()
{
	return ::GetAsyncKeyState(VK_RBUTTON) != 0;
}

bool Win32::isMMB()
{
	return ::GetAsyncKeyState(VK_MBUTTON) != 0;
}

POINT Win32::screenToClient(POINT screenPos)
{
	::ScreenToClient(getToplevelWindow(), &screenPos);
	return screenPos;
}

int Win32::registerMouseWheelListener()
{
	Win32::update_hooks();
	int handle = ++g_nextHandle;
	g_mouse_wheel_cumulative.push_back(MouseWheelInfo(handle));
	OutputDebugString(CvString::format("Win32::registerMouseWheelListener %d\n", handle).c_str());
	return handle;
}

void Win32::unregisterMouseWheelListener(int handle)
{
	foreach_(MouseWheelInfo& info, g_mouse_wheel_cumulative)
	{
		if (info.handle == handle)
		{
			g_mouse_wheel_cumulative.erase(&info);
			break;
		}
	}
	OutputDebugString(CvString::format("Win32::unregisterMouseWheelListener %d\n", handle).c_str());
}

float Win32::getMouseWheelDiff(int handle)
{
	foreach_(MouseWheelInfo& info, g_mouse_wheel_cumulative)
	{
		if (info.handle == handle)
		{
			const float w = info.cumulative;
			info.cumulative = 0;
			return w;
		}
	}
	return 0.f;
}

void Win32::pythonPublish()
{
	using namespace boost::python;
	class_<Win32>("Win32")
		.def("isRenderWindowReady", &Win32::isRenderWindowReady)
		.staticmethod("isRenderWindowReady")
		.def("getRenderWindowEpoch", &Win32::getRenderWindowEpoch)
		.staticmethod("getRenderWindowEpoch")

		.def("getCursorPos", &Win32::getCursorPos)
		.staticmethod("getCursorPos")
		.def("getCursorPosInRenderArea", &Win32::getCursorPosInRenderArea)
		.staticmethod("getCursorPosInRenderArea")
		.def("screenToClient", &Win32::screenToClient)
		.staticmethod("screenToClient")

		.def("isLMB", &Win32::isLMB)
		.staticmethod("isLMB")
		.def("isRMB", &Win32::isRMB)
		.staticmethod("isRMB")
		.def("isMMB", &Win32::isMMB)
		.staticmethod("isMMB")

		.def("registerMouseWheelListener", &Win32::registerMouseWheelListener)
		.staticmethod("registerMouseWheelListener")
		.def("unregisterMouseWheelListener", &Win32::unregisterMouseWheelListener)
		.staticmethod("unregisterMouseWheelListener")
		.def("getMouseWheelDiff", &Win32::getMouseWheelDiff)
		.staticmethod("getMouseWheelDiff")
	;
}
