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
