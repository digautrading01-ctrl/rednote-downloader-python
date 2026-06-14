# rednote-downloader-python

A self-hosted Flask web app for downloading videos from **Xiaohongshu (RedNote / 小红书)** in all available quality settings, up to **4K / 2160p**.

---

## Features

- **All link types supported** — `xiaohongshu.com/explore/...`, `xiaohongshu.com/discovery/item/...`, short links (`xhslink.com/...`), and raw share text copied from the RedNote app (including embedded Chinese characters and arbitrary query parameters)
- **All available qualities** — lists every stream the post exposes, sorted from highest to lowest resolution (4K → 2K → 1080p → 720p → …)
- **Auto-merge best quality** — the default "Best Available" option picks the highest-resolution video and best audio stream and merges them into a single MP4 via ffmpeg
- **Per-format metadata** — each quality card shows resolution label, estimated file size, bitrate, container format, and whether it includes audio
- **Server-side download** — the server fetches and (if needed) merges the video; the browser receives a clean, ready-to-save MP4 file
- **Automatic temp-file cleanup** — downloaded files are deleted from the server immediately after they are sent to the browser
- **Zero JavaScript frameworks** — plain HTML/CSS/JS frontend with no build step required

---

## Requirements

| Dependency | Version | Purpose |
|---|---|---|
| Python | ≥ 3.10 | Runtime (`str \| None` union syntax) |
| Flask | ≥ 3.0 | Web framework |
| yt-dlp | ≥ 2024.1.0 | Video extraction and download engine |
| ffmpeg | any recent | Merging separate video + audio streams (optional but recommended) |

> **ffmpeg** is needed only when selecting "Best Available" or any format that requires merging a separate video and audio stream. Without it, yt-dlp falls back to the best single-file format available for the post.

---

## Installation

### 1. Clone or download the project

```bash
git clone https://github.com/your-username/rednote-downloader-python.git
cd rednote-downloader-python
```

### 2. Create and activate a virtual environment (recommended)

```bash
# Windows
python -m venv .venv
.venv\Scripts\activate

# macOS / Linux
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 4. Install ffmpeg

**Windows** — download from [ffmpeg.org](https://ffmpeg.org/download.html) and add the `bin/` folder to your `PATH`, or use a package manager:

```powershell
# winget
winget install ffmpeg

# Chocolatey
choco install ffmpeg

# Scoop
scoop install ffmpeg
```

**macOS:**

```bash
brew install ffmpeg
```

**Linux (Debian/Ubuntu):**

```bash
sudo apt install ffmpeg
```

Verify the installation:

```bash
ffmpeg -version
```

---

## Unlocking full quality (1080p / 4K / H.265)

Xiaohongshu's server only returns the **720p H.264 stream** to unauthenticated requests.
All higher-quality tiers (1080p, 2160p/4K, H.265, AV1) are gated behind a login and are
only embedded in the page when the request carries a valid session cookie.

To unlock them, pass your logged-in browser session to the server via **one** of these
environment variables set before you run `python app.py`:

### Option A — pull cookies directly from a browser (easiest)

```bash
# Windows (PowerShell)
$env:XHS_COOKIES_BROWSER = "edge"   # or chrome, firefox, brave, opera, vivaldi, chromium
python app.py

# macOS / Linux
XHS_COOKIES_BROWSER=chrome python app.py
```

The browser must be installed on the **same machine** as the server and you must be
**logged into Xiaohongshu** in that browser. yt-dlp reads the browser's cookie database
directly (no extension needed).

### Option B — export cookies to a file

1. Install a browser extension that can export cookies in Netscape format:
   - Chrome / Edge: **"Get cookies.txt LOCALLY"**
   - Firefox: **"Export Cookies"**
2. Visit `www.xiaohongshu.com` while logged in, then export cookies to a file
   (e.g. `xhs_cookies.txt`).
3. Start the server pointing at that file:

```bash
# Windows (PowerShell)
$env:XHS_COOKIES_FILE = "C:\Users\you\xhs_cookies.txt"
python app.py

# macOS / Linux
XHS_COOKIES_FILE=/home/you/xhs_cookies.txt python app.py
```

> If neither variable is set the server still works, but quality will be limited to 720p.
> The UI displays a warning banner in that case.

---

## Running the app

```bash
python app.py
```

The server starts at `http://localhost:5000` in debug mode. Open that URL in your browser.

To change the host or port, edit the last line of `app.py`:

```python
app.run(debug=True, host="0.0.0.0", port=5000)
```

For production use, run behind a WSGI server such as Gunicorn:

```bash
pip install gunicorn
gunicorn -w 2 -b 0.0.0.0:5000 app:app
```

---

## Usage

1. Open `http://localhost:5000` in your browser.
2. Paste a RedNote link or any share text into the input box.
3. Click **Fetch Video Info** (or press **Enter**).
4. The app displays the video thumbnail, title, uploader, and duration.
5. Select a quality from the cards. "Best Available (auto-merge)" is pre-selected and recommended.
6. Click **Download**. The server downloads and merges the file, then your browser saves it.

### Accepted input formats

Any of the following can be pasted directly into the input box:

```
# Full explore URL (with or without query parameters)
https://www.xiaohongshu.com/explore/67a1b2c3d4e5f60001234567

https://www.xiaohongshu.com/explore/67a1b2c3d4e5f60001234567?xsec_token=ABC&xsec_source=pc_feed

# Discovery/item URL
https://www.xiaohongshu.com/discovery/item/67a1b2c3d4e5f60001234567

# Short link (auto-resolved)
https://xhslink.com/a/AbCdEf123

# Mobile share text (Chinese characters are automatically stripped)
复制这段内容后打开小红书App 【标题】, http://xhslink.com/a/AbCdEf123 复制本文
```

