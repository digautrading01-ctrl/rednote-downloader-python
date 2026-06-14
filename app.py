import os
import re
import uuid
import tempfile
from pathlib import Path

from flask import Flask, render_template, request, jsonify, send_file, after_this_request
import yt_dlp

app = Flask(__name__)

DOWNLOAD_DIR = Path(tempfile.gettempdir()) / "rednote_downloads"
DOWNLOAD_DIR.mkdir(exist_ok=True)

REDNOTE_HOSTS = {
    "www.xiaohongshu.com",
    "xiaohongshu.com",
    "xhslink.com",
    "www.xhslink.com",
}

# ---------------------------------------------------------------------------
# Cookie configuration
#
# Xiaohongshu gates quality above 720p behind authentication.
# Set ONE of these environment variables before starting the server to unlock
# higher quality streams (1080p, 4K, H.265, etc.):
#
#   XHS_COOKIES_BROWSER   Browser name to pull cookies from automatically.
#                         Supported: chrome, firefox, edge, safari, opera,
#                         brave, chromium, vivaldi
#                         Example: XHS_COOKIES_BROWSER=edge
#
#   XHS_COOKIES_FILE      Path to a Netscape-format cookies.txt file.
#                         Export with a browser extension such as
#                         "Get cookies.txt LOCALLY" (Chrome/Edge) or
#                         "Export Cookies" (Firefox).
#                         Example: XHS_COOKIES_FILE=C:\Users\you\xhs_cookies.txt
# ---------------------------------------------------------------------------
_COOKIES_BROWSER = os.environ.get("XHS_COOKIES_BROWSER", "").strip() or None
_COOKIES_FILE    = os.environ.get("XHS_COOKIES_FILE",    "").strip() or None


def _ydl_base_opts() -> dict:
    """Return yt-dlp options shared by both info and download calls."""
    opts: dict = {"quiet": True, "no_warnings": True}
    if _COOKIES_BROWSER:
        opts["cookiesfrombrowser"] = (_COOKIES_BROWSER,)
    elif _COOKIES_FILE:
        opts["cookiefile"] = _COOKIES_FILE
    return opts


def _auth_configured() -> bool:
    return bool(_COOKIES_BROWSER or _COOKIES_FILE)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def extract_url(raw: str) -> str | None:
    """
    Extract a RedNote URL from arbitrary input.
    Handles share-text strings that may contain Chinese characters,
    short links (xhslink.com), and any appended query parameters.
    """
    raw = raw.strip()
    # Match the first http(s) URL; stop at whitespace or Chinese characters
    pattern = r"https?://[^\s\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+"
    for match in re.findall(pattern, raw):
        # Strip trailing punctuation that is not part of the URL
        match = match.rstrip(".,;:!?）)】》")
        try:
            from urllib.parse import urlparse
            host = urlparse(match).netloc.lower()
            if host in REDNOTE_HOSTS:
                return match
        except Exception:
            continue
    # Fallback: if the raw input itself looks like a URL
    if raw.startswith("http"):
        return raw
    return None


def human_size(n: int | None) -> str:
    if not n:
        return "Unknown"
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def quality_label(f: dict) -> str:
    """Build a human-friendly quality label for a yt-dlp format entry."""
    if f.get("format_id") == "direct":
        return "Original (source quality)"

    height = f.get("height")
    if height:
        if height >= 2160:
            tag = "4K · 2160p"
        elif height >= 1440:
            tag = f"2K · {height}p"
        elif height >= 1080:
            tag = f"Full HD · {height}p"
        elif height >= 720:
            tag = f"HD · {height}p"
        else:
            tag = f"{height}p"
    else:
        tag = f.get("format_note") or f.get("format_id") or "Unknown"

    parts = [tag]
    tbr = f.get("tbr")
    if tbr:
        parts.append(f"{tbr:.0f} kbps")
    ext = (f.get("ext") or "mp4").upper()
    parts.append(ext)
    vcodec = f.get("vcodec") or ""
    if vcodec and vcodec != "none":
        codec_short = vcodec.split(".")[0]
        if codec_short not in ("avc1", "mp4v", "h264"):
            parts.append(codec_short)
    return " · ".join(parts)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status", methods=["GET"])
