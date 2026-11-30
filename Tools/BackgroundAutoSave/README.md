# Background native autosaves

Keeps the V4 serializer, the existing game zlib DLL, its compression level and
the native loader. No V5 records, Zstd, zlib-ng, Python 3 runtime or new game
options are introduced. The published save is an ordinary CivBeyondSwordSave.

The requests remain at the original `CvGame::doPreTurn0` and final
`CvGame::doTurn` call sites. `CyGame.saveGame('')` uses the same dispatcher.
Explicit manual/quick saves keep their existing path. Native autosave interval
and retention settings are read from the current profile's CivilizationIV.ini.
Multiplayer and unavailable/unsupported workers use the original engine path.

The engine thread serializes an immutable snapshot using the original writer.
A scoped zlib import shim captures its uncompressed body and the engine's
actual checksum-rollup buffer. This is a snapshot of bytes, not a reference to
mutable cities, units or globals. V4 bodies can exceed a gigabyte, so capture
uses a 4 MiB buffer and private temporary files instead of retaining the whole
world in the 32-bit game's address space.

The active autosave capture omits repeated zero rows for seven legacy unit
combat modifiers. The first row of each unit still goes through the original
tagged writer, preserving first-use dictionary declarations and their order.
A per-snapshot template holds the seven field IDs; each remaining unit block
contains only descending combat IDs, masks and nonzero values. The worker
expands all omitted rows into the exact original V4 `(field ID, int value)`
sequence before zlib sees the data. No gameplay defaults or live unit objects
are changed. Ordinary manual/quick writes retain the full native encoding.

This is private transport protocol 2, with framed literal bytes and unit
commands. The worker also accepts previous protocol-1 raw jobs. Startup checks
the bridge/worker protocol handshake. Record lengths, template IDs, masks,
combat bounds and strict row ordering are validated before expansion; failures
preserve the previous complete save. The fast path is used only for the
supported native compressed-stream layout; other streams retain dense output.
Capture statistics report expanded/transport bytes and compact/default rows.

One independent x86 process compresses and publishes snapshots in FIFO order.
It uses the existing zlib DLL and the native Z_SYNC_FLUSH framing, restores
the native checksum, flushes the completed temporary output and atomically
replaces its destination. No load hook is installed. Native checksum layout
reference: [c4lib documentation](https://github.com/hankinsohl/c4lib/blob/master/doc/Use%20of%20MD5%20in%20Binary%20Savegames.txt).
The implementation captures the actual engine rollup rather than parsing
branch-specific password/InitCore fields.

The queue admits four outstanding jobs, including the one being processed.
When full, capture waits for a slot; it never replaces or drops an accepted
request. The worker drains accepted jobs after its game process exits.
Periodic retention is applied only after successful publication, excludes
initial saves, and only matches numeric AutoSave names. A failed job retains
its `.raw` and `.failed` files under `%TEMP%/C2C-AutoSave-*`; its previous
published destination is preserved. The game reports the failure and returns
to native synchronous saving. An interrupted, unaccepted capture is not a save.
Raw transport stays outside the save directory so cloud synchronization does
not upload gigabyte-sized intermediate snapshots.

The bridge validates the known BtS 3.19 x86 checksum call site and zlib imports
before patching. An unsupported executable falls back to native saving. With
capture inactive, original zlib calls and checksum computation are forwarded.

## Build and package

Run `Build.ps1 -WorkspaceRoot <repo> -Output <build-directory>` with the retained
Clang 23 toolchain. Package the rebuilt game DLL and changed Python files with:

* `_c2c_background_save.pyd` in `Assets/Python/Contrib`;
* `C2CBackgroundSave.exe` in `Assets/BackgroundAutoSave`.

The worker uses zlib and MSVCR71 already shipped beside the game executable.
No files need to be replaced beside the executable. The runtime is built
separately from the game DLL; without it, native autosaves remain available.

## Tests

`Test/BackgroundAutoSaveWorker.py --worker <exe> --zlib <game-zlib.dll>
--output <temporary-test-directory>` runs the actual x86 worker. It checks
native framing and checksum, Unicode paths, repeated-destination FIFO order,
rotation, initial/manual-save protection, parent-exit drain and atomic failure.

Run `Test/BackgroundAutoSaveController24.py` in the game's actual Python 2.4
host with `SOURCE` set to `Assets/Python/Contrib/BackgroundAutoSave.py`. It
checks bounded-queue backpressure, capture/publication failures and native
autosave interval, initial-save, multiplayer and fallback policy.
Set optional `BRIDGE_PATH` to the freshly built `.pyd` to also exercise its
protocol/statistics API in the actual Python 2.4 host.

`Test/BackgroundAutoSaveSparse.py` exercises the production C encoder and x86
worker together, including buffer splits, signed extremes, exact sparse/dense
V4 equality and malformed-record rejection. `Test/AutoSaveUnitCombatRegression.py`
compares the extracted old/current unit writers across 48 combinations of
table size, dictionary IDs, tagged mode and active/inactive autosave capture.

On the original-C2C Sunlight T3622 input (SHA256
`0e452d94b1bf191f47b3ab323a14bb06af84c37e46dbff68f540a366a57d9e1c`), a
dense/compact/compact/dense comparison with the same candidate DLL and assets
measured snapshot times of 3.745/1.877/1.921/3.954 seconds. Mean engine-thread
capture fell from 3.849 to 1.899 seconds (50.7%); this excludes background
compression and queue backpressure. Private transport fell from 1,255,771,653
to 367,960,097 bytes; the worker still reconstructs 1,255,769,253 V4 body bytes.
All four published saves were byte-identical. Five accepted jobs, including
the existing C++ initial-autosave entry, drained after the test game exited.
The compact output also loaded through the original r11687 DLL's standard
V4 loader, retaining turn 3622 and all 382 cities. The user's 65 save files
were unchanged. Local evidence is under `Build/AutoSaveSparse_2026-11-30`.
