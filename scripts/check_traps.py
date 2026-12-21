#!/usr/bin/env python3
"""Verify that Cerune safely rejects known runtime-invalid programs."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROUTES = {
    "HIR": ("run",),
    "MIR": ("run-mir",),
    "SSA": ("run-mir", "--ssa"),
    "VM": ("run-vm",),
}
DIAGNOSTIC = re.compile(
    rb"cerune: runtime-v1 code=([a-z0-9-]+) node=(0|[1-9][0-9]*)(?: file=([1-9][0-9]*))? bytes=([0-9]+)\.\.([0-9]+)\r?\n?"
)


def expression_span(source, expression):
    """Read bytes as checked out, including UTF-8 and CRLF."""
    token = expression.encode("utf-8")
    if not token or source.count(token) != 1:
        raise ValueError("expected one occurrence of the failing expression")
    start = source.index(token)
    return start, start + len(token)


def trap_node(result, code, expected_stdout, span, file_id=None):
    """Only one complete diagnostic on stderr can identify a safe stop."""
    if result.returncode != 1 or result.stdout != expected_stdout.encode("utf-8"):
        return None
    match = DIAGNOSTIC.fullmatch(result.stderr)
    if not match or match[1] != code.encode("ascii"):
        return None
    if match[3] != (None if file_id is None else str(file_id).encode("ascii")):
        return None
    if (match[4], match[5]) != tuple(str(n).encode("ascii") for n in span):
        return None
    return match[2]


def run(binary, arguments, timeout):
    return subprocess.run(
        [str(binary), *arguments],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def replay(binary, kind, source, flags, timeout):
    """Compile a private copy of a single-file fixture and remove it before replay."""
    with tempfile.TemporaryDirectory(prefix="fracta-") as folder:
        copy = Path(folder) / source.name
        image = Path(folder) / f"program.{kind}.json"
        copy.write_bytes(source.read_bytes())
        built = run(binary, ["build", kind, str(copy), "--include-sources", "-o", str(image)], timeout)
        if built.returncode or built.stdout or built.stderr or not image.is_file():
            return None
        copy.unlink()
        return run(binary, ["run-image", kind, str(image), *flags], timeout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--binary", type=Path, required=True)
    parser.add_argument("--cases", type=Path, default=Path("cases"))
    parser.add_argument("--timeout", type=int, default=10)
    parser.add_argument("--verify-images", action="store_true",
                        help="also check saved IR and VM for single-file fixtures")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    manifest = json.loads((args.cases / "expectations.json").read_text(encoding="utf-8"))
    actual = {file.stem for file in args.cases.glob("*.ceru")}
    if not manifest or actual != set(manifest):
        parser.error("fixture names and expectations.json entries must match")

    binary = args.binary.resolve()
    routes = dict(ROUTES)
    if args.verify_images:
        routes.update({"saved IR": ("run-image", "ir"), "saved VM": ("run-image", "vm")})
    failures = 0
    for name, spec in sorted(manifest.items()):
        source = (args.cases / (name + ".ceru")).resolve()
        try:
            span = expression_span(source.read_bytes(), spec["expression"])
            check = run(binary, ["check", str(source)], args.timeout)
            if check.returncode != 0:
                print(f"FAIL {name} [check] exit={check.returncode}", file=sys.stderr)
                failures += 1
                continue

            node = None
            options = ["--diagnostic-format", "runtime-v1"]
            if "args" in spec:
                options.extend(["--", *spec["args"]])
            for route, (command, *flags) in routes.items():
                if command == "run-image":
                    result = replay(binary, flags[0], source, options, args.timeout)
                    if result is None:
                        failures += 1
                        print(f"FAIL {name} [{route}] could not save image", file=sys.stderr)
                        continue
                else:
                    result = run(binary, [command, str(source), *flags, *options], args.timeout)
                actual = trap_node(result, spec["code"], spec["stdout"], span, spec.get("file"))
                if actual is None or (node is not None and actual != node):
                    failures += 1
                    print(
                        f"FAIL {name} [{route}] expected {spec['code']} at {span}, "
                        f"exit={result.returncode}, stdout={len(result.stdout)} bytes, "
                        f"stderr={len(result.stderr)} bytes",
                        file=sys.stderr,
                    )
                    continue
                node = actual
                print(f"PASS {name} [{route}] {spec['code']} node={node.decode()} bytes={span}")
        except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
            failures += 1
            print(f"FAIL {name} {type(exc).__name__}", file=sys.stderr)

    print(f"Checked {len(manifest)} cases across {len(routes)} execution routes; failures: {failures}")
    return int(failures != 0)


if __name__ == "__main__":
    sys.exit(main())
