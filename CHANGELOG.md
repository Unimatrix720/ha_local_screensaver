# Changelog

Version numbers follow `MAJOR.MINOR.PATCH`. Each GitHub release is tagged `v<version>` (for example `v0.1.1`), and the same number is kept in `manifest.json`, `const.py` (`VERSION`) and `www/index.html` (`PAGE_VERSION`).

## 0.2.2
- Clock over the photo now lines up with the top card: the top of the digits for Shadow, Darker shadow and Glow (measured from the tablet's font), and the panel's top edge for Panel.

## 0.2.1
- Integration icon (`brand/icon.png` and `icon@2x.png`), shown in Home Assistant 2026.3 and newer.

## 0.2.0
- **Access mode:** Open (any device on the home network) or Pairing (each tablet shows a 6-digit code once; approve it under Configure → Pair a tablet). Paired tablets keep an HttpOnly cookie; per-tablet **Unpair** button and **Paired** sensor.
- Requests that come through a reverse proxy or tunnel are refused, as well as Nabu Casa and outside addresses.
- No calendars picked now means no calendar is shown (before, it showed all calendars).
- Photo cache: one resize per photo even when several tablets ask at once, unique temp files, cleanup at startup and every 6 hours (1 GB limit, 30 days unused), **Clear photo cache** button and **Photo cache size** sensor. Large photos that can't be resized are skipped instead of sent full size.
- Page: 10-second limit on every request and 15 seconds per photo, so a stuck NAS or HA restart can't freeze the slideshow. Settings checks no longer pile up.
- Fair photo shuffle.
- Timed events that span several days now show on each day ("All day" in between, "Until 3:00 PM" on the last day).
- A missing temperature shows "–" instead of 0°.
- Settings and pairings are saved right away when the integration reloads or HA restarts.

## 0.1.1
- First test build as **HA Local Screensaver** (pre-release, not for clients yet).
- Settings as entities on a Default device plus one device per tablet. A tablet follows the Default until you change one of its settings.
- Calendars are picked in the integration's Configure screen.
- Photos from any folder in `/media`, including network storage. Large photos are resized before they are sent.
- Clock: 4 styles, over the photo or at the top of the cards. With the cards on the left, the clock sits at the far right.
- Home network only (refuses Nabu Casa and outside addresses).
- The page only reloads once Home Assistant answers, so a reload during an HA restart keeps the current screen instead of showing Fully's error page.
