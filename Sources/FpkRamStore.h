#pragma once

// BtS 3.19 x86 uses the file buffer interface below when an archive has no mapped view.
namespace FpkRamStore
{
#if defined(_WIN32) && defined(_M_IX86)
	class Buffer;
	struct File
	{
		void* methods;
		HANDLE file, mapping;
		BYTE *begin, *end, *cursor;
		Buffer* buffer;
		const char* path;
		DWORD mode, size;
	};

	struct Archive
	{
		void* methods;
		CRITICAL_SECTION lock;
		File stream;
	};
	struct Node { Node *next, *prev; const char* name; Archive* archive; };
	struct Catalogue { BYTE unused[0x54]; Node* head; };
	struct SearchPath { DWORD unused; Catalogue **begin, **end; };
	STATIC_ASSERT(offsetof(Archive, stream) == 0x1c && sizeof(File) == 0x28, BtS_x86_archive_layout_mismatch);

	// One small sliding view per archive. Entry reads are already serialized by
	// BtS under Archive::lock. No pointer into this view escapes read().
	class Buffer
	{
		enum { Window = 4 * 1024 * 1024 };
		HANDLE section;
		const BYTE* view;
		DWORD first, position;
		Archive* owner;

		void discardView()
		{
			if (view) UnmapViewOfFile(view);
			view = NULL;
		}

	public:
		Buffer() : section(NULL), view(NULL), first(0), position(0), owner(NULL) {}

		// This is the engine's buffer interface, including its deleting destructor
		// slot. Storage belongs to the DLL. Closing a stream just releases its data.
		virtual void* destroy(unsigned int)
		{
			discardView();
			if (section) CloseHandle(section);
			section = NULL;
			owner = NULL;
			return this;
		}
		virtual DWORD flush() { return 0; }
		virtual DWORD read(void* output, DWORD count)
		{
			const File& f = owner->stream;
			if (!output || position >= f.size) return 0;
			if (count > f.size - position) count = f.size - position;
			DWORD done = 0;
			while (done < count)
			{
				if (!view || position - first >= Window)
				{
					discardView();
					first = position & ~(Window - 1);
					const DWORD length = std::min<DWORD>(Window, f.size - first);
					view = static_cast<const BYTE*>(MapViewOfFile(section, FILE_MAP_READ, 0, first, length));
					if (!view)
					{
						// Under extreme VA pressure keep the native file as a fallback.
						DWORD got = 0;
						if (SetFilePointer(f.file, position, NULL, FILE_BEGIN) == position
							&& ReadFile(f.file, static_cast<BYTE*>(output) + done, count - done, &got, NULL))
						{
							position += got;
							done += got;
						}
						break;
					}
				}
				const DWORD offset = position - first;
				const DWORD chunk = std::min<DWORD>(count - done, Window - offset);
				memcpy(static_cast<BYTE*>(output) + done, view + offset, chunk);
				position += chunk;
				done += chunk;
			}
			return done;
		}
		virtual DWORD write(const void*, DWORD) { return 0; }
		virtual DWORD seek(LONG distance, DWORD origin)
		{
			const DWORD size = owner->stream.size;
			const __int64 target = static_cast<__int64>(origin == FILE_BEGIN ? 0 :
				origin == FILE_CURRENT ? position : size) + distance;
			if (origin > FILE_END || target < 0 || target > size) return INVALID_SET_FILE_POINTER;
			return position = static_cast<DWORD>(target);
		}

		bool attach(Archive& archive)
		{
			File& f = archive.stream;
			if (f.buffer || !f.file || f.mode != 1 || !f.mapping || !f.begin
				|| f.size < 13 || f.size > 0x7fffffff || f.end != f.begin + f.size
				|| f.cursor < f.begin || f.cursor > f.end) return false;

			// Keep the original view intact until every byte has been copied.
			section = CreateFileMappingA(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, f.size, NULL);
			if (!section) return false;
			for (DWORD start = 0; start < f.size; start += Window)
			{
				const DWORD length = std::min<DWORD>(Window, f.size - start);
				void* dest = MapViewOfFile(section, FILE_MAP_WRITE, 0, start, length);
				if (!dest) { destroy(0); return false; }
				const bool copied = copySource(dest, f.begin + start, length);
				UnmapViewOfFile(dest);
				if (!copied) { destroy(0); return false; }
			}
			position = static_cast<DWORD>(f.cursor - f.begin);
			if (!UnmapViewOfFile(f.begin)) { destroy(0); return false; }
			CloseHandle(f.mapping);
			f.mapping = NULL;
			f.begin = f.end = f.cursor = NULL;
			owner = &archive;
			f.buffer = this;
			return true;
		}

