# Fracta

[日本語](README.md) | English

Fracta is the official vulnerability-reproduction and security-behavior laboratory for [Cerune](https://github.com/Cerune-Lang/Cerune).

Its goals are to document small, authorized, reproducible `.ceru` cases; distinguish expected safety traps from genuine security defects; and preserve regression cases after fixes. Execution-path comparison belongs in [Parallax](https://github.com/Cerune-Lang/Parallax).

The initial `cases/checked_overflow.ceru` checks that signed 32-bit integer overflow is detected, **not** that a vulnerability exists.

```sh
cerune check cases/checked_overflow.ceru
cerune run cases/checked_overflow.ceru
cerune run-vm cases/checked_overflow.ceru
```

The check should pass; runtime execution should terminate with a checked-overflow error.

## Regression checks

From this directory, point the runner at a local Cerune build.

```sh
python3 -m unittest discover -s tests -v
python3 scripts/check_traps.py --binary ../Cerune/target/debug/cerune
```

Run the [eight fixtures](cases/expectations.json) on HIR, MIR, SSA and VM. The checker locates each failing expression in the original source bytes and compares its span, stop reason, exit code 1 and prior stdout. All routes must report the same NodeId. Fixtures importing standard modules also check the source file ID.

Use each fixture name or field name only once per JSON object. Set `file` to a positive integer when the diagnostic identifies a source file. Omit it for anonymous sources.

With a development compiler, append `--verify-images` to the command above. CI uses this option to check all eight cases on six routes each. Fracta saves IR and VM images from temporary copies of the single-file fixtures, removes each copy before replay, passes the original arguments in order and compares the stopping NodeId with all four source routes. A failed build fails the test.

[Repeated division](cases/repeated_division.ceru) uses `false &&` to skip the first `1 / divisor`. The program prints `false` and `before` in order, then stops at the second division.

For a repeated expression, set both `"occurrence": 2, "total_occurrences": 2` in the [expectations](cases/expectations.json). Both fields take positive integers. Number literal matches of `expression` from 1 in source order, including comments and strings. Omitting both fields requires exactly one match.

The next two fixtures use a Cerune development build with `std:bytes::read_le`.

| Fixture | Output before stopping | Failing operation |
| --- | --- | --- |
| [Two borrowed bytes](cases/borrowed_field.ceru) | Requesting three bytes yields `None`, then two yield 4660 | Borrowing three bytes from a two-byte range, even though the backing array has another byte |
| [Integer file offset](cases/field_offset.ceru) | The maximum `i64` offset yields `None`, then the first eight bytes yield the maximum `u64` | Converting the decoded value to `i64` |

[The argument fixture](cases/literal_arguments.ceru) passes option-like and diagnostic-like text after `--`. The program prints those strings in order and then stops on division by zero. The checker reads the diagnostic from stderr. Failure logs show byte counts for captured output.

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). **Do not disclose unpatched vulnerabilities in public issues or PRs.** The project is experimental, provides no security guarantee, and has not selected a license yet.
