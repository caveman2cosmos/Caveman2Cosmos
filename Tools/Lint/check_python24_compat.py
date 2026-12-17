"""Flags Python syntax that Civ4's embedded Python 2.4 interpreter cannot run.

Assets/Python and PrivateMaps must stay runnable under Python 2.4. It is easy
to accidentally write a construct that was only added in a later Python
release (ternary expressions, any()/all(), the with-statement, etc.) since
those all look like completely ordinary modern Python and still parse fine
under a modern Python 3 toolchain - nothing short of actually running it under
2.4 will complain. This script scans the token stream (not a full 2.4 parse,
which this environment has no interpreter for) for the specific constructs
that have bitten this project before, so they can be caught before a PR does.

Usage: python Tools/Lint/check_python24_compat.py
Exit code is non-zero if anything was flagged.
"""

from __future__ import annotations

import io
import sys
import tokenize
from pathlib import Path
from typing import Iterator, List, NamedTuple


class Finding(NamedTuple):
    path: Path
    line: int
    col: int
    message: str
    snippet: str


def _root_path() -> Path:
    return Path(__file__).resolve().parents[2]


def _python_modules() -> List[Path]:
    files: List[Path] = []
    for folder in ("Assets/Python", "PrivateMaps"):
        files.extend((_root_path() / folder).rglob("*.py"))
    return files


def _logical_lines(tokens: List[tokenize.TokenInfo]) -> Iterator[List[tokenize.TokenInfo]]:
    """Groups tokens into logical lines (statements), joining implicit/explicit continuations."""
    current: List[tokenize.TokenInfo] = []
    for tok in tokens:
        if tok.type in (tokenize.NEWLINE, tokenize.ENDMARKER):
            if current:
                yield current
            current = []
        elif tok.type in (tokenize.NL, tokenize.COMMENT, tokenize.INDENT, tokenize.DEDENT, tokenize.ENCODING):
            continue
        else:
            current.append(tok)
    if current:
        yield current


def _decode_source(path: Path) -> str:
    raw = path.read_bytes()
    encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
    try:
        return raw.decode(encoding)
    except UnicodeDecodeError:
        # Declared/detected encoding didn't match the file's actual bytes (legacy
        # non-UTF-8 source). Latin-1 maps every byte 1:1 so it never fails to decode;
        # string-literal contents may come out mangled, but the keywords/operators
        # this script actually inspects are plain ASCII either way.
        return raw.decode("latin-1")


def _tokenize_text(text: str) -> List[tokenize.TokenInfo]:
    try:
        return list(tokenize.generate_tokens(io.StringIO(text).readline))
    except SyntaxError as exc:
        if "tabs and spaces" not in str(exc):
            raise
        # The tokenizer refuses ambiguous tab/space indentation outright; expanding
        # tabs to spaces removes the ambiguity (this only affects reported columns,
        # not which constructs get flagged).
        return list(tokenize.generate_tokens(io.StringIO(text.expandtabs()).readline))


