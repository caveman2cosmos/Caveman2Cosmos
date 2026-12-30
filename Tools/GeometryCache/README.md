# Adaptive Map Rendering

This optional x86 Direct3D 9 bridge pages terrain vertex buffers and native landscape data for Beyond the Sword 3.19 when the entire map is active. It works independently of FPK RAM Cache and graphical paging.

## Build and enable

Build the mod DLL with the matching BUG files. The bridge is a separate x86 DLL. Adjust the LLVM, MSVC and Windows SDK paths for your installation. Use the SDK version matching the headers and libraries.

```powershell
python Tools/GeometryCache/Build.py --llvm-bin C:/LLVM23/bin `
  --msvc-include C:/VS/VC/Tools/MSVC/14.44.35207/include `
  --msvc-lib C:/VS/VC/Tools/MSVC/14.44.35207/lib/x86 `
  --sdk "C:/Program Files (x86)/Windows Kits/10" --sdk-version 10.0.26100.0 `
  --output Build/GeometryCache
```

1. With the game closed, place the generated `d3d9.dll` beside `Civ4BeyondSword.exe`. Leave any existing Direct3D wrapper and the Windows system DLL untouched. This bridge cannot share the local DLL name with another wrapper.
2. Launch `Civ4BeyondSword.exe "mod= mods\Caveman2Cosmos"`. In BUG, enable **Adaptive Map Rendering**, disable **Viewports** and restart the game. To stop using the cache, uncheck it and restart.

The INI key is `GeometryCache`. The bridge reads `Mods\Caveman2Cosmos\UserSettings\BUG Main Interface.ini` before creating the device. The mod DLL confirms the options when BUG initializes. The cache defaults to off. If the option is off or absent, the bridge returns the system D3D9 object unchanged. Without a compatible bridge, the game keeps the standard rendering path.

## Native landscape data

With `ENABLE_NATIVE_EXE_PATCHES` enabled, the bridge checks the BtS 3.19 x86 image and the native calls for three landscape arrays and the terrain meshes. At BUG startup it verifies that the code and grid dimensions belong to the loaded executable and have the expected memory permissions. It checks all 16 calls, their targets and the surrounding instructions before redirecting the group in memory. Compatibility does not depend on the PE timestamp or image size. An incompatible layout or disabled native patches leaves the geometry cache available. Older bridges and mod DLLs can still use the original geometry-only interface.

| Array | Storage for W × H plots |
|---|---|
| Height samples | (16 × (W + 1) + 1) × (16 × (H + 1) + 1) bytes |
| Material blends | 48 × (W + 1) × (H + 1) bytes |
| Fog of war | 256 × W × H bytes |

Each array uses its own writable, delete-on-close temporary file. The engine can read and write the same continuous address range at any time, including picking and fog changes outside a draw. Windows supplies the pages on demand. If storage or mapping fails at allocation, the engine allocates and frees that array normally.

The moving window follows grids bound to stream zero in the current and previous terrain frames. It includes shared corners and wrapped edges. The bridge uses the grids' shader translations to find the corresponding 4 KiB pages. It removes cold pages from the working set at most once per 250 ms during rendering and revisits idle data every two seconds. A CPU access outside the window can fault a page back in immediately. GPU segment replacement does not set the window size.

The bridge first tries a small fitting address range for each native array. If the range becomes unavailable, Windows chooses the address. These mappings still occupy their full 32-bit address ranges. The window limits the pages requested for retention in physical RAM. The engine keeps stable pointers for picking, terrain updates and fog outside rendering.

## Native Gamebryo mesh arrays

For complete 4 × 4 landscape patches the bridge compares the normals, vertex colors, UV coordinates and triangle indices with one template per array type. Only byte-identical arrays share a template. The terrain overlay setters obtain private copies before writing colors or UVs. Positions vary with elevation and use a file-backed grid of 192 vertices per patch, with the same moving window as the other landscape arrays. If a position slot is occupied or mapping fails, its native allocation stays in use.

Partial patches and other mesh types keep their native storage. The original destructors retain ownership of all ordinary arrays. Texture data and live scene objects stay with the engine.

## Geometry buffer and I/O

The cache accepts unshared, write-only managed buffers matching the terrain grid format. It keeps the original bytes in a temporary file that Windows deletes when the file closes. Stream zero uses up to four independent 1 MiB dynamic vertex buffers in `D3DPOOL_DEFAULT` per device. The bridge creates each buffer on first use. On a miss it reads at most 16 grids (36,288 bytes) into reusable scratch space and uploads them directly to the active buffer. Appends use `D3DLOCK_NOOVERWRITE`. A hit binds the existing buffer and offset without copying the data.

When the active buffer fills, the bridge checks D3D9 event queries without forcing a flush. It prefers the least recently bound buffer whose draws have finished. It excludes the active buffer and the one still bound to stream zero. Reuse starts with a normal lock on just the selected buffer. The CPU may stall if the GPU still needs that buffer. The other buffers retain their grids. The bridge never requests `D3DLOCK_DISCARD`.

The game still sees individual managed buffers and offsets relative to each one. The bridge releases all dynamic buffers and event queries before a device reset and rebuilds them on demand. Other streams, state blocks that retain a stream, private data and `ProcessVertices` destinations use separate managed buffers so that their contents survive segment reuse.

The 4 MiB limit covers the four shared vertex buffers. It excludes driver allocations, managed exceptions, bookkeeping, pending writes, the temporary file and the native landscape views. The driver controls the physical location of each buffer and how much x86 address space stays mapped after an upload. Actual savings depend on the map and the driver. A slow temporary drive can cause pauses during camera movement. New buffers use the native path if the device lacks stream offsets or the cache cannot allocate storage.