def api_status():
    """Return server capability info so the frontend can warn about quality limits."""
    return jsonify({
        "auth_configured": _auth_configured(),
        "cookies_source": (
            f"browser:{_COOKIES_BROWSER}" if _COOKIES_BROWSER
            else f"file:{_COOKIES_FILE}" if _COOKIES_FILE
            else None
        ),
    })


@app.route("/api/info", methods=["POST"])
def api_info():
    body = request.get_json(force=True, silent=True) or {}
    raw = body.get("url", "").strip()
    if not raw:
        return jsonify({"error": "No URL provided."}), 400

    url = extract_url(raw)
    if not url:
        return jsonify({"error": "Could not find a valid RedNote URL in the input."}), 400

    ydl_opts = {**_ydl_base_opts(), "skip_download": True}

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        msg = re.sub(r"ERROR:\s*\[.*?\]\s*", "", str(exc)).strip()
        return jsonify({"error": msg}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    raw_formats = info.get("formats") or []

    # Include video-bearing formats AND the "direct" original-quality format.
    # yt-dlp sets quality=1 on "direct" but leaves vcodec unset, so the normal
    # vcodec check would silently drop it.
    video_formats = sorted(
        (
            f for f in raw_formats
            if (f.get("vcodec") or "none") != "none" or f.get("format_id") == "direct"
        ),
        # "direct" has quality=1; regular streams have no quality field (→ 0).
        # Within each tier, sort by height then bitrate, highest first.
        key=lambda f: (f.get("quality") or 0, f.get("height") or 0, f.get("tbr") or 0),
        reverse=True,
    )

    formats = [
        {
            # Try the original source file first; fall back to merging best streams.
            "format_id": "direct/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
            "label": "Best Available (auto-merge)",
            "height": None,
            "ext": "mp4",
            "filesize_str": "Varies",
            "has_audio": True,
            "is_best": True,
        }
    ]

    for f in video_formats:
        # The "direct" format is the original upload — it always contains audio.
        is_direct = f.get("format_id") == "direct"
        has_audio = is_direct or (f.get("acodec") or "none") != "none"
        formats.append(
            {
                "format_id": f["format_id"],
                "label": quality_label(f),
                "height": f.get("height"),
                "ext": f.get("ext") or "mp4",
                "filesize_str": human_size(f.get("filesize") or f.get("filesize_approx")),
                "has_audio": has_audio,
                "is_best": False,
            }
        )

    return jsonify(
        {
            "url": url,
            "title": info.get("title") or "Untitled",
            "thumbnail": info.get("thumbnail"),
            "duration": info.get("duration"),
            "uploader": info.get("uploader") or info.get("creator") or "",
            "formats": formats,
            "auth_configured": _auth_configured(),
        }
    )


@app.route("/api/download", methods=["POST"])
def api_download():
    body = request.get_json(force=True, silent=True) or {}
    url = body.get("url", "").strip()
    format_id = body.get("format_id") or "direct/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
    title = body.get("title") or "rednote_video"

    if not url:
        return jsonify({"error": "No URL provided."}), 400

    token = uuid.uuid4().hex
    output_tmpl = str(DOWNLOAD_DIR / f"{token}.%(ext)s")

    ydl_opts = {
        **_ydl_base_opts(),
        "format": format_id,
        "outtmpl": output_tmpl,
        "merge_output_format": "mp4",
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
    except yt_dlp.utils.DownloadError as exc:
        msg = re.sub(r"ERROR:\s*\[.*?\]\s*", "", str(exc)).strip()
        return jsonify({"error": msg}), 400
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500

    candidates = list(DOWNLOAD_DIR.glob(f"{token}.*"))
    if not candidates:
        return jsonify({"error": "Download completed but output file was not found."}), 500

    file_path = candidates[0]
    ext = file_path.suffix.lstrip(".")

    # Sanitize filename
    safe_title = re.sub(r'[\\/:*?"<>|]', "_", title)[:100].strip()
    download_name = f"{safe_title}.{ext}" if safe_title else f"rednote_video.{ext}"

    @after_this_request
    def _cleanup(response):
        try:
            os.unlink(file_path)
        except OSError:
            pass
        return response

    return send_file(
        file_path,
        as_attachment=True,
        download_name=download_name,
        mimetype="video/mp4",
    )


if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
