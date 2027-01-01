#pragma once

// BtS supplies one to sixteen 9x9 grids of XYZ and two texture coordinates.
static constexpr UINT gridBytes=81*7*sizeof(float);

struct TerrainBuffer;
struct TerrainStore {
    // The file survives device resets. Rebuild default-pool buffers on demand.
    struct Slot { DWORD offset; Slot* next; };
    Slot* free[16]={};
    HANDLE file=INVALID_HANDLE_VALUE;
    DWORD end=0;
    UINT live=0;
    bool disabled=false,lost=false,retired=false;
    // Only the active page receives new grids. Other pages stay drawable.
    static constexpr UINT count=4,segmentBytes=1024*1024;
    static_assert(count>=3 && segmentBytes>=16*gridBytes);
    struct Segment {
        IDirect3DVertexBuffer9* buffer=nullptr;
        IDirect3DQuery9* fence=nullptr;
        UINT64 generation=1,lastBind=0;
        bool dirty=false;
    } segments[count];
    UINT active=0,cursor=0;
    UINT64 sequence=0;
    TerrainBuffer* bound=nullptr;
    BYTE scratch[16*gridBytes];

    bool owns(IDirect3DVertexBuffer9* buffer) const {
        for (const auto& s:segments) if (s.buffer==buffer) return true;
        return false;
    }

    // Only stream-zero binds can allocate. Fence previous draws in batches,
    // including hits on older segments. A failed bind may leave the old
    // stream drawable, so never recycle the currently bound segment here.
    UINT selectSegment(IDirect3DDevice9* device,UINT boundIndex,DWORD& flags) {
        UINT ready=count,oldest=count;
        for (UINT i=0;i<count;++i) {
            if (i==boundIndex) continue;
            auto& s=segments[i];
            if (s.dirty && (s.fence || SUCCEEDED(device->CreateQuery(D3DQUERYTYPE_EVENT,&s.fence)))) {
                s.dirty=FAILED(s.fence->Issue(D3DISSUE_END));
            }
            if (i==active) continue;
            if (oldest==count || s.lastBind<segments[oldest].lastBind) oldest=i;
            const bool done=!s.lastBind || (!s.dirty && s.fence->GetData(nullptr,0,0)==S_OK);
            if (!done) continue;
            if (ready==count || s.lastBind<segments[ready].lastBind) ready=i;
        }
        // A normal Lock starts a new NOOVERWRITE interval for this page
        // only. It can wait for outstanding draws if no page was ready.
        UINT next=ready<count ? ready : oldest;
        if (segments[next].lastBind) flags=0;
        return next;
    }

    void resetBuffer() {
        bound=nullptr;
        for (auto& s:segments) {
            if (s.buffer) s.buffer->Release();
            s.buffer=nullptr;
            if (s.fence) s.fence->Release();
            s.fence=nullptr;
            s.lastBind=0;
            s.dirty=false;
            ++s.generation;
        }
        active=cursor=0;
        sequence=0;
    }

    static HANDLE temporary(const void* resource) {
        WCHAR name[MAX_PATH];
        DWORD n=GetTempPathW(MAX_PATH,name);
        if (!n || n>=MAX_PATH-40) return INVALID_HANDLE_VALUE;
        wsprintfW(name+n,L"C2C-land-%08x-%08x.tmp",GetCurrentProcessId(),UINT(resource));
        return CreateFileW(name,GENERIC_READ|GENERIC_WRITE,0,nullptr,CREATE_NEW,
                           FILE_ATTRIBUTE_NORMAL|FILE_FLAG_DELETE_ON_CLOSE,nullptr);
    }
    Slot* reserve(UINT bytes) {
        if (disabled) return nullptr;
        if (file==INVALID_HANDLE_VALUE) {
            file=temporary(this);
            if (file==INVALID_HANDLE_VALUE) { disabled=true; return nullptr; }
        }
        auto& head=free[bytes/gridBytes-1];
        Slot* slot=head;
        if (slot) head=slot->next;
        else {
            if (end>MAXDWORD-bytes) return nullptr;
            slot=new(std::nothrow) Slot{end,nullptr};
            if (!slot) return nullptr;
            end+=bytes;
        }
        ++live;
        return slot;
    }
    void clear() {
        resetBuffer();
        if (file!=INVALID_HANDLE_VALUE) CloseHandle(file);
        file=INVALID_HANDLE_VALUE;
        end=0;
        for (auto& head:free) while (head) {
            auto* slot=head; head=slot->next; delete slot;
        }
    }
    ~TerrainStore() { clear(); }
    void release(Slot* slot,UINT bytes) {
        auto& head=free[bytes/gridBytes-1];
        slot->next=head; head=slot;
        if (!--live) clear();
    }
    bool transfer(Slot* slot,void* data,UINT bytes,bool save) {
        LARGE_INTEGER pos;
        pos.QuadPart=slot->offset;
        DWORD done=0;
        return SetFilePointerEx(file,pos,nullptr,FILE_BEGIN) &&
            (save ? WriteFile(file,data,bytes,&done,nullptr) : ReadFile(file,data,bytes,&done,nullptr)) &&
            done==bytes;
    }
};
