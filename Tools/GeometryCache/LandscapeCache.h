#pragma once

// These three BtS arrays are also read outside of Draw (picking, fog updates,
// river carving). Let Windows fault file pages in at their original addresses.
// The terrain ring decides which pages to keep when trimming the working set.
namespace LandscapeCache {
    enum Layer { Heights, Corners, Fog, Layers };
    constexpr UINT pageBytes=4096; // x86
    static SRWLOCK lock=SRWLOCK_INIT;
    static bool installed=false;
    static float plotSize;
    static UINT width,height;

    // The engine indexes the three native arrays directly, including during
    // loads and picking. Place each in a fitting hole without splitting a
    // larger one. A concurrent allocation may win the race, so retry with
    // the normal OS allocator if the preferred address is unavailable.
    static BYTE* mapSurface(HANDLE section,UINT size) {
        ULONG_PTR address=0,best=0;
        UINT64 waste=UINT64(-1);
        const UINT granularity=65536; // Win32 file view alignment
        MEMORY_BASIC_INFORMATION m;
        while (VirtualQuery(reinterpret_cast<void*>(address),&m,sizeof(m))) {
            const UINT64 end=UINT64(ULONG_PTR(m.BaseAddress))+m.RegionSize;
            if (m.State==MEM_FREE) {
                const UINT64 first=(UINT64(address)+granularity-1)&~UINT64(granularity-1);
                if (first && end>=first+size && end-first-size<waste) {
                    best=ULONG_PTR(first);
                    waste=end-first-size;
                    if (waste<granularity) break;
                }
            }
            if (end<=address || end>MAXDWORD) break;
            address=ULONG_PTR(end);
        }
        if (best) {
            void* view=MapViewOfFileEx(section,FILE_MAP_WRITE,0,0,size,reinterpret_cast<void*>(best));
            if (view) return static_cast<BYTE*>(view);
        }
        return static_cast<BYTE*>(MapViewOfFile(section,FILE_MAP_WRITE,0,0,size));
    }

    struct Surface {
        BYTE* data=nullptr;
        BYTE* keep=nullptr;
        UINT bytes=0,pages=0;

        bool open(UINT size) {
            if (data || !size) return false;
            HANDLE file=TerrainStore::temporary(this);
            if (file==INVALID_HANDLE_VALUE) return false;
            HANDLE section=CreateFileMappingW(file,nullptr,PAGE_READWRITE,0,size,nullptr);
            CloseHandle(file);
            if (!section) return false;
            BYTE* view=mapSurface(section,size);
            CloseHandle(section);
            if (!view) return false;
            UINT count=1+(size-1)/pageBytes;
            keep=new(std::nothrow) BYTE[count]();
            if (!keep) { UnmapViewOfFile(view); return false; }
            data=view;
            bytes=size;
            pages=count;
            return true;
        }
        void close() {
            UnmapViewOfFile(data);
            delete[] keep;
            *this=Surface();
        }
        void retain(UINT stride,UINT x,UINT y,UINT length,UINT rows) {
            if (!data || UINT64(y+rows-1)*stride+x+length>bytes) return;
            UINT offset=y*stride+x;
            for (UINT i=0;i<rows;++i,offset+=stride) {
                UINT first=offset/pageBytes,last=(offset+length-1)/pageBytes;
                memset(keep+first,1,last-first+1);
            }
        }
        void trim() {
            // We never lock these pages. VirtualUnlock on unlocked pages
            // removes them from the working set and reports ERROR_NOT_LOCKED.
            // The section remains writable even if the trim has no effect.
            for (UINT i=0;i<pages;) {
                if (keep[i]) { ++i; continue; }
                UINT start=i;
                do { ++i; } while (i<pages && !keep[i]);
                VirtualUnlock(data+start*pageBytes,(i-start)*pageBytes);
            }
        }
    };
    static Surface surfaces[Layers];

    static constexpr UINT nativeNew=0x8f4345,nativeDelete=0x8f46b0;
#include "LandscapeMeshes.h"

