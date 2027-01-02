# HA Local Screensaver

**Version 0.5.5**

A free, local screensaver for wall devices running Fully Kiosk Browser. It shows rotating photos, a clock, the weather and a calendar agenda. Every setting is a Home Assistant entity, so you can change it from a dashboard or an automation.

| Photos with cards | Portrait photo, Rotate message card |
|---|---|
| [![Photos with cards](docs/screens/photos_cards.jpg)](docs/screens/photos_cards.jpg) | [![Portrait photo with the Rotate message card](docs/screens/portrait_rotate_card.jpg)](docs/screens/portrait_rotate_card.jpg) |
| **Message board with a template** | **Venue - Logo template** |
| [![Message board](docs/screens/message_board.jpg)](docs/screens/message_board.jpg) | [![Logo template](docs/screens/logo_board.jpg)](docs/screens/logo_board.jpg) |

Tap any picture for the full size. See the [template gallery](#gallery-starter-templates) and the [header and footer gallery](#gallery-headers-and-footers).

## What it does

- Photos from any folder in `/media`, including a NAS share added through **Settings → System → Storage → Add network storage** (choose *Media*).
- Photos are copied into a cache (`/config/.cache/ha_local_screensaver`, left out of Home Assistant backups), one copy per photo with its long side at most the Photo size (1080p, 1440p or 4K, default 4K; portrait or landscape). The devices are only ever served those copies, so the screensaver keeps working if the NAS is offline.
- The photo folders are only read at HA startup, by the **Nightly rescan** (3:00 AM by default) and when you press **Photo rescan**, so the NAS isn't touched in between.
- A **Photo library** keeps the folder list short: each screensaver's Photo folder list only shows that folder and its subfolders, not every folder on the NAS.
- Clock, weather and agenda cards. Each one can be shown or hidden. The weather card can show the current weather, the forecast, or both.
- Optional **clock weather**: an icon and the current temperature next to the time.
- Cards can sit on the left or the right, with the photo on the other side.
- Photo edge fade and rounded corners, each a slider from 0 to 15 %.
- Optional alarm icon: a shield that shows your alarm panel's state (red armed, blue disarmed), in the photo's bottom corner or as a small card.
- Optional **controls button**, e.g. "Gallery Controls", so visitors know they can touch the screen to get to the room's dashboard.
- **Screensavers and devices:** set up a screensaver per room (Gallery, Breakout 1, Kitchen), each with its own calendars and button text, and pick which one each device shows.
- Every screensaver follows the **Default Screensaver** except for the settings you change on it, and each changed setting has a reset button.
- The clock can float over the photo or sit at the top of the cards. There are 4 clock styles: Shadow, Darker shadow, Glow and Panel.
- The whole page shifts by 1–2 pixels every hour to prevent screen burn-in.
- Devices update themselves. When the integration is updated, open screensavers reload on their own.
- **Home network only.** The page and its data refuse requests that come through Nabu Casa, a reverse proxy, a tunnel or from outside your network. No tokens or passwords are stored in the URL.
- Built to run for months: every request and photo has a time limit, so a stuck NAS or an HA restart never freezes the screen.

## Install (Marketplace)

1. In the Marketplace (HACS), open the **⋮** menu and choose **Custom repositories**.
2. Add `https://github.com/Unimatrix720/ha_local_screensaver` with the category **Integration**.
3. Find **HA Local Screensaver** in the Marketplace, download it, and restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration → HA Local Screensaver**. Enter an **Install name** (optional), pick the calendars the screensavers may use, and the Access mode.

On first start it creates `/media/Screensaver` and puts a sample photo in it. `Screensaver` is also the starting **Photo library**.

## Screensavers and devices

- A **screensaver** is a named setup, usually one per room. Add one under **Configure → Add screensaver**, e.g. `Gallery 1`.
- A **device** is a physical screen. In Pairing mode it shows up in HA once it's paired, and you pick which screensaver it shows. Two devices can show the same screensaver (e.g. two doors into the Gallery).

The devices are named so they group together (HA lists them A–Z):

| Device | Example | Holds |
|---|---|---|
| Default Screensaver *install name* | Default Screensaver Unimatrix | The settings every screensaver follows, photo cache, pairing requests |
| Screensaver *name* | Screensaver Gallery 1 | That screensaver's settings, calendars, controls button, reset buttons |
| Device *name* (Pairing mode) | Device Gallery 1 Door A | Its Assigned screensaver, Page reload / Photo next, Last seen, Page showing, Check-in alerts, and (with Fully Kiosk) Screensaver timer, Restart Fully, Load start URL, Screen on, Start / Stop screensaver |

The **Install name** is set at setup and under **Configure → Install name**; leave it empty for just "Default Screensaver".

## Device address (Fully Kiosk)

Set Fully's **screensaver URL**. The **Screensaver address** sensor on each device shows the exact address to copy:

- **Pairing mode:** the same plain address on every device:
  ```
  http://HA-ADDRESS:8123/ha_local_screensaver/
  ```
  The device shows a 6-digit code. Go to **Configure → Pair a device**, enter the code, name the device (e.g. `Gallery 1 Door A`) and pick its screensaver. To move it to another room later, change **Screensaver** on its device device; there's no need to touch Fully.
- **Open mode:** the address picks the screensaver:
  ```
  http://HA-ADDRESS:8123/ha_local_screensaver/?screensaver=gallery_1
  ```
  The name is in lower case, with spaces replaced by `_`. No `?screensaver=` shows the Default Screensaver. The old `?tablet=` still works.

Use HA's own local address (IP or `homeassistant.local`), not the Nabu Casa address, and not an address that goes through a reverse proxy such as NGINX. Requests that arrive through a proxy are refused.

## Venue setup (commercial spaces)

For each room, for example the Gallery:

1. **Configure → Add screensaver:** `Gallery 1`.
2. On **Screensaver Gallery 1**: turn on the room's calendar switch (and off the others), and on **Card layout** pick **Room Controls** for Bottom left 1 or Bottom right 1 (or a Card). The button says "Gallery 1 Controls" unless you type your own **Controls text**.
3. On each device in Fully: screensaver URL as above, and the **start URL** set to the room's HA dashboard.
4. Pairing mode: pair each device and pick Gallery 1.

Any touch on the screensaver ends it, and Fully shows its start URL, so the controls button takes visitors to the room's dashboard. The screensaver itself can't be scrolled or tapped through: the first touch always closes it.

## Following the Default, and reset buttons

- Every setting on a screensaver follows the **Default Screensaver** until you change that one setting on the screensaver. Everything else keeps following.
- A changed setting gets a reset button right under it, e.g. **Calendar reset** or **Photo interval reset**. Press it and the setting follows the Default again; the button disappears.
- **Reset all to default** appears while anything on the screensaver is changed.
- A screensaver with no changes has no reset buttons. The Default never has any.
- Reset buttons come and go, so don't put them on dashboards. For automations and scripts use the action **HA Local Screensaver: Reset to default** (`ha_local_screensaver.reset`) with the screensaver device, and a setting (or none for all).
- **Controls text** is the one exception: each screensaver has its own. The Default's Controls text only labels screens showing the Default (empty = "Room Controls").

## Calendars

Built for venues with many rooms: each screen keeps a list of calendars, so 30 calendars don't mean 30 switches on every device.

- **Configure → Calendars** picks the calendars the screensavers may use (the pool; pick as many as you like). A dashboard user can only put calendars from the pool on a screen.
- Each screen shows its own list. A screensaver with no list of its own follows the Default's (one **Calendars reset** button while it has its own).
- **Calendar show add** / **Calendar show remove**: pick a calendar to add to the screen or take off it (the list goes back to "Pick to add" / "Pick to remove"). On the Default, every screensaver and the Screensaver Editor.
- **Calendars shown** (sensor): how many, with attributes `calendars` (names, in color order), `entity_ids` and `follows_default`.
- **Configure → Screensaver calendars**: pick a screensaver, then tick its calendars in one box.
- **Set calendars** action (`ha_local_screensaver.set_calendars`) for automations: a screensaver device and its calendars.
- **Colors follow each screen's own order**: its first calendar gets the first color. A room screen with one calendar always gets the first color.
- Calendars added to the pool start on for the Default only while the Default shows none.

**Add rooms from calendars** (Configure): pick the room calendars (20 breakout rooms, say). Each becomes a screensaver named after its calendar, showing just that calendar in **Now and next** style; everything else follows the Default. Calendars not in the pool yet are added to it (but not to the Default). A name that's already a screensaver is skipped.

## Weather

- If Home Assistant has exactly one weather entity (usually Met.no from onboarding), the Default's **Weather source** is filled in with it.
- With more than one, none is picked, so you choose. If the weather card or **Clock weather** is on and a screensaver has no weather (none picked, none in HA, or the picked one was removed), **Settings → Repairs** says which screensavers and what to do.
- **Weather style**: Current and forecast (default), Current (now plus today's High/Low) or Forecast (one row: Today, then the next 5 days). To hide it, set its Card to None on **Card layout**.
- **Clock weather**: the condition icon (in color) and the current temperature next to the time, in the clock's font, with a shadow that matches the clock style. Works with the weather card off, so a common setup is Clock weather on and Weather style set to Forecast.

## Photos

- **Photo order:** Random shows every photo once, shuffled, before any repeats. The two Sequential choices go A to Z by folder path, then name (case doesn't matter; `IMG_2` comes before `IMG_10`), and wrap back to A. *Continue* picks up after the last photo that device showed (kept in the device's browser, so each device has its own place); *from start* begins at the first photo each time the screensaver opens.
- **Photo size** (Studio › Management › Photos, or Configure → Photo size): 1080p, 1440p or **4K** (default): the long side of each copy (1920, 2560 or 3840 px), portrait or landscape. Bigger photos shrink to fit, keeping their shape; smaller ones are copied as they are. Changing it rebuilds the copies in the background.
- **Photo library** (Configure → Photo library): open folders one level at a time, pick **Use this folder**, then check or change the path and save. Every screensaver's **Photo folder** list shows the library and its subfolders (2 levels), so a NAS with thousands of folders stays easy to pick from. For a venue, make one library (e.g. `Screensavers`) with a subfolder per room.
- **Photo folder path**: the same setting as the Photo folder list, as text. Picking in the list fills it in (easy to copy); typing a path uses any folder under `/media`, also outside the library. `/media/` in front and backslashes are fine. If a folder in use can't be read (typo, or the NAS is offline), **Settings → Repairs** lists it.
- **Photo share** (diagnostic): where to copy photos for that screensaver's folder, ready to paste into File Explorer, e.g. `\\homeassistant.local\media\Screensaver\Gallery` (needs the **Samba share** add-on). Its `mac` attribute has the `smb://` address. If the folder is on network storage, it shows the NAS share instead, e.g. `\\192.168.1.5\Media\Pictures\Gallery`.
- **New photos:** the **Nightly rescan** picks them up (switch and time on the Default device, on by default at 3:00 AM; only new or changed photos are processed). Press **Photo rescan** to pick them up right away. Until then the devices keep showing the photos they have. A replaced photo (same name, new file) is picked up on the next rescan too.
- **The cache** is the hidden `.screensaver_cache` folder in `/media`. It's included in HA backups that include Media; it's safe to lose, the next rescan rebuilds it.

## Card layout

Since 0.6.8 the layout is a set of slots, on the dashboard's **Card layout** page and on each screensaver device:

- **Card 1–5**: the card stack, top to bottom. Each can be Clock, Weather, Calendar, Message, Logo, Alarm, Room Controls or None.
- **Bottom left 1–3** and **Bottom right 1–3**: the screen's own bottom corners, with or without cards. Each can be Logo, Alarm, Room Controls or None. **1** is the very corner; 2 and 3 sit next to it, side by side with their bottoms lined up. On the card side, the card stack stops above them.
- **Clock position**: Over photo, Above photo or Not shown. When the clock is in a card it reads **In the stack (Card N)**; picking Over photo takes it back out.

| Item | Default |
|---|---|
| Clock | Over photo |
| Weather | Card 1 |
| Calendar | Card 2 |
| Message | Card 3 |
| Alarm | Bottom left 1 (once an alarm panel is set) |
| Logo, Room Controls | Not shown |

- **One place per item.** Picking an item for a slot moves it there from wherever it was, and whatever was in that slot comes off the screen.
- **Empty slots close up**, so Card 1 and Card 3 with nothing in Card 2 show as two cards together.
- Without an alarm panel the Alarm isn't in the pick lists, but it keeps its place: if something takes its spot it moves to the next free corner spot.
- The **Card layout** sensor says "3 cards · 2 corners" and has where each item is (`weather: Card 1`, `logo: Bottom right 2`...).
- Upgrading from 0.6.7 or before sets the slots from the old positions, so every screen looks the same. The old per-item position lists (Weather position, Logo position...) are gone; automations should use the slot selects. Clock position stays.
- **Card side** still decides which side the stack is on. The clock over (or above) the photo stays on the photo's side.
- **Above photo** (0.6.7): the clock gets its own band at the top and the photo is made smaller to fit under it, so the clock never covers it. **Clock size** (50–200%) and **Clock date** (show the date) are under the clock's settings.
- With no weather, calendar, message or logo card in the stack, the clock goes back over the photo, and an alarm or Controls button set to a number goes to the card side's corner.

## Messages

- **Message text 1 title** and **Message text 2 content**: a quick message, shown within 5 seconds. The title is the big line and the content a smaller line under it; either one alone works. **Message ends** (optional) clears both at that time; clearing both clears the end time too.
- **Message calendar**: pick any calendar in HA, e.g. a Google Calendar the venue edits in Google. Events showing right now are the messages: the event name is the title, the description the content (formatting from Google is removed, line breaks are kept, up to 500 characters). All-day events show all day. Google edits can take about 15 minutes to reach HA.
- A screensaver shows its own messages (text, then its calendar) first, then the Default's, so the Default holds the venue-wide messages.
- No message active = no message card.
- Message settings aren't "followed": they're cleared, not reset, and Reset all to default keeps them.

## Message board

For a screen that shows a message instead of photos (a venue's welcome sign, a reception board).

![Message board](docs/screens/message_board.jpg)

Messages fade from one to the next (Message fade): the background crossfades and the header, footer and message fade out and in.

[![Fade between two templates, frame by frame](docs/screens/fade.jpg)](docs/screens/fade.jpg)

- **Background**: **Photos** (default), **Message board**, or **Color**.
  - **Message board**: the photo area shows the active messages large and centered, in the space next to the cards. Several messages take turns (**Message rotate**, default 10 s), with dots showing which one. The message card is left out, since the board shows them, and the message's Card doesn't matter.
  - **Color**: no photos, just the background color (with its Background style) behind the cards. Messages stay in the card.
- **Colors are color wheels.** **Background color 1**, **Background color 2**, **Message color 1 title** and **Message color 2 content** show up as lights in the Configuration section: tap one for HA's color wheel. The wheel picks the color, the **brightness slider** how dark it is: for black, pick white and slide brightness to the bottom. Automations: `light.turn_on` with `rgb_color` sets an exact color (`[0, 0, 0]` is black). Turn **Background color 2** off for one color, and **Message color 2 content** off for content in the title's color; the other two stay on. Being in Configuration keeps them out of "turn off the lights in this area" automations and voice commands.
- **Background style**: **Radial** (default), **Top to bottom**, **Diagonal** or **Solid**. With color 2 off, the gradients shade color 1 from lighter to darker (Radial is the soft light in the middle); with color 2 on, they go from color 1 to color 2 (Radial: color 1 in the middle, color 2 at the edges). Solid uses color 1 only.
- **Message font 1 title** and **Message font 2 content**: Standard (the device's own font) or one of 10 fonts that come with the integration: Great Vibes, Dancing Script, Playfair Display, Tinos (Times look), Lora, Montserrat, Inter, Comic Neue (Comic Sans look), Bebas Neue, Caveat. The content font can be **Same as title** (default), e.g. a Great Vibes title over easy-to-read Lora. Nothing to install on the device; it fetches the fonts in use from HA and keeps them. The fonts are also used in the message card.
- **Message size** (Small, Medium, Large, Extra large) and **Message align** (Center, Left, Right). A long message shrinks to fit.
- **Message image 1 header** and **Message image 2 footer**: images from **`/media/Screensaver Images`** (made at setup; `images_share` on the Default's Photo share sensor), shown above and below the message, each with its own size. Resized and cached like logos. **580 starter images** come with the integration (see below). The header can also be **Screensaver logo**: each screensaver's own logo (its Logo source), in its own colors, so one template works at every venue.
- **Message image 1 header color** and **Message image 2 footer color** (color wheels, default **gold** `#d9b76a`): one-color images, like all the starter images, are drawn in that color. Turn the color off for a full-color logo or photo: it then shows in its own colors. (Images picked before 0.5.0 keep their own colors.)
- **Background when no message** (next to Background): what the board shows with no active message: **Photos** (default: the slideshow comes back until the next message or calendar event), **Color** (the color background with the header and footer; the header twice as big in the middle), or **Default message** (**Message default 1 title** and **Message default 2 content**). One style for both: the colors, Background style and fonts you set are used while messages show and when there's no message.
- On a light background color, the clock over the photo takes the message color, without its dark shadow.
- **Card look**: **Dark** (default) or **Light** (light glass with dark text), for every card and the Controls button.

## Message templates

A template is a named look for the Message board, shared by the whole install: Background color 1 / 2 and style, Message font 1 title / 2 content, Message color 1 title / 2 content, Message size, Message align, Message height, Message image 1 header / 2 footer with their sizes and colors, and Card look (the cards and Controls button while the template shows). Photos, card positions, the clock, weather, calendar and Message fade are not part of a template.

**Using a template**
- **Message template** (Controls, next to Background) on the Default or a screensaver: **None** (its own look, as before) or a template. It follows the Default like any other setting.
- **Per calendar event**: put a line `template: Wedding` in the event's description (any case). The line is hidden, and that message shows with the Wedding template. A name that doesn't match a template is ignored (the screensaver's own look). With several messages taking turns, the look changes with each one. This works with Background Message board.
- The quick message uses the screensaver's Message template.

**Making templates: Configure (admins)**
Settings > Devices & services > HA Local Screensaver > **Configure > Message templates**: **Add a template**, **Change a template**, **Remove templates**. Pick the name and the look (HA's color pickers), then the next step gives a **test link**: open it on a computer or device on your home network to see the template with a sample message. Go back and change it, or save it. Removing a template puts screensavers that used it back on their own look.

**Making templates: the Message Templates device (managers, on a dashboard)**
A non-admin manager can't open Configure, so the **Message Templates** device has the same look settings as entities to put on a dashboard:
- **Template**: a template to change, or **New**. Its look loads into the entities below.
- **Template name**, and the look: Background color 1 / 2, Background style, Message color 1 title / 2 content, Message font 1 title / 2 content, Message size, Message align, Message image 1 header / 2 footer with their size and color.
- **Template preview link** (sensor; also in its `url` attribute): open it in a browser on the home network (the manager's computer) to see the template being edited with a sample message. It follows the changes live. The link changes when Home Assistant restarts.
- **Template preview on**: pick a screensaver and its devices show the template being edited for 2 minutes, then go back by themselves.
- **New template name** + **New template start** (Start fresh or Copy of the template being edited) + **Create template**: makes the template and opens it. **Template status** shows Saved / Unsaved changes / Not saved yet, what's unsaved, and whether the typed name can be used.
- **Template discard changes** goes back to the template's saved look. **Background colors swap** trades Color 1 and Color 2.
- On the Template preview link page, **Upload header** / **Upload footer** save a picture into Screensaver Images and pick it in the template being edited.
- **Template save** keeps the changes (a new template when Template is New). **Template save as new** makes a copy under a new Template name. Nothing changes on any screen until a save.
- **Rename template** (0.8.4): renames the template being edited to the name in **New template name**, right away (not with Save). Screensavers that use it keep it. Calendar events pick templates by name, so **Template status** `note` says which `template:` lines to update.
- **Find header image** / **Find footer image**: see Find boxes, below. To see a picture full size, open the **Catalog** and tap it.
- Templates are removed on **Management › Message Templates** (Manager and admins) or in Configure, not here.

## Starter headers and footers

The integration comes with **580 images** (original art; one-color, plus the `(color)` versions) that are copied into `/media/Screensaver Images` at setup. A file that's already there is never overwritten, and one you delete isn't copied again. Each file name starts with its category, so the Message image 1 header / 2 footer pick lists group themselves:

| Category | Images |
|---|---|
| Border (15) | Flourish, Laurel, Art deco sunburst, Stars, Line and diamond, Dots, Art deco band, Vine, Wave, Scallop, Ribbon banner, Star line, Leaf garland, String lights, Hearts. Work as headers or footers with anything |
| Holiday (26) | New Year, St Patrick, Easter, Mother's Day, Father's Day, 4th of July, Halloween, Thanksgiving, Christmas, Winter, Hanukkah, Lunar New Year, Eid, Diwali, Cross, Star of David |
| Event (18) | Wedding, Anniversary, Bridal bouquet, Birthday, Party, Graduation, Baby shower, Trophy, Award, Microphone, Lightbulb, Music notes, Dinner, Pennants, Memorial, Tiara |
| Sports (21) | Football, Basketball, Soccer (2 each), Baseball, Volleyball, Hockey, Golf, Tennis, Pickleball, Bowling, Swimming, Running, Cycling, Skiing, Cheer, Medal, Balls |
| Animal (12), Western (7), Geek (9), Fantasy (8), Hero (5), Outdoors (5), School (5), Farm (7), Music (9), Season (5) | Horses, dogs, cats, cowboy, gamepad, castle, generic superhero, mountains, school bus, barn, guitars, seasons and more |

**0.8.4 added 426** (each set has a header and a footer, one-color and `(color)`): **Spring / Summer / Fall / Winter**; **Wildlife** (elk, deer, moose, bear, buffalo, mountain lion, bighorn sheep, wolf, fox, eagle and bald eagle poses, turkey, duck, pheasant, trout: full bodies and heads); **Ocean** (shark, hammerhead, sea turtle, humpback whale, dolphin, seahorse, jellyfish, manta ray, octopus, squid, lobster, starfish); **Outdoors** (camping, hunting, fishing, off-road, hiking, trail riding, red rock, cabin); **Vacation** (beach palms, island, resort, travel); more **Holiday** (Valentine's Day, Patriotic, Pioneer Day, Labor Day, Cinco de Mayo, Earth Day, Kwanzaa, Mardi Gras); **Food**; **Home** (welcome home, family, cleaning day, garbage day); **Weather** and **Notice** (rain, storm, wind, power outage, heat and cold warnings); **Venue** (welcome, Wi-Fi, meeting, now open, safety notice); **Kids** (dinosaurs, toys, space, summer camp); and plain silhouettes of the animals. Type part of a name in **Find header image** to get to them quickly.

Every category except Border has a slim **"<Category> - Footer"** that goes with its headers. The pick lists show the names without `.svg`. Two are in full color: **Holiday - 4th of July bunting (color)** and **Border - Stars (color)** (turn the image's color off to see their own colors).

## Starter templates

29 ready-made templates are added once at setup, named by category so the Message template pick list groups itself. Change them like any other template; one you've changed is never overwritten, and one you remove isn't added again.

| Category | Templates |
|---|---|
| Event | Anniversary, Awards Night, Baby Shower, Birthday, Game Night (sports), Game Night (video games), Graduation, Kids' Party, Live Music, Memorial, Sports Banquet, Wedding, Western Night |
| Holiday | 4th of July, 4th of July (color), 4th of July (light), Christmas Trees, Diwali, Fall Harvest, Halloween, Hanukkah, Lunar New Year, New Year, Spring |
| Venue | Closed, Logo, Meeting (dark), Meeting (light), Welcome |

**Venue - Logo** and **Venue - Welcome** use **Screensaver logo** as the header, so each screensaver shows its own logo (set its Logo source; the logo itself doesn't need a place on Card layout).

## Template export and import

Build a template for a client and send it to them as a file or a code.

- **Managers (dashboard, no admin):** open the **Template preview link** (Message Templates device) on a computer on the home network.
  - **Export** (under Files) saves the template being edited as a file (`Name.template.json`) to email.
  - **Import** loads a template file into the editor as a new, unsaved template. Press **Save** (Template save) to keep it. A file with several templates asks which one to load.
- **Admins:** Settings > Devices & services > HA Local Screensaver > **Configure > Message templates**:
  - **Export a template** and **Export all templates** give a copy-and-paste code (starts with `HALS1:`) and a link to download the file (works for an hour, home network).
  - **Import templates**: paste a code or a file's text, then pick which templates to add.
- Custom header and footer images (a client's logo, for example) go inside the file and land in `/media/Screensaver Images`; the starter images are on every install, so they're referenced by name. An image that's already there is never replaced.
- An import never replaces or removes a saved template: a name that's taken gets " (2)".

[![Template preview page with Files, Upload and Catalog](docs/screens/preview_page.jpg)](docs/screens/preview_page.jpg)

## Find boxes (0.8.4)

- **Find header image**, **Find footer image** (Screensaver Editor and Message Templates) and **Find logo** (Screensaver Editor): type part of a name (*elk*, *winter*) and that one pick list only shows the pictures whose names have it. None and the picture picked now always stay. The box's `matches` / `total` attributes give the count. Each box narrows only its own list, and clears itself after 10 minutes (everyone on the dashboard shares it). Find logo is shown on the dashboard only when there are more than 10 logos.
- 0.8.4's Header / Footer / Logo preview pictures were removed in 0.8.5 (they slowed every pick down): the **Catalog** shows each picture, full size.

## Each screensaver's own header and footer pickers (0.8.5)

Each screensaver's (and the Default's) own **Message image 1 header** and **Message image 2 footer** pickers are **off** to start with: they carried the whole picture list (580 names) to every dashboard and phone app for nothing, since the dashboard sets them through the Screensaver Editor. Upgrading turns them off once. The header and footer still show; set them in the Screensaver Editor (or Message Templates). To use one in an automation, turn it back on in **Settings › Entities** (it stays on).

## Screensaver Studio (0.9.0, beta)

An admin-only page in Home Assistant's sidebar (**Screensaver Studio**, `/screensaver-studio`) that edits a screensaver on the screensaver itself. Pick a screensaver at the top. The real screensaver is drawn in a frame sized like its devices (each screensaver page reports its screen size when it checks in), or Tablet / TV / Portrait / Phone / **Custom**.

- **Click** anything on the screen (clock, cards, message, corners, the background), or use the settings buttons on the left (Screen, Message, Clock, Weather, Calendar, Logo, Room Controls, Alarm, Cards). **Screen** is the general settings: Background (Photos / Message board / Color) and only the settings for that pick. **Message** has What it says, As a card over photos, and How it looks (template first).
- Badges: tap **changed** to undo a change; **↺ Default** follows the Default again; **Reset all to Default** for the whole screensaver (on Save).
- **Card layout** (left): drag cards between Card 1–5 and the bottom corners, or to *Not on the screen*. In the frame: drag a card onto another to swap them, corner items onto each other or onto an empty bottom corner, the clock onto a card (or back onto the photo), or a card onto the other half to move the cards to that side.
- The **Color** background has its own Color 1 / 2 / style (0.9.1), which templates never change.
- **Message › How it looks** with a message template shows only the **Template** until **Modify the look…** (0.9.2), which asks:
  - **Just for this screensaver**: it gets its own copy of the look, and keeps the template's name with a *modified* tag. **Back to the template** undoes it.
  - **Change the template**: changes go to the template, and every screensaver that uses it (on Save).
  - **Save this look as a new template…**
- **Choose…** (0.9.2) for Template, Header, Footer and Logo opens a small catalog: search (starts empty, so everything shows), categories, 🔍 for full size (Fit / 1:1, ‹ ›), tap to select, **Use** (or double-tap).
- Picking a picture in its own colors (*… (color)*, a PNG/JPG, the screensaver's logo) turns its color off; picking a one-color picture turns it back on.
- **Footer matches header** picks the header's partner (*Venue - Welcome header* → *Venue - Welcome footer*) when there is one; **Footer color same as header** uses the header's color. Both are on the dashboard next to Footer color too.
- **Catalog** tab (0.9.2): the Catalog for the open screensaver (*Using for* at the top, **Change** to pick another). Its Use buttons go into your Studio draft, with the template question when the look comes from a template.
- A field saves when you leave it (Tab): your place, the open parts and the scroll stay put.
- **Fonts** (0.9.3): Title font and Content font show the font itself; Choose… shows every font drawn with your message's title.
- **Card layout:** dropping something from *Not on the screen* or a corner onto a card slot moves that card and the ones below down one (0.9.3); with all five full, the last one goes off the screen. Card onto card swaps.
- Template badges ("from Event - Wedding") open Message › How it looks.
- **Devices and Users tabs** (0.9.10): the paired tablets with search, grouping, a preview, Identify, Refresh now, pairing and Fully Kiosk controls; and per-user Studio access (only what each user is given; admins everything).
- **Permissions, logins and the Schedules tab** (0.9.11): View / Save / New / Delete for each area (plus Setup for Devices), Copy from another user, + New user (a regular Home Assistant login made from the Studio), and a Schedules tab with days per step, a day-by-day timeline, − / + brightness and Add devices….
- **Picker, import / export and Catalog permissions** (0.9.12): one searchable picker for screensavers, templates and schedules; make, rename, delete, export and import screensavers and templates in the Studio; Catalog rename, upload (or a .zip), export to .zip and Trash, each behind its permission.
- **Management tab** (0.9.13): General, Calendars (pool, online calendars, rooms from calendars), Photos (size, library, new folder), Alarm (panel and icons), Access & Pairing, and Weather, each with its own permissions.
- **Users, Logins & Kiosk Mode, Dashboard, Backup, Activity, About in Management** (0.9.14); Configure opens to the Studio, with the old menus under Classic settings.
- **Sample messages in the Studio** (0.9.15): a Samples switch and ▶ Play in the Message view to test message rotation, in the preview or on a screen.
- **Browse screensavers** (0.9.16): every screensaver as a picture, to find and open one; Random shows every photo before repeating.
- **Photo upkeep** (0.9.17, 0.9.19): one copy size, upload masters (4K / 8K / Full size), own folders, folder upload, storage line.
- **Message view** (0.9.8): a Screen / Message switch above the preview; the message board full size, edited like a template (click its parts), with What it says, Shows as and the template it comes from.
- **Default message templates** (0.9.8): the templates that ship with the integration can be changed unless Configure › Message templates › Edit default message templates is off; Reset to original puts back the shipped look.
- **Phones and tablets** (0.9.6): under ~600 px wide the preview is on top and settings slide up from the bottom; 600–1100 px shows two columns; Save is in a bar at the bottom. On a touchscreen, Card layout is tap a card, then tap where it goes.
- **Templates tab** (0.9.5): a template drawn on a Message board; click a part (header, title, content, footer, background, a sample card) or a settings button on the left. Try it with your own message, Sample cards on/off. Browse, + New (copy or the Default's look), Show on a screen, Save, Save as new…, ⋯ Rename / Delete. Starter templates are protected (Save as new… only). Delete keeps the look on the screensavers that used it.
- **Save** / **Discard** / **Show on a screen** (its devices show your draft for 2 minutes). The message text shows right away, as on the dashboard.
- Each person's changes are their own until Save, so several people can edit different screensavers at once. A screensaver someone else has open is read-only, with **Take over** (a lock lets go after 3 minutes without the page open).
- It saves the same settings as the dashboard, which keeps working as before. Templates, Devices and Schedules tabs come later.

## Screensaver Editor (dashboard)

The Screensaver Editor's and Message Templates' entity IDs are the same on every install (`select.ha_screensaver_editor_…`, `select.ha_screensaver_templates_…`), whatever the install name, so one dashboard works everywhere. Renaming them by hand doesn't stick: they go back at the next start.

One device for a dashboard that edits **any** screensaver, so a dashboard doesn't need a set of cards per screensaver. New screensavers show up in its list by themselves.

- **Screensaver**: pick Default or a screensaver. Its settings load into the editor's entities (the same settings a screensaver has).
- Change what you like. **Nothing changes on the devices until Save**, except the message (Message text 1 title, Message text 2 content, Message ends), which shows right away.
- **Save** sends the changes to the screensaver. Only the settings you changed become its own; everything you didn't touch keeps following the Default. Saving the Default changes every screen that follows it.
- **Discard changes** goes back to what's saved. **Reset to default** makes the screensaver follow the Default for everything (its message stays; not on the Default).
- **Status**: Saved or Unsaved changes. Attributes: `screensaver`, `unsaved` (what isn't saved), `own` (settings the screensaver has as its own), `follows_default` (how many follow the Default), `note` (e.g. unsaved changes thrown away when you picked another screensaver).
- **Preview on**: a screensaver whose devices show the unsaved changes for 2 minutes, then go back by themselves.
- **Rename screensaver** (0.8.4): renames the screensaver being edited to the name in **New screensaver name** (not the Default; save or discard unsaved changes first). Its devices keep it. Removing is on **Management › Screensavers**.
- **Preview link**: open it on a computer on the home network. It shows the screensaver with your unsaved changes (photos, calendar, weather and all) and follows the editor live. At the bottom center: **Files: Export / Import** and **📚 Catalog** (upload and pick pictures; see Preview & Files, below).
- **Photo next** and **Page reload** act on the picked screensaver's devices right away (on the Default: every device).
- **New screensaver name** + **Add screensaver** (follows the Default) or **Save as new screensaver** (a copy of what's in the editor, unsaved changes included). The integration reloads for a few seconds and the editor opens the new one. Removing a screensaver stays in Configure.
- **Pairing** (Pairing mode, with **Pair from the dashboard** on in Configure > Access): **Pairing waiting** shows how many devices show a code (and their addresses, never the codes). Type the code from the device in **Pairing code**, a **Pairing device name** and its **Pairing screensaver**, then **Pair device**. Five wrong codes pause it for 5 minutes. **Pairing clear requests** clears old codes. Unpairing stays admin-only.
- **New screensaver start** + **Create screensaver**: Start fresh or Copy of the screensaver being edited, in one button. The Status sensor's `new_name` / `new_name_error` show whether the typed name can be used, and `created` names the one just made.
- **Upload photos** in the Catalog: pick photos on the computer; each is turned upright, shrunk to the Photo size (Configure → Photo size) and saved as a JPEG in the edited screensaver's photo folder (the full-size file isn't kept), then the folder is rescanned. JPG, PNG and WebP, up to 40 MB each.
- **Sample 1–3 title / content / template**: sample messages the previews rotate through instead of the real ones, each with its own template (like a calendar event's). Never shown on the screens. On the dashboard they're on the **Message** page, with **Clear sample messages** (0.6.8) to empty all three.
- **Background colors swap**: Color 1 and Color 2 trade places (a draft change; waits for Save).
- Uploading a logo, header or footer is in the **📚 Catalog**: the picture goes into Screensaver Logos or Screensaver Images (a taken name gets " (2)"); then **Use** it.

[![Screensaver Editor preview page](docs/screens/editor_preview.jpg)](docs/screens/editor_preview.jpg)

## Preview & Files, and the Catalog

The preview link (Screensaver Editor's **Preview link**, Message Templates' **Template preview link**) opens the **Preview & Files** page: the screensaver or template with your unsaved changes, live. Its buttons, at the bottom:
- **Files: Export / Import**: a settings or template file to email, or one someone sent you.
- **📚 Catalog**: every picture on one scrolling page, to upload and pick (it can't delete anything: that's the Manage catalog, below).
  - **Headers & footers**: by category (your uploads first, under Yours), with a search box, drawn on your background in your header color (**Show own colors** for the image as-is). **Use as header** / **Use as footer**; **Upload a picture**.
  - **Logos** (screensavers): **Use as logo**; **Upload a logo**.
  - **Photos** (screensavers): the photo folder's photos as thumbnails (any library folder). **Upload photos** (shrunk to the Photo size).
  - **Full-size view** (0.8.5): tap any picture, logo or photo. **Fit** (fills the screen; the starter pictures are drawn sharp at any size) or **1:1** (one picture pixel per screen pixel). Background: the screensaver's, Dark, Light or See-through (a checkerboard). Headers and footers in the header color or **Own colors**. Its size in pixels, file size and type. **Use as header** / **Use as footer** / **Use as logo** right there; ‹ › or the arrow keys (or a swipe) for the next one; Esc or ✕ to close. Photos show the copy the screens use.
  - Pictures load as you scroll, so the page opens fast even with all 580 starter images.
- Add `&catalog=headers`, `logos` or `photos` to a preview link to open the Catalog on that section. Home network only, and only with the link's token.
- **Manage catalog** (Management › Files › **Open manage catalog**, Manager and admins): a one-use link, valid 5 minutes and used up when opened. Tick pictures or photos (or **Select all**) and **Move to Trash**. Built-in headers and footers and pictures in use can't be deleted; photos in a folder a screensaver rotates through need **Allow deleting photos from folders a screensaver uses** ticked. The **Trash** tab restores or deletes for good; Trash empties itself after Trash keep days (30).

[![Catalog page](docs/screens/catalog.jpg)](docs/screens/catalog.jpg)

## Screensaver export and import

Build a screensaver's look once and use it at the next client.

- **In the file:** the look and layout: background, timing, Message board look, card positions and styles, clock, weather, calendar style, logo and the Room Controls button. Its **logo**, its **Message template** and any custom header or footer images go inside.
- **Left out** (they only mean something on one install): photo folder, calendars, message calendar and the message itself. On import those stay as they are.
- **Managers (dashboard):** on the Screensaver Editor's **Preview link** page, **Export** saves `Name.screensaver.json`; **Import** loads a file into the editor, unsaved, so you can check it in the preview and then press **Save**.
- **Admins:** Configure > **Export a screensaver** (a `HALS1:` code and a download link) and **Import a screensaver** (paste a code or file text, pick the screensaver; saved right away).
- **On import:**
  - A logo or image with the same name already there is kept (not replaced). A template with the same name already there is used as it is.
  - **Weather**: the same entity if it exists; otherwise this install's only weather entity; otherwise the current one is kept and the import says to pick one under Weather source.
  - Anything that's missing or not valid in the file is skipped (the screensaver keeps its own).

## Gallery: starter templates

The 29 starter templates, each shown with the clock, the Now and Next calendar and Room Controls. Tap a picture for the full size.

### Event

| | | |
|---|---|---|
| [![Event - Anniversary](docs/templates/event-anniversary_thumb.jpg)](docs/templates/event-anniversary.jpg)<br>Event - Anniversary | [![Event - Awards Night](docs/templates/event-awards-night_thumb.jpg)](docs/templates/event-awards-night.jpg)<br>Event - Awards Night | [![Event - Baby Shower](docs/templates/event-baby-shower_thumb.jpg)](docs/templates/event-baby-shower.jpg)<br>Event - Baby Shower |
| [![Event - Birthday](docs/templates/event-birthday_thumb.jpg)](docs/templates/event-birthday.jpg)<br>Event - Birthday | [![Event - Game Night (sports)](docs/templates/event-game-night-sports_thumb.jpg)](docs/templates/event-game-night-sports.jpg)<br>Event - Game Night (sports) | [![Event - Game Night (video games)](docs/templates/event-game-night-video-games_thumb.jpg)](docs/templates/event-game-night-video-games.jpg)<br>Event - Game Night (video games) |
| [![Event - Graduation](docs/templates/event-graduation_thumb.jpg)](docs/templates/event-graduation.jpg)<br>Event - Graduation | [![Event - Kids' Party](docs/templates/event-kids-party_thumb.jpg)](docs/templates/event-kids-party.jpg)<br>Event - Kids' Party | [![Event - Live Music](docs/templates/event-live-music_thumb.jpg)](docs/templates/event-live-music.jpg)<br>Event - Live Music |
| [![Event - Memorial](docs/templates/event-memorial_thumb.jpg)](docs/templates/event-memorial.jpg)<br>Event - Memorial | [![Event - Sports Banquet](docs/templates/event-sports-banquet_thumb.jpg)](docs/templates/event-sports-banquet.jpg)<br>Event - Sports Banquet | [![Event - Wedding](docs/templates/event-wedding_thumb.jpg)](docs/templates/event-wedding.jpg)<br>Event - Wedding |
| [![Event - Western Night](docs/templates/event-western-night_thumb.jpg)](docs/templates/event-western-night.jpg)<br>Event - Western Night |  |  |

### Holiday

| | | |
|---|---|---|
| [![Holiday - 4th of July](docs/templates/holiday-4th-of-july_thumb.jpg)](docs/templates/holiday-4th-of-july.jpg)<br>Holiday - 4th of July | [![Holiday - 4th of July (color)](docs/templates/holiday-4th-of-july-color_thumb.jpg)](docs/templates/holiday-4th-of-july-color.jpg)<br>Holiday - 4th of July (color) | [![Holiday - 4th of July (light)](docs/templates/holiday-4th-of-july-light_thumb.jpg)](docs/templates/holiday-4th-of-july-light.jpg)<br>Holiday - 4th of July (light) |
| [![Holiday - Christmas Trees](docs/templates/holiday-christmas-trees_thumb.jpg)](docs/templates/holiday-christmas-trees.jpg)<br>Holiday - Christmas Trees | [![Holiday - Diwali](docs/templates/holiday-diwali_thumb.jpg)](docs/templates/holiday-diwali.jpg)<br>Holiday - Diwali | [![Holiday - Fall Harvest](docs/templates/holiday-fall-harvest_thumb.jpg)](docs/templates/holiday-fall-harvest.jpg)<br>Holiday - Fall Harvest |
| [![Holiday - Halloween](docs/templates/holiday-halloween_thumb.jpg)](docs/templates/holiday-halloween.jpg)<br>Holiday - Halloween | [![Holiday - Hanukkah](docs/templates/holiday-hanukkah_thumb.jpg)](docs/templates/holiday-hanukkah.jpg)<br>Holiday - Hanukkah | [![Holiday - Lunar New Year](docs/templates/holiday-lunar-new-year_thumb.jpg)](docs/templates/holiday-lunar-new-year.jpg)<br>Holiday - Lunar New Year |
| [![Holiday - New Year](docs/templates/holiday-new-year_thumb.jpg)](docs/templates/holiday-new-year.jpg)<br>Holiday - New Year | [![Holiday - Spring](docs/templates/holiday-spring_thumb.jpg)](docs/templates/holiday-spring.jpg)<br>Holiday - Spring |  |

### Venue

| | | |
|---|---|---|
| [![Venue - Closed](docs/templates/venue-closed_thumb.jpg)](docs/templates/venue-closed.jpg)<br>Venue - Closed | [![Venue - Logo](docs/templates/venue-logo_thumb.jpg)](docs/templates/venue-logo.jpg)<br>Venue - Logo | [![Venue - Meeting (dark)](docs/templates/venue-meeting-dark_thumb.jpg)](docs/templates/venue-meeting-dark.jpg)<br>Venue - Meeting (dark) |
| [![Venue - Meeting (light)](docs/templates/venue-meeting-light_thumb.jpg)](docs/templates/venue-meeting-light.jpg)<br>Venue - Meeting (light) | [![Venue - Welcome](docs/templates/venue-welcome_thumb.jpg)](docs/templates/venue-welcome.jpg)<br>Venue - Welcome |  |

## Gallery: headers and footers

Every starter image on a dark and a light background, by category. Tap a sheet for the full size, or open the [images folder](custom_components/ha_local_screensaver/images) to see each SVG on its own.

| | | |
|---|---|---|
| [![Animal](docs/images/animal_thumb.jpg)](docs/images/animal.jpg)<br>**Animal** | [![Border](docs/images/border_thumb.jpg)](docs/images/border.jpg)<br>**Border** | [![Event](docs/images/event_thumb.jpg)](docs/images/event.jpg)<br>**Event** |
| [![Fantasy](docs/images/fantasy_thumb.jpg)](docs/images/fantasy.jpg)<br>**Fantasy** | [![Farm](docs/images/farm_thumb.jpg)](docs/images/farm.jpg)<br>**Farm** | [![Geek](docs/images/geek_thumb.jpg)](docs/images/geek.jpg)<br>**Geek** |
| [![Hero](docs/images/hero_thumb.jpg)](docs/images/hero.jpg)<br>**Hero** | [![Holiday](docs/images/holiday_thumb.jpg)](docs/images/holiday.jpg)<br>**Holiday** | [![Music](docs/images/music_thumb.jpg)](docs/images/music.jpg)<br>**Music** |
| [![Outdoors](docs/images/outdoors_thumb.jpg)](docs/images/outdoors.jpg)<br>**Outdoors** | [![School](docs/images/school_thumb.jpg)](docs/images/school.jpg)<br>**School** | [![Season](docs/images/season_thumb.jpg)](docs/images/season.jpg)<br>**Season** |
| [![Sports](docs/images/sports_thumb.jpg)](docs/images/sports.jpg)<br>**Sports** | [![Western](docs/images/western_thumb.jpg)](docs/images/western.jpg)<br>**Western** |  |

## Logo

- Put logos in **`/media/Screensaver Logos`** (made at setup; over the Samba share it's `\\homeassistant.local\media\Screensaver Logos`, also in the Default's Photo share sensor as `logos_share`). A PNG with a see-through background or an SVG works best.
- **Logo source** lists the images in that folder. A new file shows after the next photo rescan (press **Photo rescan**, or wait for the nightly one). Each screensaver uses the Default's logo until it picks its own.
- HA keeps a cached copy, so a NAS outage never blanks it. If the picked file is removed, the logo hides and Logo source still shows its name.
- **Logo size** sets its height (3–20 % of the screen); it's never stretched.
- **Logo style**: None, **Shadow**, **Darker shadow** or **Glow** (the same looks as the clock, on the logo itself, no card), Dark card, or Light card (dark logos read better on a light card).
- Any size works: big bitmaps (print artwork included) are shrunk into the cache to fit 2400 × 800 px, keeping transparency; CMYK and other color modes are converted. If a file still can't be used, Logo source's `error` attribute says why. A logo with a solid white background shows as a white box: use a PNG with a see-through background.
- **Where it shows**: pick **Logo** for a Card or a Bottom left / right spot on **Card layout**.

## Photo sync

For venues where several devices show the same screensaver: turn on **Photo sync** and every device on it shows the same photo, changing at the same moment. HA keeps one schedule per screensaver; each device uses HA's clock, loads the next photo early and switches on time, so device clocks that are a little off don't matter. A device that opens mid-show joins on the current photo.

- Random gives one shared shuffle; both Sequential choices go A to Z together.
- **Photo next** on the screensaver (or the Default) moves every device showing it. A device's own Photo next is unavailable while sync is on.
- Two screensavers stay independent, even with the same folder.

## Check-in alerts and diagnostics

- A device that hasn't checked in for longer than its **Check-in alert after** (default 30 minutes) shows in **Settings → Repairs**, while its **Check-in alerts** switch is on. Turn alerts off for a device that's often unplugged; the minutes are kept. In Open mode it's set per screensaver. Set it on **Management › Devices** (Open mode: **Screensavers**), where **New Devices** sets what a newly paired device starts with (0.8.0; a device set to 0 before 0.8.0 has alerts off, 30 minutes kept).
- **Download diagnostics** (the integration's ⋮ menu) gives settings, screensavers, devices and their addresses, photo cache status and repairs, with no pairing secrets, for remote troubleshooting.

## Client setup (quick start)

1. **Install** through HACS (custom repository), restart Home Assistant, then Settings › Devices & services › Add integration › **HA Local Screensaver**. Give it an install name (the client's name) if you like.
2. **Photos:** put photos in `/media/Screensaver` (or point **Photo library** at another folder in /media, a NAS share included), or upload them in the preview page's **📚 Catalog** › Photos.
3. **Calendars and weather:** Management › Calendars › **Add a calendar** for each one the screens may use; each screensaver then picks its own (Screensavers › Calendar). Weather is picked on each screensaver.
4. **Screensavers:** Management › Screensavers & Devices › **New screensaver** for each room or screen group, then style it on the **Screensavers** tab (Save when done).
5. **Devices:** in Fully Kiosk, set the screensaver URL to the **Screensaver Link** on the Management tab. **Open** mode: the link shows the Default; each screensaver has its own link there too (`?screensaver=<name>`). **Pairing** mode: each device shows a code; turn on **Device access and pairing**, then pair it on Management › Access & Pairing and pick what it shows.
6. **Lock it down for the client:** on the **Dashboard Management** device turn off what they shouldn't touch, usually **Remove screensaver**, **Remove device** and **Device access and pairing** (pair the devices yourself first). These hide parts of the dashboard; they don't lock the entities.
7. **Removing the integration** (Settings › Devices & services › delete) removes its settings, pairings, photo cache and repairs. The photos, Screensaver Logos and Screensaver Images in /media are your files and stay.

## Screensaver dashboard and Management

The integration puts a **Screensaver** dashboard in the sidebar (at `/screensaver-dashboard`) with three tabs: **Message Templates**, **Screensavers** and **Management**. It's read-only and comes with the integration, so every update brings the newest version, and it works on every install because the IDs it uses never carry the install name.

![Management tab](docs/screens/management.png)

**Management** handles what used to be only in Configure:

- **Calendars:** add or remove the calendars the screensavers can use, and add **online calendars** from a link (Google's Secret address in iCal format, Outlook, a school or church .ics). They're set up as Home Assistant Remote Calendars and read every 15 minutes.
- **Alarm:** the alarm panel, and the icon for each alarm mode.
- **Photos:** photo library, photo size (with a confirmation), Rescan now, Rebuild cache, nightly rescan and its time.
- **Access & Pairing:** Open or Pairing (with a confirmation), waiting devices by address (and code, with Show pairing codes on), deny or clear them, pair a device with its code and its Assigned Screensaver, and the list of paired devices.
- **Screensavers:** reload or skip to the next photo on all screens, one screensaver's screens or one device; add, rename and remove screensavers (Remove only works while **Remove confirm** is on; it turns off by itself after a minute). In Open mode, check-in alerts per screensaver.
- **Devices** (0.8.0): every paired device with its address, Assigned Screensaver, last check-in, check-in status and schedule. Pick one to change its Assigned Screensaver, Check-in alerts and Alert after, or reload it; **New Devices** sets what a new device starts with; **Remove device**.
- **Device Schedules** (0.8.0): screen brightness through the day for Fully Kiosk devices (see below).
- **Files:** **Open manage catalog** makes a one-use link (open it within 5 minutes) to the Manage catalog, where pictures and photos can be selected and moved to **Trash**: built-in headers and footers and anything in use are protected, and photos in a screensaver's rotation need a tick first. Trash keeps them for 30 days (Trash keep days), then deletes them; **Empty trash** needs its confirm switch.
- **Dashboard** (admins only since 0.8.1): whether the sidebar dashboard loaded, the logins, **Rebuild dashboard** and **Get YAML**.

![Screensavers & Devices page](docs/screens/management_screensavers.png)

![Access & Pairing page](docs/screens/management_access.png)

The **Dashboard Management** device (Settings › Devices) decides what shows: **Sidebar dashboard**, a switch for each Management page (**Calendars**, **Alarm**, **Photos**, **Screensavers**, **Devices**, **Device Schedules**), **Device access and pairing** (shows Access & Pairing and allows pairing from the dashboard: the same setting as Configure › Access › Allow dashboard pairing, off to start with), **Remove screensaver**, **Remove device** and **Online calendars** (on to start with: adding calendars from a link), **Show pairing codes** (on to start with: waiting devices are listed with their address and code, and picking one fills in its code, so you can pair by address from off site). Turn one off to hide it from a client. The switches only hide parts of the dashboard: they don't lock the entities. The **Dashboard** page has no switch: it's always for admins only (0.8.1).

**One person edits at a time** (0.8.1). The pick lists and boxes on these pages are shared by everyone, so two people editing the same page at once change each other's picks. When someone else changed something on a page in the last 5 minutes, the page says so at the top: "⚠️ **Kaleb is editing here** (changed *Schedule* 2 min ago)". Two people signed in with the same login (for example the Screensaver User on two PCs) can't be told apart, so they get a gentler hint instead. It's a warning, not a lock. The status line on Management pages also says who made each change.

![Dashboard Management device](docs/screens/dashboard_management_device.png)

Most changes apply without restarting the integration. Access mode, adding or removing a screensaver, and pairing or unpairing a device restart it for a few seconds. Renaming a screensaver renames its entity IDs too.

**If the sidebar dashboard ever can't load** (for example after a Home Assistant change), the screensavers keep working, a Repair says so, and the Dashboard sensor shows Failed. Open **Get YAML** (`/api/ha_local_screensaver/dashboard.yaml`, home network only), and paste it into a new dashboard's Raw configuration editor until an update fixes it. The same file is how to make your own editable copy.

## Device Schedules

Screen brightness through the day, for devices running **Fully Kiosk Browser**: on **Management › Device Schedules** (0.8.0).

- **Schedules need Fully Kiosk Browser.** A device can only be on a schedule if it runs Fully Kiosk and is set up in Home Assistant's **Fully Kiosk Browser** integration. The devices come from that integration, so it works in Open and Pairing mode (in Pairing mode the table shows each paired device's own name). Other devices, like a PC in a browser, show *Not schedulable*.
- **As many schedules as needed**, each with **1–24 steps**. A step's time is **Sunrise** or **Sunset** (with minutes before or after, e.g. Sunset −30 min) or a clock time, and it sets two Fully settings: **Screensaver brightness** (while the screensaver shows) and **Full brightness** (Fully's Screen brightness), 0–255. One step = the same levels all day.
- New installs start with **Standard**: Sunrise 20 / 150, Sunset 12 / 100, 10 PM 1 / 50.
- Each device is on one schedule, or **None** (hands off: Fully keeps its own levels). Devices seen for the first time go on the **Schedule for new devices** (Standard to start with). **Assign** puts a device (or every device assigned a screensaver) on a schedule; **Move all** moves every device from one schedule to another.
- When a step starts, its levels are sent to that schedule's devices. Devices showing the screensaver restart it, so the new dim level shows at once; devices in use aren't interrupted. Levels are sent again after a restart.
- **Keep levels in step** (0.8.1, on to start with): levels are only sent again when a device's don't match the step, for example after it was off or unreachable, or someone changed them in Fully. A device that comes back online is checked 30 seconds later, and every device every 5 minutes (it reads what Home Assistant already has, so it costs next to nothing). After any send the device shows ⏳ for 2 minutes while Fully answers; if the levels still don't match they're sent once more, and after that the device shows ⚠️ *didn't stick* until the next step or **Send levels now**. Off: levels are sent only when a step starts and with Send levels now.
- **Edit Schedule** (0.8.1): one **Schedule** pick list at the top; **Create** and **Rename** both use the one **Schedule name** box, and **Remove** removes the schedule picked at the top (Standard can't be removed). The step table is titled with the schedule's name.
- The **Devices** page has the picked device's **Schedule** too (0.8.1): the same setting as on Device Schedules.
- **Full Brightness Mode** (per schedule, **admins only** since 0.8.3): **Tablet** (the default, and every schedule since the 0.8.3 upgrade) only sends the screensaver level and leaves screen brightness to the tablet: its own setting or Android's **Adaptive brightness**. The integration never writes Fully's *Screen Brightness* then, and clears it if it was set. **Set by schedule** also sends screen brightness at each step. ⚠️ On Samsung tablets, setting screen brightness turns **Adaptive brightness off**, and going back to Tablet **doesn't turn it back on**: turn it on again on each tablet (Settings › Display). That's why only admins can choose Set by schedule (and change step Full brightness); the status line lists the tablets to fix when a schedule goes back to Tablet.
- When a step changes the screensaver level while the screensaver is showing, it's turned **off once** and Fully starts it again at the new level after its own screensaver timer (0.8.2; no second command to race Fully's delay).

### Device Upkeep (0.8.2)

On the **Devices** page. A **refresh** is Fully's **Load start URL** plus a reload of the screensaver page, which keeps pages up to date and connected.

- **Timed:** after each **Refresh every** hours (1–12, 2 to start with) of screensaver time. A touch stops the screensaver and restarts the count, so a refresh never happens while someone is using a device. Per device (**Page refresh**, **Refresh every**); **New Devices** has the defaults.
- **Refresh after HA restart** (on): every device, 1 minute after Home Assistant starts (not after just reloading the integration). Devices that come online in the next 10 minutes get it when they do.
- **Include non-Fully devices** (off): TVs, PCs and other screens without Fully get their screensaver page reloaded after a restart and on their own Refresh every. Off: only with **Refresh now**.
- **Refresh now** on the picked device (it replaces Reload this device).
- **Uses Fully Kiosk** (per device, on): turn it off for a TV, PC or other screen that will never run Fully. It's then left out of the Fully Kiosk repair and Device Schedules, and its Fully Kiosk controls are hidden.
- **Fully Kiosk** controls for the picked device: Screenshot, Screensaver, Load start URL, Restart app, Screen (status), Battery, Screensaver timer, Motion detection, and **Kiosk Mode** for admins only. Kiosk Mode needs Fully Plus; set a Kiosk PIN in Fully first, or nobody can leave Kiosk Mode on the tablet. The integration never turns it on by itself.
- There's no screen-off: a touch always wakes the screen.
- **Fully checks** (Settings › Repairs): a screen showing the screensaver without a Fully Kiosk device in HA (once the Fully integration is in use), and Fully devices set up in a way that fights the screensaver: the playlist isn't this install's screensaver address, the screensaver timer is 0, Fully's own screen-off timer or sleep schedule is set, or HA can't reach Fully.

## Entity IDs

Since 0.8.0 every entity ID starts with `ha_screensaver_` and a group word, then the name. There's no install name in them, so one dashboard works on every install, and a screensaver named "Management" can't clash:

| Group | Example |
|---|---|
| Screensavers | `select.ha_screensaver_screensaver_lobby_clock_position` |
| Default | `select.ha_screensaver_default_clock_position` |
| Devices | `select.ha_screensaver_device_hall_assigned_screensaver` |
| Screensaver Editor | `button.ha_screensaver_editor_save` |
| Message Templates | `select.ha_screensaver_templates_template` |
| Screensaver Management | `sensor.ha_screensaver_management_devices` |
| Dashboard Management | `switch.ha_screensaver_dashboard_device_schedules` |

Upgrading to 0.8.0 renames the entity IDs once, keeping history and settings. IDs you renamed by hand, and IDs already taken, are left alone. A notification gives the count, and `/config/ha_local_screensaver_renamed.txt` lists every old → new ID: update any automation, script or pasted dashboard that uses an old one. The built-in dashboard is already updated.

## Logins and Kiosk Mode

Since 0.7.0 the integration can make two Home Assistant logins for the people who run the screensavers, without admin rights. **Settings › Devices & services › HA Local Screensaver › Configure › Users**:

- **Screensaver User** (`screensaver_user`) and **Screensaver Manager** (`screensaver_manager`): turn one on and type its password twice (8 or more characters). Turn one off and tick **Delete the logins I turned off** to delete it.
- **Home network only** (on to start with): the logins can't sign in from outside.
- To change a password here, type the new one twice; that login is signed out everywhere.
- Passwords go straight to Home Assistant's own logins. The integration never keeps them.
- Removing the integration deletes both logins (a notification says so). Deleting one in Settings › People raises a Repair.

**Tabs by login.** Once a login exists, the built-in Screensaver dashboard is made for this install: both logins see **Message Templates** and **Screensavers**, and the Manager also sees **Management**. Admins always see everything; other non-admin users see no tabs. A new admin or a renamed login is picked up by itself; **Rebuild dashboard** (Dashboard Management) does it by hand. The **Get YAML** file is the version made for this install.

**Admins see and do everything** (0.7.1). The Dashboard Management switches only limit the Screensaver Manager and other non-admin logins; on the built-in dashboard admins see every part, always get the Management tab and always see the pairing codes. A pasted copy of the dashboard YAML (not Get YAML) doesn't have these admin conditions.

**Change the Screensaver User's password** (Management › Access & Pairing): **Change password** makes a one-use link that must be opened within 5 minutes. The page asks for the new password twice and has **Sign out Screensaver User everywhere** (ticked to start with). It only changes the Screensaver User.

**Sign out:** each tab has a **Sign out** tile for the two logins. It opens a small page in a new tab that signs that browser out, sends the dashboard's tab to Home Assistant's login screen and closes itself (0.7.2). The logins are meant for a PC browser.

**Kiosk Mode** ([NemesisRE/kiosk-mode](https://github.com/NemesisRE/kiosk-mode), from HACS). Three switches on the **Dashboard Management** device:

| Switch | Starts | What it does |
|---|---|---|
| Kiosk Mode integration | Off | Adds the Kiosk Mode settings to the dashboard. If Kiosk Mode isn't installed, a Repair says so and nothing else changes |
| Kiosk Mode enabled | On | Live on/off (no reload): off shows Home Assistant's menus again, e.g. for setting up a device |
| Manager sidebar | Off | On: the Manager keeps Home Assistant's sidebar |

With Kiosk Mode on, the two logins keep their tabs, and the sidebar, menu button, search, Assist, notifications, the ⋮ menu and Edit dashboard are hidden. Admins are never changed. Add `?disable_km` to the address to turn it off for one visit.

## Access: Open or Pairing

Change it under **Configure → Access**.

- **Open** (default): any device on the home network can load a screensaver's address. Good for most homes.
- **Pairing**: a device shows a 6-digit code the first time, and HA shows a notification. Approve it under **Configure → Pair a device**. The device gets a secret cookie (HttpOnly, never in the URL or Fully's settings) and stays paired through reboots and HA restarts.
  - To revoke a device, press **Pairing unpair** on its device device. Its device goes away and the screen shows a new code.
  - Fully's **Clear Web Cache** is fine. **Clear Cookies**, **Clear Web Storage** or reinstalling Fully means pairing that device again.
  - A code stays valid as long as the device shows it. If the device goes away (screensaver closed, Wi-Fi drop), it shows a new code when it comes back.
  - Each device address can have one waiting request; Configure → Pair a device lists them by address.
  - **Pairing clear requests** (Default device) throws away all waiting requests; screens still showing a code get a new one by themselves. After 5 wrong codes, Configure closes and you start again.
  - A screen that has shown its code for more than 5 minutes shows up in **Settings → Repairs** with its address and how long it has waited. The repair clears itself once the screen is paired, stops asking, or you press Pairing clear requests.
  - Pairing is tied to the device's cookie, not its IP address, so a new DHCP lease doesn't unpair it. It's also tied to the host name in Fully's URL: switching from `http://192.168.1.10:8123/…` to `http://homeassistant.local:8123/…` means pairing again. Settle on HA's address before pairing.
  - Each device device has an **Address** sensor (its current address) and a **Fully Kiosk Remote Link** (`http://ADDRESS:2323`, Fully's Remote Admin page; the device page's Visit link opens it). If the **Fully Kiosk Browser** integration is set up, the device is matched to its Fully device by address and its device page shows **Connected via** that device. The two devices stay separate.

## Entities

| Entity | Where | What it does |
|---|---|---|
| **Configuration** | | |
| Bottom left 1–3, Bottom right 1–3 | Default, screensavers | Logo, Alarm (once a panel is set), Room Controls or None. 1 is the very corner (0.6.8) |
| Card 1–5 | Default, screensavers | Clock, Weather, Calendar, Message, Logo, Alarm, Room Controls or None, top to bottom (0.6.8) |
| Calendar range | Default, screensavers | How many days of events to show (1–14) |
| Calendar show add / Calendar show remove | Default, screensavers, Screensaver Editor | Pick a calendar (from Configure → Calendars) to add to this screen, or one to take off it |
| Calendars shown | Default, screensavers, Screensaver Editor | Sensor: how many calendars the screen shows; attributes `calendars` (in color order), `entity_ids`, `follows_default` |
| Calendar style | Default, screensavers | Agenda (default), or Now and next (what's on now or "Available until …", next, and the rest of today; the header shows the screensaver's name) |
| Clock position | Default, screensavers | Over photo (default), Above photo (the photo shrinks to fit under it) or Not shown; In the stack (Card N) when a Card holds the clock |
| Clock style | Default, screensavers | Shadow, Darker shadow, Glow, or Panel |
| Clock time 24-hour | Default, screensavers | 24-hour clock (off: follows the device's language) |
| Clock weather | Default, screensavers | Weather icon and current temperature next to the time (off by default) |
| Controls text | Default, screensavers | What the button says (up to 40 characters). Empty = "*Screensaver name* Controls" ("Room Controls" on the Default) |
| Background color 1 | Default, screensavers | Color wheel (a light). The board's / solid color's main color, default `#1f3350`. Always on |
| Background color 2 | Default, screensavers | Color wheel (a light). On: gradients go from color 1 to this; off (default): one color |
| Background style | Default, screensavers | Radial (default), Top to bottom, Diagonal left to right, Diagonal right to left or Solid |
| Logo size | Default, screensavers | Height of the logo, 3–20 % of the screen (default 7 %). Never stretched |
| Logo source | Default, screensavers | None, or an image in `/media/Screensaver Logos`. Attributes `found` and `error` (why a logo can't be shown) |
| Logo style | Default, screensavers | None, Shadow, Darker shadow, Glow (the clock's looks, no card), Dark card (default), or Light card (for dark logos) |
| Message align | Default, screensavers | Center (default), Left or Right (Message board) |
| Message color 1 title | Default, screensavers | Color wheel (a light). Text color on the Message board, default white. Always on |
| Message color 2 content | Default, screensavers | Color wheel (a light). On: the content's own color; off (default): the title's color |
| Message default 1 title / Message default 2 content | Default, screensavers | What the board shows when Background when no message is Default message |
| Message font 1 title | Default, screensavers | Standard (default) or one of the 10 bundled fonts; used on the board and in the message card |
| Message font 2 content | Default, screensavers | Same as title (default), Standard, or one of the 10 bundled fonts |
| Message image 1 header / Message image 2 footer | Default, screensavers, Message Templates | None, an image in `/media/Screensaver Images` (above / below the message), or for the header **Screensaver logo**. Attributes `found`, `error` |
| Message image 1 header size / Message image 2 footer size | Default, screensavers | Height, % of the screen (footer 6 %, header 12 % by default) |
| Message card style | Default, screensavers | **List** (default: all current messages in the card) or **Rotate**: a small Message board in the card (fixed 3:2 shape), one message at a time with its template's look (a calendar event's template, else the screensaver's Message template or own look), using Message rotate and Message fade |
| Message rotate | Default, screensavers | Seconds each message shows when several are active (3–60, default 10; a slider) |
| Message height | Default, screensavers, Message Templates | Where the title sits, 0 (as low as fits) to 100 (as high as fits). Default 47: the bottom of the title just under the screen's middle. The header sits above the title and the content below it, so the title stays put with or without content, header or footer |
| Message fade | Default, screensavers | Seconds to fade between messages, 0–3 in 0.1 steps (default 0.8; 0 = instant). The background crossfades and the header, footer and message fade out and in; the board also fades in and out when messages start and end |
| Message size | Default, screensavers | Small, Medium, Large (default) or Extra large; long messages shrink to fit |
| Message image 1 header color / Message image 2 footer color | Default, screensavers, Message Templates | Color wheel (a light). On (default gold): one-color images drawn in this color. Header off: the image's own colors. Footer off: the header's color (with the header's color off too, or no header: the image's own colors) |
| Message image 2 footer position | Default, screensavers, Message Templates | **Under the message** (default: right under the content, the same gap as above the title) or **At the bottom** |
| Offline repair after | devices (Open mode: screensavers) | Minutes without a check-in before Settings → Repairs lists the screen (default 30, 0 = never) |
| Pairing clear requests | Default (Pairing only) | Throws away every waiting pairing request |
| Pairing unpair | devices | Revokes the device's pairing right away |
| Photo cache rebuild | Default | Deletes every copy (never your photos) and makes them again |
| Photo corner radius | Default, screensavers | Rounds the photo's corners, 0–15 % of its shorter side in 0.5 steps (default 3.5 %, about the same as the cards) |
| Photo edge fade | Default, screensavers | Fades the photo's edges into the blurred background, 0–15 % of its shorter side in 0.5 steps (default 2 %; 10 % is a soft fade) |
| Photo interval | Default, screensavers | Seconds per photo (10–600, default 60) |
| Photo order | Default, screensavers | Random (default), Sequential, continue (A to Z, each device picks up where it left off), or Sequential, from start (A to Z from the first photo every time the screensaver opens) |
| Photo sync | Default, screensavers | Every device on the screensaver shows the same photo at the same moment (off by default) |
| *Setting* reset | screensavers | Appears when a setting is changed; makes it follow the Default again |
| Screensaver | devices | Which screensaver the device shows |
| Weather source | Default, screensavers | Which weather entity to use (filled in when HA has exactly one) |
| Weather style | Default, screensavers | Current and forecast (default), Current, or Forecast |
| **Controls** | | |
| Background | Default, screensavers | Photos (default), Message board (messages big instead of photos), or Color |
| Background when no message | Default, screensavers | Photos (default), Color (with header and footer), or Default message |
| Message template | Default, screensavers | None (default: its own look) or a template |
| Card look | Default, screensavers, Message Templates | Dark (default), Light, or Match background (light cards on a light Message board or Color background) for the cards and the Controls button. A template's Card look is used while its look shows; the screensaver's own on photos |
| Card side | Default, screensavers | Right or Left |
| Card width | Default, screensavers | Width of the card column (20–50 %) |
| Message calendar | Default, screensavers | A calendar (Google, Outlook, Local Calendar…) whose current events show as messages |
| Message ends | Default, screensavers | When the quick message clears itself (optional) |
| Message text 1 title / Message text 2 content | Default, screensavers | The quick message (big line / smaller line); shows within 5 seconds |
| Nightly rescan / Nightly rescan time | Default | Rescan every folder in use once a night (on, 3:00 AM by default). Whole install |
| Photo folder | Default, screensavers | The photo library or one of its subfolders |
| Photo folder path | Default, screensavers | The same setting as text: copy it, or type any folder under `/media` |
| Reset all to default | screensavers | Appears while anything is changed; everything follows the Default again (messages stay) |
| Page reload / Photo next | all | Buttons. On the Default they act on all devices, on a screensaver on the devices showing it, on a device on that device. With Photo sync on, a device's Photo next is unavailable: use its screensaver's |
| Page showing | devices (Open mode: screensavers) | On while the screensaver is open |
| Photo count | Default, screensavers | How many photos in the folder are ready to show |
| Photo rescan | Default | Reads the photo folders and the folder list now, and copies new or changed photos |
| **Diagnostic** | | |
| Address | devices | The address the device last checked in from (updates when it changes). Attributes `paired_from`, `changed` |
| Fully Kiosk Remote Link | devices | Fully's Remote Admin page on the device, `http://ADDRESS:2323`. Attribute `fully_device`: the matched Fully Kiosk device |
| Last seen | devices (Open mode: screensavers) | Last time the screen checked in. Open mode: attribute `addresses` lists the screens showing it in the last minute |
| Paired | devices | Shows when and from which address it was paired |
| Photo cache size | Default | Size of the copies in `/media/.screensaver_cache` |
| Photo share | Default, screensavers | Where to copy photos for the folder (Windows path; `mac` and `ha_path` attributes). The NAS share for folders on network storage |
| Screensaver address | Default, screensavers | The address to put in Fully's screensaver URL, built from HA's local network address (Settings → System → Network). Open mode: each screensaver's own address; Pairing mode: the plain address. Also in the `address` attribute |
| Photo rescan status | Default | Rescan progress: Idle, Scanning folders, Resizing 120 of 900, or Waiting for photo folder |
| **Screensaver Editor** | | Every setting a screensaver has, all under Controls, plus: |
| Screensaver | Screensaver Editor | Default or a screensaver: the one being edited |
| Save / Discard changes / Reset to default | Screensaver Editor | Save the changes (only the changed settings become its own), go back to what's saved, or make it follow the Default for everything (unavailable on the Default) |
| Status | Screensaver Editor | Saved or Unsaved changes. Attributes `screensaver`, `unsaved`, `own`, `follows_default`, `note`, `created`, `new_name`, `new_name_error` |
| Preview on | Screensaver Editor | A screensaver whose devices show the unsaved changes for 2 minutes (then Off) |
| Preview link | Screensaver Editor | A link (also in `url`) that shows the screensaver with the unsaved changes, live, with Export / Import, Upload and the Catalog |
| New screensaver name / New screensaver start / Create screensaver | Screensaver Editor | Name, Start fresh or Copy of the screensaver being edited, then make it (the editor opens it). Add screensaver and Save as new screensaver do the same in one step |
| Rename screensaver | Screensaver Editor | The screensaver being edited gets the name in New screensaver name (0.8.4) |
| Find header image / Find footer image | Screensaver Editor, Message Templates | Narrow one pick list by name (clears after 10 minutes) (0.8.4) |
| Find logo | Screensaver Editor | The same for Logo source (unavailable with 10 logos or fewer) |
| Sample 1–3 title / content / template | Screensaver Editor | Messages the previews rotate through instead of the real ones |
| Background colors swap | Screensaver Editor, Message Templates | Color 1 and Color 2 trade places (waits for Save) |
| Pairing waiting / code / device name / screensaver, Pair device, Pairing clear requests | Screensaver Editor | Pair devices from a dashboard (Pairing mode, with Pair from the dashboard on in Configure → Access) |
| Template status | Message Templates | Saved, Unsaved changes or Not saved yet. Attributes `template`, `unsaved`, `created`, `new_name`, `new_name_error`, `note` (the last rename), `used_by` |
| Rename template | Message Templates | The template being edited gets the name in New template name, right away (0.8.4) |
| New template name / New template start / Create template | Message Templates | Name, Start fresh or Copy of the template being edited, then make it (the editor opens it) |
| Template discard changes | Message Templates | Back to the template's saved look |
| Template for all screens | Message Templates | The Default's Message template (changes right away), with an ID that's the same on every install |
| Preview cards | Message Templates | Shows a sample calendar card and the Room Controls button on the Template preview page, in the template's Card look |
| Sidebar dashboard, Calendars, Alarm, Photos, Screensavers, Devices, Device Schedules, Device access and pairing, Remove screensaver, Remove device | Dashboard Management | Show the built-in sidebar dashboard, and each part of its Management tab (IDs like `switch.ha_screensaver_dashboard_remove_device`; Screensavers also shows Message Templates) |
| Calendar add / remove, Add room from calendar, Alarm panel / mode / mode icon, Photo library, Photo size, Access mode, Screens, Page reload, Photo next | Screensaver Management | The install's settings from Configure, for the Management tab (IDs like `select.ha_screensaver_management_access_mode`) |
| Pairing code / device name / screensaver, Pair device, Pairing request, Pairing deny / clear requests, Device, Device screensaver, Device unpair | Screensaver Management | Pairing and paired devices from the dashboard |
| Rename screensaver, Rename to, Remove screensaver, Remove confirm | Screensaver Management | Rename or remove a screensaver; Remove only works while Remove confirm is on (off again after a minute) |
| Template, Template rename to, Rename template, Template remove confirm, Remove template, Message templates (sensor) | Screensaver Management | Management › Message Templates (0.8.4): rename or remove a template (Remove: Manager and admins, with the confirm switch); the sensor lists every template and what uses it |
| Schedule, Schedule name, Schedule step, Step time, Step clock time, Step minutes before or after, Step screensaver / full brightness, Assign schedule, Schedule devices, Schedule for new devices, Move from / to schedule, Device schedule, Keep levels in step, Device schedules (sensor) and the Add / Rename / Remove schedule, Add / Remove step, Assign, Move all, Send levels now buttons | Screensaver Management | Device Schedules (IDs like `select.ha_screensaver_management_schedule`); the sensor's attributes are the tables on the dashboard |
| Device uses Fully Kiosk, Device page refresh, Device refresh every, Refresh now, New device page refresh, New device refresh every, Refresh after HA restart, Include non-Fully devices, and the picked device's Device screenshot / screensaver / load start URL / restart app / screen / battery / screensaver timer / motion detection / kiosk mode | Screensaver Management | Device Upkeep and the Devices page's Fully Kiosk controls (0.8.2); Full brightness mode is with the schedule entities |
| Calendars, Photo folders, Photo cache, Pairing requests, Devices, Screensavers, Dashboard, Status | Screensaver Management | Counts and lists for the Management tab; Status is the last change made there, with the page it belongs to and who made it (and, not recorded, who changed what in the last 5 minutes, for the in-use warnings) |

Names start with their topic (Alarm, Background, Calendar, Card, Clock, Controls, Logo, Message, Pairing, Photo, Weather) so each group sits together on the device page. Within a topic the position comes first, then size, source (what it shows), style (how it looks) and text, in the same order everywhere.

To show an alarm, go to **Configure → Alarm** and pick the panel. The next screen lets you choose an icon for each mode that panel has (Automatic keeps the standard icon). Leave the panel empty to turn the alarm off everywhere.

## Fully Kiosk tips

- When setting up a tablet: turn on Android's **Adaptive brightness** (Settings › Display) if it has a light sensor; Home Assistant can't turn it on. After upgrading from 0.8.0–0.8.2, turn it on again once on each scheduled tablet: those versions set screen brightness, which turns it off on Samsung tablets. Schedules with Full Brightness Mode **Tablet** then let it set the screen brightness.
- If you'll use **Kiosk Mode**, set a **Kiosk PIN** in Fully's Kiosk Mode settings before turning it on.

- Turn on **Restart unresponsive webview** (Advanced Web Settings).
- If a device still shows an old page, use Fully's **Remote Admin → Clear Web Cache**. Don't use *Clear Web Storage* or *Clear Cookies*, because those sign the device out of Home Assistant and unpair it.

## Security

- Nothing secret is stored in the page, the URL or this repository.
- Requests are answered only if they come from a private or local address, and never through Nabu Casa.
- Photos are only served from inside the chosen folder in `/media`, and only image files.