def _check_file(path: Path) -> List[Finding]:
    findings: List[Finding] = []
    try:
        tokens = _tokenize_text(_decode_source(path))
    except (tokenize.TokenError, SyntaxError) as exc:
        findings.append(Finding(path, 0, 0, f"could not tokenize file ({exc})", ""))
        return findings

    for line in _logical_lines(tokens):
        if not line:
            continue
        first = line[0]

        # with-statement (2.6 native, 2.5 w/ __future__) - only as a statement-starting keyword.
        if first.type == tokenize.NAME and first.string == "with":
            findings.append(Finding(path, first.start[0], first.start[1],
                                     "'with' statement (Python 2.6+)", first.line.rstrip()))

        # except X as e: (2.6+). The 2.4-safe form is "except X, e:".
        if first.type == tokenize.NAME and first.string == "except":
            if any(t.type == tokenize.NAME and t.string == "as" for t in line[1:]):
                findings.append(Finding(path, first.start[0], first.start[1],
                                         "'except X as e' syntax (Python 2.6+); use 'except X, e'",
                                         first.line.rstrip()))

        for idx, tok in enumerate(line):
            # any()/all() builtins (2.5+).
            if tok.type == tokenize.NAME and tok.string in ("any", "all"):
                nxt = line[idx + 1] if idx + 1 < len(line) else None
                prev = line[idx - 1] if idx > 0 else None
                is_call = nxt is not None and nxt.type == tokenize.OP and nxt.string == "("
                is_attr_access = prev is not None and prev.type == tokenize.OP and prev.string == "."
                if is_call and not is_attr_access:
                    findings.append(Finding(path, tok.start[0], tok.start[1],
                                             f"'{tok.string}()' builtin (Python 2.5+)", tok.line.rstrip()))

            # Ternary conditional expression (2.5+): "if" not at the start of the
            # logical line, with a matching "else" later on the same logical line.
            if (tok.type == tokenize.NAME and tok.string == "if" and idx != 0
                    and any(t.type == tokenize.NAME and t.string == "else" for t in line[idx + 1:])):
                findings.append(Finding(path, tok.start[0], tok.start[1],
                                         "ternary conditional expression 'X if C else Y' (Python 2.5+)",
                                         tok.line.rstrip()))

            # "literal string".format(...) calls (2.6+). Only flagged when the receiver is
            # a string literal, since this codebase also has an unrelated TradeUtil.format()
            # module function - any other receiver (a variable, another module/object) is
            # genuinely ambiguous between the two and would be a false positive.
            if (tok.type == tokenize.NAME and tok.string == "format" and idx > 0
                    and line[idx - 1].type == tokenize.OP and line[idx - 1].string == "."
                    and idx + 1 < len(line) and line[idx + 1].type == tokenize.OP and line[idx + 1].string == "("
                    and idx >= 2 and line[idx - 2].type == tokenize.STRING):
                findings.append(Finding(path, tok.start[0], tok.start[1],
                                         "'\"...\".format()' string formatting (Python 2.6+)", tok.line.rstrip()))

            # "->" return type annotation (Python 3 only).
            if tok.type == tokenize.OP and tok.string == "->":
                findings.append(Finding(path, tok.start[0], tok.start[1],
                                         "'->' return type annotation (Python 3 only)", tok.line.rstrip()))

            # Walrus operator (3.8+).
            if tok.type == tokenize.OP and tok.string == ":=":
                findings.append(Finding(path, tok.start[0], tok.start[1],
                                         "':=' walrus operator (Python 3.8+)", tok.line.rstrip()))

            # f-strings (3.6+). String token prefix is whatever precedes the quote.
            if tok.type == tokenize.STRING:
                prefix = tok.string[:tok.string.index(tok.string[-1])].lower()
                if "f" in prefix:
                    findings.append(Finding(path, tok.start[0], tok.start[1],
                                             "f-string (Python 3.6+)", tok.line.rstrip()))

            # Numeric literal underscores (3.6+), e.g. 1_000_000.
            if tok.type == tokenize.NUMBER and "_" in tok.string:
                findings.append(Finding(path, tok.start[0], tok.start[1],
                                         "numeric literal underscore separator (Python 3.6+)", tok.line.rstrip()))

    return findings


def main() -> int:
    all_findings: List[Finding] = []
    for module in sorted(_python_modules()):
        all_findings.extend(_check_file(module))

    if not all_findings:
        print("No Python 2.4-incompatible constructs found.")
        return 0

    root = _root_path()
    for finding in all_findings:
        rel = finding.path.relative_to(root)
        print(f"{rel}:{finding.line}:{finding.col}: {finding.message}")
        if finding.snippet:
            print(f"    {finding.snippet.strip()}")

    print(f"\n{len(all_findings)} potential Python 2.4 incompatibilities found.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
