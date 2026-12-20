# PureLabs Growth Suite

Build an all-in-one, self-hosted marketing automation platform on macOS (Apple Silicon) for getpurelabs.com, Instagram, and TikTok. Keep recurring SaaS and proxy fees at $0.

## Language and stack

- Run Python 3.11+ inside a local `venv`.
- Use FastAPI and SQLite for the backend.
- Serve the HTML and JavaScript frontend styled with Tailwind CSS at http://localhost:8000.

## Network and hardware separation

1. Run desktop web scraping, SERP harvesting, and Tier-1 Web 2.0 posting on macOS behind Proton VPN. Randomize delays between requests from 3 to 7 seconds and rotate User-Agents.
2. Run Instagram and TikTok automation exclusively on a physical Android phone connected over USB-C. Use `adbutils` and `uiautomator2`. Use cellular data with Wi-Fi and VPN disabled on the phone. Provide an ADB helper that toggles Airplane Mode for IP rotation.

## Coding rules

- Keep responsibilities separate across `/video_factory`, `/mobile_bot`, `/antidetect`, `/seo_engine`, `/dashboard`, and `/data`.
- Use `imageio-ffmpeg` so FFmpeg works without Homebrew.
- Test each module after creating it.
