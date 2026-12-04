# Background AutoSave — Step 1 of 3

`AutoSaveWriter.h` extracts the existing V4 compression and publication logic
from the experimental process-based autosave. It operates only on caller-owned
immutable bytes and a raw spool file, with bounded compression buffers. No
gameplay serialization or save format changes are made. This step is not yet
connected to the game and introduces no runtime behavior change.

The writer uses the existing game zlib, native Z_SYNC_FLUSH block framing and
the captured engine checksum rollup. It flushes a new `.c2c-pending` file before
atomically replacing the destination. Failures preserve the destination and
snapshot. Numeric autosave retention runs only after successful publication.
Existing pending files are never overwritten. Initial and manual saves are
excluded from numeric retention.

Run `Test/AutoSaveWriterTest.py` with Python 3 and the existing native regression
toolchain. It builds an actual x86 executable using the production writer and
checks framing, decompression, MD5, Unicode paths and failed publication.
Set `C2C_AUTOSAVE_ZLIB` to the absolute path of the game's original zlib DLL
when running outside the development fixture.

Steps 2 and 3 add the single worker lifecycle and engine-thread capture.

## Step 2 of 3: single native worker

`AutoSaveWorker.h` adds a lazily created `_beginthreadex` thread that sleeps
between callbacks. There is no queue or per-save process/thread creation. The
main-thread owner waits before submitting another callback or reusing its
context. Failure to create the thread is reported to the caller. The game is
still unchanged in this step.

`shutdown()` drains the accepted callback and joins the thread outside DllMain.
No destructor waits under the Windows loader lock. Step 3 must connect explicit
game teardown before worker destruction. `Test/AutoSaveWorkerTest.py` runs the
production worker and verifies asynchronous execution, backpressure, thread
reuse, completion, shutdown with work in progress, and restart.

## Step 3 of 3: native integration

Enable **Use background autosaves** under BUG Options > General > AutoSave
to use the worker. This option defaults to off and takes effect on the next
autosave request. Turning it off lets an accepted save finish; subsequent
requests use native saving. Manual/quick saves keep their existing path.
Snapshot preparation still pauses the game; compression and final file writing
continue in the background.

BUG's start/end/exit/late-turn saves continue to use the existing AutoSave.py
filename builder, event switches and interval. `Use Player Name` still chooses
the player or leader name, with the same era/speed/world/difficulty suffixes and
multiplayer folders. Only submission changes to `CyGame.saveAutoSave(filename)`;
disabled or multiplayer requests use the original SaveGame call with that exact
filename. Native initial/end-turn saves retain their separate CivilizationIV.ini
settings and use the engine's date formatter in their original filename pattern.
BUG-named saves are not included in numeric native autosave retention.

The original CvGame initial/end-turn autosave sites and CyGame's empty filename
route use the worker when enabled. Multiplayer, unsupported executables, missing profile
settings, capture failures and thread creation failures use native autosaves.
`AutoSaveInterval` and `MaxAutoSaves` come from the current profile CONFIG section.
The existing SystemPaths directory is read through CvAppInterface on the main
thread only; the EXE cannot call SystemPaths directly. No new Python
module, process, binary runtime, queue or serialization optimization is needed.

The known BtS 3.19 x86 checksum call and zlib imports are validated before
patching. Hooks are active only during the main-thread snapshot; other streams
and threads use original calls. A 4 MiB buffer spools raw bytes under Windows
TEMP. The worker receives immutable shell, checksum and raw data; it never
calls gDLL, GC, Python or GUI functions. Main-thread polling reports failures.

There is 1 accepted save at a time. The next request waits before capturing a
new snapshot. Game reset/load and global teardown drain and join the worker,
then restore the EXE hooks, before game objects or DLL state are released.
No join occurs in DllMain or a static destructor. Successful writes remove the
spool, `.shell` and `.md5`; failed writes retain all 3 for investigation and
disable background saving for the remaining process. Abrupt process termination
can interrupt an unfinished save; an existing completed destination is preserved.

This removes compression and final publication from the game thread, not game
serialization. Earlier process-worker timings do not constitute a benchmark of
this new thread implementation.

`Test/AutoSaveCaptureTest.py` exercises production capture across the 4 MiB
boundary, forwards another thread's zlib calls, submits the captured bytes to
the real worker and verifies the resulting V4 file. It also verifies failed
capture input consumption, cleanup and retention of failed publication data.
`Test/AutoSavePolicyTest.py` runs the production dispatcher with fake game
interfaces and real Win32 settings/IO, checking interval, multiplayer, initial
saves, profile caching, unsupported EXE fallback, error polling and shutdown.
These are native harness tests, not an in-game save/reload benchmark.

`Test/AutoSaveOptionsTest.py` runs with the game's Python 2.4 (set SOURCE to
AutoSave.py). It checks identical names with both backends, player/leader names,
all five save folders, all four event switches, interval and map-start naming.

On 2026-12-05 an isolated BtS 3.19 run with Sunlight T3622 (382 cities) verified
the checkbox, default-off native saves, enabled background saves, disabling
during work and subsequent native saving. Capture returned in 4.35--4.45 s,
versus 18.63--18.84 s for native autosaving in that run; 40--42 game updates
occurred before publication. The 1,256,294,453-byte serialized body matched a
native reference except for CvGame::m_iTurnSlice, which advances between saves.
The subsequent BUG filename routing and native date suffix changes were checked
internally using the real Python 2.4 runtime and native x86 harnesses.
