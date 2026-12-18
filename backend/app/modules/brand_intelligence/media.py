"""Bounded local decoding. Full visuals and palette regions have separate purposes."""

import io, re, shutil, subprocess, threading, base64
from pathlib import Path
from PIL import Image, ImageOps
from pypdf import PdfReader
from app.core.config import get_settings

TYPES = {
    **dict.fromkeys(["png", "jpg", "jpeg", "webp"], "image"),
    **dict.fromkeys(["mov", "mp4", "webm"], "video"),
    "pdf": "pdf",
    "txt": "text",
    "md": "text",
}
PDF_LOCK = threading.Lock()


def ffmpeg():
    configured = get_settings().BRAND_FFMPEG
    path = shutil.which(configured or "ffmpeg")
    if not path and not configured:
        import imageio_ffmpeg

        try:
            path = imageio_ffmpeg.get_ffmpeg_exe()
        except RuntimeError:
            path = None
    if not path or not Path(path).is_file():
        raise ValueError(
            "FFmpeg unavailable. Configure BRAND_FFMPEG on the API and worker."
        )
    return path


def image(data):
    # Limit decoded memory before loading the pixel buffer.
    with Image.open(io.BytesIO(data)) as im:
        if im.width * im.height > 24000000 or getattr(im, "is_animated", False):
            raise ValueError("Use a still image under 24 megapixels.")
        return im.format, ImageOps.exif_transpose(im).convert("RGB")


def validate(filename, data):
    cfg = get_settings()
    ext = Path(filename).suffix.lower()[1:]
    kind = TYPES.get(ext)
    if not kind:
        raise ValueError(
            "Supported types: PDF, PNG, JPG, JPEG, WebP, MP4, MOV, WebM, TXT and MD."
        )
    if not data:
        raise ValueError("Empty upload.")
    if len(data) > getattr(cfg, "BRAND_" + kind.upper() + "_MB") * 1048576:
        raise OverflowError("File exceeds the configured size limit.")
    if kind == "image" and image(data)[0].lower() != ("jpeg" if ext == "jpg" else ext):
        raise ValueError("Image type mismatch.")
    if kind == "text" and ("\0" in data.decode("utf-8-sig") or not data.strip()):
        raise ValueError("Use plain UTF-8 text.")
    if kind == "pdf":
        if not data.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF.")
        doc = PdfReader(io.BytesIO(data), strict=True)
        if doc.is_encrypted or not 1 <= len(doc.pages) <= cfg.BRAND_PAGES:
            raise ValueError("Encrypted, empty or oversized PDF.")
    if kind == "video":
        if not (
            data.startswith(b"\x1aE\xdf\xa3") and b"webm" in data[:256]
            if ext == "webm"
            else data[4:8] == b"ftyp"
        ):
            raise ValueError("Video type mismatch.")
        ffmpeg()
    return kind


def palette(im, region):
    # A confirmed normalized crop excludes UI. Unknown screenshots contribute no colors.
    if not region:
        return []
    x, y, r, b = region
    if not (0 <= x < r <= 1 and 0 <= y < b <= 1):
        raise ValueError("Invalid content region.")
    crop = im.crop(
        (int(x * im.width), int(y * im.height), int(r * im.width), int(b * im.height))
    )
    if min(crop.size) < 2:
        return []
    crop.thumbnail((300, 300))
    q = crop.quantize(8).convert("RGB")
    return [
        "#%02X%02X%02X" % rgb
        for n, rgb in sorted(q.getcolors(), reverse=True)
        if n > q.width * q.height * 0.015
    ]


def signature(im):
    # Difference hash plus luminance tiles preserve slide changes on similar backgrounds.
    gray = im.convert("L")
    pix = gray.resize((17, 16)).tobytes()
    return (
        sum((pix[i] > pix[i + 1]) << i for i in range(271) if i % 17 != 16),
        gray.resize((32, 32)).tobytes(),
        im.resize((1, 1)).getpixel((0, 0)),
    )


