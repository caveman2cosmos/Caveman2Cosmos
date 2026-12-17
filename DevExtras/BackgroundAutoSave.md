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
