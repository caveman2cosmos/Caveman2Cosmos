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

	static Buffer buffers[16];
	static unsigned int used = 0;

	static void cache(Catalogue* catalogue)
	{
		if (!catalogue || !catalogue->head) return;
		Node* const head = catalogue->head;
		for (Node* node = head->next; node != head && used < sizeof(buffers) / sizeof(buffers[0]); node = node->next)
		{
			Archive* archive = node->archive;
			if (!archive || archive->methods != reinterpret_cast<void*>(0xb14554)
				|| archive->stream.methods != reinterpret_cast<void*>(0xac6bf4)) continue;
			const char* path = archive->stream.path;
			const char* name = path ? strrchr(path, '\\') : NULL;
			if (!name || _strnicmp(name + 1, "C2C", 3) || !strrchr(name, '.')
				|| _stricmp(strrchr(name, '.'), ".fpk")) continue;
			EnterCriticalSection(&archive->lock);
			if (buffers[used].attach(*archive)) ++used;
			LeaveCriticalSection(&archive->lock);
		}
	}

	static void start()
	{
		// The catalogue and buffer interface are private to this particular EXE.
		// Do not touch any engine objects on other builds.
		const BYTE* image = reinterpret_cast<const BYTE*>(GetModuleHandleA(NULL));
		if (used || image != reinterpret_cast<const BYTE*>(0x400000)) return;
		const IMAGE_NT_HEADERS* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(
			image + reinterpret_cast<const IMAGE_DOS_HEADER*>(image)->e_lfanew);
		if (nt->FileHeader.TimeDateStamp != 0x4a0c27e6 || nt->OptionalHeader.SizeOfImage != 0xc0a000
			|| memcmp(image + 0x286275, "\xff\x52\x2c\x8b\x44\x24\x1c\x8b\x16\x53\x50\x8b\xce\xff\x52\x30", 16)
			|| memcmp(image + 0x288ffb, "\x8b\x11\x55\x50\xff\x52\x08", 7)
			|| memcmp(image + 0x289191, "\x8b\x4e\x18\x8b\x11\x5e\xff\x62\x10", 9)) return;

		CRITICAL_SECTION* lock = reinterpret_cast<CRITICAL_SECTION*>(0xbbd0fc);
		EnterCriticalSection(lock);
		const SearchPath* paths = *reinterpret_cast<SearchPath**>(0xbe29d0);
		if (paths)
			for (Catalogue** i = paths->begin; i != paths->end; ++i) cache(*i);
		cache(*reinterpret_cast<Catalogue**>(0xbe29d4));
		LeaveCriticalSection(lock);
	}

	static void shutdown()
	{
		while (used) buffers[--used].detach();
	}
#else
	static void start() {}
	static void shutdown() {}
#endif
}
