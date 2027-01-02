# Changelog

Version numbers follow `MAJOR.MINOR.PATCH`. Each GitHub release is tagged `v<version>` (for example `v0.1.1`), and the same number is kept in `manifest.json`, `const.py` (`VERSION`) and `www/index.html` (`PAGE_VERSION`).

## 0.10.0b7 (beta)
- **Bars wrap instead of squeezing.** On a tablet-width screen (an unfolded Fold) the buttons in the Screensavers and Templates bars piled on top of each other, and on Templates spilled over the template's name. Buttons now keep their size: when they don't fit on one row, Show / Discard / Save drop to a second row on the right. A desktop still has one row.
- **Management on a tablet-width screen** works like on a phone: the list, then a section full width with ‹ Management. Users and Permission groups scroll as one page (the rows, then name, members and Studio only), instead of squashing the rows into a thin strip.
- **− and + on every slider**, like the Schedules brightness: Clock size, Message height, the photo and card settings and every other slider move one step per tap.

## 0.10.0b6 (beta)
- **The Studio has its own settings.** Until now the Studio changed every setting through the old dashboard's editor entities in Home Assistant. It now has its own copies of those fields (the same options, limits and rules), made only for the Studio and never added to Home Assistant, reading and writing the settings directly. Nothing looks or works differently; this is what lets the next beta remove the old dashboard and its entities without touching the Studio.
- The old Screensaver dashboard and its entities still work alongside for now.

## 0.10.0b5 (beta)
- **Dashboards for Studio only groups.** A group with Studio only on has a **Dashboards** row (None / Only these / All) for the dashboards its members keep in their sidebar. Only dashboards that aren't Admin only are listed (Admin only ones are blocked for every regular login anyway). Someone in several Studio only groups gets the dashboards of all of them.
- **No dashboards = the Studio full screen.** Home Assistant's own kiosk state is turned on when they open the Studio: no sidebar and no ☰ menu, so Profile and other pages aren't a click away. The Studio's top bar gets their name, with **Change my password…** and **Sign out**. Nothing to install: the Kiosk Mode add-on isn't used.
- **Changes snap back.** If a Studio only person changes their home page or shows a hidden dashboard (Profile › Appearance), it's put back within a couple of seconds.
- The group's **Kiosk Mode** switch is gone (it needed the Kiosk Mode add-on and couldn't act on the Studio). Studio only and the Dashboards row replace it.
- Users: "What X can do" says which dashboards a Studio only person keeps, or that they get the Studio full screen.
- Fixed: the group page's ⋯ menu had no styling.
- Still to come (next beta): removing the old Screensaver dashboard, its setting entities, the built-in Screensaver User / Manager logins and the Logins & Kiosk Mode section.

