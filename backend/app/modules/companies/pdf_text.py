"""Extract bounded PDF excerpts in a separate process."""
import io
import sys

from pypdf import PdfReader


def extract(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data), strict=True)
    chunks = []
    remaining = 200000
    for index in range(min(50, len(reader.pages))):
        page = reader.pages[index]
        text = (page.extract_text() or "").strip()
        if text:
            block = f"[Page {index + 1}]\n{text}\n"[:remaining]
            chunks.append(block)
            remaining -= len(block)
            if remaining == 0:
                break
    return "".join(chunks)


if __name__ == "__main__":
    sys.stdout.buffer.write(extract(sys.stdin.buffer.read(5_000_001)).encode("utf8"))
