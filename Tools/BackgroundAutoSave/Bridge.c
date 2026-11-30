/* Captures an immutable native save on the engine thread. No game objects are
   read by the worker. Large V4 bodies are spooled with bounded memory. */
#include "Protocol.h"
#include <Python.h>

static ZInit original_init;
static ZDeflate original_deflate;
static ZEnd original_end;
static void* original_md5;
static HANDLE raw_file = INVALID_HANDLE_VALUE;
static DWORD owner, buffered, streams, ended, failed, emitted;
static uint64_t raw_bytes;
static int compression_level;
static ZStream* captured_stream;
static unsigned char* buffer;
static unsigned char* checksum;
static DWORD checksum_bytes;
static WCHAR prefix[MAX_PATH_CHARS];

static int drain(void)
{
    if (buffered && !write_all(raw_file, buffer, buffered)) failed = 1;
    buffered = 0;
    return !failed;
}

static void __cdecl capture_checksum(const unsigned char* data, DWORD length)
{
    if (!owner || owner != GetCurrentThreadId()) return;
    /* This call site hashes the native rollup, including passwords and LMA.
       Capture the actual buffer rather than reconstructing branch-specific
       InitCore fields or reading live game state on the worker. */
    if (checksum || length < 76 || length > MAX_CHECKSUM ||
        memcmp(data + length - 4, "\x4d\xe6\x40\xbb", 4)) { failed = 1; return; }
    checksum = HeapAlloc(GetProcessHeap(), 0, length);
    if (!checksum) { failed = 1; return; }
    memcpy(checksum, data, length);
    checksum_bytes = length;
}

__declspec(naked) static void md5_capture(void)
{
    __asm {
        pushfd
        pushad
        mov eax, [esp + 44]
        push eax
        mov eax, [esp + 44]
        push eax
        call capture_checksum
        add esp, 8
        popad
        popfd
        jmp dword ptr [original_md5]
    }
}

static int __cdecl start_deflate(ZStream* stream, int level, const char* version, int size)
{
    if (!owner || owner != GetCurrentThreadId()) return original_init(stream, level, version, size);
    if (streams++ || size != sizeof(ZStream) || !version || version[0] != '1') {
        failed = 1; return -2;
    }
    captured_stream = stream;
    compression_level = level;
    stream->total_in = stream->total_out = 0;
    stream->msg = NULL;
    return 0;
}

static int __cdecl stream_deflate(ZStream* stream, int flush)
{
    if (!owner || stream != captured_stream) return original_deflate(stream, flush);
    if (owner != GetCurrentThreadId() || failed || (flush != 0 && flush != 2) ||
        (!emitted && stream->avail_out < sizeof(marker))) { failed = 1; return -2; }
    while (stream->avail_in) {
        DWORD n = BUFFER_BYTES - buffered;
        if (n > stream->avail_in) n = stream->avail_in;
        memcpy(buffer + buffered, stream->next_in, n);
        buffered += n; raw_bytes += n;
        stream->next_in += n; stream->avail_in -= n; stream->total_in += n;
        if (buffered == BUFFER_BYTES && !drain()) return -2;
    }
    if (!emitted) {
        memcpy(stream->next_out, marker, sizeof(marker));
        stream->next_out += sizeof(marker); stream->avail_out -= sizeof(marker);
        stream->total_out += sizeof(marker); emitted = 1;
    }
    return 0;
}

static int __cdecl end_deflate(ZStream* stream)
{
    if (!owner || stream != captured_stream) return original_end(stream);
    ++ended;
    return drain() ? 0 : -2;
}

static int replace_pointer(void** location, void* value)
{
    DWORD old, ignored;
    if (!VirtualProtect(location, sizeof(void*), PAGE_READWRITE, &old)) return 0;
    *location = value;
    VirtualProtect(location, sizeof(void*), old, &ignored);
    return 1;
}