		static bool copySource(void* dest, const void* source, DWORD length)
		{
			__try { memcpy(dest, source, length); }
			__except (GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR ? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH)
			{ return false; }
			return true;
		}

		void detach()
		{
			if (!owner) return;
			Archive* archive = owner;
			EnterCriticalSection(&archive->lock);
			if (archive->stream.buffer == this)
			{
				archive->stream.buffer = NULL;
				SetFilePointer(archive->stream.file, position, NULL, FILE_BEGIN);
			}
			destroy(0);
			LeaveCriticalSection(&archive->lock);
		}
	};

	static const unsigned int MaxModArchives = 16;
	static const char* const basePaths[] = {
		"..\\assets\\assets0.fpk", "..\\assets\\assets1.fpk",
		"..\\assets\\assets2.fpk", "..\\assets\\assets3.fpk"
	};
	static const unsigned int BaseArchives = sizeof(basePaths) / sizeof(basePaths[0]);
	static const unsigned int MaxArchives = MaxModArchives + BaseArchives;
	static Buffer buffers[MaxArchives];
	static unsigned int used = 0;
	static const void* const archiveMethods = reinterpret_cast<const void*>(0xb14554);
	static const void* const fileMethods = reinterpret_cast<const void*>(0xac6bf4);

	static bool imageRange(const BYTE* image, const void* address, size_t length, DWORD access)
	{
		MEMORY_BASIC_INFORMATION region;
		if (!VirtualQuery(address, &region, sizeof(region)) || region.AllocationBase != image
			|| region.Type != MEM_IMAGE || region.State != MEM_COMMIT
			|| (region.Protect & PAGE_GUARD) || !(region.Protect & access)) return false;
		const size_t offset = static_cast<const BYTE*>(address) - static_cast<const BYTE*>(region.BaseAddress);
		return length <= region.RegionSize - offset;
	}

	// Match the instruction bytes and, when present, the absolute address encoded after them.
	template<size_t N>
	static bool matches(const BYTE* image, DWORD rva, const char (&code)[N], const void* operand = NULL)
	{
		const BYTE* p = image + rva;
		const size_t length = N - 1;
		return imageRange(image, p, length + (operand ? sizeof(operand) : 0),
				PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)
			&& !memcmp(p, code, length) && (!operand || !memcmp(p + length, &operand, sizeof(operand)));
	}

	static bool collect(Catalogue* catalogue, Archive** archives, unsigned int& count, Archive** base)
	{
		if (!catalogue) return true;
		Node* const head = catalogue->head;
		if (!head) return false;
		Node* prev = head;
		for (Node* node = head->next; node != head; node = node->next)
		{
			if (!node || node->prev != prev) return false;
			prev = node;
			Archive* archive = node->archive;
			if (!archive || archive->methods != archiveMethods || archive->stream.methods != fileMethods) return false;
			const char* path = archive->stream.path;
			const char* name = path ? strrchr(path, '\\') : NULL;
			if (!name) continue;
			const char* ext = strrchr(name, '.');
			if (!ext || _stricmp(ext, ".fpk")) continue;
			if (!_strnicmp(name + 1, "C2C", 3))
			{
				if (count < MaxModArchives) archives[count++] = archive;
				continue;
			}
			for (unsigned int i = 0; i < BaseArchives; ++i)
				if (!_stricmp(path, basePaths[i])) base[i] = archive;
		}
		return head->prev == prev;
	}

	// Inspect all catalogues under the engine lock before changing any stream.
	static unsigned int findArchives(const SearchPath* paths, Catalogue* fallback, Archive** archives)
	{
		__try
		{
			unsigned int count = 0;
			Archive* base[BaseArchives] = {};
			if (paths)
			{
				Catalogue** i = paths->begin;
				for (; i < paths->end; ++i)
					if (!collect(*i, archives, count, base)) return 0;
				if (i != paths->end) return 0;
			}
			if (!collect(fallback, archives, count, base)) return 0;
			// Give C2C archives first claim on system commit, regardless of catalogue order.
			for (unsigned int i = 0; i < BaseArchives; ++i)
				if (base[i]) archives[count++] = base[i];
			return count;
		}
		__except (GetExceptionCode() == EXCEPTION_ACCESS_VIOLATION || GetExceptionCode() == EXCEPTION_IN_PAGE_ERROR
			? EXCEPTION_EXECUTE_HANDLER : EXCEPTION_CONTINUE_SEARCH)
		{ return 0; }
	}