## 0.10.0b4 (beta)
- **Studio only works.** Members of a group with Studio only on get the Studio as their Home Assistant home page, and every other sidebar item hidden, on every device they sign in on. It applies as soon as the group is saved (they don't need to open anything), and new dashboards are hidden for them too. Their profile and notifications stay. Someone also in a group without Studio only keeps full Home Assistant; admins are never Studio only. Turning it off, or taking someone out of the group, puts back their own home page and only the items the Studio hid. Removing the integration puts everyone back too. This tidies Home Assistant for them; Home Assistant can't stop someone opening a page by its address.
- **Photos served straight from the library.** Photos on the Home Assistant box that already fit the Photo size (JPG, PNG, WebP or GIF, upright) are shown from their folder, with no copy in the cache. Bigger or turned photos, and photos on a NAS or network share, still get a copy. On the first rescan, existing copies that aren't needed are removed (nothing is resized again). Management › Photos shows how many are "served from the library".

## 0.10.0b3 (beta)
- **Permission groups and Users use the Screensavers layout.** The bar (picker, + New, ⋯, All saved, Discard, Save) sits on top of the middle column only, so Save ends between the middle and right columns. The right column runs full height, from the top tabs down.
- Users: "+ New user" is now "+ New", like the other pages.

## 0.10.0b2 (beta)
- **Save and Discard on Permission groups and Users**, like the Screensavers tab. Changes (scopes, ticks, items, name, members, switches; a person's groups, display name and home network only) wait until Save. Discard throws them away, and leaving the page with unsaved changes asks first. A group is saved all at once, and checked all at once: nothing is saved if any of it gives more than you have.
- The Permission groups bar matches Screensavers: picker, + New, ⋯, then All saved / Unsaved changes, Discard and Save.
- Rows follow the tab order: Screensavers, Templates, Devices, Schedules, then Calendars, Photo folders and Permission groups. "Tablets" is now **Devices**.
- Fixed: ticking something further down the page jumped back to the top.
- Fixed: the tick-several picker showed a sideways scroll bar.

## 0.10.0b1 (beta)
- **Permission groups** (Management › Permission groups) replace per-user permissions. A group covers, per kind, **None**, **Only these** (pick them) or **All** (including ones added later): Screensavers (All includes the Default), Tablets, Templates, Schedules, Calendars, Photo folders (a screensaver's own folder comes with it) and Permission groups. Each kind has its own View / Save / New / Delete (Setup for tablets) ticks. Install-wide areas (Users, General, Calendars and Photos settings, Alarm, Access & Pairing, Weather, Logins, Dashboard, Backup, Activity, About) have ticks too.
- People get the total of their groups. Nobody can give more than they have, manage a group that gives more than they have, or change their own groups. Admins always have everything.
- Each group has **Studio only** and **Kiosk Mode** switches. They're saved now; Studio only takes effect in the next beta. Kiosk Mode applies only when every group the person is in has it.
- **Add to groups:** a new screensaver, template, schedule, tablet, photo folder or permission group goes into the groups it's made for. When more than one of your groups could take it, you're asked (all ticked by default, at least one). Groups set to All of that kind get it automatically.
- **Users page:** "What Jordan can do" (one row per group), their groups with ✕ and + Add to groups…, and New user asks for groups instead of copying someone's permissions.
- Existing per-user permissions move into a "<name>'s access" group for each person, automatically.
- Lists, pickers and the Screensavers, Templates, Devices, Schedules and Catalog tabs only show what the person's groups cover.

## 0.9.20
- **Starter photo folders** in the default library (/media/Screensaver): General, Seasonal (Winter, Spring, Summer, Fall) and Screensavers (own folders). The Default screensaver uses General, so seasonal photos don't mix into the everyday rotation. Made once: a folder you delete isn't made again. Existing installs on the default library get them too; photos loose in the top folder move into General (subfolders stay put). Nothing outside /media/Screensaver is touched.
- **Photos settings with the message board:** when Background is Message board and "When there's no message" is Photos, the Photos settings (folder, order, interval…) show under the board as "Photos · when there's no message", with a Photo settings ↓ link.
- **Settings that aren't in use are hidden** instead of showing "not used now". Change the setting that uses them and they appear.
- **Management › Photos › Folders and what uses them:** every folder with its photo count and the screensavers showing it (including message boards that fall back to photos), or "not used by any screensaver".

## 0.9.19
- **Back to one photo copy size** (Management › Photos › Photo size: 1080p, 1440p or **4K**, the default). Each photo's long side is brought down to that size, portrait or landscape, keeping its shape. Photos that already fit are used as they are. The per-screen copies and per-device Photo size from 0.9.17 are removed, which also fixes two bugs found before release: small photos could drop out of rotation when a 1280 px screen checked in, and Open access mode could keep remaking copies when one screensaver had screens of different sizes.
- The copies stay out of Home Assistant backups. The first rescan after updating remakes every copy once (screens keep showing the old ones until the new ones are ready), so a big NAS library keeps the box busy for a while.
- "Keep the originals" is now "Keep the originals of uploaded photos": it only applies to photos uploaded through the Studio. Photos in your own folders (a NAS, a file share) are never changed or deleted.

## 0.9.18
- **One preview size picker** in the same row as Screen | Message, on Screensavers and Templates: ‹ [Lobby Kiosk · 1920 × 1200 ▾] ›. The list groups Its devices (one entry per screen size, with how many tablets share it), Standard sizes, and Custom…. The arrows step through the sizes. It replaces the row of size buttons and "More sizes", so it stays tidy with any number of screen sizes. On phones the size shows under the row.

## 0.9.17
- **Fixed: the Schedules tab drew one step full-screen over everything** (broken since 0.9.16; a Browse style clashed with the step list).
- **A photo copy for each screen's size.** Each photo is kept ready at the sizes your screens use (1920, 2560 or 3840 px on the long side), so tablets get sharp photos without downloading 4K files. Photos are never cropped or stretched; ones that already fit are used as they are. Screens bigger than 4K get the photo itself.
- **Photo size per device** (Devices › a device): Default, Match the screen, or Original (the photo file itself). **All devices › Photo size** sets the default.
- **Uploads are kept as a master** at the Upload size (Management › Photos: **4K**, 8K or Full size). A JPEG that already fits is kept exactly as it came (no quality loss), with location and camera data taken out. Bigger photos are shrunk once at high quality, keeping their colour profile. iPhone HEIC photos work when Home Assistant can read them. **Keep the originals** saves the untouched file in a hidden .originals folder.
- **Management › Photos:** Rescan now (with progress), Rebuild copies, nightly rescan on/off and time, photo count per folder, the size of the copies, and storage (uploaded photos and free disk, with a warning near Home Assistant Cloud's 5 GB backup limit). The old 1080p / 1440p / 4K buttons are gone.
- **The copies moved out of backups** (to /config/.cache, which Home Assistant backups leave out). They're remade when needed, so a backup with Media holds your photos once.
- **Screensaver ⋯ menu:** Refresh its screens, and Next photo.
- **Give it its own folder** (Screen › Photos): makes Screensavers/<name> in the photo library and picks it. Those folders don't show up in the library's own rotation.
- **Catalog › Photos › Upload a folder:** every photo in a folder (and its folders) at once.
- **Screen › Photos warns when its folder is gone** (moved, renamed or the NAS is away).
- **A Repairs notice says the old Screensaver dashboard goes away in 0.10.** Everything on it is in the Studio.

## 0.9.16
- **Screensavers › ▦ Browse:** every screensaver as a picture, next to the picker (like Templates). Each tile shows what its tablets show: a photo from its own folder where the photo goes (landscape or portrait, with the blurred fill), the clock, and the cards in their places and card look with sample content (three calendar events, 72° Sunny, and its own message). Message board screensavers show the board in their template's look with their own message. Under each: 📷 Photos · folder or 💬 Message board · template, the tablet count, and Default / open now / editing tags. Search, and All / Photos / Message board / On tablets. Tiles are drawn, not live pages, and load as you scroll, so 50 screensavers stay quick.
- **Random photos go through every photo before any repeats.** Each tablet remembers its place in the shuffled round (per folder) across screensaver starts and page refreshes, so short screensaver sessions no longer keep showing the same few photos. New photos join the rest of the round, deleted ones drop out, and a new round never starts with the photo that just showed (with photo sync too).

## 0.9.15
- **Message view: message 1 is always the one you're editing.** It shows this screensaver's own message in its own look (or "Your message" when nothing is typed), so changes show as you make them. Before, the old editor's sample messages took over the preview with their templates' looks, so edits seemed to do nothing.
- **Samples switch** next to ‹ ›, off by default: the sample messages rotate in after message 1. The label says which one it is, e.g. "Message 2 of 3 · Sample 1 · Event - Wedding". Calendar messages are labelled the same way.
- **Clicking a sample that uses a template** says so, with **Edit that template** and **Back to message 1**, instead of looking like it edits the sample.
- **Sample messages…** in the Studio: type each sample's title and content, pick its template, or **Clear samples**. Changes are in Activity.
- **▶ Play** rotates the messages in the preview like a screen does (its rotate time and fade). ‹ ›, Stop or a click in the preview stops it.
- **Show on a screen includes the samples** when Samples is on, to check the rotation on a real tablet.
- **Users: the permissions header stays at the top** when you scroll the grid (desktop, phone and Fold).

## 0.9.14
- **Fixed: clicking in the preview** to pick or move things, and the highlight on the picked item (broken since 0.9.10).
- **Fixed: pairing a tablet knocked the other tablets out of their screensaver.** Restarting the integration no longer resends brightness and no longer turns a showing screensaver off.
- **Fixed: the name you type on a pairing request reset every few seconds.**
- **Pairing checks for Fully Kiosk.** Each request shows "Fully Kiosk: <name>" or "No Fully Kiosk at <address>", and Uses Fully Kiosk is only ticked when one is found.
- **Brightness shows the real 0–255 number** (with a % hint, and "lowest" for 1) in Schedules and the steps list.
- **Same top bar everywhere.** The picker, + New, ⋯, Discard and Save sit in the bar under the tabs on Screensavers, Templates and Catalog, like Schedules. The header is just the title and tabs.
- **One size button per screen size** in the Screensavers preview ("1920 × 1200 · 3 tablets"); more than four sizes go under "More sizes".
- **Users moved into Management** (first item). The user picker, + New user and Copy from another user are in the bar; the permissions grid in the middle; the login on the right.
- **New Management sections:**
  - **Logins & Kiosk Mode:** set up the Screensaver User and Manager, home-network only, and the Kiosk Mode switches.
  - **Dashboard:** what the old dashboard shows.
  - **Backup:** export screensavers, templates, schedules and settings to one file, and import it (nothing is replaced; taken names get "(2)"). Tablets and logins aren't included.
  - **Activity:** who changed what in the Studio (last 300).
  - **About:** version, releases link, and Download diagnostics (admins).
- **Configure points to the Studio.** The old menus are still there under "Classic settings".

## 0.9.13
- **Management tab in the Studio**, with its own permissions per section (a Management group in the Users grid). It does what Configure does, so you don't have to go there:
  - **General** (View / Save): install name, whether the message templates that ship with the integration can be changed, and how many days Trash keeps things (7–90).
  - **Calendars** (View / Save / New / Delete): tick the calendars the screensavers can use (Save); add an online calendar by name and link (New), remove one (Delete); **Rooms from calendars** makes one screensaver per picked calendar (New, plus Screensavers › New).
  - **Photos** (View / Save / New): photo size (1080p / 1440p / 4K; the copies are remade) and the photo library folder, browsed one level at a time (Save); make a new photo folder (New).
  - **Alarm** (View / Save): the alarm panel (or None) and the icon for each of its modes.
  - **Access & Pairing** (View / Save): Open or Pairing, pairing from the old dashboard, show pairing codes on it, and a one-use link to set the Screensaver User's password.
  - **Weather** (View / Save): the weather every screensaver shows unless it picked its own (those are listed).
- Changes that add or remove things in Home Assistant (access mode, alarm on or off, install name, new rooms) restart the integration for a moment; the Studio waits and shows the section again.
- Nobody but admins gets Management until it's given on the Users tab.

## 0.9.12
- **One picker everywhere.** Picking a screensaver, template or schedule is now a button that opens a searchable list (full screen on phones), with a detail on each row (its devices, who uses it, who's editing it) and **+ New** at the bottom. It's at the top of Screensavers, Templates and Schedules (same spot on each), and in Devices (Assigned screensaver, Schedule, a pairing request's screensaver, All devices' schedule) and Schedules (Schedule for new devices). The Schedules tab's list on the left is gone: the picker replaces it.
- **Screensavers: New, Rename, Export, Delete, Import.**
  - **+ New** (Screensavers › New): a name, then start from the Default, a copy of the one open, or **a file** (import).
  - **⋯ › Rename… / Export** (Save) and **Delete…** (Delete; not the Default — its tablets show the Default).
  - An exported file carries the screensaver's template and its own pictures. On import, the template comes in only with Templates › New and the pictures only with Catalog › New (otherwise they're left out and it says so). A name that's taken gets "(2)".
  - Making or deleting a screensaver restarts the integration for a moment; the Studio waits, keeps everyone's drafts, and opens the right one.
- **Templates: Export, Export all, Import.** ⋯ › **Export** / **Export all** (Templates › Save). **+ New › A file…** imports (Templates › New); a file with several asks which ones. Names that are taken get "(2)"; nothing is replaced.
- **Catalog permissions, in the Catalog tab.**
  - **New:** Upload pictures, or a **.zip** of them.
  - **Save:** select pictures, then **Rename…** (everything that uses it follows) or **Export** (a .zip to upload on another install). The pictures that ship with the integration keep their names.
  - **Delete:** **Move to Trash**, and a **Trash** tab to restore or delete for good.
  - The Use as header / footer / logo buttons show only with Screensavers › Save. Without New the upload buttons are gone.
  - Logins that had Catalog in 0.9.11 keep uploading (they get Catalog › Save and New once).
- Catalog tab: the "Change" dropdown is gone (the picker at the top does it); it's hidden for View-only logins.
- Users: Screensavers and Catalog now have all four boxes (View / Save / New / Delete).

## 0.9.11
- **Permissions: View / Save / New / Delete for each area** (Screensavers, Templates, Catalog, Devices, Schedules, Users), plus **Setup** for Devices. View shows the tab; Save changes what's there; New creates; Delete removes. Ticking one ticks what it needs, and unticking View unticks the rest. Parts that aren't in the Studio yet show "—" (Screensavers New / Delete, Catalog Save / New / Delete).
  - 0.9.10's boxes carry over so nobody gains or loses anything (Device setup becomes Devices Setup + New + Delete; Schedules becomes Schedules View).
  - View only: screensavers and templates open without Save, Discard or Show (and never hold the lock). Templates: a new template or Save as new… needs New, Delete… needs Delete. Devices: changing a tablet's screensaver or schedule, Identify and Refresh now need Save; approving or turning down a pairing request needs New; Unpair needs Delete.
- **Users tab, new layout.** The users with search and a short summary of each one's access, a View / Save / New / Delete / Setup grid for the one picked, and **Copy from another user…**. You can give only what you have, and never change yourself or an admin.
  - **+ New user** (Users: New) makes a regular (not admin) Home Assistant login with a username and password, home network only by default, starting with a copy of someone's permissions.
  - For logins made in the Studio: display name, home network only and **Reset password…** (Users: Save). Other logins are changed in Settings › People.
  - **Delete from the Studio…** (Users: Delete) takes away every Studio permission; the Home Assistant login stays.
- **Schedules tab.** The schedules with their device counts; a day picker (Today and the next six days) over a 24-hour timeline of Screensaver and Screen brightness; a summary of the schedule's devices with any that didn't stick or are offline listed.
  - **Days per step:** each step runs on the days you pick (M T W T F S S, or Every day / Weekdays / Weekends). Steps that don't run on the picked day are dimmed. A day starts with whatever the last step of the day before left running. Steps from before run every day, so nothing changes for them.
  - Step editor: Sunrise / Sunset (minutes before or after) / At a time, the days, and both brightness sliders with **− / +** for fine tuning (0–255, with the %).
  - The schedule's devices with search, problems first, ✕ to take one off (hands off), and **+ Add devices…**: search, group by Schedule / Screensaver / Area, **Select all** per group, and which schedule each one is on now.
  - Edits stay on the page until Save (or Discard). Adding and taking off devices, Send levels now (this schedule's devices only) and the All schedules settings apply right away.
  - Permissions: View sees everything; Save changes steps, days, levels, the name, devices and Send levels now; New makes a schedule (a copy of the one open, or one step); Delete removes one (not Standard; its devices move to the schedule for new devices) and changes Keep levels in step and the schedule for new devices.
- The Management dashboard's schedule steps show their days when they don't run every day.

## 0.9.10
- **Studio for more than admins: Users tab.** Each Home Assistant user gets only the Studio parts they're given: Screensavers, Templates, Catalog, Devices, Device setup, Schedules, Users. Admins always get everything; nobody else gets anything until given it. Someone with **Users** sets other people's access, but can give only what they have themselves and can't change their own. The Studio now shows in the sidebar for every user; with nothing given it just says so.
- **Devices tab.** Every paired tablet with search (name, screensaver, area, address) and Group by Screensaver / Area / Status / None, its status (showing / awake / offline, last check-in), and a live preview of what it shows at its own screen size.
  - **Devices:** change its screensaver and schedule (with the schedule's steps shown), **Identify** (its name shows big on the screensaver page for 10 seconds) and **Refresh now**.
  - **Device setup:** approve or turn down tablets waiting to pair, rename, unpair, Uses Fully Kiosk, check-in alerts, page refresh, a screen size of its own, and **All devices** (refresh after HA restart, include non-Fully devices, new-device defaults).
  - **Device controls (Fully Kiosk):** pick its Fully device by hand (or Auto by address), add the other addresses it uses (Wi-Fi and Ethernet), screenshot, screen, battery, Fully's screensaver and timer, motion detection, Load start URL, Restart app, and Kiosk Mode (admins).
  - Changes on the Devices tab apply right away, like the Management dashboard.
- Studio: a little more room around the Screen / Message switch and the screen size buttons: between the two, and between them and the screen frame below.

## 0.9.9
- **Card layout pushes down, everywhere.** Dropping a card on a spot that has one puts it there and moves that card (and the ones below) down one, in the card stack and in each bottom corner. No more swaps. Within the same column it's a reorder. A full column pushes its last card to Not on the screen (the Studio says which).
- **No gaps.** Cards fill from Card 1, corners from slot 1: a drop on an empty spot lands right after the last card, and taking one off moves the rest up. A gap from before closes at the next change in that column.
- **Phones: fixed cards jumping a slot when you tap them.** The "picked: tap where it goes" bar now floats at the bottom instead of pushing the slots down (the slot above slid under your finger and got the card), and for half a second after picking a tap on a spot doesn't count.

## 0.9.8
- **Message view in the Studio.** A Screen / Message switch above the preview. Message view shows the screensaver's message board full size, with its real messages (‹ › steps through them), and works like the Templates tab: click the header, title, content, footer or background to change it. On the left: What it says, Shows as (Message board / Card · list / Card · rotate), the look (From <template> · Choose… · Edit this template · Back to the template · Save as new template…) and the Background, Header, Title, Content, Footer and Card look buttons.
- **How it looks** on the Screen view is now the template and **Edit the look →**; picking a template there opens the Message view.
- When the look comes from a template, your first change asks once: just for this screensaver (it keeps the template's name with a "modified" tag) or change the template.
- **The message templates that ship with the integration can be changed** (Configure › Message templates › Edit default message templates, on by default). They show a **Ships with the integration** tag, and **edited** once changed; ⋯ › **Reset to original** puts back the shipped look (Save keeps it). One you haven't changed takes a newer shipped look by itself when the integration updates; a changed one keeps yours and says a newer look ships. They still can't be renamed or deleted. Turned off, they're protected as before.
- **Touchscreens:** Card layout uses 0.9.6's tap handling again (tap a card, then tap where it goes), without dragging.
- The name tag on a picked or hovered part goes under it when the part is at the top of the screen, so it isn't cut off.

## 0.9.7
- **Phones: buttons no longer under the browser's bars.** Heights follow what you can actually see (Chrome and Safari bars come and go), and the bottom bar and Use / Cancel stay above the Android gesture bar and the iPhone home bar.
- **Short screens** (under ~700 px you can see: an iPhone Duo open or closed, a phone sideways, a short iPhone): no Studio title, a smaller preview; in two columns the top bar is one line and Show / Discard / Save go back up top.
- **Phones:** the whole page scrolls (the top bar goes away, the preview stays pinned), and the settings sheet opens only as far as the bottom of the preview.
- **Choose… popups** are full screen on a Fold too; on phones and short screens the categories are one row you swipe.
- **Fixed:** on a touchscreen, scrolling over the preview or a card could leave a blue card label (like "Room Controls") floating over everything, popups included. Touchscreens now only use tap, then tap where it goes; a mouse still drags.
- **Fixed:** the size buttons were jammed under the starter bar and the hint was cut off (the preview didn't count the room the size buttons and hint take).
- **Fixed:** the dashed box around a part of the preview could lose pieces in Chrome.

## 0.9.6
- **Studio on phones and tablets.** The layout follows the Studio's width (in CSS pixels, so a sharp "4K" phone still counts as a phone):
  - **Under ~600 px (phones, a Fold closed):** title, a row of tabs, the picker; the screen preview on top (stays in view while you scroll), the settings buttons under it. Tapping a button or a part of the preview slides its settings up from the bottom (✕ or swipe down to close). Show / Discard / Save are in a bar at the bottom.
  - **~600–1100 px (a Fold open, an upright tablet):** preview and settings buttons (two per row) on the left, the settings always open on the right, the same bottom bar.
  - **Wider:** the three columns as before.
- **Touchscreens:** Card layout works by tap, then tap where it goes (tap another card to swap); short choices (three or fewer) are big buttons. Dragging with a mouse works as before.
- The top bar no longer draws over the page on narrow screens.

## 0.9.5
- **Studio: Templates tab (beta).** Edit message templates the way you edit screensavers:
  - The template is drawn on a Message board in the middle. Click the header, title, content, footer, background or a sample card to open its settings on the right; the settings buttons on the left (Background, Header, Title, Content, Footer, Card look) show what each is set to.
  - **Try it with** your own message, and **Sample cards** on to see the Card look (calendar and Room Controls cards on the board).
  - Top bar: pick a template, **▦ Browse** (previews, search, categories, who uses it), **+ New** (a copy of the open one, or the Default's look), **Show on a screen** (the screensavers that use it show your draft for 2 minutes), Discard, **Save as new…**, **Save** (says which screens change), and **⋯** Rename / Delete.
  - **Starter templates are protected:** try changes, then Save as new… to keep them (no Save, Rename or Delete).
  - **Delete** names the screensavers using the template: they keep its look as their own, so their screens don't change.
  - Each person has their own draft and lock, like screensavers; the dashboard's Message Templates editor is untouched.
- Screensavers tab: Message › How it looks has **✎ Edit this template in Templates**.

## 0.9.4
Fixes from the 0.9.3 audit (see the audit notes): no new features.
- **Studio: Change the template keeps every change.** Picking a value that matched the screensaver's own (e.g. Align Center when the template said Right) was dropped; it now goes to the template.
- **Studio: leaving the page keeps your draft.** Going to another Home Assistant page no longer throws away unsaved changes; coming back picks them up. (Your lock still lets others in after 3 minutes away.) Closing the browser tab with unsaved changes asks first.
- **Studio: quick changes aren't lost.** A change made while the last one was still saving used to be ignored; changes now go one after another.
- **Studio: Reset all to Default** also ends "modified for …" (no Back to the template left behind).
- **Studio: smaller replies:** each change sends about 18 KB back instead of 54 KB (the header and footer lists are only sent to Choose…).
- **Footer switches:** each screensaver's and the Default's own Footer matches header / Footer color same as header start off (turned off once on upgrade); the dashboard and Studio use the Screensaver Editor's and Message Templates'. Turn one back on in Settings › Entities if an automation needs it.
- The Studio's screensaver list updates by itself (new or renamed screensavers show without a reload); the font list is added to the page once; the Choose… popup lets go of its pictures when it closes.
- A screensaver export no longer carries the internal "modified from" template ID.

## 0.9.3
- **Studio: font picker.** Title font and Content font show the font itself, with **Choose…**: every font drawn with your message's title (title font in bold, as on the screen). Tap to select, **Use** next to Cancel.
- **Studio: How it looks order:** Template, then Card look, Board background, Text, Header, Footer.
- **Studio: dropping into the card stack moves the cards down.** From *Not on the screen* or a corner onto a card slot: it goes there and that card and the ones below move down one (it used to replace the card, which dropped off the screen). With all five full, the last one goes off the screen and a message says which. Card onto card still swaps.
- **Studio: template badges name the template** ("from Event - Wedding") and open Message › How it looks.
- **Studio: the cards' own look stays put.** Card look is also the look of the screensaver's cards over photos: Modify › Just for… and Back to the template no longer change it, and Cards › Look shows the screensaver's own (not its template's).

## 0.9.2
- **Studio: Tab works.** A field saves when you leave it; the right side no longer jumps to the top, closes the part you were in or loses your place, so Tab goes to the next field.
- **Studio: Choose….** Template, Header, Footer and Logo are now a read-only name with **Choose…**, which opens a small catalog: search (it starts empty, so every picture shows), categories (it remembers the last one), the picture in use marked, 🔍 full size (Fit / 1:1, Screensaver / Dark / Light, ‹ ›). Tap to select, then **Use** next to Cancel (or double-tap). Templates show a small preview of their look and which screensavers use them. Other long lists show everything when you click in.
- **Studio: Modify the look.** With a message template, How it looks shows only the Template until **Modify the look…**: **Just for <screensaver>** (its own copy, which keeps the template's name with a *modified* tag; **Back to the template** undoes it; tap *changed* on Template to undo it all) or **Change the template** (changes go to the template on Save). The Studio now shows the template's own colors, fonts and pictures in the fields.
- **Header / Footer** instead of *Pictures*; each with its color, size and position under it.
- **Pictures in their own colors:** picking a *… (color)* picture (or a PNG/JPG, or the screensaver's logo) turns its color off; picking a one-color picture turns it back on with the last color.
- **Footer matches header** (the header's partner: *… header* → *… footer*, for every starter header) and **Footer color same as header**, in the Studio, the Screensaver Editor and Message Templates. Off until you turn them on.
- **Studio: Catalog tab** for the open screensaver (Using for, Change). Use as header / footer / logo go into your Studio draft, with the template question when needed. The Catalog works from a Studio page away from home too.
- Dashboard v8.0: Footer matches header and Footer color same as header next to every Footer color.

## 0.9.1
- **Studio: click anything.** The clock, Alarm, Room Controls and a corner Logo now open their own settings (they used to open Photos & background, because those parts let touches through to the photo on a tablet).
- **Studio: more dragging.** Corner items swap with each other; drag Logo, Alarm or Room Controls to an empty bottom-left or bottom-right area to put it there. Drag the clock onto a card to put it in the stack, or a clock in a card onto the photo for Over photo. Drop a card on the other half of the screen to move the cards to that side.
- **Studio: new layout.** Settings buttons on the left for everything (Screen, Message, Clock, Weather, Calendar, Logo, Room Controls, Alarm, Cards), each showing where it is now. **Screen** comes first: Background (Photos / Message board / Color) and only the settings for that pick; the Default message only when "When there's no message" is Default message. **Message** has three parts: What it says, As a card over photos, and How it looks (the template first).
- **Studio: undo and reset.** Tap **changed** to undo a change; **↺ Default** makes a setting follow the Default again; **Reset all to Default** for the whole screensaver (all on Save).
- **The Color background has its own colors:** Color background 1, Color background 2 and Color background style, which message templates never change (the Message board's colors stay part of its template). Upgrading copies the colors each Color screensaver shows now, so nothing changes on screen. On the dashboard they're on Background & photos when Background is Color.
- Dashboard v7.9.

## 0.9.0
- **Screensaver Studio (beta, admins only):** a new **Screensaver Studio** page in Home Assistant's sidebar. It draws the real screensaver in a frame and lets you change it right there:
  - Click the clock, a card, the message or the photo, and its settings open on the right. Settings show whether they're the screensaver's **own** or follow the **Default**, with ↺ to follow the Default again.
  - **Card layout** on the left: drag cards between Card 1–5 and the bottom corners, or off the screen. In the frame, drag a card onto another to swap them.
  - The frame is the size of the screensaver's own devices (each screensaver page now reports its screen size), or Tablet, TV, Portrait, Phone or a **Custom** size.
  - **Message look** with a template: changing it asks whether to change the template (and says which screensavers use it) or make the look this screensaver's own. **Save this look as a new template**.
  - Your changes are your own draft until **Save** (Discard throws them away; **Show on a screen** shows them on the screensaver's devices for 2 minutes). Several people can work at once on different screensavers. A screensaver someone else is editing opens read-only, with **Take over**.
  - Works away from home too (signed in to Home Assistant).
  - The dashboard and its entities work as before; both save the same settings.

## 0.8.5
- **Faster, lighter:**
  - No longer looks at every state change in Home Assistant: only the picked device's Fully Kiosk entities are watched (for the Devices page controls).
  - The big tables (Devices, Device Schedules, Message templates, Screensavers and other lists) are kept out of Home Assistant's history, so the database no longer grows with every check-in (about 11 MB a day with 30 devices before). The counts are still recorded.
  - The picture list and the Fully device list are worked out once and reused: picking a header or footer, and updates of every entity at once (rescans, uploads), are about 4–5× quicker.
- **Each screensaver's own header and footer pickers are off** (also the Default's): they carried all 580 picture names to every dashboard and phone app for nothing (about half of everything HA sends when a dashboard opens). Upgrading turns them off once, new screensavers start with them off. Set headers and footers in the Screensaver Editor or Message Templates as before. ⚠️ An automation or pasted dashboard that uses `select.ha_screensaver_screensaver_<name>_message_image_1_header` / `_2_footer` (or `ha_screensaver_default_…`): turn that entity back on in Settings › Entities; it stays on.
- **The 0.8.4 previews are gone** (Header / Footer / Logo preview): they slowed every pick down. See pictures in the Catalog instead.
- **Catalog full-size view:** tap any header, footer, logo or photo. Fit or 1:1, background (screensaver's, dark, light, see-through), header color or own colors, size in pixels, file size and type, Use as header / footer / logo, ‹ › / arrow keys / swipe, Esc to close.
- **Catalog loads pictures as you scroll** (one-color pictures all loaded at once before).
- Dashboard v7.8.

## 0.8.4
- **426 new starter images** (580 in all): headers and footers in one color and "(color)" for Spring, Summer, Fall and Winter; Wildlife (elk, deer, moose, bear, buffalo, mountain lion, bighorn sheep, wolf, fox, eagles, turkey, duck, pheasant, trout: full bodies and heads); Ocean (sharks, sea turtle, whale, dolphin, seahorse, jellyfish, manta ray, octopus, squid, lobster, starfish); Outdoors (camping, hunting, fishing, off-road, hiking, trail riding, red rock, cabin); Vacation; more Holidays; Food; Home; Weather and Notice; Venue; Kids; plus plain silhouettes. Copied once like the others: a deleted one stays deleted, your own pictures aren't touched.
- **Find boxes:** **Find header image** and **Find footer image** on the Screensaver Editor and Message Templates, and **Find logo** on the Screensaver Editor (shown on the dashboard only with more than 10 logos). Type part of a name and that one pick list only shows matches (the current pick and None always stay); a note shows how many match. Each box clears itself after 10 minutes.
- **Previews:** **Header preview**, **Footer preview** (both pages) and **Logo preview** (Screensaver Editor) image entities draw the picked picture the way the screens do: one-color pictures in their Message image color (footer color off = the header's), on Background color 1; the logo with its Logo style. A missing file says so.
- **Rename** next to Create: one **Name** box on the Screensaver Editor (`button.ha_screensaver_editor_rename_screensaver`) and Message Templates (`button.ha_screensaver_templates_rename_template`). A template rename happens right away (not with Save). Devices and screensavers keep what they use (it's linked by ID). Calendar events pick templates by name, so the rename says which `template:` lines to update.
- **Management › Message Templates** (Manager and admins): every template and what uses it, Rename, and **Remove** with the ⚠️ warning and the confirm switch. Removing puts its screensavers back on their own look; a removed starter template stays removed. Remove stays in Configure too. Device Schedules keep their own Remove.
- Fix: a logo or picture uploaded while a photo rescan was reading the folders could drop out of the pick list until the next rescan.
- Dashboard v7.7.

## 0.8.3
- **Every schedule switches to Full Brightness Mode Tablet** on upgrade (once), so the integration no longer sets screen brightness anywhere unless an admin chooses to.
- **Full Brightness Mode and step Full brightness are admins only** (on the dashboard and when changed any other way by a non-admin). On Samsung tablets, setting screen brightness turns Adaptive brightness off and going back to Tablet doesn't turn it back on; the picker now warns about this, and going back to Tablet lists the tablets that need Adaptive brightness turned on again by hand.
- After upgrading from 0.8.0–0.8.2: turn Adaptive brightness on once on each scheduled tablet (Settings › Display).
- Dashboard v7.6.

## 0.8.2
- **Device Upkeep** (Devices page): a refresh is Fully's Load start URL plus a reload of the screensaver page. Timed: after each *Refresh every* hours of screensaver time (2 to start with; a touch restarts the count, so it never interrupts anyone), per device with New Devices defaults. **Refresh after HA restart** (on): every device 1 minute after Home Assistant starts, and devices that come online in the next 10 minutes when they do. **Include non-Fully devices** (off): TVs and PCs get their screensaver page reloaded too. **Refresh now** replaces Reload this device. A **Refresh** column in the Devices table shows the setting and the last time.
- **Uses Fully Kiosk** per device: off for a TV, PC or other screen that never runs Fully: no Fully repair, no schedule ("No Fully (by choice)"), Fully controls hidden.
- **Fully Kiosk controls** for the picked device on the Devices page: Screenshot, Screensaver, Load start URL, Restart app, Screen (status), Battery (and charging), Screensaver timer, Motion detection, and **Kiosk Mode** for admins only (Fully Plus; off unless an admin turns it on).
- **Full Brightness Mode** per schedule: **Tablet** (default for Standard and new schedules) sends only the screensaver level and clears Fully's Screen Brightness, so the tablet's own or Adaptive brightness is used; **Set by schedule** works as before. An unchanged Standard switches to Tablet on upgrade. Tables show "Tablet" in the Full column.
- A showing screensaver whose level changes is turned **off once**; Fully starts it again at the new level (no more off-and-on that could race Fully's delay).
- Dashboard v7.5.

## 0.8.1
- **Keep levels in step** (Device Schedules, on to start with): levels are only sent again when a device's don't match the step, checked 30 seconds after a device comes back online and every 5 minutes for all devices (it reads what Home Assistant already has, so it costs next to nothing). After any send a device shows ⏳ for 2 minutes while Fully answers, then it's checked; a mismatch is sent once more, and after a second miss it shows ⚠️ *didn't stick* until the next step or **Send levels now** (no endless retries). Devices on None are never touched. Turn it off to send only at each step.
- **Edit Schedule:** one **Schedule** pick list. **Remove** removes the schedule picked at the top (the separate Schedule to remove list is gone; picking another schedule turns the confirm switch off). **Create** and **Rename** share one **Schedule name** box (`text.ha_screensaver_management_schedule_name`; New schedule name and Rename schedule to are removed).
- **Devices page:** the picked device's **Schedule** (`select.ha_screensaver_management_device_schedule`), the same setting as on Device Schedules; *Not schedulable* without a Fully Kiosk device.
- **Dashboard page is admins only** on the built-in dashboard; its Dashboard Management switch is removed.
- **Who is editing:** when someone else changed something on the same page in the last 5 minutes, the page warns at the top ("⚠️ Kaleb is editing here"). Two people on the same login get a gentler hint. A warning, not a lock. The Management status line says who made each change.
- **Dashboard v7.4:** Device Schedules and Edit Schedule laid out as tried in the v7.3 test (two side-by-side groups, Keep levels in step, step tables titled "*Schedule* Steps", Today list gone, Clock time or Minutes shown by the step's time, "⚠️ Remove *Schedule* ⚠️", brightness slider and buttons); Devices table full width with late devices first and Alert after; Paired Devices last on Access & Pairing so the list never pushes the controls down.

## 0.8.0
- ⚠️ **Entity IDs renamed (once, on upgrade).** Every entity ID now starts with `ha_screensaver_` and a group word: `ha_screensaver_screensaver_lobby_…`, `ha_screensaver_default_…`, `ha_screensaver_device_hall_…`, `ha_screensaver_editor_…`, `ha_screensaver_templates_…`, `ha_screensaver_management_…`, `ha_screensaver_dashboard_…`. No install name, so one dashboard fits every install. History and settings are kept; IDs renamed by hand and IDs already taken are left alone. A notification gives the count and `/config/ha_local_screensaver_renamed.txt` lists every old → new ID: update automations, scripts and pasted dashboards. The built-in dashboard is already updated.
- **Tablets are now Devices** (a tablet, a PC, an Android kiosk box): device names "Device Hall", the dashboard, README and Repairs. **Shows** is now **Assigned Screensaver**.
- **Device Schedules** (Management): screen brightness through the day for devices running Fully Kiosk Browser (from the Fully Kiosk Browser integration, so Open and Pairing mode). As many schedules as needed, each with 1–24 steps: Sunrise / Sunset ± minutes or a clock time, with Screensaver brightness and Full brightness (0–255). New installs get **Standard** (Sunrise 20 / 150, Sunset 12 / 100, 10 PM 1 / 50). Each device is on one schedule or None (hands off); new devices go on the Schedule for new devices. Assign a device or every device assigned a screensaver; Move all from one schedule to another. Devices showing the screensaver restart it so the new dim level shows at once. No screen-off, so a touch always wakes the screen.
- **Fully checks** (Repairs): a screen without a Fully Kiosk device in HA; a Fully device whose playlist isn't this install's screensaver, whose screensaver timer is 0, with Fully's own screen-off timer or sleep schedule set, or that HA can't reach.
- **Fully controls on each device:** Screensaver timer, Restart Fully, Load start URL, Screen on, Start / Stop screensaver (using the matched Fully Kiosk device).
- **Check-in alerts:** Offline repair after is now **Check-in alert after** (5–1440 minutes) with its own **Check-in alerts** switch per device (Open mode: per screensaver). A device set to 0 before has alerts off, 30 minutes kept. New devices start with the **New Devices** defaults.
- **Dashboard v7.0:** Screensavers & Tablets split into **Screensavers** and **Devices** (table with address, Assigned Screensaver, last check-in, check-in status and schedule; per-device settings; New Devices; Remove device). New **Device Schedules** page. Waiting to Pair is only on Access & Pairing. The Management status shows late devices and the running schedule step.
- **Dashboard Management:** Screensavers and tablets is now **Screensavers**, plus new **Devices** and **Device Schedules** switches (they copy the old switch on upgrade); Remove tablet → **Remove device**; Tablet access and pairing → **Device access and pairing**.

## 0.7.2
- **Sign out fixed.** The Sign out tile used to open Home Assistant's profile page, which Kiosk Mode doesn't cover: it came up blank, and after a refresh it showed the sidebar and other dashboards. Sign out is now a page of its own: it ends that browser's sign-in, sends the dashboard's tab to the login screen and closes itself. It never shows the profile page or the sidebar, and it only signs out the browser that opens it. Meant for a PC browser.

## 0.7.1
- **Admins see and do everything.** The Dashboard Management switches now only limit the Screensaver Manager and other non-admin logins: on the built-in dashboard every part a switch hides still shows for admins, and the Management tab always shows for them.
- Adding or removing an online calendar with **Online calendars** off still works for an admin (a non-admin gets the "turned off" message).
- **Pairing codes** always show for admins in the waiting list, and picking a request fills in its code for them, even with **Show pairing codes** off. (The Request pick list itself is shared by everyone, so it only shows codes with the switch on.)
- Dashboard v6.1: a note on the Dashboard page that the switches don't limit admins.

## 0.7.0
- **Logins** (Configure › Users): **Screensaver User** and **Screensaver Manager**, regular Home Assistant users (not admins), home network only by default. Turn one on and type its password twice to make it; turn it off (with the confirm tick) to delete it. Passwords go straight to Home Assistant; the integration never keeps them.
- **Tabs by login:** the built-in dashboard is made for each install. Both logins get Message Templates and Screensavers; the Manager (and admins) also get Management. Other non-admin users get no tabs. It rebuilds itself when users change; **Rebuild dashboard** on Dashboard Management does it by hand. Get YAML gives the version made for the install.
- **Change Screensaver User password** (Management › Access & Pairing): a one-use, 5-minute link to a page with the new password twice and **Sign out Screensaver User everywhere** (ticked to start with).
- **Sign out** tile on each tab for the two logins (opens the profile page with Log out).
- **Kiosk Mode** (NemesisRE/kiosk-mode) switches on Dashboard Management: **Kiosk Mode integration** (off to start; a Repair if Kiosk Mode isn't installed), **Kiosk Mode enabled** (live on/off), **Manager sidebar** (off to start). The logins keep their tabs; the sidebar, menu button, search, Assist, notifications, ⋮ menu and Edit are hidden. Admins are never changed; `?disable_km` always works.
- Kiosk Mode follows a login's current name, so renaming it in Settings › People doesn't break anything. Deleting one there raises a Repair.
- Removing the integration deletes both logins and says so.
- Dashboard v6.0: Screensaver User Password on Access & Pairing; Logins & Kiosk Mode status and Rebuild dashboard on the Dashboard page.

## 0.6.8
- **Card layout:** the per-item position lists are replaced by slots: **Card 1–5** (Clock, Weather, Calendar, Message, Logo, Alarm, Room Controls or None) and **Bottom left 1–3** / **Bottom right 1–3** (Logo, Alarm, Room Controls or None; 1 is the very corner). You choose the order in each corner. One place per item: picking an item for a slot moves it there, and whatever was in that slot comes off. Empty slots close up.
- **Clock position** is Over photo, Above photo or Not shown, and reads **In the stack (Card N)** when a Card holds the clock.
- Upgrading sets the slots from the old positions (ties and numbers 6–7 keep their order), so every screen looks the same. Screensaver files from before 0.6.8 import the same way. Automations that set Weather / Calendar / Message / Logo / Alarm / Controls position need the slot selects now.
- New **Card layout** sensor ("3 cards · 2 corners"), with where each item is as attributes.
- Without an alarm panel the Alarm keeps its place: if something takes its spot, it moves to the next free corner spot.
- **Clock fixes:** the weather icon in the clock grows and shrinks with **Clock size**, and the Message board starts under the clock's real height, so a big clock no longer covers the board's header.
- **Clear sample messages** button (Screensaver Editor).
- Dashboard v5.9: a **Card layout** page (Card Stack, Bottom Corners, Clock, Card Look; Card look renamed), a **Messages** section on the Screensavers tab (Message, Message look, Header & footer) with a full-width Background & photos tile, **Room & Alarm Controls** renamed, item pages show where each item is with a button to Card layout, Sample Messages and Clear sample messages on the Message page, and **Paired Tablets** with their addresses on Access & Pairing (and an Address column on Screensavers & Tablets).

## 0.6.7
- **Bottom left / right corner** for Logo, Alarm and Controls (replacing Bottom corner and Bottom of cards): the screen's own corners, with or without cards, so the Controls button can go right even with no cards. Items in the same corner sit side by side with their bottoms lined up, from the corner inward: Controls, Alarm, Logo. On the card side, the card stack stops above them. Existing settings move over by themselves (Bottom corner → the photo side's corner, Bottom of cards → the card side's), so screens look the same; automations that set these by name need the new names.
- **Clock position › Above photo:** the clock gets its own band and the photo shrinks to fit under it, so the clock never covers a photo.
- **Clock size** (50–200%): the time, date and clock weather together. **Clock date**: show or hide the date.
- **Message card always:** with no message, the message card stays in the stack with its template's look (colors, header and footer pictures, e.g. a logo); messages fade in over it and back.
- Screensaver files from before 0.6.7 import with their corners moved over too.
- Dashboard v5.8: Show the date, Clock size and Message card always, and notes for the new choices.

## 0.6.6
- **Uploading is in the 📚 Catalog only:** the preview pages' Upload buttons are gone; the bar is Files: Export · Import · 📚 Catalog. The Catalog uploads and picks pictures, and no longer deletes anything (photos included).
- **Manage catalog** (Management › Files › **Open manage catalog**): a one-use link, made when you press the button, that must be opened within 5 minutes and stops working once opened (a bookmarked or forwarded link is no use). There: upload, tick pictures or photos, **Select all**, and **Move to Trash**.
  - Headers and footers that come with the integration can't be deleted (Built-in).
  - Headers, footers and logos a screensaver or template uses can't be deleted (In use: who).
  - Photos in a folder a screensaver rotates through can only be deleted with **Allow deleting photos from folders a screensaver uses** ticked.
- **Trash:** deleted pictures go to a hidden Trash (`/media/.screensaver_trash`); photos to a hidden `.screensaver_trash` folder inside their own photo folder (on a NAS too, so it's a quick move). The Manage catalog's Trash tab can **Restore** (a taken name gets " (2)") or **Delete forever**. Anything in Trash longer than **Trash keep days** (30, 7–90) is deleted for good. **Empty trash** needs its confirm switch. Removing the integration leaves Trash alone and says where it is.
- Dashboard v5.7: a **Files** page on Management, and every note now says to upload in the 📚 Catalog.

## 0.6.5
- **Online calendars** (Management › Calendars): type a name, paste a calendar link (.ics or webcal://, like Google's Secret address in iCal format) and press **Add online calendar**. It sets up Home Assistant's Remote Calendar for the link and adds the calendar to the screensavers' list, without a restart. A link that can't be used says why (needs a sign-in, can't be reached, not a calendar feed). The link is kept hidden: dots in its box, never in Status, cleared once added. **Remove online calendar** deletes one again.
- Online calendars added here are read every 15 minutes (Remote Calendar on its own reads a link once a day).
- **Online calendars** switch on Dashboard Management (on to start with) shows or hides this and allows it.
- Dashboard v5.6.

## 0.6.4
- **Show pairing codes** (Dashboard Management, on by default): the tablets waiting to pair are listed as Address · Code · Waiting on Access & Pairing and on Screensavers & Tablets (Waiting to Pair), and picking a request under **Request** fills in its code. Pair by address with a stack of tablets, or from off site without seeing the screen. Turn it off for a client to keep codes only on the tablets.
- Dashboard v5.5.

## 0.6.3
- **Deleting the integration cleans up after itself:** its saved settings and templates, the pairing records, the photo cache (the resized copies, which can be several GB), its repairs and the pairing notification are removed, so nothing is left behind and a later install starts fresh. Your own files in /media stay: the photos, Screensaver Logos and Screensaver Images.
- README: a **Client setup (quick start)**, and screenshots of the Management tab, its Screensavers & Tablets and Access & Pairing pages, and the Dashboard Management device.

## 0.6.2
- **Access mode and Photo size need a confirmation** on the Management tab: pick what to change to, turn on **Access mode confirm** / **Photo size confirm** (off again after a minute), then press **Access mode apply** / **Photo size apply**. The dashboard warns that Access changes every screen at once, and that a new photo size makes every copy again.
- **Fewer restarts:** calendars, alarm icons, changing from one alarm panel to another, photo library, photo size, dashboard pairing and renaming a screensaver now apply without restarting the integration (from Configure too). Access mode, adding or removing a screensaver, pairing or unpairing a tablet, and adding or clearing the alarm panel still restart it (devices or entities come and go).
- **Renaming a screensaver renames its entity IDs**: `select.screensaver_hall_background` becomes `select.screensaver_main_hall_background`. Automations that use the old IDs need updating.
- The Screensaver Editor's pairing entities always exist now, and are unavailable while dashboard pairing is off.
- Dashboard v5.4: the confirm switch and Apply button under Access mode and Photo size, with a "Now: … → …" line.

## 0.6.1
- **Dashboard Management** device (was Dashboards): every Management toggle in one place, with IDs like `switch.dashboard_management_remove_tablet`. On upgrade the old `switch.dashboards_*` IDs move to the new ones and keep their on/off.
- **Tablet access and pairing:** one switch that shows the Access & Pairing page and allows pairing from the dashboard (the same setting as Configure > Access > Allow dashboard pairing). Replaces Management's Dashboard pairing switch and the old access section switch.
- **Remove screensaver** and **Remove tablet** switches hide those parts of Screensavers & Tablets.
- **Screens** pick list with **Page reload** and **Photo next** (Screensaver Management): all screens, a screensaver's screens, or one tablet.
- **Status** says which page a change belongs to (`page`, `at`), so each Management page shows only its own message, for 5 minutes.
- Dashboard v5.3 (built-in and `screensaver_dashboard_full.yaml`): one tile per page, Screensaver Link, New screensaver tile, Reload / Next photo, no Add rooms or duplicate tiles, Pairing parts only in Pairing mode.

## 0.6.0
- **Built-in Screensaver dashboard** in the sidebar (`/screensaver-dashboard`): read-only, comes with the integration, so every update brings the newest version. It's dashboard v5.0: Message Templates, Screensavers and the new Management tab.
- **Fail-safe:** if Home Assistant ever stops the dashboard from loading, the integration and screensavers keep running, a Repair explains how to paste it by hand, and the Dashboard sensor shows Failed. **Get YAML** (`/api/ha_local_screensaver/dashboard.yaml`, home network only) gives the same dashboard as a paste-ready file.
- **Screensaver Management** device (fixed IDs like `select.management_access_mode`): calendars (add/remove, Add room from calendar), alarm panel and an icon per mode, photo library, photo size, rescan, cache rebuild, nightly rescan and time, Open/Pairing, dashboard pairing, deny/clear waiting tablets, pair a tablet, unpair, what each tablet shows, rename screensaver, and remove screensaver behind **Remove confirm** (turns off by itself after a minute). Lists and counts for each, plus a Status sensor with the last change.
- **Dashboards** device: a switch for each Management section (hide Access & Pairing from a client, for example) and **Sidebar dashboard**. These are configuration entities, so they're not on the Management tab.
- Dashboard v5.0 (also in `screensaver_dashboard_full.yaml` for pasting by hand): the Management tab and its pages.

## 0.5.13
- **Preview cards** switch on the Message Templates device (`switch.message_templates_preview_cards`): turn it on and the Template preview page also shows a sample calendar card (agenda style, made-up venue events) and the Room Controls button, drawn in the template's **Card look**, so you can see what Dark, Light and Match background do with that template. Off shows just the message. It's a preview setting only; no screen changes.

## 0.5.12
- **Fix: the Template preview page showed no header or footer pictures in Pairing mode.** Its picture requests didn't carry the preview link's key, so Home Assistant refused them on a computer that isn't a paired tablet. (The Catalog and the Screensaver Editor's preview page weren't affected.)
- A photo that can't be opened safely (a broken file, or one with far too many pixels) gets a clear message on Upload photos ("That file isn't a photo that can be read.") instead of a server error, and its Catalog thumbnail falls back to the photo itself.
- README: the preview page's buttons by their current names (Files: Export / Import, Upload, Catalog), the newer Screensaver Editor and Message Templates entities in the entity table, and fresh preview page screenshots.

## 0.5.11
- **Fixed entity IDs for dashboards.** The Screensaver Editor's and Message Templates' entity IDs no longer carry the install name: `select.screensaver_editor_background` and `select.message_templates_template` on every install, named or not, so one dashboard fits all. On upgrade their IDs move to the fixed ones, including IDs renamed by hand (the Default, screensaver and tablet devices keep theirs).
- **Template for all screens** on the Message Templates device: the Default's Message template, with a fixed ID for dashboards.

## 0.5.10
- **New template, the same way as New screensaver**: **New template name**, **New template start** (Start fresh, or Copy of the template being edited) and a **Create template** button on the Message Templates device; the editor opens the new template.
- **Template status** sensor: Saved, Unsaved changes or Not saved yet, with `unsaved`, `created`, `new_name` and `new_name_error` (like the Screensaver Editor's Status).
- The Template preview page's buttons sit at the bottom center, like the Screensaver Editor's.
- The **Files:** and **Upload:** labels on the preview pages stay readable on light backgrounds.

## 0.5.9
- **Catalog page**: browse every picture without scrolling pick lists. Open it from the preview page (📚 Catalog) or the dashboard.
  - **Headers & footers**: grouped by category (your own under Yours, first), a search box, each drawn on your background in your header color (or its own colors). Tap **Use as header** / **Use as footer** (unsaved until Save). **Upload a picture** adds one.
  - **Logos** (Screensaver Editor): **Use as logo**, **Upload a logo**.
  - **Photos** (Screensaver Editor): the photo folder's photos as thumbnails, any library folder. **Upload photos** (shrunk to the Photo size) and **Remove** (deletes the photo from the folder, after a check).
- **Preview page buttons renamed and grouped**: **Files: Export / Import** and **Upload: Photos / Logo / Header / Footer** (templates: Header / Footer), plus **📚 Catalog**.

## 0.5.8
- **Calendars scale to big venues.** Each screen keeps a list of calendars instead of a switch per calendar: **Calendar show add** and **Calendar show remove** pick lists plus a **Calendars shown** sensor on the Default, every screensaver and the Screensaver Editor. Every screen shows the same calendars as before the update.
- **Configure → Screensaver calendars**: pick a screensaver and tick its calendars. **Set calendars** action for automations.
- **Configure → Add rooms from calendars**: one screensaver per room calendar, named after it, showing just that calendar in Now and next.
- **Colors** follow each screen's own order (its first calendar gets the first color), instead of the order across the whole install.
- Calendars added in Configure start on for the Default only while it shows none.
- **Add photos from the preview page**: the Screensaver Editor's preview page has **Add photos** (several at once). Each photo is turned upright, shrunk to the install's Photo size and saved as a JPEG in the edited screensaver's photo folder (only that copy is kept; a taken name gets " (2)"), then the folder is rescanned. No NAS or share needed. JPG, PNG and WebP, up to 40 MB each.
- **Create screensaver**: **New screensaver start** (Start fresh, or Copy of the screensaver being edited) and a **Create screensaver** button on the Screensaver Editor, for a one-button New screensaver page. The Status sensor adds `created` (the one just made), `new_name` and `new_name_error` (the typed name, or why it can't be used).
- **Upgrade note:** the Calendar show *name* switches are removed (Calendar show reset is now **Calendars reset**). Automations that flipped them can use Calendar show add / remove or the Set calendars action.

## 0.5.7
- **New screensavers from the dashboard**: type a **New screensaver name** on the Screensaver Editor, then **Add screensaver** (follows the Default) or **Save as new screensaver** (a copy of what's in the editor, unsaved changes included; the screensaver being edited isn't changed). The integration reloads for a few seconds and the editor opens the new one. Removing a screensaver stays in Configure.
- **Sample messages**: up to 3 sample messages on the Screensaver Editor (title, content and template each). The preview link and Preview on tablets rotate through them instead of the real messages; the screens never show them.
- **Upload pictures from the preview pages**: **Upload logo / header / footer** on the Screensaver Editor's preview page and **Upload header / footer** on the Template preview page. The picture is saved in Screensaver Logos or Screensaver Images (a taken name gets " (2)"; nothing is replaced) and picked in the draft, unsaved until Save.
- **Pair tablets from the dashboard** (Pairing mode): a new Configure > Access toggle, **Pair from the dashboard**, adds **Pairing waiting** (how many tablets show a code, with their addresses; never the codes), **Pairing code**, **Pairing tablet name**, **Pairing screensaver**, **Pair tablet** and **Pairing clear requests** to the Screensaver Editor. Off by default. Five wrong codes pause it for 5 minutes. Unpairing stays in Configure and on the Tablet devices.
- **Background colors swap** button on the Screensaver Editor and Message Templates devices: Color 1 and Color 2 trade places (waits for Save).
- **Template discard changes** button on the Message Templates device: back to the template's saved look.
- **Background style**: **Diagonal left to right** (was Diagonal; set on upgrade) and new **Diagonal right to left**. Older template and screensaver files with Diagonal still import.
- **Message rotate** is a slider and tops out at 1 minute (3–60 seconds). A longer setting becomes 60 on upgrade.
- The preview pages' buttons sit at the bottom center (Screensaver Editor), with messages above them.
- The Screensaver Editor no longer has Offline repair after (it's on each screensaver's device in Open mode, each Tablet device in Pairing mode).

## 0.5.6
- **Screensaver Editor**: a new device for dashboards that edits any screensaver (or the Default) from one set of entities. Pick a screensaver, change its settings, then **Save**. Only the settings you changed become the screensaver's own; the rest keep following the Default. **Discard changes**, **Reset to default**, a **Status** sensor (unsaved changes, own settings), **Preview on** (a screensaver's tablets show the unsaved changes for 2 minutes) and a **Preview link** that shows the whole screensaver with the unsaved changes, live. The message text and end time still change right away. Photo next, Page reload and Offline repair after act on the picked screensaver.
- **Screensaver export and import**: **Download settings** / **Import settings** on the editor's preview page, and Configure > **Export a screensaver** / **Import a screensaver**. The file carries the look and layout plus the logo, the Message template and custom images; photo folder, calendars and the message stay behind. Weather uses the same entity, else the install's only one, else keeps the current one (and says so).

## 0.5.5
- **Template export and import.** Managers: the Template preview link page has **Download template** (a `.template.json` file to email) and **Import template** (loads into the editor, unsaved until Template save; a file with several templates asks which one). Admins: Configure > Message templates > **Export a template**, **Export all templates** (a copy-and-paste `HALS1:` code plus a download link) and **Import templates** (paste a code or file text, pick which to add). Custom header/footer images travel inside the file; starter images by name. Imports never replace a saved template (a taken name gets " (2)") or an existing image.
- **The rotation dots stay put**: fixed at the bottom of the message area instead of moving with the message. A footer At the bottom sits above them.
- **README**: new screenshots, a gallery of all 29 starter templates (thumbnails open the full picture), and a header and footer gallery by category.

## 0.5.4
- **Message image 2 footer position**: **Under the message** (new default: right under the content, the same gap as between the header and the title, so the header, title, content and footer read as one group) or **At the bottom** (as before). Part of templates; the starter templates use Under the message.
- **Footer color off follows the header**: the footer is drawn in the header's color (with the header's color off too, or no header, the images' own colors).
- **Message card style: Rotate**: the message card can show a small Message board, one message at a time, with each message's template look (background, header, footer, fonts, colors), in a fixed 3:2 card so the cards below don't move. Uses Message rotate and Message fade. **List** (all messages, as before) stays the default.

## 0.5.3
- **No font swap at the end of a fade.** The fonts every message uses are loaded as soon as the messages arrive, and the fade waits for the next message's fonts before fading back in (at most 2 seconds), so text never switches fonts or resizes on screen.

## 0.5.2
- **The title always lands in the same spot.** The header sits above it and the content below it, so a message with or without content, header or footer (or the Controls button) no longer moves the title. The footer sits at the bottom on its own.
- **Message height** (0–100, default 47: just above the middle) sets where the title sits. Part of templates; applies to every message, including the Default message.
- **Message fade** (0–3 seconds in 0.1 steps, default 0.8): the background crossfades (no flash), and the header, footer and message fade out and in together. A header or footer that stays the same doesn't blink. The board fades in and out when messages start and end. Cards and the Controls button change color softly.
- **Card look in templates**, plus a new **Match background** choice (light cards on a light background). Starter templates: Light for Wedding, Baby Shower, Spring, Kids' Party, Meeting (light), Welcome and 4th of July (light); Dark for the rest (filled in on upgrade without touching your changes). On photos the screensaver's own Card look is used.

## 0.5.1
- **29 starter templates**, added once at setup and named by category: Event (Anniversary, Awards Night, Baby Shower, Birthday, Game Night (sports), Game Night (video games), Graduation, Kids' Party, Live Music, Memorial, Sports Banquet, Wedding, Western Night), Holiday (4th of July, 4th of July (color), 4th of July (light), Christmas Trees, Diwali, Fall Harvest, Halloween, Hanukkah, Lunar New Year, New Year, Spring) and Venue (Closed, Logo, Meeting (dark), Meeting (light), Welcome). A template you've changed is never overwritten; one you remove isn't added again.
- **Screensaver logo** as Message image 1 header: each screensaver's own Logo source, in its own colors (used by Venue - Logo and Venue - Welcome).
- **Controls position: Bottom of cards**: the Room Controls button in the screen's corner under the cards, with the same look as Bottom corner.
- **Header before footer**: Message header / footer are now **Message image 1 header** and **Message image 2 footer** (with their color and size), so the header settings come first on the device page. Entity IDs follow the new names once on upgrade.
- Two full-color images: Holiday - 4th of July bunting (color) and Border - Stars (color).
- The Photo cache size sensor's `cached_photos` counts photos only (not logo and header images).

## 0.5.0
- **Message templates.** Named looks for the Message board (background colors and style, title/content fonts and colors, size, align, header and footer with sizes and colors), shared by every screensaver.
  - **Configure > Message templates** (admins): Add, Change, Remove, with a test link to see the template before saving.
  - **Message Templates device** (managers, on a dashboard): Template (pick one or New), Template name, the look entities, **Template preview link** (any browser on the home network, follows the changes live), **Template preview on** (a screensaver's tablets show it for 2 minutes), **Template save** and **Template save as new**. No delete on the dashboard.
  - **Message template** pick list on the Default and each screensaver (next to Background).
  - **Per calendar event**: a `template: Name` line in the description (hidden) shows that event with that template; the look changes with each message as they take turns.
- **152 starter headers and footers** (original one-color art) copied into `/media/Screensaver Images` once at setup, named `Category - Name` so the pick lists group them: Border, Holiday, Event, Sports, Animal, Western, Geek, Fantasy, Hero, Outdoors, School, Farm, Music, Season, with a matching footer per category. Never overwrites a file; a deleted one isn't copied again.
- **Message header color** and **Message footer color** (color wheels, default gold): one-color images are drawn in that color; off = the image's own colors. Images picked before 0.5.0 keep their own colors.
- Message header / footer pick lists show names without the file type.
- New device **Message Templates** with its own entities.

## 0.4.10
- **Black and dark colors.** On the color wheels the brightness slider now sets how dark the color is (black: pick white, slide brightness to the bottom). Automations: `rgb_color` sets an exact color.
- **Message color 2 content**: a color wheel for the content line; off (default) = the title's color.
- **Card look Light** now also gives the Controls button the light look.
- **Background**: Photos, Message board or **Color** (was Solid color). **Background when no message** (was Message when none, now next to Background): **Photos** (new default), **Color** (was Header and footer only) or Default message. Background Message board + When no message Photos: messages and calendar events take over the screen, the slideshow comes back when there are none.
- **Renamed so title and content sit side by side**: Message text 1 title / 2 content, Message default 1 title / 2 content, Message font 1 title / 2 content, Message color 1 title / 2 content. Entity IDs follow the new names (renamed once on upgrade).

## 0.4.9
- **Color wheels.** **Background color 1**, **Background color 2** and **Message color** are now lights (Configuration section), so HA shows its color wheel. Background color 2 off = one color. Replaces the 0.4.8 color text boxes.
- **Background style**: Radial (default), Top to bottom, Diagonal or Solid, replacing Background fill. One color: the 0.4.8 shading (Radial looks exactly as before). Two colors: color 1 to color 2.
- **Message title** and **Message content** for the quick message, and **Message default title** / **Message default content**, replacing the `|` split (0.4.8 text with `|` is split on upgrade). Either line alone works.
- **Message content font** (Same as title by default); Message font is now **Message title font**.
- Calendar message descriptions: formatting from Google removed, line breaks kept, up to 500 characters.

## 0.4.8
- **Message board.** New **Background** pick list: Photos (default), **Message board** (the active messages large and centered in place of the photos; several take turns with dots) or **Solid color** (no photos).
- **Message font**: Standard or one of 10 bundled fonts (Great Vibes, Dancing Script, Playfair Display, Tinos, Lora, Montserrat, Inter, Comic Neue, Bebas Neue, Caveat), also used in the message card. **Message size**, **Message align**, **Message color**, **Message rotate**. Long messages shrink to fit.
- **Background color** (#hex or a name) and **Background fill** (Gradient or Solid).
- **Message header** and **Message footer** images from the new `/media/Screensaver Images` folder, with sizes; cached like logos. The Default's Photo share sensor has `images_share`.
- **Message when none**: Header and footer only, Photos, or **Message default**.
- A quick message can have a smaller second line: `Big line | small line`.
- On a light background color the clock over the photo takes the message color, without its shadow.
- **Card look**: Dark (default) or Light glass cards.

## 0.4.7
- **Large logos work.** Bitmap logos are shrunk into the cache to fit 2400 × 800 px (shape and transparency kept). Very large images (print artwork) are allowed, big JPEGs are decoded at a reduced size, and CMYK, palette and 16-bit images are converted. SVGs are used as they are.
- **Logo style: Shadow, Darker shadow, Glow** — the clock's looks on the logo itself, with no card. Logo style is now None, Shadow, Darker shadow, Glow, Dark card or Light card.
- Logo source has an `error` attribute that says why a logo can't be shown (e.g. "couldn't read the image").

## 0.4.6
- **Logo source** pick list: None or an image in `/media/Screensaver Logos` (made at setup; add logos over the Samba share, they show after the next photo rescan). Replaces the Logo file text box; a logo set by path in 0.4.5 is copied into the folder and picked. The Default's Photo share sensor has the folder's share path (`logos_share`). The folder is never offered as a photo folder.
- **Settings order on the device page.** Each topic's position comes first, then size, source, style and text in the same order: Calendar range (was Calendar days), Calendar show *name* (was Calendar *name*), Clock time 24-hour (was Clock 24-hour), Logo style (was Logo backing), Weather source (was Weather entity), Weather style (was Weather card).
- **Card side** and **Card width** moved to the Controls section.
- Existing installs keep their entity IDs (only the names change); new installs get IDs from the new names.

## 0.4.5
- **Card positions.** Every item has one position pick list: Not shown, its special place, or 1–7 in the card stack: **Clock position** (Over photo), **Logo position** (Bottom of cards), **Weather position**, **Calendar position**, **Message position**, **Alarm position** (Bottom corner), **Controls position** (Bottom corner). Ties sit in the order Clock, Logo, Weather, Calendar, Message, Alarm, Controls. Card side stays.
  - Replaces Clock visible, Calendar visible, Alarm visible, Controls visible, Card order and Weather card's Off choice. Your settings carry over (e.g. Calendar on top = Calendar 1, Weather 2; Top of cards = Clock 1; Card stack = 7).
- **Messages**: **Message text** with optional **Message ends**, and **Message calendar** (any HA calendar, e.g. Google). A screensaver shows its own messages, then the Default's. No active message = no card.
- **Logo**: **Logo file** (image under /media, cached), **Logo size**, **Logo backing** (None, Dark card, Light card), shown as a card or under the cards at the outer edge.
- **Calendar style**: Agenda or **Now and next** (now or "Available until …", next, the rest of today; header shows the screensaver's name).
- **Photo sync**: every tablet on a screensaver shows the same photo at the same moment, using HA's clock. Photo next on the screensaver moves them all; a tablet's own Photo next is unavailable while synced.
- **Offline repair after** on each tablet (Open mode: each screensaver), default 30 minutes, 0 = never: Settings → Repairs lists screens that stopped checking in.
- **Clock 24-hour** switch.
- **Download diagnostics** for remote troubleshooting (no pairing secrets).

## 0.4.4
- **Repair: a screen is waiting to pair.** In Pairing mode, a screen that has shown its code for more than 5 minutes is listed in Settings → Repairs with its address and how long it has waited. Clears by itself once it's paired, stops asking, or Pairing clear requests is pressed.
- **Address** sensor on each tablet: the address it last checked in from, updated when it changes (e.g. a new DHCP lease). Attributes `paired_from` and `changed`. Pairing still doesn't depend on the address.
- **Fully Kiosk Remote Link** sensor on each tablet: `http://ADDRESS:2323` (Fully's Remote Admin). The tablet device's Visit link opens it.
- With the **Fully Kiosk Browser** integration set up, each paired tablet is matched to its Fully device by address and shows **Connected via** that device. The devices stay separate.
- Open mode: each screensaver's **Last seen** has an `addresses` attribute with the screens showing it in the last minute.

## 0.4.3
- **Photo order** select (Default and every screensaver, follows the Default, with a reset button): **Random** (default), **Sequential, continue** (A to Z; each tablet picks up after the last photo it showed) or **Sequential, from start** (A to Z from the first photo every time the screensaver opens). Sorted by folder path, then name, case-insensitive, with numbers in number order. Photo next follows the order.

## 0.4.2
- **Clock weather** switch (off by default): the weather icon, in color, and the current temperature next to the time, in the clock's font. The icon gets a shadow matching each clock style so it reads over bright photos. Works in every clock style, over the photo or in the card stack, and with the weather card off.
- **Weather card** select: Current and forecast (default), Current, Forecast, or Off. Forecast is one row starting with Today. Replaces the **Weather visible** and **Weather current only** switches; your settings carry over (Weather visible off → Off, Weather current only on → Current).
- The weather repair also appears when Clock weather is on and a screensaver has no weather.
- **Photo library** (Configure → Photo library): browse `/media` one folder at a time, then confirm the path. The **Photo folder** list only shows the library and its subfolders, and the folder scan no longer walks the whole NAS. Starts as `Screensaver`; folders already picked outside it keep working.
- **Photo folder path** text box on the Default and every screensaver: shows the picked folder to copy, or type any folder under `/media`. Shares the Photo folder's reset button. A folder in use that can't be read shows in **Settings → Repairs**.
- **Photo share** sensor (diagnostic): where to copy photos for that screensaver's folder, e.g. `\\homeassistant.local\media\Screensaver` (Samba share add-on), or the NAS share when the folder is on network storage.
- **Nightly rescan** switch and **Nightly rescan time** on the Default device (on, 3:00 AM by default) for the whole install.
- Moved to the device page's **Controls** section: Photo folder, Photo folder path, Nightly rescan and its time, and **Reset all to default**.
- New sleet icon (rain and snow together).

## 0.4.1
- **Weather current only** switch (Default and every screensaver, off by default): shows just the current weather and today's High/Low, without the 5-day forecast, so the weather card is shorter. Follows the Default, with a reset button when changed.
- **Screensaver address** sensor on the Default and every screensaver: the exact address to copy into Fully's screensaver URL, built from HA's local network address (so the real port is used). Open mode shows each screensaver's own `?screensaver=` address; Pairing mode shows the plain address.

## 0.4.0
- **Screensavers and tablets.** What used to be a "tablet" is now a **screensaver** (a named setup, usually one per room). A **tablet** is a physical screen: in Pairing mode it gets its own device when paired, and you pick its screensaver there.
  - Configure: **Add screensaver** / **Remove screensaver** (were Add/Remove a tablet).
  - Pairing mode: every tablet uses the plain address `…/ha_local_screensaver/`. **Pair a tablet** asks for the code, a tablet name and the screensaver it shows. Change **Screensaver** on the tablet device to move it; no change in Fully needed.
  - Open mode: the address picks the screensaver, `?screensaver=gallery_1` (the old `?tablet=` still works).
  - Tablet devices: Screensaver, Page reload, Photo next, Page showing, Last seen, Paired, Pairing unpair (these moved off the screensaver devices in Pairing mode).
- **Device names** group together: **Default Screensaver *install name***, **Screensaver *name***, **Tablet *name***. New **Install name** at setup and under Configure.
- **Per-setting following.** A screensaver follows the Default for every setting except the ones changed on it. Each changed setting gets a **"*Setting* reset"** button, plus **Reset all to default**. The **Custom settings** switch is gone. New action **ha_local_screensaver.reset** for automations.
- **Per-screensaver calendars.** Each calendar picked in Configure gets a switch on every screensaver (**Calendar *name***), with one **Calendar reset**. New calendars start on for the Default and off where a screensaver picked its own. Each calendar keeps one color everywhere.
- **Controls button** for venues, e.g. "Gallery Controls", in the bottom corner next to the alarm or in the card stack: **Controls visible** (off by default), **Controls position**, **Controls text** (empty = "*Screensaver name* Controls"; "Room Controls" on the Default).
- **Weather:** the Default's Weather entity is filled in when HA has exactly one weather entity ("Automatic" is gone). With none, several, or a removed one, **Settings → Repairs** says which screensavers have no weather.
- **New defaults** for new installs: Photo corner radius 3.5 %, Photo edge fade 2 %, Photo size 4K.
- Fixed "Translation error: INVALID_TAG" on the Add a tablet screen, and Configure → Alarm text that still said "Show alarm".
- **Upgrade from 0.3.x:** tablets become screensavers with the same settings (a Custom one keeps only what differs from the Default). Paired tablets become tablet devices showing their screensaver and keep working with their old address and cookie. Manual device names are cleared (the Default's becomes the Install name) and **entity IDs are renamed** to follow the new device names:
  - `select.hall_screensaver_card_side` → `select.screensaver_hall_card_side`
  - `select.screensaver_default_card_side` (or your renamed Default, e.g. `select.screensaver_unimatrix_card_side`) → `select.default_screensaver_unimatrix_card_side`
  - Pairing mode: `binary_sensor.hall_screensaver_page_showing`, `sensor.hall_screensaver_last_seen`, `binary_sensor.hall_screensaver_paired`, `button.hall_screensaver_pairing_unpair` → `…tablet_hall_…`
  - `switch.*_custom_settings` is removed.
  Update dashboards, automations and scripts that use the old IDs.

## 0.3.6
- **Alarm icons drawn without SVG masks.** On some Android tablets (Fully Kiosk's WebView) the symbol (house, lock, moon…) didn't show and the shield was plain. Each icon is now one shape with the symbol punched through, so it looks the same everywhere.

## 0.3.5
- **Photo edge fade** and **Photo corner radius** are now sliders: 0–15 % of the photo's shorter side, in 0.5 steps. 0 is the default for both (hard, square edges). About 3.5 % corner radius matches the cards; 10 % fade is a soft fade.
- They replace **Photo edges** (Hard/Medium/Soft), **Photo edge fade medium / soft** and **Photo corners** (No radius/Medium/Strong). Those entities are removed on upgrade, and every device starts at 0, so set the sliders again after updating.

## 0.3.4
- **Entities renamed so each topic groups together** on the device page (HA sorts A–Z): Alarm…, Calendar…, Card…, Clock…, Pairing…, Photo…, Weather…, Page…
  - Show clock / weather / calendar / alarm → **Clock / Weather / Calendar / Alarm visible**
  - Agenda days → **Calendar days**; Weather → **Weather entity**
  - Medium / Soft edge fade → **Photo edge fade medium / soft**
  - Rescan photos → **Photo rescan**; Rebuild photo cache → **Photo cache rebuild**; Photo rescan (sensor) → **Photo rescan status**
  - Next photo → **Photo next**; Reload page → **Page reload**; Showing → **Page showing**
  - Clear pairing requests → **Pairing clear requests**; Unpair → **Pairing unpair**
- **Rounded corners now fade smoothly** with Medium or Soft edges. Before, the fade stopped at the curve and left a sharp outline.
- **Entity IDs are renamed to match on upgrade.** IDs you changed yourself are left alone. Update any dashboards, automations or scripts that use the old IDs.

## 0.3.3
- **Metallic alarm icons** matched to the cards: the state color with soft brushed-metal shading and a thin satin rim in the cards' greys. Arming and Pending are now a filled amber shield (still pulsing).
- **Photo edges:** Hard (default), Medium or Soft. Medium and Soft fade the photo's own edges into the blurred background; how much is adjustable per device (**Medium edge fade** 1–10 %, default 3; **Soft edge fade** 5–25 %, default 10; % of the photo's shorter side).
- **Photo corners:** No radius (default), Medium or Strong.
- **Photo cache size** now climbs while a rescan runs instead of jumping at the end.
- README pictures use AI-generated example photos.

## 0.3.2
- **Photo cache redesign.** Photos are copied into a hidden `.screensaver_cache` folder in `/media` by a rescan, and the tablets are only served those copies (works even if the NAS is offline). Big JPEGs are decoded at reduced size, so copying is 3-5x faster.
- **Rescan photos** button (replaces Refresh folder list). The photo folders are only read at HA startup and when it's pressed, so the NAS isn't touched in between; use an automation to pick up new photos. New **Photo rescan** sensor shows progress. **Clear photo cache** is now **Rebuild photo cache**.
- **Configure → Photo size:** 1080p, 1440p (default) or 4K.
- If the photo folder isn't reachable at startup (NAS still waking up), HA retries a few times, and the tablets retry an empty photo list every 30 seconds.
- A calendar or weather hiccup no longer blanks the cards: the tablets keep what they have and try again.
- The page stops checking in while the screensaver is closed, so the Showing sensor stays off.
- AM/PM stays small on browsers that put a narrow space before it.
- Pairing: a code stays valid as long as the tablet shows it (one notification per attempt); one waiting request per device address; a full list drops its oldest request; new **Clear pairing requests** button.
- Minimum Home Assistant version is now 2026.3.0. README says Marketplace instead of HACS.

## 0.3.1
- **Alarm set up in one place:** pick the alarm panel under **Configure → Alarm** (leave it empty for none), then pick icons for its modes on the next screen. Each device now has a **Show alarm** switch instead of its own panel picker, and **Alarm position** stays.
- **Show alarm** and **Alarm position** only appear on the devices once a panel is set; clearing the panel removes them again.
- Upgrading from 0.3.0 moves the panel picked on the devices into Configure, and turns on Show alarm wherever it was showing.
- **New Glow clock style:** no more dark oval behind the clock. The time and date get a soft shadow that follows the letters (about 25 px), so bright photos stay clean.

## 0.3.0
- **Alarm icon.** Pick an alarm panel (**Alarm panel**, Off by default) and where it goes (**Alarm position**): the bottom corner of the photo, on the side away from the cards, or a small card under the weather and calendar with the state written next to it. Both follow the Default/custom rule like every other setting.
- Shield icons for each state: red when armed (Home, Away, Night, Vacation, Custom), blue when disarmed, amber and slowly pulsing while arming or pending, red and flashing when triggered, grey when the panel is unavailable. Display only; the tablet can't arm or disarm anything.
- **Configure → Alarm icons:** pick an icon for each mode your alarm panel actually has (read from the panel's supported modes), e.g. a plain shield for a panel that only has Armed and Disarmed. Choices: shield with house, lock, moon, star or check mark, plain shield, crossed-out shield, or Automatic. Set per panel, so every tablet shows the same icon; colors stay automatic.
- Updates within about 5 seconds of a state change.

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
