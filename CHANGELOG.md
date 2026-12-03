# Changelog

Version numbers follow `MAJOR.MINOR.PATCH`. Each GitHub release is tagged `v<version>` (for example `v1.0.1`), and the same number is kept in `manifest.json`, `const.py` (`VERSION`) and `www/index.html` (`PAGE_VERSION`).

## 1.0.1
- First public release as **HA Local Screensaver**.
- Settings as entities on a Default device plus one device per tablet. A tablet follows the Default until you change one of its settings.
- Calendars are picked in the integration's Configure screen.
- Photos from any folder in `/media`, including network storage. Large photos are resized before they are sent.
- Clock: 4 styles, over the photo or at the top of the cards. With the cards on the left, the clock sits at the far right.
- Home network only (refuses Nabu Casa and outside addresses).
- The page only reloads once Home Assistant answers, so a reload during an HA restart keeps the current screen instead of showing Fully's error page.
