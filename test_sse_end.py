import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path

from sse_end import inspect_stream, main


DATA = b'data: {"choices":[]}\n\n'
DONE = b'data: [DONE]\n\n'
SAMPLE = Path(__file__).with_name("complete.sse")


class StreamTests(unittest.TestCase):
    def test_substring_baseline(self):
        cases = [DATA + DONE, DATA, DATA + DONE[:-1],
                 DATA + DONE + DATA, DATA + DONE * 2]
        self.assertEqual([b"[DONE]" in sample for sample in cases],
                         [True, False, True, True, True])
        reports = [inspect_stream([sample]) for sample in cases]
        self.assertEqual([r["complete"] for r in reports],
                         [True, False, False, False, False])
        self.assertEqual(reports[1]["issues"], {"missing_done": None})
        self.assertEqual(reports[2]["issues"]["truncated_frame"], 3)
        self.assertEqual(reports[3]["issues"]["data_after_done"], 5)
        self.assertEqual(reports[4]["issues"]["duplicate_done"], 5)

    def test_every_split_and_byte_chunks(self):
        sample = SAMPLE.read_bytes().replace(b"\r\n", b"\n")
        for newline in (b"\r\n", b"\n", b"\r"):
            raw = b"\xef\xbb\xbf" + sample.replace(b"\n", newline)
            expected = {"frames": 2, "done_markers": 1, "complete": True, "issues": {}}
            for i in range(len(raw) + 1):
                self.assertEqual(inspect_stream([raw[:i], raw[i:]]), expected)
            self.assertEqual(inspect_stream(bytes([b]) for b in raw), expected)

    def test_incomplete_line_and_utf8_tail(self):
        for tail in (b"data: [DONE]", b"data: [DONE]\n", b"data: \xe4\xbd"):
            report = inspect_stream([DATA + tail])
            self.assertEqual(report["issues"]["truncated_frame"], 3)
            self.assertEqual(report["done_markers"], 0)

    def test_marker_inside_text_or_named_event(self):
        payload = b'data: {"choices":[],"note":"[DONE]"}\n\n'
        for stream in (payload, DATA + b"event: message\n" + DONE, DATA + b": [DONE]\n"):
            self.assertEqual(inspect_stream([stream])["done_markers"], 0)

    def test_no_payload(self):
        for stream in (b"", b": ping\n\n", DONE):
            self.assertIn("no_data", inspect_stream([stream])["issues"])

    def test_malformed_payload_does_not_echo_content(self):
        report = inspect_stream([b"data: private content\n\ndata: {}\n\n" + DONE])
        self.assertEqual(report["issues"], {"invalid_payload": 1})
        self.assertNotIn("private", json.dumps(report))

    def test_truncated_after_done(self):
        report = inspect_stream([DATA + DONE + b"data: "])
        self.assertEqual(report["issues"], {"truncated_frame": 5})

    def test_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "stream.sse")
            with redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path)]), 2)
            for payload, code in ((DATA, 1), (DATA + DONE, 0)):
                path.write_bytes(payload)
                with redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main([str(path), "--chunk-size", "1"]), code)
                self.assertEqual(json.loads(out.getvalue())["complete"], code == 0)
                self.assertEqual(path.read_bytes(), payload)