    // One local 9x9 grid per splat, up to 16 per buffer. The shader's
    // translation is available at draw time, not necessarily at stream bind.
    struct Footprint {
        float left,right,bottom,top;
        bool known=false;
        void measure(const BYTE* data,UINT bytes) {
            known=false;
            left=bottom=1.e7f;
            right=top=-1.e7f;
            for (UINT offset=0;offset<bytes;offset+=gridBytes) {
                for (UINT corner : {0u,8u,72u,80u}) {
                    float xy[2];
                    memcpy(xy,data+offset+corner*7*sizeof(float),sizeof(xy));
                    if (!(fabsf(xy[0])<1.e6f && fabsf(xy[1])<1.e6f)) {
                        left=right=0;
                        return;
                    }
                    left=(std::min)(left,xy[0]); right=(std::max)(right,xy[0]);
                    bottom=(std::min)(bottom,xy[1]); top=(std::max)(top,xy[1]);
                }
            }
        }
        bool pending() const { return !known && left<right && bottom<top; }
        void locate(IDirect3DDevice9* device) {
            float m[12];
            if (FAILED(device->GetVertexShaderConstantF(4,m,3)) ||
                m[0]!=1 || m[5]!=1 || m[10]!=1 || m[1]!=0 || m[4]!=0 ||
                !(fabsf(m[3])<1.e6f && fabsf(m[7])<1.e6f)) {
                left=right=0;
                return;
            }
            left+=m[3]; right+=m[3]; bottom+=m[7]; top+=m[7];
            known=true;
        }
        void retain() const {
            if (!known) return;
            const int x=int(floorf(left/plotSize+width*.5f));
            const int y=int(floorf(height*.5f-top/plotSize));
            const int w=int(ceilf(right/plotSize+width*.5f))-x;
            const int h=int(ceilf(height*.5f-bottom/plotSize))-y;
            if (w<=0 || h<=0 || w>8 || h>8) return;
            // Wrapped copies of a patch can be drawn one world away.
            const UINT u=(x%int(width)+int(width))%int(width);
            const UINT v=(y%int(height)+int(height))%int(height);
            for (UINT j=0;j<UINT(h);) {
                UINT row=(v+j)%height,ny=(std::min)(height-row,UINT(h)-j);
                for (UINT i=0;i<UINT(w);) {
                    UINT col=(u+i)%width,nx=(std::min)(width-col,UINT(w)-i);
                    // Corner records are 48 bytes. Height patches overlap
                    // at a sample. Fog has 4x4 records of 16 bytes per plot.
                    surfaces[Corners].retain((width+1)*48,col*48,row,48*(nx+1),ny+1);
                    surfaces[Heights].retain((width+1)*16+1,col*16,row*16,(nx+1)*16+1,(ny+1)*16+1);
                    surfaces[Fog].retain(width*4*16,col*4*16,row*4,nx*4*16,ny*4);
                    Mesh::retain(col,row,nx,ny);
                    i+=nx;
                }
                j+=ny;
            }
        }
    };

    // A surface backed by a native allocation must always use native delete[].
    static void* __cdecl allocate(Layer layer,UINT size) {
        AcquireSRWLockExclusive(&lock);
        Surface& s=surfaces[layer];
        void* view=nullptr;
        if (enabled && s.open(size)) {
            view=s.data;
            if (layer==Heights) {
                // BtS publishes both corner counts immediately before grid init.
                const UINT cols=*reinterpret_cast<UINT*>(0xbe25cc);
                const UINT rows=*reinterpret_cast<UINT*>(0xbe25c8);
                if (cols>1 && rows>1 && cols<=65536 && rows<=65536 &&
                    UINT64(cols*16+1)*(rows*16+1)==size) {
                    width=cols-1;
                    height=rows-1;
                }
            }
        }
        ReleaseSRWLockExclusive(&lock);
        return view ? view : reinterpret_cast<void* (__cdecl*)(UINT)>(nativeNew)(size);
    }
    static void* __cdecl heightGrid(UINT size) { return allocate(Heights,size); }
    static void* __cdecl materials(UINT size) { return allocate(Corners,size); }
    static void* __cdecl visibility(UINT size) { return allocate(Fog,size); }
    static void __cdecl release(void* ptr) {
        if (!ptr) return;
        AcquireSRWLockExclusive(&lock);
        for (Surface& s:surfaces) {
            if (ptr!=s.data) continue;
            if (&s==&surfaces[Heights]) width=height=0;
            s.close();
            ReleaseSRWLockExclusive(&lock);
            return;
        }
        ReleaseSRWLockExclusive(&lock);
        reinterpret_cast<void (__cdecl*)(void*)>(nativeDelete)(ptr);
    }

