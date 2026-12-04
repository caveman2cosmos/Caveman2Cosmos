"""Exercise XML art-style merge ordering and values using the native SDK."""
from pathlib import Path
from NativeFixtureTest import compile_and_run


if __name__ == '__main__':
    compile_and_run(Path(__file__).with_suffix('.cpp').read_text(), 'UnitArtStyleCacheTest')
