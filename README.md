# HA Local Screensaver

**Version 0.3.4**

A free, local screensaver for wall tablets running Fully Kiosk Browser. It shows rotating photos, a clock, the weather and a calendar agenda. Every setting is a Home Assistant entity, so you can change it from a dashboard or an automation.

![Layouts](docs/layouts.png)

## What it does

- Photos from any folder in `/media`, including a NAS share added through **Settings → System → Storage → Add network storage** (choose *Media*).
- Photos are copied into a hidden `.screensaver_cache` folder in `/media`, shrunk to the size you pick (1080p, 1440p or 4K). The tablets are only ever served those copies, so the screensaver keeps working if the NAS is offline.
- The photo folder is only read at HA startup and when you press **Photo rescan** (or an automation does), so the NAS isn't touched in between.
- Clock, weather and agenda cards. Each one can be shown or hidden.
- Cards can sit on the left or the right, with the photo on the other side.
- Photo edges (Hard, Medium or Soft fade, adjustable) and rounded corners (No radius, Medium or Strong).
- Optional alarm icon: a shield that shows your alarm panel's state (red armed, blue disarmed), in the photo's bottom corner or as a small card.
- The clock can float over the photo or sit at the top of the cards. There are 4 clock styles: Shadow, Darker shadow, Glow and Panel.
- The whole page shifts by 1–2 pixels every hour to prevent screen burn-in.
- Tablets update themselves. When the integration is updated, open screensavers reload on their own.
- **Home network only.** The page and its data refuse requests that come through Nabu Casa, a reverse proxy, a tunnel or from outside your network. No tokens or passwords are stored in the URL.
- **Open or Pairing access.** Open lets any device on your home network show a tablet's screensaver. Pairing makes each tablet show a 6-digit code once, which you approve in Home Assistant.
- Built to run for months: every request and photo has a time limit, so a stuck NAS or an HA restart never freezes the screen.

## Install (Marketplace)

1. In the Marketplace (HACS), open the **⋮** menu and choose **Custom repositories**.
2. Add `https://github.com/Unimatrix720/ha_local_screensaver` with the category **Integration**.
3. Find **HA Local Screensaver** in the Marketplace, download it, and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → HA Local Screensaver**. Pick the calendars to show (none picked = no calendar is shown) and the Access mode.

On first start it creates `/media/Screensaver` and puts a sample photo in it.

## Add tablets

Open **HA Local Screensaver → Configure → Add a tablet** and give it a name, for example `Hall`. Each tablet becomes its own device.

In Fully Kiosk on that tablet, set the screensaver URL to:

```
http://<HA address>:8123/ha_local_screensaver/?tablet=hall
```

The `tablet=` value is the name in lower case, with spaces replaced by `_` (for example, `Master Bedroom` becomes `master_bedroom`).

Use HA's own local address (IP or `homeassistant.local`), not the Nabu Casa address, and not an address that goes through a reverse proxy such as NGINX. Requests that arrive through a proxy are refused.

## Photos

- **Photo size** (Configure → Photo size): 1080p (1920 × 1080), **1440p** (2560 × 1440, default) or 4K (3840 × 2160). Bigger photos shrink to fit, keeping their shape; smaller ones are copied as they are. Changing it rebuilds the copies in the background.
- **New photos:** press **Photo rescan**, or add an automation that presses it (for example every night, or after your photo backup). Until then the tablets keep showing the photos they have. A replaced photo (same name, new file) is picked up on the next rescan too.
- **The cache** is the hidden `.screensaver_cache` folder in `/media`. It's included in HA backups that include Media; it's safe to lose, the next rescan rebuilds it.

## Access: Open or Pairing

Change it under **Configure → Access**.

