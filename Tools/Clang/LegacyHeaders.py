"""Generate private Clang-compatible VC71 headers; never alter installed headers."""
from pathlib import Path


def prepare(source, output):
    edits = {
        'xstring': [(b'(basic_string<_Elem, _Traits, _Alloc>::size_type)(-1);',
                     b'(typename basic_string<_Elem, _Traits, _Alloc>::size_type)(-1);')],
        'limits.h': [(b'#define LLONG_MIN     0x8000000000000000',
                      b'#define LLONG_MIN     (-9223372036854775807LL - 1)')],
        'stddef.h': [(b'#define offsetof(s,m)   (size_t)( (ptrdiff_t)&(((s *)0)->m) )',
                      b'#define offsetof(s,m)   __builtin_offsetof(s,m)'),
                     (b'#define offsetof(s,m)   (size_t)&(((s *)0)->m)',
                      b'#define offsetof(s,m)   __builtin_offsetof(s,m)')],
        'stdarg.h': [(b'#define va_start(ap,v)  ( ap = (va_list)_ADDRESSOF(v) + _INTSIZEOF(v) )\r\n'
                       b'#define va_arg(ap,t)    ( *(t *)((ap += _INTSIZEOF(t)) - _INTSIZEOF(t)) )\r\n'
                       b'#define va_end(ap)      ( ap = (va_list)0 )\r\n\r\n'
                       b'#elif   defined(_M_MRX000)',
                       b'#define va_start(ap,v)  __builtin_va_start(ap,v)\r\n'
                       b'#define va_arg(ap,t)    __builtin_va_arg(ap,t)\r\n'
                       b'#define va_end(ap)      __builtin_va_end(ap)\r\n\r\n'
                       b'#elif   defined(_M_MRX000)')],
    }
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    for name, replacements in edits.items():
        data = (Path(source) / name).read_bytes()
        for before, after in replacements:
            if data.count(before) != 1:
                raise ValueError('Unexpected VC71 header anchor: ' + name)
            data = data.replace(before, after)
        (output / name).write_bytes(data)
