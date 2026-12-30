#pragma once

// Included inside LandscapeCache. These offsets describe only the BtS 3.19
// landscape constructor and its NiTriShapeData, never arbitrary NiGeometry.
namespace Mesh {
    constexpr UINT patchSide=4,vertices=192,positionBytes=vertices*12;
    constexpr UINT destroy=0x8f46b6;
    static void nativeFree(void* p) {
        reinterpret_cast<void (__cdecl*)(void*)>(destroy)(p);
    }

    // Entries are published once under the landscape lock. Their addresses
    // live as long as the pinned bridge, including across device resets.
    template<UINT bytes> struct Template {
        alignas(16) BYTE copy[bytes];
        bool initialized=false;

        void share(BYTE*& ptr) {
            if (!ptr || ptr==copy) return;
            if (!initialized) {
                memcpy(copy,ptr,bytes);
                initialized=true;
            } else if (memcmp(copy,ptr,bytes)) return;
            nativeFree(ptr);
            ptr=copy;
        }
        void detach(BYTE*& ptr) const {
            if (ptr!=copy) return;
            // Use the same throwing allocator as the game's constructor.
            BYTE* local=reinterpret_cast<BYTE* (__cdecl*)(UINT)>(nativeNew)(bytes);
            memcpy(local,copy,bytes);
            ptr=local;
        }
    };
    static Template<vertices*12> normals;
    static Template<vertices*16> colors;
    static Template<vertices*8> uv;
    static Template<vertices*3> indices;

    static void __cdecl releaseArray(void* p) {
        if (p!=normals.copy && p!=colors.copy && p!=uv.copy && p!=indices.copy) nativeFree(p);
    }

    // Position data varies with elevation. Pack the grids by world block
    // instead of mapping one Windows allocation per small array.
    static Surface positions;
    static BYTE* used=nullptr;
    static UINT across=0,rows=0,live=0;

    static void storePosition(BYTE*& ptr,UINT x,UINT y,UINT w,UINT h) {
        if (!ptr || x%4 || y%4 || x/4>=w || y/4>=h) return;
        if (!positions.data) {
            if (w>16384 || h>16384 || UINT64(w)*h*positionBytes>MAXDWORD || !positions.open(w*h*positionBytes)) return;
            used=new(std::nothrow) BYTE[w*h]();
            if (!used) { positions.close(); return; }
            across=w;
            rows=h;
        }
        if (w!=across || h!=rows) return;
        const UINT index=(y/4)*across+x/4;
        if (used[index]) return; // A scene may still hold the previous mesh.
        BYTE* slot=positions.data+positionBytes*index;
        memcpy(slot,ptr,positionBytes);
        nativeFree(ptr);
        ptr=slot;
        used[index]=1;
        ++live;
    }
    static void __cdecl releasePosition(void* ptr) {
        AcquireSRWLockExclusive(&lock);
        const UINT offset=UINT(ptr)-UINT(positions.data);
        if (offset>=positions.bytes || offset%positionBytes || !used[offset/positionBytes]) {
            ReleaseSRWLockExclusive(&lock);
            nativeFree(ptr);
            return;
        }
        used[offset/positionBytes]=0;
        if (!--live) {
            positions.close();
            delete[] used;
            used=nullptr;
            across=rows=0;
        }
        ReleaseSRWLockExclusive(&lock);
    }
    static void retain(UINT col,UINT row,UINT nx,UINT ny) {
        if (!positions.data) return;
        // The mesh bank starts at the south edge, opposite to the height grid.
        if (across!=(width+3)/4 || rows!=(height+3)/4) return;
        row=height-row-ny;
        const UINT x=col/4,y=row/4;
        positions.retain(across*positionBytes,x*positionBytes,y,
            ((col+nx-1)/4+1-x)*positionBytes,(row+ny-1)/4+1-y);
    }

    static BYTE** arrays(UINT* patch) {
        if (!patch || patch[0]!=0xae840c || !patch[29]) return nullptr;
        UINT* shape=reinterpret_cast<UINT*>(patch[29]);
        if (shape[0]!=0xacbd00 || !shape[45]) return nullptr;
        UINT* data=reinterpret_cast<UINT*>(shape[45]);
        return data[0]==0xacdad8 ? reinterpret_cast<BYTE**>(data) : nullptr;
    }
    constexpr UINT build=0x499ab0;
    static void __fastcall create(UINT* patch,const UINT* bank,UINT x,UINT y,UINT w,UINT h,UINT a,UINT b) {
        using Init=void (__thiscall*)(UINT*,UINT,UINT,UINT,UINT,UINT,UINT);
        reinterpret_cast<Init>(build)(patch,x,y,w,h,a,b);
        if (!enabled || w!=patchSide || h!=patchSide) return;
        BYTE** data=arrays(patch);
        if (!data || data[2] || (UINT(data[3])&0xffff)!=vertices) return;
        AcquireSRWLockExclusive(&lock);
        if (bank && bank[0]==0xae84d4 && bank[9]==4 && bank[10]==4)
            storePosition(data[8],x,y,bank[11],bank[12]);
        normals.share(data[9]);
        colors.share(data[10]);
        uv.share(data[11]);
        indices.share(data[18]);
        ReleaseSRWLockExclusive(&lock);
    }

    // The grid dimensions in the height map are published later. The caller
    // already has the CvPlotLandscape bank in ESI, and ECX holds this patch.
    __declspec(naked) static void createCall() {
        __asm {
            mov edx,esi
            jmp create
        }
    }

    // Only the plot overlay setters can change colors and UVs. Split a
    // template on the actual edit, not on a repeated request or a draw.
    static void* __fastcall writableUV(BYTE** data,void*,UINT channel) {
        uv.detach(data[11]);
        return reinterpret_cast<void* (__thiscall*)(BYTE**,UINT)>(0x9061c0)(data,channel);
    }
    static bool __fastcall compareColor(void* current,UINT* patch,const void* value) {
        if (reinterpret_cast<bool (__thiscall*)(void*,const void*)>(0x931d50)(current,value)) return true;
        if (BYTE** data=arrays(patch)) colors.detach(data[10]);
        return false;
    }
    // At the comparison call ECX holds the color, EDI the owning patch.
    __declspec(naked) static void colorCall() {
        __asm {
            mov edx,edi
            jmp compareColor
        }
    }
}