	static void start()
	{
		const BYTE* image = reinterpret_cast<const BYTE*>(GetModuleHandleA(NULL));
		if (used || image != reinterpret_cast<const BYTE*>(0x400000)) return;

		// FPK entry reads and the file buffer's read and seek calls.
		if (!matches(image, 0x286275, "\xff\x52\x2c\x8b\x44\x24\x1c\x8b\x16\x53\x50\x8b\xce\xff\x52\x30")
			|| !matches(image, 0x288ffb, "\x8b\x11\x55\x50\xff\x52\x08")
			|| !matches(image, 0x289191, "\x8b\x4e\x18\x8b\x11\x5e\xff\x62\x10")) return;

		// Verify the addresses used by the loader before touching the lock or either catalogue.
		CRITICAL_SECTION* const lock = reinterpret_cast<CRITICAL_SECTION*>(0xbbd0fc);
		SearchPath** const paths = reinterpret_cast<SearchPath**>(0xbe29d0);
		Catalogue** const fallback = reinterpret_cast<Catalogue**>(0xbe29d4);
		const DWORD writable = PAGE_READWRITE | PAGE_WRITECOPY;
		if (!matches(image, 0x286c80, "\x51\x55\x56\x57\x68", lock)
			|| !matches(image, 0x28705e, "\x8b\x15", paths)
			|| !matches(image, 0x2870b5, "\x8b\x0d", fallback)
			|| !matches(image, 0x28b7c0, "\x8d\x46\x04\x50\xc7\x06", archiveMethods)
			|| !matches(image, 0x28b7d0, "\x33\xc0\xc7\x46\x1c", fileMethods)
			// SearchPath begin/end at +4/+8, catalogue sentinel at +0x54 and node archive at +0xc.
			|| !matches(image, 0x287068, "\x8b\x72\x04\x85\xf6\x75\x04\x33\xc9\xeb\x08\x8b\x4a\x08")
			|| !matches(image, 0x28e2f9, "\x8b\x44\x24\x0c\x3b\x47\x54\x75\x04\x33\xf6\xeb\x03\x8b\x70\x0c")
			|| !imageRange(image, lock, sizeof(*lock), writable)
			|| !imageRange(image, paths, sizeof(*paths), writable)
			|| !imageRange(image, fallback, sizeof(*fallback), writable)) return;

		Archive* archives[MaxArchives];
		EnterCriticalSection(lock);
		const unsigned int count = findArchives(*paths, *fallback, archives);
		for (unsigned int i = 0; i < count; ++i)
		{
			Archive* archive = archives[i];
			EnterCriticalSection(&archive->lock);
			if (buffers[used].attach(*archive)) ++used;
			LeaveCriticalSection(&archive->lock);
		}
		LeaveCriticalSection(lock);
	}

	// SystemPaths.py resolves UserSettings relative to the game executable,
	// even in a development install with a redirected DLL source directory.
	// Wait for BUG itself on first run or if the value is ambiguous.
	static void startFromSettings()
	{
		wchar_t path[MAX_PATH];
		const DWORD length = GetModuleFileNameW(NULL, path, MAX_PATH);
		if (!length || length >= MAX_PATH) return;
		wchar_t* const name = wcsrchr(path, L'\\');
		if (!name) return;
		const std::wstring ini = std::wstring(path, name + 1)
			+ L"Mods\\Caveman2Cosmos\\UserSettings\\BUG Main Interface.ini";
		wchar_t value[16];
		if (GetPrivateProfileStringW(L"Main", L"FPKRAMCache", L"", value, 16, ini.c_str())
			&& (!_wcsicmp(value, L"True") || !wcscmp(value, L"1"))) start();
	}

	static void shutdown()
	{
		while (used) buffers[--used].detach();
	}
#else
	static void start() {}
	static void startFromSettings() {}
	static void shutdown() {}
#endif
}