- **Open** (default): any device on the home network can load a tablet's screensaver address. Good for most homes.
- **Pairing**: the first time a tablet opens its address it shows a 6-digit code, and HA shows a notification. Go to **Configure → Pair a tablet** and enter the code. The tablet gets a secret cookie (HttpOnly, never in the URL or Fully's settings) and stays paired through reboots and HA restarts.
  - To revoke a tablet, press its **Pairing unpair** button. It goes back to showing a code.
  - Fully's **Clear Web Cache** is fine. **Clear Cookies**, **Clear Web Storage** or reinstalling Fully means pairing that tablet again.
  - A code stays valid as long as the tablet shows it. If the tablet goes away (screensaver closed, Wi-Fi drop), it shows a new code when it comes back.
  - Each device can have one waiting request, so another device asking to pair as the same tablet can't spoil the real tablet's code. Configure → Pair a tablet shows each request's address.
  - **Pairing clear requests** (Default device) throws away all waiting requests; tablets still showing a code get a new one by themselves. After 5 wrong codes, Configure closes and you start again.

## Default and custom settings

The **Screensaver Default** device holds the settings every tablet uses.

- Change a setting on the Default device and every tablet that follows it updates.
- Change a setting on one tablet and that tablet switches to **Custom settings**. It keeps its own values from then on.
- Turn **Custom settings** off to make the tablet follow the Default again.

## Entities

| Entity | Where | What it does |
|---|---|---|
| **Configuration** | | |
| Alarm position | all (once a panel is set) | Bottom corner (of the photo, away from the cards) or Card stack (with the state written out) |
| Alarm visible | all (once a panel is set) | Show or hide the alarm icon |
| Calendar days | all | How many days of events to show (1–14) |
| Calendar visible | all | Show or hide the calendar card |
| Card order | all | Weather on top, or Calendar on top |
| Card side | all | Right or Left |
| Card width | all | Width of the card column (20–50 %) |
| Clock position | all | Over photo, or Top of cards |
| Clock style | all | Shadow, Darker shadow, Glow, or Panel |
| Clock visible | all | Show or hide the clock |
| Custom settings | tablets | On when the tablet has its own settings |
| Pairing clear requests | Default (Pairing only) | Throws away every waiting pairing request |
| Pairing unpair | tablets (Pairing only) | Revokes the tablet's pairing right away |
| Photo cache rebuild | Default | Deletes every copy (never your photos) and makes them again |
| Photo corners | all | No radius, Medium or Strong rounding |
| Photo edge fade medium / soft | all | How much fades, as % of the photo's shorter side (Medium 1–10 %, default 3; Soft 5–25 %, default 10) |
| Photo edges | all | Hard, Medium or Soft. Medium and Soft fade the photo's edges into the blurred background |
| Photo folder | all | A folder inside `/media` |
| Photo interval | all | Seconds per photo (10–600) |
| Weather entity | all | Which weather entity to use (Automatic picks the first one) |
| Weather visible | all | Show or hide the weather card |
| **Controls** | | |
| Page reload / Photo next | all | Buttons. On the Default device they act on all tablets |
| Page showing | tablets | On while the screensaver is open on that tablet |
| Photo count | all | How many photos in the folder are ready to show |
| Photo rescan | Default | Reads the photo folders and the folder list, and copies new or changed photos. Use an automation (e.g. nightly) to pick up new photos automatically |
| **Diagnostic** | | |
| Last seen | tablets | Last time the tablet checked in |
| Paired | tablets (Pairing only) | On when the tablet is paired; shows when and from which address |
| Photo cache size | Default | Size of the copies in `/media/.screensaver_cache` |
| Photo rescan status | Default | Rescan progress: Idle, Scanning folders, Resizing 120 of 900, or Waiting for photo folder |

Names start with their topic (Alarm, Calendar, Card, Clock, Pairing, Photo, Weather) so each group sits together on the device page.

To show an alarm, go to **Configure → Alarm** and pick the panel. The next screen lets you choose an icon for each mode that panel has (Automatic keeps the standard icon). Leave the panel empty to turn the alarm off everywhere.

## Fully Kiosk tips

- Turn on **Restart unresponsive webview** (Advanced Web Settings).
- If a tablet still shows an old page, use Fully's **Remote Admin → Clear Web Cache**. Don't use *Clear Web Storage* or *Clear Cookies*, because those sign the tablet out of Home Assistant.

## Security

- Nothing secret is stored in the page, the URL or this repository.
- Requests are answered only if they come from a private or local address, and never through Nabu Casa.
- Photos are only served from inside the chosen folder in `/media`, and only image files.