def duplicate(a, b):
    return (
        (a[0] ^ b[0]).bit_count() <= 5
        and max(abs(x - y) for x, y in zip(a[2], b[2])) < 10
        and sum(abs(x - y) > 18 for x, y in zip(a[1], b[1])) < 5
    )


def frames(path, interval, check, checkpoint=None):
    # A worker decodes at most eight samples before releasing its slot.
    # Only compact hashes and the next timestamp survive between deliveries.
    cfg = get_settings()
    # Restrict container and protocols even for disguised playlists. Probe with FFmpeg itself.
    args = [
        ffmpeg(),
        "-nostdin",
        "-protocol_whitelist",
        "file",
        "-f",
        "matroska" if path.suffix == ".webm" else "mov",
        "-i",
        str(path),
    ]
    info = subprocess.run(args, stderr=subprocess.PIPE, timeout=12).stderr.decode(
        errors="replace"
    )
    match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", info)
    if not match or "Video:" not in info:
        raise ValueError("Unreadable video or missing duration.")
    seconds = int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3])
    if not 0 < seconds <= cfg.BRAND_SECONDS:
        raise ValueError("Video exceeds configured duration.")
    # Seek separately to bound cancellation latency and eliminate temporary frame files.
    seen = [
        (x, base64.b64decode(y), z) for x, y, z in (checkpoint or {}).get("hashes", [])
    ]
    start = (checkpoint or {}).get("next_second", 0)
    end = int(seconds + 0.999)
    stop = min(end, start + interval * 8) if checkpoint is not None else end
    for t in range(start, stop, interval):
        check()
        raw = subprocess.run(
            args[:2]
            + ["-ss", str(t)]
            + args[2:]
            + [
                "-frames:v",
                "1",
                "-vf",
                "scale=1280:1280:force_original_aspect_ratio=decrease",
                "-f",
                "image2pipe",
                "-vcodec",
                "mjpeg",
                "-",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
        ).stdout
        if not raw:
            continue
        im = image(raw)[1]
        sig = signature(im)
        if any(duplicate(sig, s) for s in seen):
            continue
        seen.append(sig)
        yield {
            "seconds": t,
            "duration": seconds,
            "capped": len(seen) >= cfg.BRAND_FRAMES and t + interval < seconds,
        }, im
        if len(seen) >= cfg.BRAND_FRAMES:
            if checkpoint is not None:
                checkpoint.clear()
            return
    if checkpoint is not None and stop < end:
        checkpoint.update(
            next_second=stop,
            hashes=[[x, base64.b64encode(y).decode(), z] for x, y, z in seen],
        )
        return
    if checkpoint is not None:
        checkpoint.clear()
    if not seen:
        raise ValueError("No readable video frames.")


def extract(path, kind, interval, check, checkpoint=None):
    # Keep pages separate so text-bearing designs also reach vision.
    if kind == "video":
        yield from frames(path, interval, check, checkpoint)
    elif kind == "image":
        yield {}, image(path.read_bytes())[1]
    elif kind == "text":
        yield {"text": path.read_text("utf-8-sig")}, None
    else:
        import pypdfium2 as pdf

        reader = PdfReader(str(path), strict=True)
        start = (checkpoint or {}).get("next_page", 0)
        end = (
            min(start + 8, len(reader.pages))
            if checkpoint is not None
            else len(reader.pages)
        )
        for n in range(start, end):
            page = reader.pages[n]
            check()
            with PDF_LOCK, pdf.PdfDocument(str(path)) as doc:
                p = doc[n]
                scale = min(2, 1600 / max(p.get_size()))
                im = p.render(scale=scale).to_pil().convert("RGB")
            yield {"page": n + 1, "text": page.extract_text() or ""}, im

        if checkpoint is not None:
            checkpoint.clear()
            if end < len(reader.pages):
                checkpoint.update(next_page=end)


def jpeg(im):
    im.thumbnail((1600, 1600))
    stream = io.BytesIO()
    im.save(stream, "JPEG", quality=86)
    return stream.getvalue()
