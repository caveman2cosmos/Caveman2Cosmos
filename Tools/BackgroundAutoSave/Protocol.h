/* Private transport only. Published files retain the native V4 save format. */
#ifndef C2C_BACKGROUND_SAVE_PROTOCOL
#define C2C_BACKGROUND_SAVE_PROTOCOL
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdint.h>
#include <string.h>
#include <wchar.h>
#include "../../Sources/AutoSaveUnitCombat.h"

enum { JOB_MAGIC = 0x31534143, JOB_VERSION = 2, JOB_VERSION_RAW = 1, BUFFER_BYTES = 4 * 1024 * 1024,
       MAX_SHELL = 4 * 1024 * 1024, MAX_CHECKSUM = 128 * 1024, MAX_PATH_CHARS = 2048 };
typedef struct JobHeader {
    uint32_t magic, version;
    int32_t level;
    uint32_t keep, pathChars, shellBytes, checksumBytes, turn;
    uint64_t rawBytes;
} JobHeader;
typedef struct ZStream {
    const unsigned char *next_in;
    unsigned avail_in;
    unsigned long total_in;
    unsigned char *next_out;
    unsigned avail_out;
    unsigned long total_out;
    char *msg;
    void *state, *alloc, *release, *opaque;
    int data_type;
    unsigned long adler, reserved;
} ZStream;
typedef int (__cdecl *ZInit)(ZStream*, int, const char*, int);
typedef int (__cdecl *ZDeflate)(ZStream*, int);
typedef int (__cdecl *ZEnd)(ZStream*);
static const unsigned char marker[] = {
    0x78,0x01,0x00,0x0f,0x00,0xf0,0xff,0x43,0x32,0x43,0x2d,0x52,0x41,0x57,
    0x2d,0x53,0x41,0x56,0x45,0x2d,0x56,0x31,0x00,0x00,0x00,0xff,0xff
};
static int write_all(HANDLE file, const void* data, DWORD size)
{
    DWORD n;
    return WriteFile(file, data, size, &n, NULL) && n == size;
}
static int read_all(HANDLE file, void* data, DWORD size)
{
    DWORD n;
    return ReadFile(file, data, size, &n, NULL) && n == size;
}
static int add_suffix(WCHAR* out, const WCHAR* prefix, const WCHAR* suffix)
{
    if (wcslen(prefix) + wcslen(suffix) >= MAX_PATH_CHARS) return 0;
    wcscpy(out, prefix); wcscat(out, suffix); return 1;
}
#endif