    // Match the live executable layout, as in FpkRamStore. Check every range
    // before reading instructions or redirecting any call.
    constexpr DWORD codeAccess=PAGE_EXECUTE_READ|PAGE_EXECUTE_READWRITE|PAGE_EXECUTE_WRITECOPY;
    static bool imageRange(const BYTE* image,const void* address,SIZE_T length,DWORD access) {
        MEMORY_BASIC_INFORMATION region;
        if (!VirtualQuery(address,&region,sizeof(region)) || region.AllocationBase!=image ||
            region.Type!=MEM_IMAGE || region.State!=MEM_COMMIT ||
            (region.Protect&PAGE_GUARD) || !(region.Protect&access)) return false;
        const SIZE_T offset=UINT(address)-UINT(region.BaseAddress);
        return length<=region.RegionSize-offset;
    }

    struct Site {
        UINT address,target;
        const char* before;
        const char* after;
        UINT replacement;
        void redirect(UINT destination) const {
            const DWORD offset=destination-address-5;
            memcpy(reinterpret_cast<BYTE*>(address)+1,&offset,sizeof(offset));
        }
        bool matches(const BYTE* image) const {
            const BYTE* p=reinterpret_cast<const BYTE*>(address);
            if (!imageRange(image,p-6,6+5+7,codeAccess) ||
                !imageRange(image,reinterpret_cast<const void*>(target),1,codeAccess)) return false;
            DWORD offset;
            memcpy(&offset,p+1,sizeof(offset));
            return p[0]==0xe8 && address+5+offset==target &&
                !memcmp(p-6,before,6) && !memcmp(p+5,after,7);
        }
    };
    // Visibility grid, corner table (teardown and rebuild), then height
    // samples. Install every release path before changing any allocation.
    static const Site sites[]={
        // Shared NiTriShapeData arrays, position pool, overlay writes and construction.
        {0x907304,Mesh::destroy,"\xeb\x27\x8b\x46\x20\x50","\x8b\x4e\x24\x51\xe8\xa4\xd3",UINT(Mesh::releasePosition)},
        {0x90730d,Mesh::destroy,"\xfe\xff\x8b\x4e\x24\x51","\x8b\x56\x28\x52\xe8\x9b\xd3",UINT(Mesh::releaseArray)},
        {0x907316,Mesh::destroy,"\xfe\xff\x8b\x56\x28\x52","\x8b\x46\x2c\x50\xe8\x92\xd3",UINT(Mesh::releaseArray)},
        {0x90731f,Mesh::destroy,"\xfe\xff\x8b\x46\x2c\x50","\x83\xc4\x10\x8b\x7e\x38\x85",UINT(Mesh::releaseArray)},
        {0x91607e,Mesh::destroy,"\xc7\x06\xd8\xda\xac\x00","\x8b\x7e\x54\x83\xc4\x04\x85",UINT(Mesh::releaseArray)},
        {0x49a8eb,0x9061c0,"\xb4\x00\x00\x00\x6a\x00","\x8b\xd0\x8b\x47\x78\x8b\xc8",UINT(Mesh::writableUV)},
        {0x49a983,0x931d50,"\x8d\x34\xd0\x55\x8b\xce","\x84\xc0\x75\x70\x8b\xcd\x8b",UINT(Mesh::colorCall)},
        {0x49b0b6,Mesh::build,"\x8b\x0c\x81\x52\x55\x53","\x8b\x44\x24\x0c\x8b\x7c\x24",UINT(Mesh::createCall)},
        {0x460c99,nativeDelete,"\xc0\x5e\x5b\x74\x0f\x50","\x83\xc4\x04\xc7\x07\x00\x00",UINT(release)},
        {0x47700b,nativeDelete,"\xff\x3b\xc7\x74\x0c\x50","\x83\xc4\x04\x89\x7e\x40\x8b",UINT(release)},
        {0x47701e,nativeDelete,"\x40\x3b\xc7\x74\x0c\x50","\x83\xc4\x04\x89\x7e\x40\x53",UINT(release)},
        {0x477218,nativeDelete,"\x40\x85\xc0\x74\x10\x50","\x83\xc4\x04\xc7\x43\x40\x00",UINT(release)},
        {0x4b7aaf,nativeDelete,"\xed\x3b\xc5\x74\x0c\x50","\x83\xc4\x04\x89\x6e\x58\x8b",UINT(release)},
        {0x460bab,nativeNew,"\xaf\xe8\xc1\xe5\x08\x55","\x83\xc4\x04\x89\x03\xff\x15",UINT(visibility)},
        {0x477265,nativeNew,"\x04\x76\xc1\xe0\x04\x50","\x83\xc4\x04\x5f\x89\x43\x40",UINT(materials)},
        {0x4b7c5e,nativeNew,"\xeb\x2a\x0f\xaf\xcb\x51","\x8b\x4e\x54\x8b\xf8\x8b\x46",UINT(heightGrid)}
    };
    static bool compatible(const BYTE* image) {
        const auto* dos=reinterpret_cast<const IMAGE_DOS_HEADER*>(image);
        if (!dos || dos->e_magic!=IMAGE_DOS_SIGNATURE || DWORD(dos->e_lfanew)>0x1000) return false;
        const auto* nt=reinterpret_cast<const IMAGE_NT_HEADERS*>(image+dos->e_lfanew);
        if (nt->Signature!=IMAGE_NT_SIGNATURE || nt->FileHeader.Machine!=IMAGE_FILE_MACHINE_I386 ||
            !imageRange(image,image+0x76d11,16,codeAccess) ||
            !imageRange(image,reinterpret_cast<const void*>(0xbe25c8),2*sizeof(UINT),PAGE_READWRITE|PAGE_WRITECOPY) ||
            memcmp(image+0x76d11,"\x89\x15\xcc\x25\xbe\x00\x8b\x54\x24\x20\x89\x2d\xc8\x25\xbe\x00",16)) return false;
        for (const Site& s:sites) if (!s.matches(image)) return false;
        return true;
    }

