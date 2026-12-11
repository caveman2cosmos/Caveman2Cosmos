"""Exercise the unused railway storage component before gameplay integration.

Run from a Visual Studio developer prompt with --compiler cl or clang-cl.
"""
import argparse
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = r'''
#include "RailwayLayer.h"
#include <cassert>
#include <cstdio>
int main()
{
    RailwayLayer a, b;
    assert(a.empty() && a.get(0) == -1);
    assert(a.set(47999, -1, 48000) && a.empty());
    assert(!a.set(48000, 0, 48000) && a.empty());
    assert(!a.set(0, 255, 48000) && a.empty());
    assert(a.set(47999, 254, 48000));
    assert(a.get(47999) == 254 && a.get(0) == -1);
    assert(a.set(0, 0, 48000) && a.get(0) == 0);
    assert(!a.set(0, 1, 24000) && a.get(0) == 0);
    assert(!a.set(0, -2, 48000) && a.get(0) == 0);
    assert(b.empty() && b.get(47999) == -1);
    assert(a.set(47999, -1, 48000) && !a.empty());
    assert(a.set(0, -1, 48000) && a.empty());
    assert(a.set(1, 12, 10) && a.get(1) == 12);
    a.clear();
    assert(a.empty() && a.get(1) == -1);
    puts("PASS dormant storage: lazy allocation, bounds, 0..254 IDs, independent arrays and release");
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--compiler', default='cl')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cpp, exe = out/'railway-layer.cpp', out/'railway-layer.exe'
    cpp.write_text(SOURCE, encoding='utf-8')
    subprocess.run([args.compiler, '/nologo', '/EHsc',
                    '/I'+str(ROOT/'Sources'), str(cpp), '/Fe:'+str(exe)], cwd=out, check=True)
    subprocess.run([str(exe)], cwd=out, check=True)


if __name__ == '__main__':
    main()
