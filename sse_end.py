"""Check the framing and final marker of a local Chat Completions SSE file."""

import argparse
import json
import sys
from pathlib import Path


def _lines(chunks):
    pending = bytearray()
    after_cr = False
    for chunk in chunks:
        for byte in chunk:
            # CRLF 可能跨块，CR 已经结束一行，随后的 LF 不再产生空行。
            if after_cr and byte == 10:
                after_cr = False
                continue
            after_cr = byte == 13
            if after_cr or byte == 10:
                yield bytes(pending), True
                pending.clear()
            else:
                pending.append(byte)
    if pending:
        yield bytes(pending), False


def inspect_stream(chunks):
    frames = markers = 0
    data = []
    named = False
    start = None
    issues = {}

    for line_no, (raw, terminated) in enumerate(_lines(chunks), 1):
        if line_no == 1:
            raw = raw.removeprefix(b"\xef\xbb\xbf")
        if raw.startswith(b":"):
            continue
        if not terminated:
            issues.setdefault("truncated_frame", start or line_no)
            break
        if raw:
            field, _, value = raw.partition(b":")
            if field == b"data":
                start = start or line_no
                data.append(value.removeprefix(b" "))
            elif field == b"event":
                start = start or line_no
                named = True
            continue

        # 空行才提交一帧。仅裸 data 帧可作为终止标记，正文同名字符串不算。
        if data:
            body = b"\n".join(data)
            if not named and body.strip() == b"[DONE]":
                markers += 1
                if markers > 1:
                    issues.setdefault("duplicate_done", start)
            else:
                if markers:
                    issues.setdefault("data_after_done", start)
                frames += 1
                try:
                    obj = json.loads(body.decode("utf-8"))
                except (ValueError, RecursionError):
                    obj = None
                if not isinstance(obj, dict) or not isinstance(obj.get("choices"), list):
                    issues.setdefault("invalid_payload", start)
        data.clear()
        start = None
        named = False

    # 文件结束时不补空行。完整数据帧与完整会话是两项不同的检查。
    if start is not None:
        issues.setdefault("truncated_frame", start)
    if not frames:
        issues["no_data"] = None
    if not markers:
        issues["missing_done"] = None
    return {
        "frames": frames, "done_markers": markers,
        "complete": not issues, "issues": issues,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stream", type=Path)
    parser.add_argument("--chunk-size", type=int, default=65536)
    args = parser.parse_args(argv)
    if args.chunk_size <= 0:
        parser.error("chunk size must be positive")
    try:
        with args.stream.open("rb") as source:
            report = inspect_stream(iter(lambda: source.read(args.chunk_size), b""))
    except (OSError, OverflowError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(report))
    return int(not report["complete"])


if __name__ == "__main__":
    sys.exit(main())
