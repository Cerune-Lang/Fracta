import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.check_traps import expression_span, replay, trap_node


class TrapRecognitionTest(unittest.TestCase):
    diagnostic = b"cerune: runtime-v1 code=division-by-zero node=5 bytes=7..12\n"

    def recognize(self, status=1, stdout=b"before\n", stderr=diagnostic):
        result = subprocess.CompletedProcess([], status, stdout, stderr)
        return trap_node(result, "division-by-zero", "before\n", (7, 12))

    def test_exact_expected_diagnostic_and_prior_output(self):
        self.assertEqual(self.recognize(), b"5")

    def test_malformed_or_extra_diagnostics_do_not_pass(self):
        for stderr in (
            self.diagnostic.replace(b"division-by-zero", b"integer-overflow"),
            self.diagnostic.replace(b"7..12", b"8..13"),
            self.diagnostic.replace(b" node=5", b""),
            self.diagnostic * 2,
            self.diagnostic + b"extra",
        ):
            with self.subTest(stderr=stderr):
                self.assertIsNone(self.recognize(stderr=stderr))

    def test_crash_or_normal_exit_does_not_pass(self):
        for status in (-11, 0, 2):
            self.assertIsNone(self.recognize(status=status))

    def test_importing_program_requires_the_expected_source_id(self):
        data = self.diagnostic.replace(b" bytes=", b" file=1 bytes=")
        result = subprocess.CompletedProcess([], 1, b"before\n", data)
        for source, expected in ((1, b"5"), (2, None), (None, None)):
            actual = trap_node(result, "division-by-zero", "before\n", (7, 12), source)
            self.assertEqual(actual, expected)

    def test_output_is_not_a_diagnostic(self):
        self.assertIsNone(self.recognize(stdout=self.diagnostic, stderr=b""))
        self.assertIsNone(self.recognize(stdout=b""))

    def test_byte_offset_uses_original_line_endings(self):
        self.assertEqual(expression_span("桜\r\n  7 / z".encode(), "7 / z"), (7, 12))
        for expression in ("", "absent", "z"):
            with self.assertRaises(ValueError):
                expression_span(b"z + z", expression)


class ReplayTest(unittest.TestCase):
    def test_replay_removes_only_the_copy_and_preserves_program_args(self):
        flags = ["--diagnostic-format", "runtime-v1", "--", "--trace", "two words"]
        data = b"print(7);\r\n"

        def execute(binary, args, timeout):
            if args[0] == "build":
                copy = Path(args[2])
                self.assertNotEqual(copy, source)
                self.assertEqual(copy.read_bytes(), data)
                Path(args[-1]).write_bytes(b"saved")
                return subprocess.CompletedProcess([], 0, b"", b"")
            self.assertEqual(args[:2], ["run-image", "vm"])
            self.assertEqual(args[3:], flags)
            image = Path(args[2])
            self.assertEqual(image.read_bytes(), b"saved")
            self.assertFalse((image.parent / source.name).exists())
            return subprocess.CompletedProcess([], 1, b"7\n", b"")

        with tempfile.TemporaryDirectory() as folder, patch("scripts.check_traps.run", execute):
            source = Path(folder) / "sample.ceru"
            source.write_bytes(data)
            result = replay("cerune", "vm", source, flags, 10)
            self.assertEqual(result.stdout, b"7\n")
            self.assertEqual(source.read_bytes(), data)

    def test_failed_build_and_missing_output_cannot_count_as_a_stop(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "sample.ceru"
            source.write_bytes(b"print(7);\n")
            for status in (0, 1):
                with patch("scripts.check_traps.run") as execute:
                    execute.return_value = subprocess.CompletedProcess([], status, b"", b"")
                    self.assertIsNone(replay("cerune", "ir", source, [], 10))
                    execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
