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

_UNSET = object()


def valid_file_id(value):
    # Cerune omits the file field for anonymous sources (SourceId 0).
    return value is _UNSET or (type(value) is int and value > 0)


def parse_expectations(text):
    def unique_keys(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    manifest = json.loads(text, object_pairs_hook=unique_keys)
    if not isinstance(manifest, dict):
        raise ValueError("expected a JSON object of fixtures")
    for spec in manifest.values():
        if not isinstance(spec, dict):
            raise ValueError("expected a JSON object for each fixture")
        if not valid_file_id(spec.get("file", _UNSET)):
            raise ValueError("file must be a positive integer when present")
    return manifest


def expression_span(source, expression, *, occurrence=_UNSET, total_occurrences=_UNSET):
    """Select a literal match in the checked-out bytes, preserving UTF-8 and CRLF."""
    if not isinstance(expression, str) or not expression:
        raise ValueError("expected a nonempty expression")
    if occurrence is _UNSET and total_occurrences is _UNSET:
        occurrence = total_occurrences = 1
    if (type(occurrence) is not int or type(total_occurrences) is not int
            or not 1 <= occurrence <= total_occurrences):
        raise ValueError("expected an occurrence and a matching positive total")

    token = expression.encode("utf-8")
    start = -1
    for number in range(1, total_occurrences + 1):
        # Advance one byte to count overlapping matches too.
        start = source.find(token, start + 1)
        if start < 0:
            raise ValueError("fewer matches than expected")
        if number == occurrence:
            span = start, start + len(token)
    if source.find(token, start + 1) >= 0:
        raise ValueError("more matches than expected")
    return span


def trap_node(result, code, expected_stdout, span, file_id=_UNSET):
    """Only one complete diagnostic on stderr can identify a safe stop."""
    if result.returncode != 1 or result.stdout != expected_stdout.encode("utf-8"):
        return None
    match = DIAGNOSTIC.fullmatch(result.stderr)
    if not match or match[1] != code.encode("ascii"):
        return None
    if not valid_file_id(file_id):
        return None
    if match[3] != (None if file_id is _UNSET else str(file_id).encode("ascii")):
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

    try:
        manifest = parse_expectations((args.cases / "expectations.json").read_text(encoding="utf-8"))
    except ValueError as exc:
        parser.error(f"invalid expectations.json ({exc})")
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
            span = expression_span(
                source.read_bytes(), spec["expression"],
                occurrence=spec.get("occurrence", _UNSET),
                total_occurrences=spec.get("total_occurrences", _UNSET),
            )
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
                actual = trap_node(result, spec["code"], spec["stdout"], span, spec.get("file", _UNSET))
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