static PyObject* install(PyObject* self, PyObject* unused)
{
    BYTE* base = (BYTE*)GetModuleHandleW(NULL);
    IMAGE_NT_HEADERS* nt = (IMAGE_NT_HEADERS*)(base + ((IMAGE_DOS_HEADER*)base)->e_lfanew);
    IMAGE_IMPORT_DESCRIPTOR* desc;
    void** slots[3] = {0};
    void* replacements[3] = {start_deflate, stream_deflate, end_deflate};
    const char* names[3] = {"deflateInit_", "deflate", "deflateEnd"};
    BYTE* call = base + 0x000af3d8;
    DWORD old, ignored;
    unsigned i;
    (void)self; (void)unused;
    if (original_md5) Py_RETURN_TRUE;
    if (nt->FileHeader.Machine != IMAGE_FILE_MACHINE_I386 ||
        nt->OptionalHeader.SizeOfImage < 0x00287bb7)
        return PyErr_Format(PyExc_RuntimeError, "Unsupported executable for background autosaves");
    if (memcmp(call, "\xe8\xd3\x87\x1d\x00", 5) ||
        memcmp(base + 0x00287bb0, "\x8b\x53\x10\x8b\x4c\x24\x08", 7))
        return PyErr_Format(PyExc_RuntimeError, "Unsupported BtS executable for background autosaves");
    desc = (IMAGE_IMPORT_DESCRIPTOR*)(base + nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
    for (; desc->Name; ++desc) {
        IMAGE_THUNK_DATA *name, *entry;
        if (!desc->OriginalFirstThunk) continue;
        name = (IMAGE_THUNK_DATA*)(base + desc->OriginalFirstThunk);
        entry = (IMAGE_THUNK_DATA*)(base + desc->FirstThunk);
        for (; name->u1.AddressOfData; ++name, ++entry) {
            IMAGE_IMPORT_BY_NAME* symbol;
            if (IMAGE_SNAP_BY_ORDINAL(name->u1.Ordinal)) continue;
            symbol = (IMAGE_IMPORT_BY_NAME*)(base + name->u1.AddressOfData);
            for (i=0; i<3; ++i) if (!strcmp((const char*)symbol->Name, names[i])) slots[i] = (void**)&entry->u1.Function;
        }
    }
    if (!slots[0] || !slots[1] || !slots[2])
        return PyErr_Format(PyExc_RuntimeError, "Native zlib imports were not found");
    original_init = (ZInit)*slots[0]; original_deflate = (ZDeflate)*slots[1]; original_end = (ZEnd)*slots[2];
    if (!VirtualProtect(call, 5, PAGE_EXECUTE_READWRITE, &old)) return PyErr_SetFromWindowsErr(0);
    for (i=0; i<3; ++i) if (!replace_pointer(slots[i], replacements[i])) {
        unsigned j;
        void* originals[3] = {(void*)original_init, (void*)original_deflate, (void*)original_end};
        for (j=0; j<i; ++j) replace_pointer(slots[j], originals[j]);
        VirtualProtect(call, 5, old, &ignored);
        return PyErr_SetFromWindowsErr(0);
    }
    original_md5 = base + 0x00287bb0;
    *(int32_t*)(call+1) = (int32_t)((BYTE*)md5_capture - (call+5));
    FlushInstructionCache(GetCurrentProcess(), call, 5);
    VirtualProtect(call, 5, old, &ignored);
    Py_RETURN_TRUE;
}

static int unicode_path(PyObject* value, WCHAR* out)
{
    if (!PyUnicode_Check(value) || PyUnicode_GET_SIZE(value) >= MAX_PATH_CHARS) {
        PyErr_SetString(PyExc_ValueError, "Expected a bounded Unicode file path"); return 0;
    }
    memcpy(out, PyUnicode_AS_UNICODE(value), PyUnicode_GET_SIZE(value)*sizeof(WCHAR));
    out[PyUnicode_GET_SIZE(value)] = 0;
    return 1;
}

static void clear_capture(int remove_raw)
{
    WCHAR path[MAX_PATH_CHARS];
    owner = 0;
    if (raw_file != INVALID_HANDLE_VALUE) CloseHandle(raw_file);
    raw_file = INVALID_HANDLE_VALUE;
    if (remove_raw && add_suffix(path, prefix, L".raw")) DeleteFileW(path);
    if (checksum) HeapFree(GetProcessHeap(), 0, checksum);
    checksum = NULL; checksum_bytes = 0;
    captured_stream = NULL;
}

static PyObject* begin(PyObject* self, PyObject* args)
{
    PyObject* value;
    WCHAR path[MAX_PATH_CHARS];
    (void)self;
    if (!PyArg_ParseTuple(args, "O", &value) || !unicode_path(value, path)) return NULL;
    if (!original_md5 || owner) return PyErr_Format(PyExc_RuntimeError, "Capture is unavailable or already active");
    wcscpy(prefix, path);
    if (!add_suffix(path, prefix, L".raw")) return PyErr_Format(PyExc_ValueError, "Capture path is too long");
    if (!buffer) buffer = HeapAlloc(GetProcessHeap(), 0, BUFFER_BYTES);
    if (!buffer) return PyErr_NoMemory();
    raw_file = CreateFileW(path, GENERIC_WRITE, FILE_SHARE_READ, NULL, CREATE_NEW, FILE_ATTRIBUTE_TEMPORARY | FILE_FLAG_SEQUENTIAL_SCAN, NULL);
    if (raw_file == INVALID_HANDLE_VALUE) return PyErr_SetFromWindowsErr(0);
    buffered = streams = ended = failed = emitted = 0; raw_bytes = 0;
    owner = GetCurrentThreadId();
    Py_RETURN_NONE;
}

static PyObject* abort_capture(PyObject* self, PyObject* unused)
{
    (void)self; (void)unused;
    clear_capture(1);
    Py_RETURN_NONE;
}

static PyObject* finish(PyObject* self, PyObject* args)
{
    PyObject *shell_value, *output_value;
    WCHAR shell_path[MAX_PATH_CHARS], output[MAX_PATH_CHARS], temp[MAX_PATH_CHARS], job[MAX_PATH_CHARS];
    unsigned keep, turn;
    HANDLE input = INVALID_HANDLE_VALUE, request = INVALID_HANDLE_VALUE;
    unsigned char* shell = NULL;
    DWORD size, error = ERROR_INVALID_DATA;
    JobHeader h;
    int ok = 0;
    (void)self;
    if (!PyArg_ParseTuple(args, "OOII", &shell_value, &output_value, &keep, &turn) ||
        !unicode_path(shell_value, shell_path) || !unicode_path(output_value, output)) return NULL;
    if (!owner || owner != GetCurrentThreadId() || failed || streams != 1 || ended != 1 ||
        !emitted || !raw_bytes || !checksum || !drain()) goto done;
    CloseHandle(raw_file); raw_file = INVALID_HANDLE_VALUE;
    input = CreateFileW(shell_path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, NULL);
    if (input == INVALID_HANDLE_VALUE) goto done;
    size = GetFileSize(input, NULL);
    if (!size || size > MAX_SHELL) goto done;
    shell = HeapAlloc(GetProcessHeap(), 0, size);
    if (!shell) { error = ERROR_NOT_ENOUGH_MEMORY; goto done; }
    if (!read_all(input, shell, size)) goto done;
    if (!add_suffix(temp, prefix, L".tmp") || !add_suffix(job, prefix, L".job")) goto done;
    request = CreateFileW(temp, GENERIC_WRITE, 0, NULL, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, NULL);
    if (request == INVALID_HANDLE_VALUE) goto done;
    memset(&h, 0, sizeof(h));
    h.magic = JOB_MAGIC; h.version = JOB_VERSION; h.level = compression_level;
    h.keep = keep; h.turn = turn; h.pathChars = (uint32_t)wcslen(output)+1;
    h.shellBytes = size; h.checksumBytes = checksum_bytes; h.rawBytes = raw_bytes;
    if (!write_all(request, &h, sizeof(h)) || !write_all(request, output, h.pathChars*sizeof(WCHAR)) ||
        !write_all(request, shell, size) || !write_all(request, checksum, checksum_bytes) || !FlushFileBuffers(request)) goto done;
    CloseHandle(request); request = INVALID_HANDLE_VALUE;
    ok = MoveFileExW(temp, job, MOVEFILE_WRITE_THROUGH) != 0;
done:
    if (input != INVALID_HANDLE_VALUE) CloseHandle(input);
    if (request != INVALID_HANDLE_VALUE) CloseHandle(request);
    if (shell) HeapFree(GetProcessHeap(), 0, shell);
    clear_capture(!ok);
    if (!ok) return PyErr_SetFromWindowsErr(error);
    DeleteFileW(shell_path);
    Py_RETURN_NONE;
}

static PyObject* paths(PyObject* self, PyObject* unused)
{
    WCHAR module[MAX_PATH_CHARS], exe[MAX_PATH_CHARS];
    WCHAR *a, *b;
    DWORD x, y;
    (void)self; (void)unused;
    x=GetModuleFileNameW(GetModuleHandleW(L"_c2c_background_save.pyd"),module,MAX_PATH_CHARS);
    y=GetModuleFileNameW(NULL,exe,MAX_PATH_CHARS);
    if(!x||x>=MAX_PATH_CHARS||!y||y>=MAX_PATH_CHARS)return PyErr_SetFromWindowsErr(0);
    a=wcsrchr(module,L'\\');b=wcsrchr(exe,L'\\');
    if(!a||!b)return PyErr_Format(PyExc_RuntimeError,"Runtime paths are unavailable");
    return Py_BuildValue("NN",PyUnicode_FromWideChar(module,a-module),PyUnicode_FromWideChar(exe,b-exe));
}

static PyMethodDef methods[] = {
    {"install", install, METH_NOARGS, NULL},
    {"begin", begin, METH_VARARGS, NULL},
    {"finish", finish, METH_VARARGS, NULL},
    {"abort", abort_capture, METH_NOARGS, NULL},
    {"paths", paths, METH_NOARGS, NULL},
    {NULL, NULL, 0, NULL}
};
PyMODINIT_FUNC init_c2c_background_save(void) { Py_InitModule("_c2c_background_save", methods); }
