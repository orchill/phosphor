# phosphor

A **PDF toolbox and media downloader** that runs on your own computer.
Files are processed locally. There are no accounts and no telemetry.

![phosphor home screen](docs/screenshots/home-dark.png)

## What it does

### Download media from almost anywhere

Paste a link from **YouTube, Reddit, X / Twitter, Instagram, TikTok** or any site
[yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md).
You get the best quality the site offers by default, with no re-encoding.

| Paste a link | Download and track it |
|---|---|
| ![Media downloader](docs/screenshots/media-dark.png) | ![Finished download](docs/screenshots/media-done.png) |

- **Source quality**: best video + best audio, merged as MP4 (or MKV when needed). Audio is saved untouched.
- **Opt-in extras**: MP3/M4A conversion, resolution cap, H.264 compatibility mode.
- **Instagram profile pictures**: paste a profile link (full size when you are signed in).
- **Carousels and multi-video posts** download whole. Direct X / Reddit image links save in original size.
- Live progress with speed and ETA. Cancel any time.

### Work with PDFs

Merge, split, reorder and rotate pages, compress, turn images into a PDF and back, and extract embedded images.
Originals are never modified; every result is a new file.

| All tools | Reorder and rotate pages |
|---|---|
| ![PDF tools](docs/screenshots/pdf-tools.png) | ![Organize pages](docs/screenshots/organize.png) |

### Built for speed

| `Ctrl+K` command palette | Settings | Light theme | Phone-sized screens |
|---|---|---|---|
| ![Command palette](docs/screenshots/palette.png) | ![Settings](docs/screenshots/settings.png) | ![Light theme](docs/screenshots/home-light.png) | ![Mobile](docs/screenshots/mobile-media.png) |

Dark and light themes, three accent colours, and a task tray that follows running jobs from any page.

## Install

You need [Python 3.10+](https://www.python.org/downloads/) (tick **Add python.exe to PATH**).
[FFmpeg](https://ffmpeg.org/) is needed for merging and audio conversion, not for the PDF tools.

**Windows:** `winget install Gyan.FFmpeg`, then double-click **`scripts\start.bat`**.
**Linux / macOS:** install FFmpeg with your package manager, then run `./scripts/start.sh`.

The first run sets everything up and opens **http://127.0.0.1:8756** in your browser.
phosphor is a small local server: stop it with `scripts\stop.bat` (or `./scripts/stop.sh`).

## Signing in to sites

Some posts need a login: YouTube's bot check, age-restricted videos, and many
Instagram, X, Reddit and TikTok posts. Open **media downloader → cookies / sign-in**:

1. Log in to the site in your browser.
2. Export its cookies with an extension such as *Get cookies.txt LOCALLY* and paste them, or choose **browser cookies**.
3. Press **Test sign-in**.

Cookies stay in `data/cookies.txt` on your machine, are never logged or shown, and
can be cleared in the same tab. Keep several sites signed in at once by leaving
*keep cookies already saved for other sites* ticked.

## Settings

`config.json` is created on first start. Most options are also in the **Settings** page.

| Option | Default | Meaning |
|---|---|---|
| `output_dir` | `outputs/` | where results and downloads go |
| `max_download_gb` / `max_duration_hours` | `2` / `4` | safety limits (`0` = none) |
| `ffmpeg_path` / `ytdlp_path` | auto | set only if the tools are not on `PATH` |
| `host` / `port` | `127.0.0.1` / `8756` | keep localhost unless you understand the risk |

## Troubleshooting

| Problem | Fix |
|---|---|
| "FFmpeg was not found" | Install it, restart phosphor, or set the path in Settings |
| "sign-in / bot verification", "login required" | Add your cookies (see above) |
| Cookies worked, now fail | Sessions expire: export fresh cookies |
| Instagram picture is only 150 px | Sign in with Instagram cookies for the full size |
| Port already in use | Run `scripts\stop.bat`, or change `port` in `config.json` |
| Page says "API running" | Build the UI: `cd frontend && npm install && npm run build` |
| A download fails midway | Open the task's diagnostics log, or `data/logs/app.log` |

## Limits

- Private, members-only and DRM-protected content is never downloaded; cookies only prove it is *your* access.
- Playlists, channels and profiles download only their first item (a single post with up to 20 items is the exception).
- yt-dlp cannot fetch Instagram, X or Reddit *photo* posts: use a direct image link instead.
- Cookies are stored as plain text (the format yt-dlp needs); on Windows the file is locked down to your user.

## For developers

```bat
.venv\Scripts\python.exe -m pytest     :: backend tests
cd frontend && npm run build           :: type-check + production build
cd frontend && npm run e2e             :: Playwright, offline
cd frontend && npm run shots           :: regenerate screenshots
```

See [CHANGELOG.md](CHANGELOG.md) for release history and
[frontend/e2e/README.md](frontend/e2e/README.md) for the end-to-end setup.

## License

MIT, see [LICENSE](LICENSE). PyMuPDF is AGPL-3.0 (fine for personal local use).
Downloading media may be illegal depending on the content and where you live; you are
responsible for following site terms and copyright law.
