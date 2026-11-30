"""Exercise the real x86 V4 writer, queue drain, rotation and atomic failures.
Run with Python 3: --worker .../C2CBackgroundSave.exe --zlib .../zlib1.dll.
"""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import zlib

MARKER = bytes.fromhex('7801000f00f0ff4332432d5241572d534156452d5631000000ffff')
HEADER = struct.Struct('<IIiIIIIIQ')
U32 = struct.Struct('<I')


def string(value):
    return U32.pack(len(value)) + value


def fixture():
    core = b'V4 immutable native InitCore fixture'
    prefix = U32.pack(302) + string(b'Mods\\Caveman2Cosmos\\') + string(b'') + U32.pack(0)
    prefix += b''.join(string(b'') for _ in range(5)) + U32.pack(len(core)) + core + U32.pack(0)
    rollup = U32.pack(0) + U32.pack(302) + b'\0' + b''.join(string(b'') for _ in range(5))
    rollup += string('password'.encode('utf-16le')) + U32.pack(0)*42
    rollup += string(hashlib.md5(MARKER).hexdigest().encode())
    rollup += string(hashlib.md5(core).hexdigest().encode()) + bytes.fromhex('4de640bb')
    suffix = U32.pack(0) + b'unchanged trailing engine/Python metadata\0'
    shell = prefix + string(MARKER) + suffix + string(hashlib.md5(rollup).hexdigest().encode())
    return prefix, suffix, shell, rollup


def verify(path, expected, prefix, suffix, rollup):
    data = path.read_bytes()
    assert data.startswith(prefix), path
    at = len(prefix)
    compressed = bytearray()
    while True:
        size = U32.unpack_from(data, at)[0]
        at += 4
        if not size:
            break
        assert 0 < size <= 65536
        compressed += data[at:at+size]
        at += size
    assert zlib.decompressobj().decompress(compressed) == expected, path
    assert data[at:-36] == suffix[4:], path
    updated = bytearray(rollup)
    updated[-72:-40] = hashlib.md5(compressed).hexdigest().encode()
    assert data[-36:-32] == U32.pack(32)
    assert data[-32:] == hashlib.md5(updated).hexdigest().encode(), path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--worker', type=Path, required=True)
    parser.add_argument('--zlib', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    prefix, suffix, shell, rollup = fixture()
    with tempfile.TemporaryDirectory(dir=args.output, prefix='fifo-') as d:
        root = Path(d)
        session = root/'pending'; session.mkdir()
        target_dir = root/'Zażółć'; target_dir.mkdir()
        owner = subprocess.Popen([sys.executable, '-c', 'import sys;sys.stdin.buffer.read()'], stdin=subprocess.PIPE,
                                 creationflags=subprocess.CREATE_NO_WINDOW)
        worker = None
        locked_handle = None
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.CreateFileW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                      ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p)
        kernel.CreateFileW.restype = ctypes.c_void_p
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        try:
            def submit(i, name, payload, keep=2, corrupt=False):
                name = str(target_dir/name)
                path = name.encode('utf-16le') + b'\0\0'
                header = HEADER.pack(0x31534143, 1, -1, keep, len(path)//2, len(shell), len(rollup), i, len(payload))
                base = session/('%010d' % i)
                base.with_suffix('.raw').write_bytes(payload)
                base.with_suffix('.job').write_bytes(header + path + shell + (b'X'+rollup[1:] if corrupt else rollup))
                return Path(name)
            initial = submit(0, 'AutoSave_Initial_400.CivBeyondSwordSave', b'initial', keep=0)
            old = submit(1, 'AutoSave_401 - BC-100.CivBeyondSwordSave', b'old')
            middle = submit(2, 'AutoSave_402.CivBeyondSwordSave', bytes(range(256))*300)
            final = submit(3, 'AutoSave_403.CivBeyondSwordSave', b'first version')
            large = b'large immutable body\0'+os.urandom(2*1024*1024)
            submit(4, final.name, large)
            manual = target_dir/'Manual.CivBeyondSwordSave'; manual.write_bytes(b'keep manual')
            broken = target_dir/'Failed.CivBeyondSwordSave'; broken.write_bytes(b'previous complete save')
            submit(5, broken.name, b'do not publish', corrupt=True)
            locked = target_dir/'Locked.CivBeyondSwordSave'; locked.write_bytes(b'locked previous save')
            locked_handle = kernel.CreateFileW(str(locked), 0x80000000, 0, None, 3, 0x80, None)
            assert locked_handle not in (None, ctypes.c_void_p(-1).value)
            submit(6, locked.name, b'compressed but publication must fail')
            recovered = submit(7, 'Recovered.CivBeyondSwordSave', b'accepted after failures', keep=0)
            env = dict(os.environ)
            env['PATH'] = str(args.zlib.resolve().parent) + os.pathsep + env.get('PATH', '')
            worker = subprocess.Popen([str(args.worker.resolve()), str(session), str(owner.pid), str(args.zlib.resolve())],
                                      creationflags=subprocess.CREATE_NO_WINDOW, env=env)
            end = time.monotonic()+15
            while not (session/'ready').exists():
                assert worker.poll() is None, ('worker startup failed', worker.returncode)
                assert time.monotonic()<end
                time.sleep(.01)
            # The process must finish all accepted jobs even after its owner exits.
            owner.stdin.close(); assert owner.wait(timeout=10)==0
            assert worker.wait(timeout=30)==2, 'Only the intentionally malformed job may fail'
            verify(initial, b'initial', prefix, suffix, rollup)
            verify(middle, bytes(range(256))*300, prefix, suffix, rollup)
            verify(final, large, prefix, suffix, rollup)
            verify(recovered, b'accepted after failures', prefix, suffix, rollup)
            assert not old.exists(), 'Periodic rotation must retain only two completed saves'
            assert manual.read_bytes()==b'keep manual'
            assert broken.read_bytes()==b'previous complete save'
            kernel.CloseHandle(locked_handle); locked_handle = None
            assert locked.read_bytes()==b'locked previous save'
            assert not list(session.glob('*.job'))
            assert sorted(p.name for p in session.glob('*.failed'))==['0000000005.failed','0000000006.failed']
            assert sorted(p.name for p in session.glob('*.raw'))==['0000000005.raw','0000000006.raw']
            assert not list(target_dir.glob('*.c2c-pending'))
            print('PASS real x86 worker: native framing/checksums, Unicode, FIFO replacement, rotation, initial/manual protection, owner-exit drain, malformed-input/locked-target failure, retained recovery data and later-job completion')
        finally:
            if locked_handle is not None:
                kernel.CloseHandle(locked_handle)
            for process in (worker, owner):
                if process is not None and process.poll() is None:
                    process.kill(); process.wait()


if __name__ == '__main__':
    main()