    // Called once at BUG startup, before the engine builds its landscape.
    // Validate every original call and obtain access to all pages first.
    static bool install(const BYTE* image,float scale) {
        if (UINT(image)!=0x400000 || !(scale>=1 && scale<=100000) || !compatible(image)) return false;
        constexpr UINT pages[]={0x460000,0x477000,0x4b7000,0x49a000,0x49b000,0x907000,0x916000};
        DWORD previous[_countof(pages)];
        UINT n=0;
        for (;n<_countof(pages);++n) {
            if (!VirtualProtect(reinterpret_cast<void*>(pages[n]),pageBytes,PAGE_EXECUTE_READWRITE,&previous[n])) break;
        }
        bool ok=n==_countof(pages);
        if (ok) {
            plotSize=scale;
            for (const Site& s:sites) s.redirect(s.replacement);
            if (!FlushInstructionCache(GetCurrentProcess(),nullptr,0)) {
                for (const Site& s:sites) s.redirect(s.target);
                FlushInstructionCache(GetCurrentProcess(),nullptr,0);
                ok=false;
            }
        }
        while (n) {
            DWORD ignored;
            --n;
            VirtualProtect(reinterpret_cast<void*>(pages[n]),pageBytes,previous[n],&ignored);
        }
        return ok;
    }
}
