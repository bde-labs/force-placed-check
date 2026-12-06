import argparse
import json
import sys
from dataclasses import asdict
from typing import IO, Any, Optional, Sequence
from .checker import check
from .parsing import parse


def main(argv: Sequence[str], stdin: Optional[IO[Any]] = None,
         stdout: Optional[IO[str]] = None, stderr: Optional[IO[str]] = None) -> int:
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    parser = argparse.ArgumentParser(prog='force_placed_check', add_help=False, allow_abbrev=False)
    parser.add_argument('--json', action='store_true')
    parser.add_argument('files', nargs='+')
    try:
        # argparse writes errors through its own stream; redirect them to the supplied stream.
        from contextlib import redirect_stderr, redirect_stdout
        with redirect_stderr(stderr), redirect_stdout(stdout):
            args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code)
    if args.files.count('-') > 1:
        print('error: stdin may be specified only once', file=stderr)
        return 2
    inputs = []
    for label in args.files:
        try:
            if label == '-':
                content = getattr(stdin, 'buffer', stdin).read()
                if isinstance(content, bytes):
                    content = content.decode('utf-8', errors='strict')
                else:
                    content.encode('utf-8', errors='strict')
            else:
                with open(label, encoding='utf-8') as source:
                    content = source.read()
            inputs.append((label, parse(content)))
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            print(f'{label}: {exc}', file=stderr)
            return 2
    findings, summary = check(inputs)
    if args.json:
        print(json.dumps({'files': args.files, 'summary': summary, 'findings': [asdict(f) for f in findings]}), file=stdout)
    else:
        for f in findings:
            print(f'{f.file}:{f.loan_id} {f.check_id} {f.severity}: {f.message}', file=stdout)
        print('summary: ' + ' '.join(f'{k}={v}' for k, v in summary.items()), file=stdout)
    return int(summary['errors'] > 0)


def main_cli() -> int:
    return main(sys.argv[1:])