---

## Project structure

```
rednote-downloader-python/
├── app.py              # Flask application (routes + download logic)
├── requirements.txt    # Python dependencies
├── README.md           # This file
└── templates/
    └── index.html      # Single-page frontend (HTML + CSS + JS)
```

---

## How it works

### URL extraction (`extract_url`)

The function scans the raw input for the first `http(s)://` URL that belongs to a recognized RedNote host. It tolerates surrounding Chinese text, share-message wrappers, and trailing punctuation. All original query parameters (e.g. `xsec_token`) are preserved because some are required for access.

Recognized hosts:
- `www.xiaohongshu.com`
- `xiaohongshu.com`
- `xhslink.com` (short links — resolved automatically by yt-dlp)
- `www.xhslink.com`

### Format listing (`GET /` → `POST /api/info`)

yt-dlp fetches the post metadata without downloading. The server exposes two categories of formats, sorted highest-quality first, and prepends a "Best Available" entry as the default:

**Original format (`Original (source quality)`)**
RedNote stores the original uploaded file at `sns-video-bd.xhscdn.com`. yt-dlp exposes this as a format with id `direct`. When available, it is the highest-quality option and is tried first by "Best Available". It contains both video and audio in a single file and requires no ffmpeg merge.

**Streaming formats**
These are the transcoded delivery streams that RedNote's CDN serves (e.g. 720p, 1080p). They are sorted by resolution then bitrate. Some are video-only; those require ffmpeg to merge with the best audio stream.

Each format entry includes:
- `format_id` — yt-dlp format selector used during download
- `label` — human-readable string (e.g. `Full HD · 1080p · 4200 kbps · MP4`)
- `filesize_str` — estimated size in B / KB / MB / GB
- `has_audio` — whether the stream includes an audio track

### Download (`POST /api/download`)

1. A UUID-named temporary file is created in the system temp directory.
2. yt-dlp downloads the requested format. If the format selector requires merging (e.g. `bestvideo+bestaudio`), ffmpeg produces a single MP4. The `Original` format is a pre-merged file and needs no ffmpeg step.
3. Flask streams the file to the browser as an attachment.
4. The temp file is deleted immediately after the response is sent (`after_this_request` hook).

The downloaded file is named after the post title with filesystem-unsafe characters replaced by underscores, truncated to 100 characters.

---

## API reference

### `POST /api/info`

Returns metadata and available formats for a RedNote URL.

**Request body (JSON):**

```json
{ "url": "<RedNote URL or share text>" }
```

**Response (JSON):**

```json
{
  "url": "https://www.xiaohongshu.com/explore/...",
  "title": "Video title",
  "thumbnail": "https://...",
  "duration": 42,
  "uploader": "Author name",
  "formats": [
    {
      "format_id": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best",
      "label": "Best Available (auto-merge)",
      "height": null,
      "ext": "mp4",
      "filesize_str": "Varies",
      "has_audio": true,
      "is_best": true
    },
    {
      "format_id": "137",
      "label": "Full HD · 1080p · 4200 kbps · MP4",
      "height": 1080,
      "ext": "mp4",
      "filesize_str": "85.3 MB",
      "has_audio": false,
      "is_best": false
    }
  ]
}
```

**Error response:**

```json
{ "error": "Human-readable error message" }
```

---

### `POST /api/download`

Downloads a video in the requested format and returns the binary file.

**Request body (JSON):**

```json
{
  "url": "https://www.xiaohongshu.com/explore/...",
  "format_id": "137",
  "title": "Video title"
}
```

| Field | Required | Description |
|---|---|---|
| `url` | Yes | The cleaned RedNote URL returned by `/api/info` |
| `format_id` | No | yt-dlp format selector. Defaults to best quality auto-merge. |
| `title` | No | Used as the downloaded filename. Defaults to `rednote_video`. |

**Response:** Binary MP4 file as an attachment (`Content-Disposition: attachment`).

**Error response (JSON):**

```json
{ "error": "Human-readable error message" }
```

---

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| "Could not find a valid RedNote URL" | Input does not contain a recognized host | Make sure the URL starts with `xiaohongshu.com` or `xhslink.com` |
| "ERROR: Unable to extract..." | Post is private, deleted, or region-restricted | Try a different post, or log in via cookies (see below) |
| `Original (source quality)` card does not appear | The post has no `originVideoKey` in its metadata | Select the highest streaming format (e.g. 1080p) instead |
| Download starts but the file has no audio | ffmpeg not installed or not on PATH | Install ffmpeg and restart the server |
| Very slow download | Large high-quality file being downloaded server-side | Normal behaviour; wait for the browser prompt |
| "Download completed but output file was not found" | Disk full or temp directory is not writable | Free up disk space or change `DOWNLOAD_DIR` in `app.py` |


## Limitations

- **No batch / playlist support** — one video URL at a time.
- **No progress bar** — the browser download prompt appears only after the server finishes downloading and merging the file. The "Downloading on server, please wait..." status message is shown during this time.
- **Server storage** — temp files live on the server until the response is sent. Ensure sufficient free disk space for the largest quality you intend to download.
- **Single-user / local use** — no authentication, no rate limiting, no queue. Not designed for public deployment without additional hardening.

---

## License

MIT — use freely, modify as needed.
