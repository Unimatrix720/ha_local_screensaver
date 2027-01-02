/* HA Local Screensaver - Screensaver Studio (0.9.0 beta). An HA sidebar panel (admins only).
   Draws the real screensaver page in a frame the size of the devices that show it, with the card layout on the left
   and the settings of whatever you click on the right. Your changes are your own draft until Save; a screensaver
   someone else is editing opens read-only (Take over to edit it). */
const ITEMS = { clock: "Clock", weather: "Weather", calendar: "Calendar", message: "Message", logo: "Logo",
  alarm: "Alarm", controls: "Room Controls" };
const LABEL_TO_ITEM = Object.fromEntries(Object.entries(ITEMS).map(([k, v]) => [v, k]));
const PRESETS = [
  { id: "tablet", label: "Tablet 16:10", w: 1920, h: 1200, dpr: 1.5 },
  { id: "tv", label: "TV 16:9", w: 1920, h: 1080, dpr: 1 },
  { id: "portrait", label: "Portrait", w: 1200, h: 1920, dpr: 1.5 },
  { id: "phone", label: "Phone", w: 1170, h: 2532, dpr: 3 },
];
const PAGE_IDS = [["clock", "clock"], ["weather", "weather"], ["agenda", "calendar"],
  ["msg", "message", "says"], ["bmsg", "message", "says"], ["bhdr", "message", "look"], ["bftr", "message", "look"],
  ["logo", "logo"], ["alarm", "alarm"], ["ctl", "controls"]];
// 0.9.5 Templates tab: the parts of the board (CSS selectors in the frame) and the setting each opens
const TPL_IDS = [["#bhdr", "header"], ["#bmsg .bt", "title"], ["#bmsg .bs", "content"], ["#bftr", "footer"],
  ["#agenda", "card"], ["#ctl", "card"]];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

class ScreensaverStudio extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.st = null; this.list = []; this.sel = null; this.size = null; this.custom = { w: 1920, h: 1080, dpr: 1 };
    this.open = new Set(); this.busy = false; this.msg = ""; this.openParts = new Set(); this.view = "edit";
  }
  set hass(h) { const first = !this._hass; this._hass = h; if (first) this.start(); }
  get hass() { return this._hass; }
  set narrow(n) { this._narrow = n; this.toggleAttribute("narrow", !!n); }
  connectedCallback() {
    this.beat = setInterval(() => this.heartbeat(), 30000);
    // 0.9.6: the layout follows the Studio's own width (CSS pixels): phone / two columns / three columns
    this.ro = new ResizeObserver(() => this.layoutFor());
    this.ro.observe(this);
    this.toggleAttribute("touch", matchMedia("(pointer: coarse)").matches);
    this.onMsg = e => this.catalogMsg(e); window.addEventListener("message", this.onMsg);
    this.onLeave = e => { if (this.st && this.st.unsaved && this.st.can_edit) { e.preventDefault(); e.returnValue = ""; } };
    window.addEventListener("beforeunload", this.onLeave);
    if (this._hass && this.st) this.heartbeat();      // back on the page: the same draft (0.9.4)
    this.onResize = () => this.fit(); window.addEventListener("resize", this.onResize);
  }
  disconnectedCallback() {
    clearInterval(this.beat); window.removeEventListener("resize", this.onResize); window.removeEventListener("message", this.onMsg);
    window.removeEventListener("beforeunload", this.onLeave);
    if (this.ro) this.ro.disconnect();
    // 0.9.4: the session (your draft) stays when you go to another HA page; the lock lets others in after 3 minutes
    // without this page, and coming back picks the draft up again (the token is kept for this browser tab)
  }
  can(p) { return !!(this.admin || (this.perms && this.perms.has(p))); }        // 0.9.11: "area.level"
  ws(m) { return this._hass.callWS(Object.assign({ type: "ha_local_screensaver/studio" }, this.token ? { token: this.token } : {}, m)); }

  /* 0.10.0b5: Home Assistant's own kiosk state (no sidebar, no menu button) for Studio only people with no
     dashboards. Not the Kiosk Mode add-on: nothing to install. Set each time the Studio opens (it's their home page). */
  kiosk(on) {
    if (!on && !window.__halsKiosk) return;
    window.__halsKiosk = on;
    window.dispatchEvent(new CustomEvent("hass-kiosk-mode", { detail: { enable: on } }));
  }
  meMenu() {
    const me = this.meInfo; if (!me || !me.lock) return "";
    return `<span class="mewrap"><button id="mebtn" class="mebtn" aria-label="${esc(me.name)}: account"><i>${esc((me.name || "?").trim().charAt(0).toUpperCase())}</i><span class="wtxt">${esc(me.name)}</span></button>
      <span id="memenu" class="menu" hidden>${me.password ? `<button id="mepw">Change my password…</button>` : ""}<button id="meout">Sign out</button></span></span>`;
  }
  wireMe() {
    const b = this.$("#mebtn"); if (!b) return;
    const m = this.$("#memenu");
    b.onclick = () => { m.hidden = !m.hidden; };
    const pw = this.$("#mepw"); if (pw) pw.onclick = () => { m.hidden = true; this.myPassword(); };
    this.$("#meout").onclick = () => { if (confirm("Sign out of Home Assistant?")) this.dispatchEvent(new CustomEvent("hass-logout", { bubbles: true, composed: true })); };
  }
  myPassword() {
    const box = this.$("#modal"); if (!box) return;
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>Change my password</h2>
      <label class="f2">Current password<input id="mp0" type="password" autocomplete="current-password"></label>
      <label class="f2">New password<input id="mp1" type="password" autocomplete="new-password"></label>
      <label class="f2">New password again<input id="mp2" type="password" autocomplete="new-password"></label>
      <p class="small" id="mperr"></p>
      <div class="btns"><button id="mpno">Cancel</button><button class="primary" id="mpyes">Change</button></div></div></div>`;
    const $ = id => this.$("#" + id), err = t => { $("mperr").textContent = t; };
    $("mpno").onclick = () => { box.innerHTML = ""; };
    $("mpyes").onclick = async () => {
      if (!$("mp0").value) return err("Type your current password.");
      if ($("mp1").value.length < 8) return err("The new password needs at least 8 characters.");
      if ($("mp1").value !== $("mp2").value) return err("The two new passwords don't match.");
      try {
        await this._hass.callWS({ type: "config/auth_provider/homeassistant/change_password", current_password: $("mp0").value, new_password: $("mp1").value });
        box.innerHTML = ""; this.say("Password changed.");
      } catch (e) { err(e.code === "invalid_current_password" ? "That isn't your current password." : (e.message || String(e))); }
    };
    $("mp0").focus();
  }
  async start() {
    this.shell();
    try {
      const me = await this.ws({ cmd: "me" });      // 0.9.10: only the tabs this login was given
      this.tabset = new Set(me.boxes);   /* 0.9.14: was this.boxes, which hid the boxes() method (preview clicks) */ this.perms = new Set(me.perms || []); this.admin = me.admin;
      this.meInfo = me; this.kiosk(!!me.lock);        // 0.10.0b5: Studio only, no dashboards: the Studio full screen
      if (!this.tabset.size) { this.$("#root").innerHTML = `<div class="empty">Nothing here for your login yet.</div>`; return; }
      if (!this.tabset.has("screensavers") && !this.tabset.has("catalog")) {
        if (this.tabset.has("templates")) { await this.setView("templates"); return; }
        this.renderBare(); await this.setView(["devices", "schedules", "management"].find(b => this.tabset.has(b))); return;
      }
      const r = await this.ws({ cmd: "start" });
      this.list = r.screensavers; this.version = r.version; this.gnew = r.groups_new || {}; this.gauto = r.groups_auto || {};
      const want = sessionStorage.getItem("hals_studio_key");
      await this.load(this.list.find(s => s.key === want) ? want : this.list[0].key);
      if (!this.tabset.has("screensavers")) await this.setView("catalog");
    } catch (e) { this.fail(e); }
  }
  async load(key) {
    this.token = sessionStorage.getItem("hals_studio_token") || undefined;
    let st;
    try { st = await this.ws({ cmd: "open", key }); }
    catch (e) { if (e.code === "expired") { this.token = undefined; st = await this.ws({ cmd: "open", key }); } else throw e; }
    this.token = st.token; sessionStorage.setItem("hals_studio_token", st.token); sessionStorage.setItem("hals_studio_key", key);
    this.sel = null; this.size = null; this.apply(st, true);
  }
  /* 0.9.4: changes go one after another (a quick second change waits for the first instead of being dropped) */
  call(m) {
    const run = () => this.send(m);
    const p = (this.q || Promise.resolve()).then(run, run);
    this.q = p.catch(() => {});
    return p;
  }
  async send(m) {
    this.busy = true;
    try { const st = await this.ws(m); this.apply(st); return st; }
    catch (e) {
      if (e.code === "template_choice") return this.templateChoice(m);
      if (e.code === "expired") { await this.load(this.st.key); this.say("The page had timed out: your changes weren't kept."); return; }
      this.say(e.message || String(e));
    } finally { this.busy = false; }
  }
  apply(st, fresh) {
    const keyChanged = !this.st || this.st.key !== st.key;
    this.st = st;
    if (!this.size) { const g = this.devGroups()[0]; this.size = g ? { ...g } : { ...PRESETS[0] }; }
    this.render(fresh || keyChanged);
    this.refreshFrame();
  }
  async refreshList() {                                // 0.9.4: screensavers added or renamed since the Studio opened
    try {
      const r = await this.ws({ cmd: "start" }); this.list = r.screensavers; this.gnew = r.groups_new || {}; this.gauto = r.groups_auto || {};
    } catch (e) { /* keep the old list */ }
  }
  devSize(d) { return { label: `${d.name}`, w: d.width, h: d.height, dpr: d.dpr || 1 }; }
  /* 0.9.14: one size button per screen size (tablets with the same size share it); a size set by hand keeps its own */
  devGroups() {
    const m = new Map();
    for (const d of (this.st && this.st.sizes) || []) {
      const k = d.override ? "set:" + d.viewer : `${d.width}x${d.height}@${d.dpr || 1}`;
      if (!m.has(k)) m.set(k, { w: d.width, h: d.height, dpr: d.dpr || 1, set: !!d.override, names: [] });
      m.get(k).names.push(d.name);
    }
    return [...m.values()].sort((a, b) => b.names.length - a.names.length).map(g => ({
      ...g, id: `dev:${g.set ? "set:" + g.names[0] : ""}${g.w}x${g.h}@${g.dpr}`,
      label: g.set ? `${g.names[0]} (set)` : g.names.length === 1 ? g.names[0] : `${g.w} × ${g.h} · ${g.names.length} tablets`,
      title: `${g.w} × ${g.h} px: ${g.names.join(", ")}` }));
  }
  async heartbeat() {
    if (!this.token || document.hidden) return;
    try {
      const r = await this.ws({ cmd: "heartbeat" });
      if (r.can_edit !== this.st.can_edit || r.locked_by !== this.st.locked_by || r.note !== this.st.note) {
        const st = await this.ws({ cmd: "state" }); this.apply(st);
      }
      this.refreshList();
    } catch (e) { if (e.code === "expired") this.load(this.st.key).catch(() => {}); }
  }
  say(t) { this.msg = t; const m = this.$("#msg"); if (m) { m.textContent = t; m.hidden = !t; clearTimeout(this.mt); if (t) this.mt = setTimeout(() => { m.hidden = true; }, 9000); } }
  fail(e) { this.shadowRoot.querySelector("#root").innerHTML = `<div class="empty">Couldn't open the Studio: ${esc(e.message || e)}</div>`; }
  $(s) { return this.shadowRoot.querySelector(s); }
  $$(s) { return [...this.shadowRoot.querySelectorAll(s)]; }

  /* ---------------- page frame ---------------- */
  refreshFrame() {
    const f = this.$("#frame");
    if (!f) return;
    const src = this.st.kind === "template" ? `/ha_local_screensaver/?preview=${encodeURIComponent(this.st.token)}&studio=1`
      : `/ha_local_screensaver/?editor=${encodeURIComponent(this.st.token)}&studio=1${this.mview ? "&msgview=1" : ""}${this.mview && this.samples ? "&samples=1" : ""}`;
    if (!f.dataset.src || f.dataset.src !== src) { f.dataset.src = src; f.src = src; return; }
    try { f.contentWindow.pollSettings && f.contentWindow.pollSettings(); } catch (e) { /* loading */ }
    clearTimeout(this.ft); this.ft = setTimeout(() => this.drawPick(), 700);
  }
  layoutFor() {
    const w = this.clientWidth || innerWidth, l = w < 600 ? "phone" : w < 1100 ? "two" : "wide";
    this.style.setProperty("--hl", Math.max(0, Math.round(this.getBoundingClientRect().left)) + "px");   // HA's sidebar
    // 0.9.7: short screens (a phone sideways, a short iPhone, an iPhone Duo open): under 700 px of what you can see
    this.toggleAttribute("short", l !== "wide" && this.visH() < 700);
    if (this.getAttribute("layout") !== l) { this.setAttribute("layout", l); if (this.st && this.$("#right")) this.renderSide(); }
    this.fit();
  }
  visH() { return Math.round((window.visualViewport && visualViewport.height) || innerHeight); }   // without the browser's bars
  fit() {
    const stage = this.$("#stage"), dev = this.$("#device"), f = this.$("#frame"), ov = this.$("#overlay");
    if (!stage || !this.size) return;
    const cw = Math.round(this.size.w / (this.size.dpr || 1)), ch = Math.round(this.size.h / (this.size.dpr || 1));
    const lay = this.getAttribute("layout"), narrow = lay && lay !== "wide", short = this.hasAttribute("short"), vh = this.visH();
    if (this.ro && this._obs !== stage) { this.ro.observe(stage); this._obs = stage; }   // the starter bar changes the room left
    // 0.9.7: the room the size buttons, the hint, the gaps and the frame take (was a guess of 70 px, too small)
    const sz = this.$("#sizes"), hint = this.$("#stage > .hint");
    const cb = this.$("#cbar");                       // 0.9.14: the picker / Save bar is in the content area now
    const used = 24 + (sz ? sz.offsetHeight + 24 : 0) + (hint && hint.offsetParent ? hint.offsetHeight + 12 : 0) + 26
      + (cb && cb.offsetParent ? cb.offsetHeight + 12 : 0);
    const aw = stage.clientWidth - (narrow ? 20 : 60);
    const ah = !narrow ? stage.clientHeight - used : lay === "phone" ? vh * (short ? 0.3 : 0.4) : vh * (short ? 0.5 : 0.42);
    const k = Math.min(aw / cw, ah / ch, 1.5);
    for (const el of [f, ov]) { el.style.width = cw + "px"; el.style.height = ch + "px"; el.style.transform = `scale(${k})`; }
    dev.style.width = Math.round(cw * k) + "px"; dev.style.height = Math.round(ch * k) + "px";
    this.k = k; this.style.setProperty("--ik", (1 / k).toFixed(3));
    // 0.9.7 phone: the settings sheet opens only as far as the bottom of the preview (pinned at the top)
    if (lay === "phone") this.style.setProperty("--sheetmax", Math.round(Math.max(vh * 0.42, vh - stage.offsetHeight - 62)) + "px");
    this.drawPick();
  }
  pageDoc() { try { return this.$("#frame").contentDocument; } catch (e) { return null; } }
  /* 0.9.1: what's under the pointer, by where each part of the screen is (the clock and the corners let touches
     through to the photo on a tablet, so the page itself can't say). The smallest box under the pointer wins. */
  boxes() {
    const d = this.pageDoc(); if (!d) return [];
    const out = [];
    const mv = this.mview && this.st && this.st.kind !== "template";   // 0.9.8 Message view: the board's parts, m_ settings
    for (const [id, item0, part] of (this.st && (this.st.kind === "template" || mv) ? TPL_IDS : PAGE_IDS)) {
      const item = mv ? "m_" + item0 : item0;
      const el = id.startsWith("#") ? d.querySelector(id) : d.getElementById(id);
      if (!el || el.classList.contains("hidden")) continue;
      const r = el.getBoundingClientRect();
      if (r.width < 4 || r.height < 4) continue;
      const cs = d.defaultView.getComputedStyle(el);
      if (cs.display === "none" || cs.visibility === "hidden" || +cs.opacity === 0) continue;
      out.push({ id, item, part, el, x: r.left, y: r.top, w: r.width, h: r.height });
    }
    return out;
  }
  itemAt(x, y) {
    const hit = this.boxes().filter(b => x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h)
      .sort((a, b) => a.w * a.h - b.w * b.h)[0];
    return hit || { item: this.st && this.st.kind === "template" ? "background" : this.mview ? "m_background" : "screen", el: null, part: null };
  }
  rectOf(el) { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; }
  drawPick() {
    const ov = this.$("#overlay"); if (!ov) return;
    ov.querySelectorAll(".pick").forEach(n => n.remove());
    let el = this.selEl && this.selEl.isConnected ? this.selEl : null;
    if (!el && this.sel) el = this.findEl(this.sel);
    const d = this.pageDoc();
    const r = el ? this.rectOf(el) : ((this.sel === "screen" || this.sel === "m_background" || (this.sel === "background" && this.st.kind === "template")) && d ? { x: 0, y: 0, w: d.documentElement.clientWidth, h: d.documentElement.clientHeight } : null);
    if (!r) return;
    const b = document.createElement("div");
    b.className = "pick" + (el ? "" : " whole") + (el && r.y < 44 ? " under" : "");   // 0.9.8: near the top, the name goes under the box
    Object.assign(b.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" });
    const slot = this.slotOf(this.sel);
    b.innerHTML = `<span>${esc(this.itemName(this.sel))}${slot ? " · " + esc(slot.label) : ""}</span>`;
    ov.appendChild(b);
  }
  findEl(item) { const b = this.boxes().filter(x => x.item === item && !x.part).sort((a, c) => c.w * c.h - a.w * a.h)[0]; return b ? b.el : null; }
  itemName(i) { const s = this.st && [...this.st.sections, ...(this.st.msections || [])].find(x => x.id === i); return s ? s.title : ITEMS[i] || i; }
  slotOf(item) {
    const L = this.st.layout, lbl = ITEMS[item]; if (!lbl || !L) return null;
    if (item === "message" && (this.field_("background") || {}).value === "Message board") return null;   // full screen
    return [...L.cards, ...L.corners.left, ...L.corners.right].find(s => s.item === lbl) || null;
  }
  field_(name) { for (const s of this.st.sections) for (const p of s.parts) for (const f of p.fields) if (f.field === name) return f; return null; }
  /* Where a drop would go: { kind, label, run } or null */
  dropFor(item, p, t) {
    const L = this.st.layout, d = this.pageDoc(); if (!d) return null;
    const W = d.documentElement.clientWidth, H = d.documentElement.clientHeight;
    const lbl = ITEMS[item], from = this.slotOf(item), corner = ["logo", "alarm", "controls"].includes(item);
    if (t && t.el && t.item !== item && ITEMS[t.item]) {
      const to = this.slotOf(t.item);
      if (to) {
        if (!to.options.includes(lbl)) return { bad: true, label: `${lbl} can't go there` };
        const label = `Put ${lbl} in ${to.label} (${this.itemName(t.item)} moves down)`;   // 0.9.9: push down, no swaps
        return { label, run: () => this.moveTo(lbl, to.slot), el: t.el };
      }
    }
    const side = (this.field_("card_side") || {}).value === "Left" ? "left" : "right";
    const half = p.x < W / 2 ? "left" : "right";
    if (p.y > H * 0.8) {                                         // the bottom corners
      const slots = L.corners[half], free = slots.find(s => !s.item || s.item === "None") || slots[slots.length - 1];
      if (!corner) return { bad: true, label: "Only Logo, Alarm and Room Controls go in the corners" };
      if (from && slots.includes(from)) return null;
      return { label: `Bottom ${half} corner`, run: () => this.call({ cmd: "move", item: lbl, slot: free.slot }), zone: { x: half === "left" ? 0 : W / 2, y: H * 0.8, w: W / 2, h: H * 0.2 } };
    }
    if (item === "clock" && from && half !== side) {
      return { label: "Over the photo", run: () => this.call({ cmd: "clock", value: "Over photo" }), zone: { x: half === "left" ? 0 : W / 2, y: 0, w: W / 2, h: H * 0.8 } };
    }
    const inStack = from && from.slot.startsWith("slot_card_");
    const flipTo = inStack && half !== side ? half : (item === "clock" && !from && half === side ? (side === "left" ? "right" : "left") : null);
    if (flipTo) {
      const v = flipTo === "left" ? "Left" : "Right";
      return { label: `Move the cards to the ${flipTo}`, run: async () => { const r = await this.call({ cmd: "set", field: "card_side", value: v }); if (r) this.say(`Cards moved to the ${flipTo}. Tap “changed” on Card side to undo.`); },
        zone: { x: flipTo === "left" ? 0 : W / 2, y: 0, w: W / 2, h: H * 0.8 } };
    }
    return null;
  }
  wireOverlay() {
    const ov = this.$("#overlay");
    let down = null;
    const pt = e => { const r = ov.getBoundingClientRect(); return { x: (e.clientX - r.left) / this.k, y: (e.clientY - r.top) / this.k }; };
    // 0.9.7: no dragging on the preview with a finger (a drag turned into a scroll left its label on the screen)
    const draggable = it => this.st.can_edit && !this.hasAttribute("touch") && !this.mview && (ITEMS[it] && (this.slotOf(it) || it === "clock"));
    ov.onpointermove = e => {
      const p = pt(e);
      if (down) {
        if (!down.drag && Math.hypot(p.x - down.x, p.y - down.y) > 10 && draggable(down.item)) { down.drag = true; this.ghost(this.itemName(down.item), e); }
        if (down.drag) { this.moveGhost(e); down.target = this.dropFor(down.item, p, this.itemAt(p.x, p.y)); this.hover(down.target); }
        return;
      }
      const t = this.itemAt(p.x, p.y);
      this.hover(t.el && t.item !== this.sel ? { el: t.el, label: "" } : null);
    };
    ov.onpointerleave = () => { if (!down) this.hover(null); };
    ov.onpointercancel = () => { down = null; this.dropGhost(); this.hover(null); };
    ov.onpointerdown = e => { if (this.mpos && this.mpos.playing) this.frameMsg({ hals: "msgplay", on: false });   // 0.9.15
      if (e.pointerType === "mouse") ov.setPointerCapture(e.pointerId); const p = pt(e), t = this.itemAt(p.x, p.y); down = { ...p, cx: e.clientX, cy: e.clientY, item: t.item, el: t.el, part: t.part }; };
    ov.onpointerup = async e => {
      const d = down; down = null; this.dropGhost(); this.hover(null);
      if (!d) return;
      if (!d.drag && e.pointerType !== "mouse" && Math.hypot(e.clientX - d.cx, e.clientY - d.cy) > 12) return;   // a scroll, not a tap
      if (d.drag) {
        if (d.target && d.target.bad) this.say(d.target.label + ".");
        else if (d.target && d.target.run) await d.target.run();
        return;
      }
      this.select(d.item, d.el, d.part);
    };
  }
  hover(t) {
    const ov = this.$("#overlay"); ov.querySelectorAll(".hov").forEach(n => n.remove());
    if (!t || (!t.el && !t.zone && !t.bad)) return;
    const r = t.el ? this.rectOf(t.el) : t.zone;
    if (!r) { if (t.bad && this.g) this.g.dataset.bad = t.label; return; }
    const b = document.createElement("div");
    b.className = "hov" + (t.run ? " drop" : "") + (t.bad ? " bad" : "") + (r.y < 44 ? " under" : "");
    Object.assign(b.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" });
    if (t.label) b.innerHTML = `<span>${esc(t.label)}</span>`;
    ov.appendChild(b);
  }
  ghost(label, e) { const g = document.createElement("div"); g.className = "ghost"; g.textContent = label; this.shadowRoot.appendChild(g); this.g = g; this.moveGhost(e); }
  moveGhost(e) { if (this.g) { this.g.style.left = e.clientX + 12 + "px"; this.g.style.top = e.clientY + 12 + "px"; } }
  dropGhost() { if (this.g) { this.g.remove(); this.g = null; } }
  select(item, el, part) {
    this.sel = item; this.selEl = el || null;
    this.openPart = part || null; this.openParts = new Set(part ? [part] : []);
    this.renderLeftActive(); this.renderSide(); this.drawPick();
  }

  /* ---------------- rendering ---------------- */
  shell() {
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div id="root"><div class="empty">Opening the Studio…</div></div><div id="pkm"></div>`;
  }
  render(full) {
    const st = this.st, root = this.$("#root");
    if (full || !this.$("#stage")) {
      root.innerHTML = `
      <header>
        <ha-menu-button></ha-menu-button>
        <h1>Screensaver Studio <span class="beta">beta</span></h1>
        ${this.navHtml()}${this.meMenu()}
      </header>
      <div id="lock"></div>
      <div id="body">
        <aside id="left"></aside>
        <main id="stage">
          <div class="cbar" id="cbar">        ${st.kind === "template" ? `<span class="pickrow2">${this.pkBtn("tpick", st.is_new ? "New template (not saved)" : st.name, "Template")}
        <button id="tbrowse" title="Browse templates">▦<span class="wtxt"> Browse</span></button><button id="tnew" title="New template">+<span class="wtxt"> New</span></button></span>
        <span class="grow"></span><span class="acts"><span id="unsaved"></span>
        <button id="show">Show<span class="wtxt"> on a screen</span></button><button id="discard">Discard</button><button id="saveas">Save as<span class="wtxt"> new</span>…</button><button id="save" class="primary">Save</button>
        <span class="more"><button id="tmore" aria-label="More">⋯</button><span id="tmenu" hidden><button id="treset">Reset to original</button><button id="trename">Rename…</button><button id="texp">Export</button><button id="texpall">Export all</button><button id="tdelete" class="danger">Delete…</button></span></span></span>`
        : `<span class="pickrow2">${this.pkBtn("pick", st.name, "Screensaver")}<button id="sbrowse" title="Browse screensavers">▦<span class="wtxt"> Browse</span></button>${this.can("screensavers.new") ? `<button id="snew" title="New screensaver">+<span class="wtxt"> New</span></button>` : ""}
          <span class="more"><button id="smore" aria-label="More">⋯</button><span id="smenu" class="menu" hidden><button id="sbump">Refresh its screens</button><button id="snext">Next photo</button><button id="sren">Rename…</button><button id="sexp">Export</button><button id="sdel" class="danger">Delete…</button></span></span></span>
        <span class="grow"></span><span class="acts"><span id="unsaved"></span>
        <button id="show">Show<span class="wtxt"> on a screen</span></button><button id="discard">Discard</button><button id="save" class="primary">Save</button></span>`}
</div>
          <div id="sizes"></div>
          <div id="device"><iframe id="frame" title="Screensaver"></iframe><div id="overlay"></div></div>
          <div id="mstep" hidden><button id="mprev" aria-label="Previous message">‹</button><span id="mpos" aria-live="polite"></span><button id="mnext" aria-label="Next message">›</button>
            <button id="mplay" aria-pressed="false" title="Rotate the messages like a screen does">▶<span class="wtxt"> Play</span></button>
            <button id="msamp" aria-pressed="false" title="Show the sample messages after this one">Samples</button>
            <button id="medit" title="Type the sample messages and pick their templates">Sample messages…</button></div>
          <div class="hint">${st.kind === "template" ? "Click the header, title, content, footer or background · nothing changes on the screens until Save" : "Click anything on the screen to change it · drag a card onto another and the cards there move down · nothing changes on the screens until Save"}</div>
        </main>
        <aside id="right"></aside>
      </div>
      <div id="catpane" hidden></div><div id="devpane" hidden></div><div id="schedpane" hidden></div><div id="userpane" hidden></div><div id="mgmtpane" hidden></div>
      <div id="msg" hidden></div><div id="modal"></div>`;
      this.$("#frame").onload = () => { this.fit(); setTimeout(() => this.drawPick(), 900); };
      if (st.kind === "template") this.wireTemplateBar();
      else {
        this.$("#pick").onclick = () => this.pickScreensaver();
        this.wireScreensaverBar();
        this.$("#save").onclick = async () => { const r = await this.call({ cmd: "save" }); if (r && r.saved) this.say(r.saved.length ? `Saved: ${r.saved.join(", ")}.` : "Nothing to save."); };
        this.$("#show").onclick = async () => { const on = !this.st.showing; const r = await this.call({ cmd: "show", on, samples: !!this.samples }); if (r && on) this.say(`${this.st.name}'s screens show your changes for 2 minutes.`); };
      }
      this.$("#discard").onclick = () => this.call({ cmd: "discard" });
      const step = d => this.frameMsg({ hals: "msgstep", d });
      if (this.$("#mprev")) { this.$("#mprev").onclick = () => step(-1); this.$("#mnext").onclick = () => step(1); }
      if (this.$("#mplay")) this.$("#mplay").onclick = () => this.frameMsg({ hals: "msgplay", on: !(this.mpos && this.mpos.playing) });   // 0.9.15
      if (this.$("#msamp")) this.$("#msamp").onclick = () => this.setSamples(!this.samples);
      if (this.$("#medit")) this.$("#medit").onclick = () => this.editSamples();
      const mb = this.$("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
      this.wireOverlay();
      this.$$("nav [data-view]").forEach(b => b.onclick = () => this.setView(b.dataset.view));   // see setView
      this.wireMe();
    }
    if (this.$("#pick")) this.$("#pick span").textContent = st.name;
    if (this.$("#tpick")) this.$("#tpick span").textContent = st.is_new ? "New template (not saved)" : st.name;
    if (st.kind !== "template" && this.$("#smenu")) {          // 0.9.12 ⋯: Rename / Export (Save), Delete (Delete)
      const sv = this.can("screensavers.save"), def = st.is_default;
      this.$("#sren").hidden = !sv || def; this.$("#sexp").hidden = !sv; this.$("#sdel").hidden = def || !this.can("screensavers.delete");
      this.$("#smore").parentElement.hidden = ![...this.$("#smenu").children].some(b => !b.hidden);
    }
    this.$("#unsaved").innerHTML = st.is_new ? `<span class="dot">● Not saved yet</span>` : st.unsaved ? `<span class="dot">● ${st.unsaved} unsaved change${st.unsaved === 1 ? "" : "s"}</span>` : `<span class="ok">All saved</span>`;
    for (const id of ["save", "discard", "show"]) this.$("#" + id).disabled = !st.can_edit || (id !== "show" && !st.unsaved);
    if (st.kind === "template") {
      this.$("#save").disabled = !st.can_edit || st.starter || !st.unsaved;
      this.$("#save").title = st.starter ? "Default message templates are protected (Configure › Message templates): Save as new…" : "";
      this.$("#show").disabled = !st.can_edit || !st.used_by.length;
      this.$("#show").title = st.used_by.length ? `Show your draft on ${st.used_by.join(", ")} for 2 minutes` : "No screensaver uses this template yet";
      this.$("#saveas").disabled = !st.can_edit;
      const shipped = !!(st.shipped && st.shipped.starter);           // 0.9.8: ships with the integration
      const tsv = this.can("templates.save");
      this.$("#treset").hidden = !st.can_reset; this.$("#trename").hidden = shipped || st.is_new || st.starter;
      this.$("#tdelete").hidden = shipped || st.is_new || !this.can("templates.delete");
      this.$("#texp").hidden = st.is_new || !tsv; this.$("#texpall").hidden = !tsv;
    }
    if (st.look_only || st.kind === "template") {             // 0.9.11: View only hides what would change it
      const lo = !!st.look_only;
      for (const id of ["save", "discard", "show"]) this.$("#" + id).hidden = lo;
      if (lo) this.$("#unsaved").innerHTML = "";
      if (st.kind === "template") {
        this.$("#tnew").hidden = !this.can("templates.new");
        this.$("#saveas").hidden = lo || !this.can("templates.new");
        if (lo) for (const id of ["treset", "trename", "tdelete"]) this.$("#" + id).hidden = true;
        this.$("#tmore").parentElement.hidden = ![...this.$("#tmenu").children].some(b => !b.hidden);
      }
    }
    this.$("#show").classList.toggle("on", !!st.showing); this.$("#show").innerHTML = st.showing ? `Showing<span class="wtxt"> on its screens</span>` : `Show<span class="wtxt"> on a screen</span>`;
    this.$("#lock").innerHTML = st.look_only ? "" : st.locked_by ? `<div class="lockbar">🔒 <b>${esc(st.locked_by)}</b> is editing ${esc(st.name)}. You can look, but not change it.
        <button id="take">Take over</button></div>` : st.note ? `<div class="lockbar note">${esc(st.note)}</div>`
      : st.starter && this.can("templates.new") ? `<div class="lockbar">🔒 <b>${esc(st.name)}</b> ships with the integration and is protected: try changes, then <button id="saveas2">Save as new…</button> to keep them as your own.</div>` : "";
    const take = this.$("#take"); if (take) take.onclick = () => this.call({ cmd: "take_over" });
    const sa2 = this.$("#saveas2"); if (sa2) sa2.onclick = () => this.tSaveAs();
    this.renderSizes(); if (st.kind === "template") this.renderTplLeft(); else if (this.mview) this.renderMsgLeft(); else this.renderLeft(); this.renderSide(); this.fit();
    const ms = this.$("#mstep"); if (ms) ms.hidden = !(this.mview && st.kind !== "template");
    const me = this.$("#medit"); if (me) me.hidden = !st.can_edit;
    const sb = this.$("#msamp"); if (sb) { sb.setAttribute("aria-pressed", String(!!this.samples)); sb.classList.toggle("on", !!this.samples); }
    const hint = this.$("#stage > .hint"); if (hint && st.kind !== "template") hint.textContent = this.mview
      ? "Click the header, title, content, footer or background · ‹ › steps through the messages · nothing changes on the screens until Save"
      : "Click anything on the screen to change it · drag a card onto another and the cards there move down · nothing changes on the screens until Save";
    this.showPane();
  }
  /* ---------------- 0.9.12 the standard picker: a button that opens a searchable list ---------------- */
  pkBtn(id, label, aria, dis) { return `<button class="pkbtn" id="${id}" aria-label="${esc(aria || "")}: ${esc(label)}" ${dis ? "disabled" : ""}><span>${esc(label)}</span><i aria-hidden="true">▾</i></button>`; }
  pick(o) {
    const box = this.$("#pkm"); let q = "";
    const close = () => { box.innerHTML = ""; document.removeEventListener("keydown", key); };
    const key = e => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", key);
    box.innerHTML = `<div class="scrim" id="pks"><div class="pk pkl" role="dialog" aria-modal="true" aria-label="${esc(o.title)}">
      <div class="pkh"><h2>${esc(o.title)}</h2><button id="pkx">Cancel</button></div>
      ${o.items.length > 6 ? `<div class="pks"><input id="pkq" type="search" placeholder="🔍 Search" aria-label="Search"></div>` : ""}
      <div class="pklist" id="pklist"></div>
      ${(o.actions || []).length ? `<div class="pkf">${o.actions.map((a, i) => `<button data-act="${i}" class="wide">${esc(a.label)}</button>`).join("")}</div>` : ""}</div></div>`;
    const draw = () => {
      const n = q.trim().toLowerCase(), list = o.items.filter(x => !n || [x.name, x.detail].some(v => v && v.toLowerCase().includes(n)));
      let grp = null;                                  // 0.9.18: items can carry a group heading
      box.querySelector("#pklist").innerHTML = list.map(x => `${x.group && x.group !== grp ? `<div class="pkgh">${esc(grp = x.group)}</div>` : ""}<button class="pkr ${x.id === o.cur ? "on" : ""}" data-id="${esc(x.id)}">
        <span class="pkn">${esc(x.name)}${x.lock ? " 🔒" : ""}</span>${x.detail ? `<small>${esc(x.detail)}</small>` : ""}${x.id === o.cur ? `<i class="pkc" aria-hidden="true">✓</i>` : ""}</button>`).join("")
        || `<p class="small" style="padding:10px 18px">Nothing matches.</p>`;
      box.querySelectorAll("[data-id]").forEach(b => b.onclick = () => { close(); if (b.dataset.id !== o.cur || o.always) o.onPick(b.dataset.id); });
    };
    draw();
    box.querySelector("#pkx").onclick = close;
    box.querySelector("#pks").onclick = e => { if (e.target.id === "pks") close(); };
    box.querySelectorAll("[data-act]").forEach(b => b.onclick = () => { close(); o.actions[+b.dataset.act].onClick(); });
    const qi = box.querySelector("#pkq");
    if (qi) { qi.oninput = () => { q = qi.value; draw(); }; if (!this.hasAttribute("touch")) qi.focus(); }
  }
  /* 0.10.0: the tick-several picker (search, Tick all shown / Untick all, "N ticked") */
  pickMany(o) {
    const box = this.$("#pkm"), sel = new Set(o.cur || []); let q = "";
    const close = () => { box.innerHTML = ""; };
    box.innerHTML = `<div class="scrim" id="pks"><div class="pk pkl" role="dialog" aria-modal="true" aria-label="${esc(o.title)}">
      <div class="pkh"><h2>${esc(o.title)}</h2><button id="pkx">Cancel</button></div>
      <div class="pks"><input id="pkq" type="search" placeholder="🔍 Search ${o.items.length}" aria-label="Search"></div>
      <div class="pmt"><button class="linkbtn" id="pma">Tick all shown</button><button class="linkbtn" id="pmn">Untick all</button><span id="pmc"></span></div>
      <div class="pklist" id="pklist"></div>
      ${o.note ? `<p class="small" style="padding:0 18px">${esc(o.note)}</p>` : ""}
      <div class="pkf"><span class="grow"></span><button class="primary" id="pmd">${esc(o.done || "Done")}</button></div></div></div>`;
    const shown = () => { const n = q.trim().toLowerCase(); return o.items.filter(x => !n || [x.name, x.detail].some(v => v && v.toLowerCase().includes(n))); };
    const draw = () => {
      box.querySelector("#pklist").innerHTML = shown().map(x => `<label class="pkr pmr ${sel.has(x.id) ? "on" : ""}"><input type="checkbox" data-id="${esc(x.id)}" ${sel.has(x.id) ? "checked" : ""}>
        <span class="pkn">${esc(x.name)}</span>${x.detail ? `<small>${esc(x.detail)}</small>` : ""}</label>`).join("") || `<p class="small" style="padding:10px 18px">Nothing matches.</p>`;
      box.querySelector("#pmc").textContent = `${sel.size} ticked`;
      box.querySelectorAll("[data-id]").forEach(c => c.onchange = () => { c.checked ? sel.add(c.dataset.id) : sel.delete(c.dataset.id); draw(); });
    };
    draw();
    box.querySelector("#pkx").onclick = close;
    box.querySelector("#pks").onclick = e => { if (e.target.id === "pks") close(); };
    box.querySelector("#pma").onclick = () => { shown().forEach(x => sel.add(x.id)); draw(); };
    box.querySelector("#pmn").onclick = () => { sel.clear(); draw(); };
    box.querySelector("#pmd").onclick = () => { close(); o.onDone([...sel]); };
    const qi = box.querySelector("#pkq"); qi.oninput = () => { q = qi.value; draw(); }; if (!this.hasAttribute("touch")) qi.focus();
  }
  /* 0.10.0 Add to groups: the login's groups a new thing can go in (asked only when more than one fits).
     Resolves with null (no question: the server picks), the ids ticked, or undefined (cancelled). */
  askGroups(kind, list) {
    list = list || (this.gnew || {})[kind] || [];
    if (list.length < 2) return Promise.resolve(null);
    const auto = (this.gauto || {})[kind] || [];
    return new Promise(ok => this.pickMany({ title: "Add to groups", items: list.map(g => ({ id: g.id, name: g.name })), cur: list.map(g => g.id),
      note: "Your groups that can make these. At least one, so you keep access." + (auto.length ? ` Groups covering all of them get it by themselves: ${auto.join(", ")}.` : ""),
      done: "Create", onDone: ids => ok(ids) }));
  }
  /* ---------------- 0.9.16 Screensavers › Browse: drawn tiles (no live pages), so 50 stay quick ---------------- */
  async browseScreensavers() {
    let r; try { r = await this.ws({ cmd: "browse" }); } catch (e) { this.say(e.message || String(e)); return; }
    this.fontsReady();
    const T = r.tiles, cur = this.st.key, box = this.$("#modal");
    const kind = t => t.background === "board" ? "board" : "photos";
    const B = this.bz = { q: "", f: "all", sel: cur };
    const n = { all: T.length, photos: T.filter(t => kind(t) === "photos").length, board: T.filter(t => kind(t) === "board").length, tablets: T.filter(t => t.tablets).length };
    box.innerHTML = `<div class="scrim"><div class="pk" role="dialog" aria-modal="true" aria-label="Browse screensavers">
      <div class="pkh"><h2>Screensavers</h2><button id="bzx">Cancel</button></div>
      <div class="pks"><input type="search" id="bzq" placeholder="Search ${T.length} screensavers" aria-label="Search"></div>
      <div class="pkc">${[["all", `All (${n.all})`], ["photos", `Photos (${n.photos})`], ["board", `Message board (${n.board})`], ["tablets", `On tablets (${n.tablets})`]]
        .map(([k, l]) => `<button class="chip ${k === "all" ? "on" : ""}" data-bf="${k}">${esc(l)}</button>`).join("")}</div>
      <div class="pkg sst" id="bzg"></div>
      <div class="pkf"><span id="bzsel" class="small"></span><span class="grow"></span><button id="bzno">Cancel</button><button class="primary" id="bzopen">Open</button></div></div></div>`;
    const close = () => { box.innerHTML = ""; if (this.bio) { this.bio.disconnect(); this.bio = null; } document.removeEventListener("keydown", key); };
    const key = e => { if (e.key === "Escape") close(); };
    document.addEventListener("keydown", key);
    const open = async k => { close(); if (k !== cur) await this.load(k).catch(err => this.say(err.message)); };
    const mark = () => {
      this.$$("#bzg [data-k]").forEach(el => el.classList.toggle("sel", el.dataset.k === B.sel && B.sel !== cur));
      const nm = k => (T.find(t => t.key === k) || {}).name || "";
      this.$("#bzsel").innerHTML = B.sel !== cur ? `Selected: <b>${esc(nm(B.sel))}</b> · open now: ${esc(nm(cur))} · double-tap also opens it` : `Open now: <b>${esc(nm(cur))}</b>`;
      this.$("#bzopen").disabled = B.sel === cur;
    };
    const draw = () => {
      const q = B.q.trim().toLowerCase();
      const list = T.filter(t => (!q || `${t.name} ${t.folder} ${t.template}`.toLowerCase().includes(q)) &&
        (B.f === "all" || (B.f === "tablets" ? t.tablets > 0 : kind(t) === B.f)));
      const g = this.$("#bzg");
      g.innerHTML = list.length ? list.map(t => {
        const what = kind(t) === "board" ? `💬 Message board${t.template ? " · " + t.template : ""}` : t.background === "solid" ? "🎨 Color" : `📷 Photos${t.folder ? " · " + t.folder.split("/").pop() : ""}`;
        const tags = [t.default ? `<span class="b fol">Default</span>` : "", t.key === cur ? `<span class="b own">open now</span>` : "",
          t.editing ? `<span class="b chg">editing: ${esc(t.editing)}</span>` : ""].join("");
        return `<div class="tile ${t.key === cur ? "cur" : ""}" data-k="${esc(t.key)}" tabindex="0" role="button" aria-label="${esc(t.name)}">
          <div class="st" data-tile="${esc(t.key)}"><div class="stl">loading preview…</div></div>
          <div class="nm"><span>${esc(t.name)} ${tags}</span><small>${esc(what)} · ${t.tablets} tablet${t.tablets === 1 ? "" : "s"}${t.default ? " · every screensaver follows it" : ""}</small></div></div>`;
      }).join("") : `<p class="small">Nothing matches “${esc(B.q)}”.</p>`;
      g.querySelectorAll("[data-k]").forEach(el => {
        el.onclick = () => { B.sel = el.dataset.k; mark(); };
        el.ondblclick = () => open(el.dataset.k);
        el.onkeydown = e => { if (e.key === "Enter") open(el.dataset.k); else if (e.key === " ") { e.preventDefault(); B.sel = el.dataset.k; mark(); } };
      });
      if (this.bio) this.bio.disconnect();            // draw a tile only once it scrolls into view
      this.bio = new IntersectionObserver(es => es.forEach(e => {
        if (!e.isIntersecting) return;
        const t = T.find(x => x.key === e.target.dataset.tile); if (t) this.drawTile(e.target, t);
        this.bio.unobserve(e.target);
      }), { root: g, rootMargin: "300px 0px" });
      g.querySelectorAll("[data-tile]").forEach(el => this.bio.observe(el));
      mark();
    };
    this.$("#bzx").onclick = close; this.$("#bzno").onclick = close; this.$("#bzopen").onclick = () => open(B.sel);
    this.$(".scrim").onclick = e => { if (e.target.classList.contains("scrim")) close(); };
    this.$("#bzq").oninput = e => { B.q = e.target.value; draw(); };
    this.$$("[data-bf]").forEach(b => b.onclick = () => { B.f = b.dataset.bf; this.$$("[data-bf]").forEach(x => x.classList.toggle("on", x === b)); draw(); });
    draw();
    const c = this.$("#bzg .tile.cur"); if (c) c.scrollIntoView({ block: "center" });
    this.$("#bzq").focus();
  }
  /* one tile: the photo where it goes (or the board), the clock, the cards in their slots with sample content */
  drawTile(el, t) {
    const clockTxt = () => { const d = new Date(); let h = d.getHours(); const m = String(d.getMinutes()).padStart(2, "0");
      if (t.clock_24h) return `${String(h).padStart(2, "0")}:${m}`; const ap = h < 12 ? "AM" : "PM"; h = h % 12 || 12; return `${h}:${m}<small> ${ap}</small>`; };
    const date = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    const clk = (cls) => `<div class="${cls}" style="--k:${t.clock_size || 1}"><div class="tm">${clockTxt()}</div>${t.clock_date ? `<div class="dt">${esc(date)}</div>` : ""}</div>`;
    const msgT = t.text || (t.sub ? "" : "Welcome"), msgS = t.text || t.sub ? t.sub : "";
    const fam = f => f ? `"hals-${f}", serif` : "inherit";
    if (t.background === "board") {
      const b = t.board || {}, img = (f, c) => f ? (f === "@logo" ? "" : this.art("image", f, c)) : "";
      el.innerHTML = `<div class="stb" style="background:${this.bgOf(b)};text-align:${esc(b.align || "center")}">
        ${t.show_clock ? clk("sclk over") : ""}<div class="h">${img(t.header, b.header_color)}</div>
        ${msgT ? `<div class="ttl" style="color:${esc(b.text_color || "#fff")};font-family:${esc(fam(t.message_font))}">${esc(msgT)}</div>` : ""}
        ${msgS ? `<div class="ct" style="color:${esc(b.content_color || b.text_color || "#fff")};font-family:${esc(fam(t.content_font == null ? t.message_font : t.content_font))}">${esc(msgS)}</div>` : ""}
        <div class="ft">${img(t.footer, b.footer_color)}</div></div>`;
      this.lazyMasks(el); return;
    }
    const o = t.order || {}, overPhoto = t.clock_over_photo;
    const card = (k, body) => `<div class="sc ${t.card_look === "light" ? "light" : ""}">${body}</div>`;
    const bodies = {
      clock: () => card("clock", clk("sclk")),
      weather: () => card("weather", `<div class="ch">Weather</div><div class="wx">☀ 72°</div><div class="cl">Sunny</div>`),
      calendar: () => card("calendar", `<div class="ch">Calendar</div><div class="cl">9:00 AM Breakfast</div><div class="cl">12:00 PM Lunch</div><div class="cl">6:00 PM Dinner</div>`),
      message: () => card("message", `${msgT ? `<div class="cm">${esc(msgT)}</div>` : ""}${msgS ? `<div class="cl">${esc(msgS)}</div>` : ""}`),
      alarm: () => card("alarm", `<div class="cl">🛡 Alarm · Disarmed</div>`),
      controls: () => card("controls", `<div class="cl">⚙ ${esc(t.controls_text || "Controls")} ›</div>`) };
    const shown = { clock: t.show_clock && !overPhoto, weather: t.show_weather, calendar: t.show_calendar, message: t.show_message,
      alarm: t.alarm && !t.alarm_corner, controls: t.controls && !t.controls_corner };
    const stack = Object.keys(bodies).filter(k => shown[k] && (o[k] || 0) > 0).sort((a, b) => o[a] - o[b]);
    if (t.show_clock && !overPhoto && !stack.length) stack.unshift("clock");
    const cw = Math.min(60, Math.max(15, t.card_width || 32)), left = t.card_side === "left", none = !stack.length;
    const zone = none ? "left:1.9cqw;right:1.9cqw" : left ? `left:${cw + 4.4}cqw;right:1.9cqw` : `left:1.9cqw;right:${cw + 4.4}cqw`;
    const url = t.photo ? `/api/ha_local_screensaver/catalog_file?` + new URLSearchParams({ editor: this.st.token, kind: "photo", name: t.photo, folder: t.folder }) : "";
    const solid = t.background === "solid";
    const corner = (on, side, body) => on && side ? `<div class="scn ${side === "left" ? "l" : "r"}">${body}</div>` : "";
    el.innerHTML = `<div class="stile" style="${solid ? `background:${this.bgOf(t.board)}` : ""}">
      ${url && !solid ? `<div class="sbg" style="background-image:url('${esc(url)}')"></div>` : ""}
      <div class="sz" style="${zone}">${url && !solid ? `<img alt="" src="${esc(url)}">` : solid ? "" : `<div class="snp">No photos yet</div>`}
        ${t.show_clock && (overPhoto || none) ? clk("sclk over") : ""}</div>
      ${none ? "" : `<div class="ss" style="width:${cw}cqw;${left ? "left" : "right"}:2.2cqw">${stack.map(k => bodies[k]()).join("")}</div>`}
      ${corner(t.controls, t.controls_corner, `⚙ ${esc(t.controls_text || "Controls")} ›`)}${corner(t.alarm, t.alarm_corner, "🛡")}</div>`;
    const im = el.querySelector(".sz img");
    if (im) im.onload = () => {                       // fit like a tablet: contain, rounded by the photo's own corners
      const z = im.parentElement.getBoundingClientRect(), nw = im.naturalWidth, nh = im.naturalHeight; if (!nw || !z.width) return;
      const k = Math.min(z.width / nw, z.height / nh), w = nw * k, h = nh * k;
      Object.assign(im.style, { width: w + "px", height: h + "px", left: (z.width - w) / 2 + "px", top: (z.height - h) / 2 + "px",
        borderRadius: Math.round(Math.min(w, h) * (t.corner_radius || 0)) + "px", opacity: 1 });
    };
  }
  pickScreensaver() {
    this.pick({ title: "Screensavers", cur: this.st.key,
      items: this.list.map(x => ({ id: x.key, name: x.name, detail: [`${x.devices || 0} device${x.devices === 1 ? "" : "s"}`, x.editing ? `🔒 ${x.editing} is editing` : ""].filter(Boolean).join(" · ") })),
      onPick: k => this.load(k).catch(err => this.say(err.message)),
      actions: this.can("screensavers.new") ? [{ label: "+ New screensaver", onClick: () => this.ssNew() }] : [] });
    this.refreshList();
  }
  /* ---------------- 0.9.12 new / rename / export / delete / import ---------------- */
  download(name, text) {
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "application/json" })); a.download = name;
    this.shadowRoot.appendChild(a); a.click(); setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
  }
  async exportCmd(m) {
    try { const r = await this.dws(m); this.download(r.file, r.text); this.say(`Exported ${r.file}. Import it with + New on this or another install.`); }
    catch (e) { this.say(e.message || String(e)); }
  }
  readFile(accept) {
    return new Promise(ok => {
      const i = document.createElement("input"); i.type = "file"; i.accept = accept;
      i.onchange = () => { const f = i.files[0]; if (!f) return ok(null); const rd = new FileReader(); rd.onload = () => ok({ name: f.name, text: rd.result }); rd.readAsText(f); };
      i.click();
    });
  }
  wireScreensaverBar() {
    const nb = this.$("#snew"); if (nb) nb.onclick = () => this.ssNew();
    const bb = this.$("#sbrowse"); if (bb) bb.onclick = () => this.browseScreensavers();   // 0.9.16
    const mm = this.$("#smore"); if (!mm) return;
    const menu = this.$("#smenu"), hide = () => { menu.hidden = true; };
    mm.onclick = () => { menu.hidden = !menu.hidden; };
    this.$("#sexp").onclick = () => { hide(); this.exportCmd({ cmd: "ss_export", key: this.st.key }); };
    const bump = async what => { hide(); try { const r = await this.dws({ cmd: "ss_bump", key: this.st.key, data: { what } }); this.say(r.note); } catch (e) { this.say(e.message || String(e)); } };
    this.$("#sbump").onclick = () => bump("reload");      // 0.9.17
    this.$("#snext").onclick = () => bump("next");
    this.$("#sren").onclick = async () => {
      hide(); const name = prompt("New name for the screensaver:", this.st.name); if (!name || name === this.st.name) return;
      try { const r = await this.dws({ cmd: "ss_rename", key: this.st.key, data: { name } }); this.say(r.note); await this.refreshList(); await this.call({ cmd: "state" }); }
      catch (e) { this.say(e.message || String(e)); }
    };
    this.$("#sdel").onclick = async () => {
      hide();
      const n = (this.list.find(x => x.key === this.st.key) || {}).devices || 0;
      if (!confirm(`Delete ${this.st.name}?` + (n ? ` Its ${n} device${n === 1 ? "" : "s"} will show the Default.` : "") + " This can't be undone (Export it first to keep a copy).")) return;
      const gone = this.st.key;
      try { const r = await this.dws({ cmd: "ss_delete", key: gone }); await this.afterReload("default", r.note, gone); }
      catch (e) { this.say(e.message || String(e)); }
    };
  }
  ssNew() {
    const box = this.$("#modal"), cur = this.st && this.st.kind !== "template" ? this.st : null;
    box.innerHTML = `<div class="scrim"><div class="dlg wide3" role="dialog" aria-modal="true"><h2>New screensaver</h2>
      <label class="f2">Name<input id="n_sn" autocomplete="off"></label>
      <div class="f2">Start from<div class="nsrc">
        <label><input type="radio" name="nsrc" value="default" checked> The Default <small>follows it until you change something</small></label>
        ${cur && !cur.is_default ? `<label><input type="radio" name="nsrc" value="${esc(cur.key)}"> A copy of ${esc(cur.name)}</label>` : ""}
        <label><input type="radio" name="nsrc" value="file"> A file… <small>a screensaver exported from this or another install</small></label></div></div>
      <p class="small" id="n_fn"></p>
      <div class="btns"><button id="n_no">Cancel</button><button class="primary" id="n_yes">Create</button></div></div></div>`;
    let file = null;
    const $ = id => this.$("#" + id);
    box.querySelectorAll("[name=nsrc]").forEach(r => r.onchange = async () => {
      if (r.value !== "file" || !r.checked) return;
      file = await this.readFile(".json,.txt,application/json");
      $("n_fn").textContent = file ? `File: ${file.name}` : "";
      if (file && !$("n_sn").value) { try { $("n_sn").value = JSON.parse(file.text).name || ""; } catch (e) { /* a code, not a file */ } }
    });
    $("n_no").onclick = () => { box.innerHTML = ""; };
    $("n_yes").onclick = async () => {
      const from = box.querySelector("[name=nsrc]:checked").value;
      if (from === "file" && !file) { this.say("Pick the file first."); return; }
      try {
        const groups = await this.askGroups("screensavers"); if (groups === undefined) return;
        const r = await this.dws({ cmd: "ss_new", data: { name: $("n_sn").value, from, ...(file ? { text: file.text } : {}), ...(groups ? { groups } : {}) } });
        box.innerHTML = "";
        await this.afterReload(r.key, `Made ${r.name}.` + (r.notes.length ? " " + r.notes.join(" ") : ""));
      } catch (e) { this.say(e.message || String(e)); }
    };
    $("n_sn").focus();
  }
  /* A new or deleted screensaver reloads the integration (its device): wait for it, then open the one wanted */
  async afterReload(key, note, gone) {
    this.say("Setting it up…");
    const wait = ms => new Promise(r => setTimeout(r, ms));
    await wait(1200);
    for (let i = 0; i < 40; i++) {
      try {
        const r = await this.ws({ cmd: "start" });
        if (r.screensavers.some(x => x.key === key) && !(gone && r.screensavers.some(x => x.key === gone))) {
          this.list = r.screensavers; sessionStorage.setItem("hals_studio_key", key);
          if (this.view !== "edit") await this.setView("edit");
          await this.load(key); this.say(note); return;
        }
      } catch (e) { /* still reloading */ }
      await wait(1000);
    }
    this.say("Home Assistant is taking a while: reload this page.");
  }
  async tImport() {
    const f = await this.readFile(".json,.txt,application/json"); if (!f) return;
    const go = async pick => {
      try {
        const r = await this.dws({ cmd: "t_import", data: { text: f.text, ...(pick ? { pick } : {}) } });
        if (r.choose) return this.tImportPick(r.choose, go);
        if (!r.added.length) { this.say("Nothing was imported."); return; }
        if (r.ids.length) await this.openTemplate(r.ids[0]);
        this.say(`Imported ${r.added.join(", ")}.` + (r.notes.length ? " " + r.notes.join(" ") : ""));
      } catch (e) { this.say(e.message || String(e)); }
    };
    go(null);
  }
  tImportPick(names, go) {
    const box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg wide3" role="dialog" aria-modal="true"><h2>Import templates</h2><p>This file has ${names.length}. Pick the ones to add:</p>
      <div class="tip">${names.map((n, i) => `<label class="pkd"><input type="checkbox" data-i="${i}" checked><span class="dn">${esc(n)}</span></label>`).join("")}</div>
      <p class="small">A name that's taken gets “(2)”: nothing here is replaced.</p>
      <div class="btns"><button id="i_no">Cancel</button><button class="primary" id="i_yes">Import</button></div></div></div>`;
    this.$("#i_no").onclick = () => { box.innerHTML = ""; };
    this.$("#i_yes").onclick = () => { const pick = [...box.querySelectorAll("[data-i]:checked")].map(c => +c.dataset.i); box.innerHTML = ""; if (pick.length) go(pick); };
  }
  /* ---------------- 0.9.5 Templates tab ---------------- */
  showPane() {
    const v = this.view, body = this.$("#body");
    if (body) body.hidden = !(v === "edit" || v === "templates");
    for (const [id, on] of [["catpane", v === "catalog"], ["devpane", v === "devices"], ["schedpane", v === "schedules"], ["userpane", v === "users"], ["mgmtpane", v === "management"]]) {
      const p = this.$("#" + id); if (p) p.hidden = !on;
    }
    this.toggleAttribute("paneview", ["devices", "users", "schedules", "management"].includes(v));      // no screensaver picker or Save there
    this.$$("nav [data-view]").forEach(b => b.classList.toggle("on", b.dataset.view === v));
    clearInterval(this.dpoll); this.dpoll = null;
    if (v === "catalog") this.renderCatalog();
    else if (v === "devices") this.openDevices();
    else if (v === "users") this.openUsers();
    else if (v === "schedules") this.openSchedules();
    else if (v === "management") this.openManage();
    else this.fit();
  }
  navHtml() {
    const B = this.tabset || new Set(), t = [];
    if (B.has("screensavers")) t.push(`<b data-view="edit">Screensavers</b>`);
    if (B.has("templates")) t.push(`<b data-view="templates">Templates</b>`);
    if (B.has("devices")) t.push(`<b data-view="devices">Devices</b>`);
    if (B.has("schedules")) t.push(`<b data-view="schedules">Schedules</b>`);
    if (B.has("catalog")) t.push(`<b data-view="catalog">Catalog</b>`);
    if (B.has("management")) t.push(`<b data-view="management">Management</b>`);
    return `<nav>${t.join("")}</nav>`;
  }
  /* 0.9.10: a login with only Devices / Users: no screensaver session, just those tabs */
  renderBare() {
    this.$("#root").innerHTML = `<header><ha-menu-button></ha-menu-button><h1>Screensaver Studio <span class="beta">beta</span></h1>${this.navHtml()}<span class="grow"></span>${this.meMenu()}</header>
      <div id="devpane" hidden></div><div id="schedpane" hidden></div><div id="userpane" hidden></div><div id="mgmtpane" hidden></div><div id="msg" hidden></div><div id="modal"></div>`;
    const mb = this.$("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
    this.$$("nav [data-view]").forEach(b => b.onclick = () => this.setView(b.dataset.view));
    this.wireMe();
  }
  async editTemplate(id) { await this.setView("templates", id); }
  async openTemplate(id, copyOf) {
    let tok = this.ttok || sessionStorage.getItem("hals_studio_ttoken") || undefined, st;
    const m = { cmd: "topen", key: id || "", ...(copyOf ? { value: copyOf } : {}) };
    try { st = await this._hass.callWS({ type: "ha_local_screensaver/studio", ...m, ...(tok ? { token: tok } : {}) }); }
    catch (e) { if (e.code === "expired" || e.code === "invalid") st = await this._hass.callWS({ type: "ha_local_screensaver/studio", ...m }); else throw e; }
    this.token = this.ttok = st.token; sessionStorage.setItem("hals_studio_ttoken", st.token);
    if (st.id) sessionStorage.setItem("hals_studio_tid", st.id);
    this.sel = null; this.size = this.size || null; this.apply(st, true);
  }
  wireTemplateBar() {
    const st = () => this.st;
    this.$("#tpick").onclick = () => this.pick({ title: "Templates", cur: this.st.id,
      items: this.st.templates.map(t => ({ id: t.id, name: t.name, detail: [t.shipped ? "ships with the integration" : "", t.used ? `used by ${t.used}` : "not used"].filter(Boolean).join(" · "), lock: t.starter })),
      onPick: id => this.openTemplate(id).catch(err => this.say(err.message)),
      actions: this.can("templates.new") ? [{ label: "+ New template", onClick: () => this.tNew() }] : [] });
    this.$("#texp").onclick = () => { this.$("#tmenu").hidden = true; this.exportCmd({ cmd: "t_export", key: st().id }); };
    this.$("#texpall").onclick = () => { this.$("#tmenu").hidden = true; this.exportCmd({ cmd: "t_export", key: "all" }); };
    this.$("#tbrowse").onclick = () => this.choose("__browse");
    this.$("#tnew").onclick = () => this.tNew();
    this.$("#saveas").onclick = () => this.tSaveAs();
    this.$("#save").onclick = async () => {
      if (st().is_new) return this.tSaveAs();
      const users = st().used_by;
      const r = await this.call({ cmd: "save" });
      if (r && r.saved) this.say(`Saved ${r.saved}.` + (users.length ? ` ${users.join(" and ")} show it now.` : ""));
    };
    this.$("#show").onclick = async () => { const on = !st().showing; const r = await this.call({ cmd: "show", on }); if (r && on && r.shown_on) this.say(`${r.shown_on.join(" and ")} show your draft for 2 minutes.`); };
    this.$("#tmore").onclick = () => { const m = this.$("#tmenu"); m.hidden = !m.hidden; };
    this.$("#treset").onclick = async () => {
      this.$("#tmenu").hidden = true;
      if (!confirm(`Put ${st().name} back to the look it ships with? Nothing changes on the screens until Save.`)) return;
      const r = await this.call({ cmd: "reset_original" });
      if (r) this.say(`${st().name} is back to its original look. Save to keep it${st().used_by.length ? ` (${st().used_by.join(" and ")} will show it)` : ""}.`);
    };
    this.$("#trename").onclick = async () => {
      this.$("#tmenu").hidden = true;
      const name = prompt("New name for the template:", st().name); if (!name || name === st().name) return;
      const r = await this.call({ cmd: "rename", name });
      if (r && r.renamed) this.say(`Renamed ${r.renamed[0]} to ${r.renamed[1]}. Calendar events with “template: ${r.renamed[0]}” need updating.`);
    };
    this.$("#tdelete").onclick = () => { this.$("#tmenu").hidden = true; this.tDelete(); };
  }
  async tSaveAs() {
    const st = this.st, name = prompt("Name for the new template:", st.is_new ? "" : `Copy of ${st.name}`); if (!name) return;
    const groups = await this.askGroups("templates"); if (groups === undefined) return;
    const r = await this.call({ cmd: "save", name, on: true, ...(groups ? { groups } : {}) });
    if (r && r.saved) this.say(`Saved as ${r.saved}. Pick it for a screensaver in Message › How it looks.`);
  }
  tNew() {
    const st = this.st, box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>New template</h2>
      <p>Start from:</p><button class="primary big" id="n_copy">A copy of ${esc(st.name)}<small>Its colors, fonts and pictures</small></button>
      <button class="big" id="n_blank">The Default look<small>The Default screensaver's message look</small></button>
      <button class="big" id="n_file">A file…<small>Import templates exported from this or another install</small></button><button id="n_no">Cancel</button></div></div>`;
    const done = async how => { box.innerHTML = ""; if (how) await this.openTemplate(null, how === "copy" ? st.id || undefined : undefined).catch(e => this.say(e.message)); };
    this.$("#n_copy").onclick = () => done("copy"); this.$("#n_blank").onclick = () => done("blank"); this.$("#n_no").onclick = () => done(null);
    this.$("#n_file").onclick = () => { box.innerHTML = ""; this.tImport(); };
  }
  tDelete() {
    const st = this.st, box = this.$("#modal"), u = st.used_by;
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>Delete ${esc(st.name)}?</h2>
      <p>${u.length ? `<b>${esc(u.join(" and "))}</b> use${u.length === 1 ? "s" : ""} it. ${u.length === 1 ? "It keeps" : "They keep"} this look as ${u.length === 1 ? "its" : "their"} own, so nothing changes on ${u.length === 1 ? "its" : "their"} screens.` : "No screensaver uses it."}</p>
      <p>Calendar events that pick it with “template: ${esc(st.name)}” will use their screensaver's look instead.</p>
      <button class="dangerbtn" id="d_yes">Delete it</button><button id="d_no">Cancel</button></div></div>`;
    this.$("#d_no").onclick = () => { box.innerHTML = ""; };
    this.$("#d_yes").onclick = async () => {
      box.innerHTML = "";
      try {
        const r = await this.ws({ cmd: "delete" });
        this.say(`Deleted ${st.name}.` + (r.kept && r.kept.length ? ` ${r.kept.join(" and ")} kept its look.` : ""));
        this.ttok = null; sessionStorage.removeItem("hals_studio_ttoken"); sessionStorage.removeItem("hals_studio_tid");
        const t = await this._hass.callWS({ type: "ha_local_screensaver/studio", cmd: "tstart" });
        await this.openTemplate(t.templates.length ? t.templates[0].id : null);
      } catch (e) { this.say(e.message || String(e)); }
    };
  }
  renderTplLeft() {
    const st = this.st, f = n => this.field_(n) || {};
    const label = v => (v && v !== "None" ? String(v) : "none");
    const where = id => {
      if (id === "background") { const s = f("board_style").value, two = f("board_color2").on; return `${s || ""} · ${two ? "2 colors" : "1 color"}`; }
      if (id === "header") return label(f("header_file").value).replace(/^.* - /, "");
      if (id === "title") return `${f("message_font").value || ""} · ${f("message_size").value || ""}`;
      if (id === "content") return f("message_content_font").value || "";
      if (id === "footer") { const fo = st.follow || {}; return (fo.footer_file ? "matches header" : label(f("footer_file").value).replace(/^.* - /, "")) + (fo.footer_color ? " · header color" : ""); }
      if (id === "card") return f("card_look").value || "";
      return "";
    };
    this.$("#left").innerHTML = `<h3>Settings</h3>
      ${st.sections.map(s => `<button class="nb" data-sec="${s.id}"><span>${esc(s.title)}</span><small>${esc(where(s.id))}</small></button>`).join("")}
      <h3 style="margin-top:18px">This template</h3>
      ${st.shipped && st.shipped.starter ? `<p class="shipline"><span class="b ship">Ships with the integration</span>${st.shipped.edited ? ` <span class="b chg">edited</span>` : ""}</p>
        ${st.shipped.newer ? `<p class="small">A newer look ships with the integration. ⋯ › Reset to original takes it.</p>` : ""}` : ""}
      <div class="info">${st.starter ? "🔒 Protected<br><small>Save as new… to keep changes</small>" : st.is_new ? "New template<br><small>Save gives it a name</small>"
        : st.used_by.length ? `Used by <b>${esc(st.used_by.join(", "))}</b><br><small>Save changes ${st.used_by.length === 1 ? "its screen" : "their screens"}</small>` : "Not used by a screensaver yet"}</div>
      <h3 style="margin-top:18px">Try it with</h3>
      <input id="ttext" maxlength="120" value="${esc(st.sample.text || "")}" placeholder="Title" aria-label="Sample title">
      <input id="tsub" maxlength="255" value="${esc(st.sample.sub || "")}" placeholder="Content" aria-label="Sample content" style="margin-top:6px">
      <h3 style="margin-top:14px">Sample cards</h3>
      <div class="seg"><button data-cards="0" class="${st.cards ? "" : "on"}">Off</button><button data-cards="1" class="${st.cards ? "on" : ""}">On (Card look)</button></div>`;
    this.$$("#left [data-sec]").forEach(b => b.onclick = () => this.select(b.dataset.sec, null, null));
    const sample = () => this.call({ cmd: "sample", value: this.$("#ttext").value, sub: this.$("#tsub").value });
    this.$("#ttext").onchange = sample; this.$("#tsub").onchange = sample;
    this.$$("#left [data-cards]").forEach(b => b.onclick = () => this.call({ cmd: "cards", on: b.dataset.cards === "1" }));
    this.renderLeftActive();
  }
  /* ---------------- tabs: Screensavers / Templates / Catalog (each keeps its own session) ---------------- */
  async setView(v, tid) {
    if (this.view === "management" && v !== "management" && !this.leaveOk()) { this.renderTabs && this.renderTabs(); return; }
    if (v === "devices" || v === "users" || v === "schedules" || v === "management" || (v === "catalog" && !(this.st && this.st.kind === "template"))) { this.view = v; this.showPane(); return; }
    const wasTpl = this.st && this.st.kind === "template";
    if (v === "templates") {
      if (!wasTpl) { this.sst = this.st; this.stok = this.token; }
      this.view = v;
      const want = tid || (wasTpl ? null : (this.tst && this.tst.id) || sessionStorage.getItem("hals_studio_tid"));
      if (wasTpl && !tid) { this.showPane(); return; }
      try {
        if (!want) { const t = await this._hass.callWS({ type: "ha_local_screensaver/studio", cmd: "tstart" }); await this.openTemplate(t.templates.length ? t.templates[0].id : null); }
        else await this.openTemplate(want);
      } catch (e) { this.say(e.message || String(e)); }
      return;
    }
    if (wasTpl) { this.tst = this.st; this.ttok = this.token; this.st = this.sst; this.token = this.stok; this.view = v; this.sel = null; this.render(true); this.refreshFrame(); return; }
    this.view = v; this.showPane();
  }
  /* ---------------- 0.9.10 Devices tab ---------------- */
  dws(m) { return this._hass.callWS(Object.assign({ type: "ha_local_screensaver/studio" }, m)); }
  async openDevices() {
    if (!this.dgroup) { try { this.dgroup = localStorage.getItem("hals_dev_group") || "screensaver"; } catch (e) { this.dgroup = "screensaver"; } }
    await this.loadDevices();
    this.dpoll = setInterval(() => { if (!document.hidden && this.view === "devices") this.loadDevices(true); }, 10000);
  }
  async loadDevices(quiet) {
    try { this.dev = await this.dws({ cmd: "d_list" }); }
    catch (e) { if (!quiet) this.say(e.message || String(e)); return; }
    const pane = this.$("#devpane");
    const typing = pane && pane.contains(this.shadowRoot.activeElement) && /INPUT|SELECT/.test(this.shadowRoot.activeElement.tagName);
    if (quiet && typing) { this.renderDevList(); return; }
    this.renderDevices();
  }
  async dcall(m) {
    try {
      const r = await this.dws(m); this.dev = r; if (r.note) this.say(r.note);
      this.renderDevices(); return r;
    } catch (e) { this.say(e.message || String(e)); this.renderDevices(); return null; }
  }
  dsetv(field, value, key) { return this.dcall({ cmd: "d_set", key: key || this.dsel, field, value }); }
  curDev() { return this.dev && this.dev.devices.find(d => d.id === this.dsel); }
  renderDevices() {
    const pane = this.$("#devpane"), D = this.dev; if (!pane || !D) return;
    if (this.dsel !== "all" && !this.curDev()) this.dsel = D.devices.length ? D.devices[0].id : (D.setup ? "all" : null);
    if (!pane.querySelector(".dv")) {
      pane.innerHTML = `<div class="dv"><aside class="dvl"><input id="dq" type="search" placeholder="🔍 Search tablets (name, screensaver, area, address)" aria-label="Search tablets">
        <label class="fl2">Group by <select id="dgroup"><option value="screensaver">Screensaver</option><option value="area">Area</option><option value="status">Status</option><option value="none">None (A–Z)</option></select></label>
        <div id="dreq"></div><div id="dlist"></div></aside>
        <main class="dvm" id="dvm"></main><aside class="dvr" id="dvr"></aside></div>`;
      const q = pane.querySelector("#dq"); q.value = this.dq || ""; q.oninput = () => { this.dq = q.value; this.renderDevList(); };
      const g = pane.querySelector("#dgroup"); g.value = this.dgroup; g.onchange = () => { this.dgroup = g.value; try { localStorage.setItem("hals_dev_group", g.value); } catch (e) { /* private */ } this.renderDevList(); };
    }
    this.renderDevList(); this.renderDevMain(); this.renderDevRight();
  }
  renderDevList() {
    const D = this.dev, box = this.$("#dlist"), rq = this.$("#dreq"); if (!box) return;
    const q = (this.dq || "").trim().toLowerCase();
    const hit = d => !q || [d.name, d.screensaver_name, d.area, d.address, ...(d.addrs || []).map(a => a.address)].some(x => x && String(x).toLowerCase().includes(q));
    const list = D.devices.filter(hit).sort((a, b) => a.name.localeCompare(b.name));
    const gname = d => this.dgroup === "screensaver" ? d.screensaver_name : this.dgroup === "area" ? (d.area || "No area")
      : this.dgroup === "status" ? ({ showing: "Showing", awake: "Awake", offline: "Offline" }[d.status]) : "";
    const groups = new Map();
    for (const d of list) { const g = gname(d); if (!groups.has(g)) groups.set(g, []); groups.get(g).push(d); }
    const order = this.dgroup === "status" ? ["Showing", "Awake", "Offline"] : [...groups.keys()].sort((a, b) => a.localeCompare(b));
    const row = d => `<button class="dvi ${d.id === this.dsel ? "on" : ""}" data-dev="${esc(d.id)}"><span class="sd ${d.status}"></span><span class="dn">${esc(d.name)}</span><small>${d.status === "offline" ? `offline · ${esc(d.last_seen.replace(" ago", ""))}` : d.status}${d.uses_fully && !d.fully && D.setup ? " · no Fully" : ""}</small></button>`;
    box.innerHTML = (D.setup ? `<button class="dvi ${this.dsel === "all" ? "on" : ""}" data-dev="all"><span class="dn">⚙ All devices</span><small>upkeep · new devices</small></button>` : "") +
      (list.length ? order.filter(g => groups.has(g)).map(g => (g ? `<h3>${esc(g)}</h3>` : "") + groups.get(g).map(row).join("")).join("")
        : `<p class="small">${D.devices.length ? "No tablets match." : "No tablets paired yet."}</p>`);
    box.querySelectorAll("[data-dev]").forEach(b => b.onclick = () => { this.dsel = b.dataset.dev; this.renderDevices(); });
    // 0.9.14: the 10 s refresh kept wiping a typed name. Typed names are kept per request, and the box isn't
    // redrawn while you're in it or when nothing about the requests changed.
    const rqKey = JSON.stringify((D.requests || []).map(r => [r.id, r.fully])) + D.pairing;
    if (rq && (rq.contains(this.shadowRoot.activeElement) || (rq.dataset.k === rqKey && rq.children.length))) return;
    if (rq) rq.dataset.k = rqKey;
    this.rqn = this.rqn || {};
    if (rq) rq.innerHTML = D.requests ? ((D.requests || []).map(r => `<div class="dreq">New tablet wants to pair · <b>code ${esc(r.code)}</b><div class="small">${esc(r.ip)} · ${esc(r.ago)}</div>
        <div class="small">${r.fully ? `Fully Kiosk: <b>${esc(r.fully)}</b>` : `No Fully Kiosk at ${esc(r.ip)}`}</div>
        <input data-rn="${esc(r.id)}" placeholder="Tablet name" aria-label="Tablet name" value="${esc(this.rqn[r.id] || "")}"><button class="pkbtn" data-rs="${esc(r.id)}" data-v="${esc(this.rqs && this.rqs[r.id] || D.screensavers[0].key)}"><span>${esc((D.screensavers.find(x => x.key === (this.rqs && this.rqs[r.id])) || D.screensavers[0]).name)}</span><i aria-hidden="true">▾</i></button>
        <div class="btns"><button class="primary" data-ra="${esc(r.id)}">Approve</button><button data-rd="${esc(r.id)}">Deny</button></div></div>`).join("") ||
        (D.pairing ? `<p class="small">To pair a tablet, open the screensaver page on it: its code shows up here to approve.</p>` : "")) : "";
    if (rq) {
      rq.querySelectorAll("[data-rn]").forEach(i => i.oninput = () => { this.rqn[i.dataset.rn] = i.value; });
      rq.querySelectorAll("[data-ra]").forEach(b => b.onclick = async () => { const id = b.dataset.ra;
        const groups = await this.askGroups("tablets", D.groups_new); if (groups === undefined) return;
        const r = await this.dcall({ cmd: "d_act", value: "approve", key: id, name: rq.querySelector(`[data-rn="${id}"]`).value, field: rq.querySelector(`[data-rs="${id}"]`).dataset.v, ...(groups ? { groups } : {}) });
        if (r) { delete this.rqn[id]; if (this.rqs) delete this.rqs[id]; } });
      rq.querySelectorAll("[data-rs]").forEach(b => b.onclick = () => this.pick({ title: "Screensaver", cur: b.dataset.v,
        items: D.screensavers.map(x => ({ id: x.key, name: x.name })), onPick: k => { (this.rqs = this.rqs || {})[b.dataset.rs] = k; b.dataset.v = k; b.querySelector("span").textContent = D.screensavers.find(x => x.key === k).name; } }));
      rq.querySelectorAll("[data-rd]").forEach(b => b.onclick = () => { delete this.rqn[b.dataset.rd]; this.dcall({ cmd: "d_act", value: "deny", key: b.dataset.rd }); });
    }
  }
  async renderDevMain() {
    const m = this.$("#dvm"), d = this.curDev(); if (!m) return;
    if (!d) { m.innerHTML = this.dsel === "all" ? `<div class="empty">Settings for every device, and for new ones.</div>` : `<div class="empty">No tablet picked.</div>`; return; }
    const w = d.size.w || 1920, h = d.size.h || 1200, dpr = d.size.dpr || 1, cw = Math.round(w / dpr), ch = Math.round(h / dpr);
    if (!m.querySelector("#dframe") || m.dataset.key !== d.screensaver || m.dataset.id !== d.id) {
      m.dataset.key = d.screensaver; m.dataset.id = d.id;
      m.innerHTML = `<div class="small">${esc(d.name)} · ${d.size.w ? `${d.size.w}×${d.size.h} @ ${dpr}×` : "screen size not reported yet"}</div>
        <div class="dvdev" id="dvdev"><iframe id="dframe" title="What it shows"></iframe></div><div class="dstat" id="dstat"></div>`;
      try { const r = await this.dws({ cmd: "d_view", key: d.screensaver, token: this.dtok }); this.dtok = r.token; } catch (e) { return; }
      const f = m.querySelector("#dframe"); if (!f) return;
      f.style.width = cw + "px"; f.style.height = ch + "px";
      f.src = `/ha_local_screensaver/?editor=${encodeURIComponent(this.dtok)}&studio=1`;
    } else if (this.dtok) this.dws({ cmd: "d_view", key: d.screensaver, token: this.dtok }).catch(() => {});   // keeps it open
    const dev = m.querySelector("#dvdev"), f = m.querySelector("#dframe");
    const lay = this.getAttribute("layout"), aw = m.clientWidth - 40;
    const ah = Math.max(160, !lay || lay === "wide" ? m.clientHeight - 110 : this.visH() * (lay === "phone" ? 0.32 : 0.4));
    const k = Math.min(aw / cw, ah / ch);
    dev.style.width = Math.round(cw * k) + "px"; dev.style.height = Math.round(ch * k) + "px"; f.style.transform = `scale(${k})`;
    const dot = { showing: "🟢", awake: "🟡", offline: "🔴" }[d.status];
    m.querySelector("#dstat").textContent = `${dot} ${d.status === "showing" ? `Showing ${d.screensaver_name}` : d.status === "awake" ? "Awake" : "Offline"} · checked in ${d.last_seen}` +
      (d.address ? ` · ${d.address}` : "") + (d.fully ? ` · via Fully Kiosk: ${d.fully}` : "");
  }
  renderDevRight() {
    const r = this.$("#dvr"), D = this.dev; if (!r) return;
    const tg = (id, label, on, dis) => `<label class="tg2"><span>${label}</span><input type="checkbox" id="${id}" ${on ? "checked" : ""} ${dis ? "disabled" : ""}></label>`;
    if (this.dsel === "all" && D.setup) {
      const A = D.all;
      r.innerHTML = `<h2>All devices</h2><h3>Device upkeep</h3>${tg("a_restart", "Refresh after HA restart", A.restart)}${tg("a_non", "Include non-Fully devices", A.non_fully)}
        <h3>New devices</h3>${tg("a_ck", "Check-in alerts", A.new_checkin)}<label class="f2">Alert after (minutes)<input type="number" id="a_min" min="5" step="5" value="${A.new_minutes}"></label>
        ${tg("a_rf", "Page refresh", A.new_refresh)}<label class="f2">Refresh every (hours of screensaver)<input type="number" id="a_hr" min="1" value="${A.new_hours}"></label>
        <div class="f2">Schedule${this.pkBtn("a_sch", (D.schedules.find(x => x.id === A.new_schedule) || { name: "None" }).name, "Schedule for new devices")}</div>`;
      const on = (id, f) => { const e = r.querySelector("#" + id); e.onchange = () => this.dsetv(f, e.type === "checkbox" ? e.checked : e.value, "all"); };
      on("a_restart", "restart"); on("a_non", "non_fully"); on("a_ck", "new_checkin"); on("a_min", "new_minutes"); on("a_rf", "new_refresh"); on("a_hr", "new_hours");
      r.querySelector("#a_sch").onclick = () => this.pick({ title: "Schedule for new devices", cur: A.new_schedule, items: D.schedules.map(x => ({ id: x.id, name: x.name })), onPick: v => this.dsetv("new_schedule", v, "all") });
      return;
    }
    const d = this.curDev(); if (!d) { r.innerHTML = ""; return; }
    const S = D.setup, C = d.controls;
    const sched = d.schedule ? `<div class="f2">Schedule${this.pkBtn("d_sch", d.schedule.name, "Schedule", !D.can.save)}</div>
      ${d.schedule.steps.length ? `<div class="dsteps">${d.schedule.steps.map(x => `<div>${esc(x)}</div>`).join("")}</div>` : ""}` : "";
    r.innerHTML = `<h2>${esc(d.name)}</h2><div class="small">${d.paired ? `Paired ${esc(d.paired)}` : ""}${d.area ? ` · Area: ${esc(d.area)}` : ""}</div>
      <h3>Device</h3>
      ${S ? `<label class="f2">Name<input id="d_name" value="${esc(d.name)}"></label>` : ""}
      <div class="f2">Assigned screensaver${this.pkBtn("d_scr", d.screensaver_name, "Assigned screensaver", !D.can.save)}</div>
      ${S ? tg("d_uf", "Uses Fully Kiosk", d.uses_fully) : ""}
      ${sched}
      ${S ? `${tg("d_ck", "Check-in alerts", d.checkin.on)}<label class="f2">Alert after (minutes)<input type="number" id="d_min" min="5" step="5" value="${d.checkin.minutes}"></label>
        ${tg("d_rf", "Page refresh", d.refresh.on)}<label class="f2">Refresh every (hours of screensaver)<input type="number" id="d_hr" min="1" value="${d.refresh.hours}"></label>
        <label class="f2">Screen size <small>${d.size.w ? `reported ${d.size.w}×${d.size.h} @ ${d.size.dpr}×` : ""}</small><input id="d_size" placeholder="As reported (or type 1920x1200)" value="${d.size.override ? d.size.override.join("x") : ""}"></label>`
        : `<p class="small">Last check-in ${esc(d.last_seen)}</p>`}
      <div class="btns">${D.can.save ? `<button id="d_refresh">⟳ Refresh now</button><button id="d_ident">◎ Identify</button>` : ""}${D.can.delete ? `<button id="d_unpair" class="danger">Unpair…</button>` : ""}</div>
      ${S ? `<h3>Device controls (Fully Kiosk)</h3>
        <label class="f2">Fully Kiosk device<select id="d_pin"><option value="">Auto (matched by address)${!d.fully_pin && d.fully ? ": " + esc(d.fully) : ""}</option>${(D.fully_devices || []).map(f => `<option value="${esc(f.id)}" ${f.id === d.fully_pin ? "selected" : ""}>${esc(f.name)}${f.address ? ` (${esc(f.address)})` : ""}</option>`).join("")}</select></label>
        <div class="fl2">Its addresses</div>${d.addrs.map(a => `<div class="addr">${esc(a.address)} <small>${a.own ? "checks in from here" : "also this device"}</small>${a.own ? "" : `<button class="x" data-rm="${esc(a.address)}" aria-label="Remove">✕</button>`}</div>`).join("")}
        <div class="addrow"><input id="d_addr" placeholder="Add an address (192.168.1.50)"><button id="d_add">Add</button></div>
        ${C ? `${C.shot ? `<img class="shot" alt="Screenshot" src="${esc(this.shotUrl(C.shot))}">` : ""}
          <p class="small">Screen ${C.screen === null ? "?" : C.screen ? "on" : "off"}${C.battery !== null ? ` · Battery ${C.battery}%${C.charging ? " · charging" : ""}` : ""}${C.reachable ? "" : " · not reachable right now"}</p>
          ${tg("d_fss", "Screensaver", C.screensaver)}<label class="f2">Screensaver timer (seconds)<input type="number" id="d_ftm" min="10" step="5" value="${C.timer ?? ""}"></label>
          ${tg("d_fmo", "Motion detection", C.motion)}
          <div class="btns"><button id="d_fls">Load start URL</button><button id="d_frs">Restart app…</button></div>
          ${D.admin ? tg("d_fki", "Kiosk Mode", C.kiosk) + `<p class="small">Kiosk Mode needs Fully Plus and a Kiosk PIN set on the tablet.</p>` : ""}`
        : `<p class="small">${d.uses_fully ? "No Fully Kiosk device matched yet: pick one above or add the address it uses." : "Set not to use Fully Kiosk."}</p>`}` : ""}`;
    const $ = id => r.querySelector("#" + id);
    const bind = (id, f, conv) => { const e = $(id); if (e) e.onchange = () => this.dsetv(f, conv ? conv(e) : (e.type === "checkbox" ? e.checked : e.value)); };
    bind("d_name", "name"); bind("d_uf", "uses_fully"); bind("d_ck", "checkin");
    if ($("d_scr")) $("d_scr").onclick = () => this.pick({ title: `Screensaver for ${d.name}`, cur: d.screensaver, items: D.screensavers.map(x => ({ id: x.key, name: x.name })), onPick: v => this.dsetv("screensaver", v) });
    if ($("d_sch")) $("d_sch").onclick = () => this.pick({ title: `Schedule for ${d.name}`, cur: d.schedule.id, items: [...D.schedules.map(x => ({ id: x.id, name: x.name })), { id: "None", name: "None", detail: "hands off" }], onPick: v => this.dsetv("schedule", v) });
    bind("d_min", "checkin_minutes"); bind("d_rf", "refresh"); bind("d_hr", "refresh_hours"); bind("d_size", "size"); bind("d_pin", "fully_pin");
    bind("d_fss", "fully_screensaver"); bind("d_ftm", "fully_timer"); bind("d_fmo", "fully_motion"); bind("d_fki", "fully_kiosk");
    const act = (id, v, ask) => { const e = $(id); if (e) e.onclick = () => { if (ask && !confirm(ask)) return; this.dcall({ cmd: "d_act", key: d.id, value: v }); }; };
    act("d_refresh", "refresh"); act("d_ident", "identify"); act("d_unpair", "unpair", `Unpair ${d.name}? It shows the pairing code again until someone approves it.`);
    act("d_fls", "load_start"); act("d_frs", "restart", `Restart Fully Kiosk on ${d.name}?`);
    const add = $("d_add"); if (add) add.onclick = () => this.dsetv("add_address", $("d_addr").value);
    r.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => this.dsetv("remove_address", b.dataset.rm));
  }
  shotUrl(ent) {
    const st = this._hass && this._hass.states[ent];
    return st && st.attributes.access_token ? `/api/image_proxy/${ent}?token=${st.attributes.access_token}&t=${Date.now() >> 14}` : "";
  }
  /* ---------------- 0.9.11 Users tab: View / Save / New / Delete per area, Studio-made logins ---------------- */
  async openUsers() {
    try { this.users = await this.dws({ cmd: "u_list" }); } catch (e) { this.say(e.message || String(e)); return; }
    this.renderUsers();
  }
  async ucall(m) {
    try { const r = await this.dws(m); this.users = r; if (r.made) this.usel = r.made; this.renderManage(); return r; }
    catch (e) { this.say(e.message || String(e)); this.renderManage(); return null; }
  }
  renderUsers() {
    const p = this.$("#userpane"), U = this.users; if (!p || !U) return;
    if (!p.querySelector(".uv")) {
      p.innerHTML = `<div class="dv uv"><aside class="dvl"><input id="uq" type="search" placeholder="🔍 Search users" aria-label="Search users">
        <div id="unewb"></div><div id="ulist"></div></aside><main class="ug" id="ug"></main><aside class="dvr" id="ur"></aside></div>`;
      const q = p.querySelector("#uq"); q.value = this.uq || ""; q.oninput = () => { this.uq = q.value; this.renderUserList(); };
    }
    if (!U.users.find(u => u.id === this.usel)) this.usel = (U.users.find(u => !u.admin && !u.self) || U.users[0] || {}).id;
    p.querySelector(".uv").toggleAttribute("data-detail", !!this.udetail);
    p.querySelector("#unewb").innerHTML = U.mine.includes("users.new") ? `<button class="primary wide" id="unew">+ New user</button>` : "";
    const nb = p.querySelector("#unew"); if (nb) nb.onclick = () => this.uNew();
    this.renderUserList(); this.renderUserGrid(); this.renderUserRight();
  }
  renderUserList() {
    const U = this.users, box = this.$("#ulist"); if (!box) return;
    const q = (this.uq || "").trim().toLowerCase();
    const list = U.users.filter(u => !q || [u.name, u.username, u.summary].some(x => x && x.toLowerCase().includes(q)));
    box.innerHTML = list.map(u => `<button class="dvi urow ${u.id === this.usel ? "on" : ""}" data-u="${esc(u.id)}"><span class="un"><span>${esc(u.name)}${u.admin ? ` <span class="b ship">admin</span>` : ""}${u.made ? ` <span class="b ship">made here</span>` : ""}${u.self ? ` <span class="small">· you</span>` : ""}</span>
      <small>${esc(u.summary)}</small></span><span class="chev">›</span></button>`).join("") || `<p class="small">No users match.</p>`;
    box.querySelectorAll("[data-u]").forEach(b => b.onclick = () => { this.usel = b.dataset.u; this.udetail = true; this.renderUsers(); });
  }
  renderUserGrid() {                                   // 0.10.0: read-only "What Jordan can do", one row per group
    const U = this.users, g = this.$("#ug"), u = U.users.find(x => x.id === this.usel); if (!g) return;
    if (!u) { g.innerHTML = `<div class="empty">No user picked.</div>`; return; }
    const first = (u.name || "").split(" ")[0] || "They";
    if (u.admin) { g.innerHTML = `<h3>What ${esc(first)} can do</h3><div class="info">Everything: admins always have every permission and aren't put in groups.</div>`; return; }
    const K = [["screensavers", "Screensavers"], ["templates", "Templates"], ["tablets", "Devices"], ["schedules", "Schedules"], ["folders", "Catalog"]];
    g.innerHTML = `<h3>What ${esc(first)} can do</h3>${u.what.length ? `<div class="utw"><table class="ugrid wcan"><tr><th>From</th><th>Covers</th>${K.map(k => `<th>${k[1]}</th>`).join("")}</tr>
      ${u.what.map(w => `<tr><td>${esc(w.name)}</td><td class="cv">${esc(w.covers)}</td>${K.map(k => `<td>${w.can[k[0]] ? esc(w.can[k[0]].join(", ")) : "—"}</td>`).join("")}</tr>`).join("")}
      <tr class="dim"><td>Everything else</td><td class="cv" colspan="${K.length + 1}">not available</td></tr></table></div>` : `<p class="small">Not in any group yet, so nothing in the Studio.</p>`}
      ${u.what.some(w => Object.keys(w.install).length) ? `<p class="small">Install-wide: ${esc([...new Set(u.what.flatMap(w => Object.keys(w.install)))].join(", "))}.</p>` : ""}
      <div class="note2">${u.studio_only ? `Studio only: <b>yes</b> · ${u.dashboards === null ? "keeps all dashboards" : u.dashboards.length ? `keeps ${esc(u.dashboards.join(", "))}` : "the Studio full screen, no sidebar"}` : "Studio only: <b>no</b> (full Home Assistant)"}.
        Change what a group gives in Management › Permission groups.</div>`;
  }
  renderUserRight() {
    const U = this.users, r = this.$("#ur"), u = U.users.find(x => x.id === this.usel); if (!r) return;
    if (!u || u.admin || u.self) { r.innerHTML = ""; return; }
    const mine = new Set(U.mine), save = mine.has("users.save"), d = this.udraft && this.udraft.id === u.id ? this.udraft : (this.uTake(u), this.udraft);
    const redraw = () => this.renderManage();
    r.innerHTML = `<h3>Login</h3>${u.made && save ? `<label class="f2">Display name<input id="u_name" value="${esc(d.name)}"></label>
        <label class="tg2"><span>Only from the home network</span><input type="checkbox" id="u_lo" ${d.local_only ? "checked" : ""}></label>
        <div class="btns"><button id="u_pw">Reset password…</button></div>`
      : `<p class="small">${u.made ? "" : "Its name, password and where it can sign in from are in Settings › People."}</p>`}
      <h3>Permission groups <span class="small">${d.groups.length}</span></h3>
      ${d.groups.map(g => `<div class="mem"><span>${esc(g.name)}</span>${g.can_change ? `<button class="x" data-ugo="${esc(g.id)}" aria-label="Take out of ${esc(g.name)}">✕</button>` : ""}</div>`).join("") || `<p class="small">None yet.</p>`}
      ${save && U.groups.length ? `<button class="linkbtn" id="u_addg">+ Add to groups…</button>` : ""}
      ${mine.has("users.delete") && u.groups.length ? `<h3>Remove</h3><button class="danger" id="u_rm">Delete from the Studio…</button>
        <p class="small">Takes ${esc(u.name)} out of every group. The Home Assistant login stays (Settings › People).</p>` : ""}`;
    const $ = id => r.querySelector("#" + id);
    if ($("u_name")) $("u_name").oninput = () => { const was = this.udirty(); d.name = $("u_name").value;
      if (was !== this.udirty()) { const pos = $("u_name").selectionStart; redraw(); const i = this.$("#u_name"); if (i) { i.focus(); i.setSelectionRange(pos, pos); } } };
    if ($("u_lo")) $("u_lo").onchange = () => { d.local_only = $("u_lo").checked; redraw(); };
    if ($("u_pw")) $("u_pw").onclick = () => this.uPassword(u);
    if ($("u_rm")) $("u_rm").onclick = () => { if (confirm(`Delete ${u.name} from the Studio? They come out of every group; their Home Assistant login stays.`)) { this.udraft = null; this.ucall({ cmd: "u_remove", key: u.id }); } };
    r.querySelectorAll("[data-ugo]").forEach(b => b.onclick = () => { d.groups = d.groups.filter(g => g.id !== b.dataset.ugo); redraw(); });
    if ($("u_addg")) $("u_addg").onclick = () => {
      this.pickMany({ title: `Groups for ${d.name}`, items: U.groups.map(g => ({ id: g.id, name: g.name })), cur: d.groups.map(g => g.id).filter(id => U.groups.some(g => g.id === id)),
        onDone: ids => { const keep = d.groups.filter(g => !U.groups.some(x => x.id === g.id));
          d.groups = [...keep, ...ids.map(id => ({ id, name: U.groups.find(g => g.id === id).name, can_change: true }))]; redraw(); } });
    };
  }
  uNew() {
    const U = this.users, box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg wide3" role="dialog" aria-modal="true"><h2>New user</h2>
      <label class="f2">Display name<input id="n_name" autocomplete="off"></label>
      <label class="f2">Username<input id="n_user" autocomplete="off" autocapitalize="none"></label>
      <div class="two2"><label class="f2">Password<input id="n_pw" type="password" autocomplete="new-password"></label><label class="f2">Again<input id="n_pw2" type="password" autocomplete="new-password"></label></div>
      <label class="tg2"><span>Only from the home network</span><input type="checkbox" id="n_lo" checked></label>
      <div class="f2">Permission groups${U.new_needs_group ? " <small>at least one</small>" : ""}<div class="ngl">${U.groups.map(g => `<label class="pkd"><input type="checkbox" data-ng="${esc(g.id)}" ${U.groups.length === 1 ? "checked" : ""}><span class="dn">${esc(g.name)}</span></label>`).join("") || `<p class="small">No groups you can add people to yet.</p>`}</div></div>
      <p class="small">Makes a regular (not admin) Home Assistant login. What they can do comes from their groups.</p>
      <div class="btns"><button id="n_no">Cancel</button><button class="primary" id="n_yes">Create</button></div></div></div>`;
    const $ = id => this.$("#" + id);
    $("n_no").onclick = () => { box.innerHTML = ""; };
    $("n_yes").onclick = async () => {
      const r = await this.ucall({ cmd: "u_new", data: { name: $("n_name").value, username: $("n_user").value, password: $("n_pw").value,
        again: $("n_pw2").value, local_only: $("n_lo").checked, groups: [...box.querySelectorAll("[data-ng]:checked")].map(c => c.dataset.ng) } });
      if (r) { box.innerHTML = ""; this.say("Login made. They sign in on the Home Assistant login page."); }
    };
  }
  uPassword(u) {
    const box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>Reset ${esc(u.name)}'s password</h2>
      <label class="f2">New password<input id="p_pw" type="password" autocomplete="new-password"></label><label class="f2">Again<input id="p_pw2" type="password" autocomplete="new-password"></label>
      <p class="small">They're signed out everywhere and sign in again with the new one.</p>
      <div class="btns"><button id="p_no">Cancel</button><button class="primary" id="p_yes">Reset</button></div></div></div>`;
    this.$("#p_no").onclick = () => { box.innerHTML = ""; };
    this.$("#p_yes").onclick = async () => {
      const r = await this.ucall({ cmd: "u_login", key: u.id, data: { password: this.$("#p_pw").value, again: this.$("#p_pw2").value } });
      if (r) { box.innerHTML = ""; this.say(`${u.name}'s password was reset.`); }
    };
  }
  /* ---------------- 0.9.11 Schedules tab ---------------- */
  async openSchedules() {
    await this.loadSchedules(this.ssid);
    clearInterval(this.spoll);
    this.spoll = setInterval(() => { if (!document.hidden && this.view === "schedules") this.loadSchedules(this.ssid, true); else if (this.view !== "schedules") clearInterval(this.spoll); }, 15000);
  }
  async loadSchedules(sid, quiet) {
    let r; try { r = await this.dws({ cmd: "s_list", key: sid || undefined }); } catch (e) { if (!quiet) this.say(e.message || String(e)); return; }
    this.sTake(r, quiet);
  }
  sTake(r, quiet) {
    const same = this.sch && this.sch.schedule.id === r.schedule.id;
    this.sch = r; this.ssid = r.schedule.id;
    if (!same || !this.sdirty) {
      this.sdraft = JSON.parse(JSON.stringify({ name: r.schedule.name, full_mode: r.schedule.full_mode, steps: r.schedule.steps }));
      this.sdirty = false;
      if (!same) { this.sstep = r.schedule.running; this.sday = 0; this.smore = false; }
      this.sstep = Math.min(this.sstep || 0, this.sdraft.steps.length - 1);
    }
    if (r.note) { this.say(r.note); delete r.note; }
    const pane = this.$("#schedpane");
    const typing = quiet && pane && pane.contains(this.shadowRoot.activeElement) && /INPUT|SELECT/.test(this.shadowRoot.activeElement.tagName);
    if (typing) { this.renderSchedDevs(); this.renderSchedMain(); return; }
    this.renderSchedules();
  }
  async scall(m) {
    try { const r = await this.dws(m); if (m.cmd !== "s_devices") this.sTake(r); return r; }
    catch (e) { this.say(e.message || String(e)); return null; }
  }
  sDirty() { this.sdirty = true; this.renderSchedules(); }
  sLabel(s) {
    if (s.at === "time") { const [h, m] = s.time.split(":").map(Number); return `${(h % 12) || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; }
    const o = +s.offset || 0; return (s.at === "sunrise" ? "Sunrise" : "Sunset") + (o ? ` ${o > 0 ? "+" : "−"}${Math.abs(o)} min` : "");
  }
  sDays(d) {
    const N = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], x = [...d].sort();
    if (x.length === 7) return "every day"; if (x.join() === "0,1,2,3,4") return "weekdays"; if (x.join() === "5,6") return "weekends";
    if (x.length >= 3 && x[x.length - 1] - x[0] === x.length - 1) return `${N[x[0]]}–${N[x[x.length - 1]]}`;
    return x.map(i => N[i]).join(", ");
  }
  sPct(v) { v = +v || 0; return v <= 0 ? "lowest" : v >= 255 ? "100%" : v / 255 * 100 < 1 ? "under 1%" : `${Math.round(v / 255 * 100)}%`; }   // 0.9.14: a hint, never 0% above 0
  sMin(s, d) {
    if (s.at === "time") { const [h, m] = s.time.split(":").map(Number); return h * 60 + m; }
    return Math.max(0, Math.min(1439, (s.at === "sunrise" ? d.sunrise : d.sunset) + (+s.offset || 0)));
  }
  sOrder(steps, d) { return steps.map((s, i) => ({ i, m: this.sMin(s, d) })).filter(x => steps[x.i].days.includes(d.weekday)).sort((a, b) => a.m - b.m || a.i - b.i); }
  sPlan(k) {
    const D = this.sch.schedule.days, steps = this.sdraft.steps;
    let carry = 0;
    for (let b = 1; b <= 7; b++) { const o = this.sOrder(steps, D[(k - b + 14) % 7]); if (o.length) { carry = o[o.length - 1].i; break; } }
    const plan = [{ at: 0, i: carry }];
    for (const x of this.sOrder(steps, D[k])) { if (x.m === 0) plan[0].i = x.i; else plan.push({ at: x.m, i: x.i }); }
    return plan;
  }
  renderSchedules() {
    const pane = this.$("#schedpane"), R = this.sch; if (!pane || !R) return;
    if (!pane.querySelector(".sv")) {
      pane.innerHTML = `<div class="dv sv"><aside class="dvl" id="sl"></aside><main class="sm" id="sm"></main><aside class="dvr" id="sr"><div id="sstep"></div><div id="sdevs"></div></aside></div>`;
    }
    this.renderSchedLeft(); this.renderSchedMain(); this.renderSchedStep(); this.renderSchedDevs();
  }
  renderSchedLeft() {
    const l = this.$("#sl"), R = this.sch, C = R.can, d = this.sdraft, ro = !C.save; if (!l) return;
    const day = R.schedule.days[this.sday || 0];
    const order = this.sOrder(d.steps, day).map(x => x.i), rest = d.steps.map((_, i) => i).filter(i => !order.includes(i));
    l.innerHTML = `<h3>This schedule</h3>
      ${ro ? `<div class="info"><b>${esc(d.name)}</b><br><small>Screen brightness: ${d.full_mode === "set" ? "set by the schedule" : "left to the tablet"}</small></div>`
        : `<label class="f2">Name<input id="s_name" value="${esc(d.name)}"></label>
      <div class="f2">Screen brightness<div class="seg" style="margin-top:4px"><button data-fm="tablet" class="${d.full_mode === "tablet" ? "on" : ""}">Leave to the tablet</button><button data-fm="set" class="${d.full_mode === "set" ? "on" : ""}">Set by the schedule</button></div></div>`}
      <h3>Steps</h3>${[...order, ...rest].map(i => { const s = d.steps[i], off = !order.includes(i);
        return `<button class="stp ${i === this.sstep ? "on" : ""} ${off ? "off" : ""}" data-st="${i}"><b>${esc(this.sLabel(s))}</b><small>${esc(this.sDays(s.days))}<br>${s.saver}${d.full_mode === "set" ? ` · ${s.full}` : ""}</small></button>`; }).join("")}
      ${ro ? "" : `<button class="wide" id="s_add" ${d.steps.length >= 24 ? "disabled" : ""}>+ Add a step</button>`}
      ${C.delete ? `<h3>All schedules</h3><label class="tg2"><span>Keep levels in step</span><input type="checkbox" id="s_keep" ${R.keep ? "checked" : ""}></label>
        <div class="f2">Schedule for new devices${this.pkBtn("s_newd", (R.schedules.find(x => x.id === R.new_schedule) || { name: "None" }).name, "Schedule for new devices")}</div>
        ${R.schedule.standard ? "" : `<button class="danger wide" id="s_del">Delete ${esc(R.schedule.name)}…</button>`}` : ""}`;
    const $ = id => l.querySelector("#" + id);
    l.querySelectorAll("[data-s]").forEach(b => b.onclick = () => this.sSwitch(b.dataset.s));
    l.querySelectorAll("[data-st]").forEach(b => b.onclick = () => { this.sstep = +b.dataset.st; this.ssheet = true; this.renderSchedules(); });
    l.querySelectorAll("[data-fm]").forEach(b => b.onclick = () => { d.full_mode = b.dataset.fm; this.sDirty(); });
    if ($("s_name")) $("s_name").oninput = () => { d.name = $("s_name").value; if (!this.sdirty) { this.sdirty = true; this.renderSchedMain(); } };
    if ($("s_add")) $("s_add").onclick = () => { const src = d.steps[this.sstep] || {}; d.steps.push({ at: "time", offset: 0, time: "12:00", saver: src.saver ?? 20, full: src.full ?? 150, days: [0, 1, 2, 3, 4, 5, 6] }); this.sstep = d.steps.length - 1; this.ssheet = true; this.sDirty(); };
    if ($("s_new")) $("s_new").onclick = () => this.sNew();
    if ($("s_keep")) $("s_keep").onchange = () => this.scall({ cmd: "s_all", key: this.ssid, field: "keep", value: $("s_keep").checked });
    if ($("s_newd")) $("s_newd").onclick = () => this.pick({ title: "Schedule for new devices", cur: R.new_schedule,
      items: [...R.schedules.map(x => ({ id: x.id, name: x.name })), { id: "None", name: "None", detail: "hands off" }],
      onPick: v => this.scall({ cmd: "s_all", key: this.ssid, field: "new_schedule", value: v }) });
    if ($("s_del")) $("s_del").onclick = () => { if (confirm(`Delete ${R.schedule.name}? Its devices move to the schedule for new devices.`)) this.scall({ cmd: "s_delete", key: this.ssid }); };
  }
  sSwitch(sid) {
    if (sid === this.ssid) return;
    if (this.sdirty && !confirm(`Discard your unsaved changes to ${this.sch.schedule.name}?`)) { this.renderSchedules(); return; }
    this.sdirty = false; this.ssheet = false; this.loadSchedules(sid);
  }
  renderSchedMain() {
    const m = this.$("#sm"), R = this.sch, S = R.schedule, C = R.can, d = this.sdraft; if (!m) return;
    const N = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], k = this.sday || 0, day = S.days[k];
    const plan = this.sPlan(k), W = 1440;
    const seg = (f, i) => { const v = d.steps[plan[i].i][f], a = plan[i].at, b = i + 1 < plan.length ? plan[i + 1].at : W;
      return `<div class="sg ${plan[i].i === this.sstep ? "on" : ""}" data-st="${plan[i].i}" style="left:${a / W * 100}%;width:${(b - a) / W * 100}%;background:rgba(255,200,80,${(0.14 + v / 255 * 0.8).toFixed(3)});color:${v > 150 ? "#222" : "#ddd"}" title="${esc(this.sLabel(d.steps[plan[i].i]))} · ${v} (${this.sPct(v)})">${b - a >= 75 ? v : ""}</div>`; };
    const lane = f => plan.map((_, i) => seg(f, i)).join("");
    const counts = {}; S.devices.forEach(x => { counts[x.status] = (counts[x.status] || 0) + 1; });
    const bad = S.devices.filter(x => x.status === "didn't stick" || x.status === "offline");
    const dirty = this.sdirty;
    m.innerHTML = `<div class="shead">${this.pkBtn("s_pk", S.name, "Schedule")}${C.new ? `<button id="s_new2">+<span class="wtxt"> New</span></button>` : ""}<div class="sbar">${dirty ? `<span class="dot">● Unsaved changes</span>` : `<span class="ok">All saved</span>`}<span class="grow"></span>
        ${C.save ? `<button id="s_send" ${dirty ? "disabled title=\"Save first\"" : ""}>Send levels now</button><button id="s_disc" ${dirty ? "" : "disabled"}>Discard</button><button class="primary" id="s_save" ${dirty ? "" : "disabled"}>Save</button>` : ""}</div></div>
      <div class="sdays">${S.days.map((x, i) => `<button data-day="${i}" class="${i === k ? "on" : ""}">${x.today ? "Today" : N[x.weekday]}</button>`).join("")}</div>
      <div class="small">${esc(d.name)} · ${day.today ? "today" : ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][day.weekday]} · dimmed steps don't run that day</div>
      <div class="tl"><div class="tll">Screensaver<br><small>brightness</small></div><div class="lane">${lane("saver")}</div>
        <div class="tll">Screen<br><small>brightness</small></div><div class="lane ${d.full_mode === "set" ? "" : "tab"}">${d.full_mode === "set" ? lane("full") : `<span>Left to the tablet</span>`}</div>
        <div></div><div class="hrs">${["12a", "3a", "6a", "9a", "12p", "3p", "6p", "9p", "12a"].map((h, i) => `<span style="left:${i / 8 * 100}%">${h}</span>`).join("")}
          ${day.today ? `<i class="now" style="left:${S.now / W * 100}%"></i>` : ""}</div></div>
      <div class="ssum">${S.devices.length} device${S.devices.length === 1 ? "" : "s"}${["in step", "sending", "didn't stick", "offline"].filter(x => counts[x]).map(x => ` · ${counts[x]} ${x}`).join("")}</div>
      ${bad.map(x => `<div class="sprob">✕ ${esc(x.name)}: ${x.status === "offline" ? "offline (Fully not reachable)" : "levels didn't stick"}</div>`).join("")}
      ${R.fully ? "" : `<p class="small">No Fully Kiosk Browser devices in Home Assistant yet: schedules set brightness through it.</p>`}`;
    const $ = id => m.querySelector("#" + id);
    m.querySelectorAll("[data-day]").forEach(b => b.onclick = () => { this.sday = +b.dataset.day; this.renderSchedules(); });
    m.querySelectorAll(".sg").forEach(b => b.onclick = () => { this.sstep = +b.dataset.st; this.ssheet = true; this.renderSchedules(); });
    if ($("s_save")) $("s_save").onclick = () => this.sSave();
    if ($("s_disc")) $("s_disc").onclick = () => { this.sdirty = false; this.sTake(this.sch); };
    if ($("s_send")) $("s_send").onclick = () => this.scall({ cmd: "s_send", key: this.ssid });
    $("s_pk").onclick = () => this.pick({ title: "Schedules", cur: S.id,
      items: R.schedules.map(x => ({ id: x.id, name: x.name, detail: `${x.devices} device${x.devices === 1 ? "" : "s"}` })),
      onPick: v => this.sSwitch(v), actions: C.new ? [{ label: "+ New schedule", onClick: () => this.sNew() }] : [] });
    if ($("s_new2")) $("s_new2").onclick = () => this.sNew();
  }
  async sSave() {
    const d = this.sdraft, cur = JSON.stringify(d.steps[this.sstep]);
    const r = await this.scall({ cmd: "s_save", key: this.ssid, data: { name: d.name, full_mode: d.full_mode, steps: d.steps } });
    if (r) { const i = this.sdraft.steps.findIndex(s => JSON.stringify(s) === cur); if (i >= 0) { this.sstep = i; this.renderSchedules(); } }
  }
  renderSchedStep() {
    const box = this.$("#sstep"), R = this.sch, d = this.sdraft, ro = !R.can.save, s = d.steps[this.sstep]; if (!box) return;
    this.toggleAttribute("ssheet", !!this.ssheet);
    if (!s) { box.innerHTML = ""; return; }
    if (ro) {
      box.innerHTML = `<div class="grab"></div><div class="ssh"><h2>Step ${this.sstep + 1} · ${esc(this.sLabel(s))}</h2><button class="phoneonly" id="s_done">Done</button></div>
        <div class="info">Runs ${esc(this.sDays(s.days))}<br>Screensaver brightness ${s.saver} · ${this.sPct(s.saver)}<br>Screen brightness ${d.full_mode === "set" ? `${s.full} · ${this.sPct(s.full)}` : "left to the tablet"}</div>`;
      const dn = box.querySelector("#s_done"); if (dn) dn.onclick = () => { this.ssheet = false; this.toggleAttribute("ssheet", false); };
      return;
    }
    const D = ["M", "T", "W", "T", "F", "S", "S"], dis = "";
    const lvl = (id, label, f) => `<div class="f2">${label}<span class="lv">${s[f]} · ${this.sPct(s[f])}</span>
      <div class="pm"><button data-pm="${f}" data-d="-1" ${dis} aria-label="Less">−</button><input type="range" id="${id}" min="0" max="255" step="1" value="${s[f]}" ${dis}><button data-pm="${f}" data-d="1" ${dis} aria-label="More">+</button></div></div>`;
    box.innerHTML = `<div class="grab"></div><div class="ssh"><h2>Step ${this.sstep + 1} · ${esc(this.sLabel(s))}</h2><button class="phoneonly" id="s_done">Done</button></div>
      <h3>When</h3><div class="seg">${[["sunrise", "Sunrise"], ["sunset", "Sunset"], ["time", "At a time"]].map(([v, t]) => `<button data-at="${v}" class="${s.at === v ? "on" : ""}" ${dis}>${t}</button>`).join("")}</div>
      ${s.at === "time" ? `<label class="f2">Time<input type="time" id="s_time" value="${esc(s.time)}" ${dis}></label>`
        : `<label class="f2">Minutes before (−) or after (+)<input type="number" id="s_off" min="-240" max="240" step="5" value="${+s.offset || 0}" ${dis}></label>`}
      <h3>Days</h3><div class="sdc">${D.map((x, i) => `<button data-dy="${i}" class="${s.days.includes(i) ? "on" : ""}" ${dis} aria-label="${["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"][i]}">${x}</button>`).join("")}</div>
      ${ro ? "" : `<div class="sdq"><button data-q="0,1,2,3,4,5,6">Every day</button><button data-q="0,1,2,3,4">Weekdays</button><button data-q="5,6">Weekends</button></div>`}
      <h3>Levels</h3>${lvl("s_sv", "Screensaver brightness (0–255)", "saver")}
      ${d.full_mode === "set" ? lvl("s_fu", "Screen brightness (0–255)", "full") : `<p class="small">Screen brightness is left to the tablet (This schedule › Screen brightness).</p>`}
      ${ro || d.steps.length <= 1 ? "" : `<div class="btns"><button class="danger" id="s_rm">Delete step</button></div>`}`;
    if (ro) return;
    const $ = id => box.querySelector("#" + id);
    const set = (f, v) => { s[f] = v; this.sDirty(); };
    box.querySelectorAll("[data-at]").forEach(b => b.onclick = () => set("at", b.dataset.at));
    if ($("s_time")) $("s_time").onchange = () => { if ($("s_time").value) set("time", $("s_time").value.slice(0, 5)); };
    if ($("s_off")) $("s_off").onchange = () => set("offset", Math.max(-240, Math.min(240, parseInt($("s_off").value, 10) || 0)));
    box.querySelectorAll("[data-dy]").forEach(b => b.onclick = () => { const i = +b.dataset.dy, has = s.days.includes(i);
      if (has && s.days.length === 1) { this.say("A step runs on at least one day."); return; }
      set("days", has ? s.days.filter(x => x !== i) : [...s.days, i].sort()); });
    box.querySelectorAll("[data-q]").forEach(b => b.onclick = () => set("days", b.dataset.q.split(",").map(Number)));
    const slide = (id, f) => { const e = $(id); if (!e) return;
      e.oninput = () => { s[f] = +e.value; const lv = e.closest(".f2").querySelector(".lv"); lv.textContent = `${s[f]} · ${this.sPct(s[f])}`; };
      e.onchange = () => set(f, +e.value); };
    slide("s_sv", "saver"); slide("s_fu", "full");
    box.querySelectorAll("[data-pm]").forEach(b => b.onclick = () => { const f = b.dataset.pm; set(f, Math.max(0, Math.min(255, s[f] + +b.dataset.d))); });
    if ($("s_rm")) $("s_rm").onclick = () => { d.steps.splice(this.sstep, 1); this.sstep = Math.max(0, this.sstep - 1); this.sDirty(); };
    const done = box.querySelector("#s_done"); if (done) done.onclick = () => { this.ssheet = false; this.toggleAttribute("ssheet", false); };
  }
  renderSchedDevs() {
    const box = this.$("#sdevs"), R = this.sch, S = R.schedule, C = R.can; if (!box) return;
    const q = (this.sq || "").trim().toLowerCase();
    const list = S.devices.filter(x => !q || [x.name, x.area].some(v => v && v.toLowerCase().includes(q)));
    const show = this.smore || q ? list : list.slice(0, 8);
    const dot = { "in step": "g", sending: "y", "didn't stick": "r", offline: "r" };
    box.innerHTML = `<h3>Devices on ${esc(S.name)} (${S.devices.length})</h3>
      ${S.devices.length > 6 ? `<input id="s_q" type="search" placeholder="🔍 Search" aria-label="Search devices" value="${esc(this.sq || "")}">` : ""}
      ${show.map(x => `<div class="sdl"><span class="sd2 ${dot[x.status] || ""}"></span><span class="dn">${esc(x.name)}</span><small>${esc(x.status)}</small>${C.save ? `<button class="x" data-off="${esc(x.id)}" aria-label="Take ${esc(x.name)} off" title="Take off this schedule (hands off)">✕</button>` : ""}</div>`).join("")
        || `<p class="small">${S.devices.length ? "No devices match." : "No devices on this schedule."}</p>`}
      ${list.length > show.length ? `<button class="linkbtn" id="s_more">+ ${list.length - show.length} more</button>` : ""}
      ${C.save ? `<button class="wide" id="s_adddev">+ Add devices…</button>` : ""}`;
    const sq = box.querySelector("#s_q"); if (sq) { sq.oninput = () => { this.sq = sq.value; this.renderSchedDevs(); const n = this.$("#s_q"); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }; }
    const more = box.querySelector("#s_more"); if (more) more.onclick = () => { this.smore = true; this.renderSchedDevs(); };
    box.querySelectorAll("[data-off]").forEach(b => b.onclick = () => this.scall({ cmd: "s_assign", key: this.ssid, value: "off", data: { ids: [b.dataset.off] } }));
    const add = box.querySelector("#s_adddev"); if (add) add.onclick = () => this.sAddDevices();
  }
  async sAddDevices() {
    const r = await this.scall({ cmd: "s_devices", key: this.ssid }); if (!r) return;
    const box = this.$("#modal"), picked = new Set();
    let q = "", g = this.sgroup || "schedule";
    const draw = () => {
      const list = r.devices.filter(x => !q || [x.name, x.area, x.screensaver, x.schedule].some(v => v && v.toLowerCase().includes(q)));
      const key = x => g === "schedule" ? x.schedule : g === "screensaver" ? x.screensaver : g === "area" ? (x.area || "No area") : "";
      const groups = new Map(); list.sort((a, b) => a.name.localeCompare(b.name)).forEach(x => { const k = key(x); if (!groups.has(k)) groups.set(k, []); groups.get(k).push(x); });
      box.querySelector("#a_list").innerHTML = [...groups.keys()].sort((a, b) => a.localeCompare(b)).map(k => `${k ? `<h3>${esc(k)}${groups.get(k).some(x => !x.here) ? ` <button class="mini" data-all="${esc(k)}">Select all</button>` : ""}</h3>` : ""}
        ${groups.get(k).map(x => `<label class="pkd"><input type="checkbox" data-id="${esc(x.id)}" ${x.here || picked.has(x.id) ? "checked" : ""} ${x.here ? "disabled" : ""}><span class="dn">${esc(x.name)}</span><small>${x.here ? "already on it" : `on ${esc(x.schedule)}`}</small></label>`).join("")}`).join("")
        || `<p class="small">${r.devices.length ? "No devices match." : "No Fully Kiosk devices in Home Assistant."}</p>`;
      box.querySelectorAll("[data-id]").forEach(c => c.onchange = () => { c.checked ? picked.add(c.dataset.id) : picked.delete(c.dataset.id); foot(); });
      box.querySelectorAll("[data-all]").forEach(b => b.onclick = () => { groups.get(b.dataset.all).filter(x => !x.here).forEach(x => picked.add(x.id)); draw(); });
      foot();
    };
    const foot = () => { const n = picked.size, b = box.querySelector("#a_yes"); b.disabled = !n; b.textContent = n ? `Add ${n} device${n === 1 ? "" : "s"}` : "Add devices"; box.querySelector("#a_n").textContent = n ? `${n} picked` : ""; };
    box.innerHTML = `<div class="scrim"><div class="pk sadd" role="dialog" aria-modal="true"><div class="pkh"><h2>Add devices to ${esc(this.sch.schedule.name)}</h2><button id="a_no">Cancel</button></div>
      <div class="pks sadds"><input id="a_q" type="search" placeholder="🔍 Search tablets" aria-label="Search tablets"><select id="a_g" aria-label="Group by"><option value="schedule">Group by: Schedule</option><option value="screensaver">Group by: Screensaver</option><option value="area">Group by: Area</option><option value="none">No groups (A–Z)</option></select></div>
      <div class="sal" id="a_list"></div>
      <div class="pkf"><span class="small deskonly">Picked tablets move here from the schedule they're on.</span><span class="grow"></span><span id="a_n" class="small"></span><button class="primary" id="a_yes" disabled>Add devices</button></div></div></div>`;
    box.querySelector("#a_g").value = g;
    box.querySelector("#a_q").oninput = e => { q = e.target.value.trim().toLowerCase(); draw(); };
    box.querySelector("#a_g").onchange = e => { g = this.sgroup = e.target.value; draw(); };
    box.querySelector("#a_no").onclick = () => { box.innerHTML = ""; };
    box.querySelector("#a_yes").onclick = async () => { const ids = [...picked]; box.innerHTML = ""; await this.scall({ cmd: "s_assign", key: this.ssid, data: { ids } }); };
    draw();
  }
  sNew() {
    if (this.sdirty && !confirm(`Discard your unsaved changes to ${this.sch.schedule.name}?`)) return;
    const box = this.$("#modal"), cur = this.sch.schedule;
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>New schedule</h2>
      <label class="f2">Name<input id="n_sname" autocomplete="off"></label>
      <label class="f2">Start with<select id="n_sfrom"><option value="${esc(cur.id)}">A copy of ${esc(cur.name)}</option><option value="">One step at 12:00 PM</option></select></label>
      <div class="btns"><button id="n_no">Cancel</button><button class="primary" id="n_yes">Create</button></div></div></div>`;
    this.$("#n_no").onclick = () => { box.innerHTML = ""; };
    this.$("#n_yes").onclick = async () => {
      this.sdirty = false;
      const groups = await this.askGroups("schedules", this.sch.groups_new); if (groups === undefined) return;
      const r = await this.scall({ cmd: "s_new", data: { name: this.$("#n_sname").value, copy_of: this.$("#n_sfrom").value || null, ...(groups ? { groups } : {}) } });
      if (r) box.innerHTML = "";
    };
  }
  /* ---------------- 0.9.13 Management tab: what Configure does, a permission per section ---------------- */
  async openManage() {
    try { this.mg = await this.dws({ cmd: "m_list" }); } catch (e) { this.say(e.message || String(e)); return; }
    this.renderManage();
  }
  async mcall(m) {
    try {
      const r = await this.dws(m); this.mg = r;
      if (r.reload) { this.say("Applying…"); await this.mReload(); }
      if (r.note) this.say(r.note);
    } catch (e) { this.say(e.message || String(e)); }
    this.renderManage();
  }
  async mReload() {
    const wait = ms => new Promise(r => setTimeout(r, ms));
    await wait(1500);
    for (let i = 0; i < 30; i++) { try { this.mg = await this.dws({ cmd: "m_list", value: this.mbrowse }); return; } catch (e) { await wait(1000); } }
  }
  mset(sec, field, value, data) { return this.mcall({ cmd: "m_set", key: sec, field, value, ...(data ? { data } : {}) }); }
  mact(sec, value, data) { return this.mcall({ cmd: "m_act", key: sec, value, data: data || {} }); }
  renderManage() {
    const p = this.$("#mgmtpane"), G = this.mg; if (!p || !G) return;
    const L = { users: ["Users", "people, their groups, logins"], groups: ["Permission groups", "what each group can do"], general: ["General", "install name, templates, Trash"], calendars: ["Calendars", "which ones, online, rooms"], photos: ["Photos", "size, upkeep, uploads, library"],
      alarm: ["Alarm", "panel and icons"], access: ["Access & Pairing", "open or pairing, codes"], weather: ["Weather", "for every screensaver"],
      logins: ["Logins & Kiosk Mode", "Screensaver User and Manager"], dashboard: ["Dashboard", "what the old dashboard shows"],
      backup: ["Backup", "export and import"], activity: ["Activity", "who changed what"], about: ["About", "version and diagnostics"] };
    if (!G.sections.includes(this.msec)) this.msec = G.sections[0];
    if (!p.querySelector(".mv")) p.innerHTML = `<div class="dv mv"><aside class="dvl" id="ml"></aside><main class="mm" id="mm"></main></div>`;
    p.querySelector(".mv").toggleAttribute("data-detail", !!this.mdetail);
    p.querySelector("#ml").innerHTML = `<h3>Management</h3>` + G.sections.map(s => `<button class="dvi urow ${s === this.msec ? "on" : ""}" data-ms="${s}"><span class="un"><span>${L[s][0]}</span><small>${L[s][1]}</small></span><span class="chev">›</span></button>`).join("");
    p.querySelectorAll("[data-ms]").forEach(b => b.onclick = () => { if (b.dataset.ms !== this.msec && !this.leaveOk()) return; this.msec = b.dataset.ms; this.mdetail = true; this.renderManage(); });
    const m = p.querySelector("#mm"), sec = this.msec, C = G.can[sec] || {}, ro = !C.save, dis = ro ? "disabled" : "";
    const tg = (id, label, on, d) => `<label class="tg2"><span>${label}</span><input type="checkbox" id="${id}" ${on ? "checked" : ""} ${d || dis}></label>`;
    m.classList.toggle("wide", sec === "users" || sec === "groups");
    if (sec === "users") { this.renderManageUsers(m); return; }
    if (sec === "groups") { this.renderManageGroups(m); return; }
    let h = `<button class="linkbtn back" id="mback">‹ Management</button><h2>${L[sec][0]}</h2>`;
    if (sec === "general") {
      const D = G.general;
      h += `<label class="f2">Install name <small>added to its devices' names, e.g. “Screensaver Editor ${esc(D.install_name || "Lobby")}”</small><input id="m_in" value="${esc(D.install_name)}" ${dis} placeholder="None"></label>
        ${tg("m_es", "The message templates that ship with the integration can be changed", D.edit_starters)}
        <label class="f2">Trash keeps things for (days, 7–90)<input type="number" id="m_td" min="7" max="90" value="${D.trash_days}" ${dis}></label>`;
    } else if (sec === "calendars") {
      const D = G.calendars;
      h += `<h3>Calendars the screensavers can use</h3><p class="small">Each screensaver then picks which of these it shows.</p>
        ${D.all.map(c => `<label class="pkd"><input type="checkbox" data-cal="${esc(c.id)}" ${c.on ? "checked" : ""} ${dis}><span class="dn">${esc(c.name)}</span><small>${esc(c.id)}</small></label>`).join("") || `<p class="small">No calendars in Home Assistant yet.</p>`}
        <h3>Online calendars</h3>${D.online.map(o => `<div class="addr">${esc(o.name)} <small>${esc(o.entity || "loading…")}</small>${C.delete ? `<button class="x" data-orm="${esc(o.id)}" aria-label="Remove ${esc(o.name)}">✕</button>` : ""}</div>`).join("") || `<p class="small">None added here.</p>`}
        ${C.new ? `<div class="addrow"><input id="m_on" placeholder="Name (Family, Venue events)"><input id="m_ol" placeholder="Link (https:// or webcal://)" type="password" autocomplete="off"><button id="m_oa">Add</button></div>
          <p class="small">The link is like a password: anyone with it can see the calendar. Google: calendar settings › Secret address in iCal format.</p>` : ""}
        ${C.new && D.rooms_ok ? `<h3>Rooms from calendars</h3><p class="small">One screensaver per calendar, named after it, showing just that calendar.</p>
          <div class="rooms">${D.all.map(c => `<label class="pkd"><input type="checkbox" data-room="${esc(c.id)}"><span class="dn">${esc(c.name)}</span></label>`).join("")}</div><button id="m_rooms" class="wide">Add rooms</button>` : ""}`;
    } else if (sec === "photos") {
      const D = G.photos;
      const gb = n => n == null ? "?" : n >= 1024 ** 3 ? (n / 1024 ** 3).toFixed(1) + " GB" : Math.max(1, Math.round(n / 1024 ** 2)) + " MB";
      const R = D.rescan, busy = R.state !== "Idle", S = D.storage;
      h += `<h3>Photo upkeep</h3>
        <div class="info">${busy ? `<b>${esc(R.state)}</b>${R.total ? ` · ${R.done} of ${R.total}` : ""}` : `Last rescan: ${R.last ? esc(new Date(R.last).toLocaleString()) : "not yet"}`}
          <div class="btns"><button id="m_rs" ${busy ? "disabled" : dis}>Rescan now</button><button id="m_rb" ${busy ? "disabled" : dis}>Rebuild copies…</button></div></div>
        ${tg("m_nr", "Rescan every night", D.nightly)}
        <label class="f2">Nightly rescan time<input type="time" id="m_nt" value="${esc(D.nightly_time)}" ${D.nightly ? dis : "disabled"}></label>
        <p class="small">A rescan finds photos added or removed outside the Studio (a NAS folder, a file share). Photos uploaded here show up on their own.</p>
        <h3>Uploads</h3>
        <div class="f2">Upload size${this.pkBtn("m_us", D.upload_size, "Upload size", ro)}</div>
        <p class="small">Uploaded photos are kept at this size, shape untouched (never cropped). ${D.upload_size === "Full size" ? "Full size keeps them as big as they came." : `Bigger ones are shrunk to ${esc(D.upload_size)} once, at high quality.`} Location and camera data are taken out.${D.heic ? " iPhone HEIC photos are turned into JPEG." : ""}</p>
        ${tg("m_ko", "Keep the originals of uploaded photos (hidden .originals folder, not shown on screens)", D.keep_originals)}
        <h3>Copies for the screens</h3>
        <div class="f2">Photo size${this.pkBtn("m_psz", D.size, "Photo size", ro)}</div>
        <div class="info">${D.copies.files} cop${D.copies.files === 1 ? "y" : "ies"} · ${gb(D.copies.bytes)}${D.copies.direct ? ` · ${D.copies.direct} served from the library` : ""}</div>
        <p class="small">Photos on this Home Assistant box that already fit this size are shown straight from their folder, with no copy. Bigger ones, and photos on a NAS or network share, get a copy with the long side at most this size (portrait or landscape, shape kept). Changing the size redoes the copies. Your photos are never changed, and the copies aren't in Home Assistant backups.</p>
        <h3>Storage</h3>
        <div class="info">Uploaded photos (library): <b>${gb(S.photos)}</b> · free on disk: <b>${gb(S.free)}</b>${S.near_limit ? `<br><span class="warn">Close to Home Assistant Cloud's ${gb(S.cloud_limit)} backup limit when Media is in the backup.</span>` : ""}</div>
        ${D.counts.length ? `<h3>Folders and what uses them</h3>${D.counts.map(c => `<div class="fuse"><div><span class="dn">${esc(c.folder)}</span><small>${c.photos == null ? "" : `${c.photos} photo${c.photos === 1 ? "" : "s"}`}</small></div>
          <small class="${c.used_by.length ? "" : "nu"}">${c.used_by.length ? esc(c.used_by.join(", ")) : "not used by any screensaver"}</small></div>`).join("")}` : ""}
        <h3>Photo library</h3><p class="small">The folder whose folders the screensavers' Photo folder list offers. Now: <b>/media/${esc(D.library)}</b></p>
        ${ro ? "" : `<div class="info">/media/${esc(D.browse)}
          <div class="btns">${D.browse ? `<button id="m_up">↑ Up</button>` : ""}${D.browse && D.browse !== D.library ? `<button class="primary" id="m_use">Use this folder</button>` : ""}</div>
          ${D.subfolders.map(f => `<button class="dvi" data-open="${esc(f)}"><span class="dn">📁 ${esc(f)}</span><small>open</small></button>`).join("") || `<p class="small">No folders inside.</p>`}</div>`}
        ${C.new ? `<h3>New photo folder</h3><div class="addrow"><input id="m_nf" placeholder="Folder name (Lobby photos)"><button id="m_nfb">Make it in ${esc((this.mbrowse ?? D.library) || "media")}</button></div>` : ""}`;
    } else if (sec === "alarm") {
      const D = G.alarm, pn = (D.panels.find(x => x.id === D.panel) || { name: "None" }).name;
      h += `<div class="f2">Alarm panel${this.pkBtn("m_ap", pn, "Alarm panel", ro)}</div><p class="small">The screensavers' alarm card and controls use it. None: no alarm anywhere.</p>
        ${D.modes.length ? `<h3>Icons</h3>${D.modes.map(x => `<div class="f2">${esc(x.name)}${this.pkBtn("m_ic_" + x.id, (D.icons.find(i => i.id === x.icon) || {}).name || x.icon, x.name + " icon", ro)}</div>`).join("")}` : ""}`;
    } else if (sec === "access") {
      const D = G.access;
      h += `<h3>Access</h3><div class="seg"><button data-acc="open" class="${D.mode === "open" ? "on" : ""}" ${dis}>Open</button><button data-acc="pairing" class="${D.mode === "pairing" ? "on" : ""}" ${dis}>Pairing</button></div>
        <p class="small">${D.mode === "open" ? "Any device on the home network can show a screensaver; the address picks which one." : "Each tablet is approved once (Devices tab), and you pick its screensaver there."}</p>
        ${tg("m_dp", "Tablets can be paired on the old Screensaver dashboard too", D.dashboard_pairing)}
        ${tg("m_sc", "Show pairing codes on the old dashboard", D.show_codes)}
        <h3>Screensaver User password</h3>${D.user_login ? `${D.password_link ? `<p class="small">Open within 5 minutes (once): <a href="${esc(D.password_link)}" target="_blank" rel="noopener">Set the password</a></p>` : ""}
          ${ro ? "" : `<button id="m_pw">Make a one-use link</button>`}` : `<p class="small">The Screensaver User login isn't set up.</p>`}`;
    } else if (sec === "logins") {
      const D = G.logins;
      h += `<p class="small">Shared logins for tablets and for people who run the screens. Passwords go straight to Home Assistant.</p>
        ${D.logins.map(l => `<div class="info lgn"><b>${esc(l.name)}</b> <small>${esc(l.username)} · ${l.ready ? (l.active ? "ready" : "turned off in Settings › People") + (l.local_only ? " · home network only" : "") : "not set up"}</small>
          <div class="btns">${l.ready ? `${C.save ? `<button data-lpw="${l.role}">Change password…</button>` : ""}${C.delete ? `<button class="danger" data-lrm="${l.role}">Delete…</button>` : ""}`
            : C.new ? `<button class="primary" data-lmk="${l.role}">Set up…</button>` : ""}</div></div>`).join("")}
        ${tg("m_llo", "These logins only work from the home network", D.local_only)}
        <h3>Kiosk Mode</h3>${D.kiosk_installed ? "" : `<p class="small">Kiosk Mode (NemesisRE/kiosk-mode, in HACS) isn't installed; these do nothing until it is.</p>`}
        ${tg("m_k1", "Use Kiosk Mode for these logins", D.kiosk.kiosk_mode)}${tg("m_k2", "Kiosk Mode on (hides the header and sidebar)", D.kiosk.kiosk_enabled)}${tg("m_k3", "Screensaver Manager keeps the sidebar", D.kiosk.manager_sidebar)}`;
    } else if (sec === "dashboard") {
      h += `<p class="small">What the old Screensaver dashboard shows. The Studio replaces it over time.</p>` + G.dashboard.switches.map(x => tg("m_d_" + x.id, esc(x.name), x.on)).join("");
    } else if (sec === "backup") {
      const D = G.backup, ck = (k, x) => `<label class="pkd"><input type="checkbox" data-bk="${k}" value="${esc(x.id)}" checked ${C.save ? "" : "disabled"}><span class="dn">${esc(x.name)}</span></label>`;
      h += `${C.save ? `<h3>Export</h3><p class="small">One file, to keep or to set up another install. Screensavers and templates bring their pictures. Tablets and logins stay here.</p>
        <details open><summary>Screensavers (${D.screensavers.length})</summary>${D.screensavers.map(x => ck("screensavers", x)).join("")}</details>
        <details><summary>Templates (${D.templates.length})</summary>${D.templates.map(x => ck("templates", x)).join("")}</details>
        <details><summary>Schedules (${D.schedules.length})</summary>${D.schedules.map(x => ck("schedules", x)).join("")}</details>
        <label class="pkd"><input type="checkbox" id="m_bset" checked><span class="dn">Management settings</span><small>upload size, weather, Trash, dashboard</small></label>
        <button class="primary wide" id="m_bexp">Export</button>` : ""}
        ${C.new ? `<h3>Import</h3><p class="small">Open a backup file, untick what you don't want, then Import. Nothing here is replaced: names that are taken get “(2)”.</p>
        <button class="wide" id="m_bopen">Open a backup file…</button><div id="m_bpeek"></div>` : ""}`;
    } else if (sec === "activity") {
      const lg = G.activity.log;
      h += `<p class="small">Changes made in the Studio, newest first (the last 300).</p>` + (lg.length ? lg.map(x => `<div class="sdl"><span class="dn">${esc(x.what)}</span><small>${esc(x.by)} · ${esc(new Date(x.at).toLocaleString())}</small></div>`).join("") : `<p class="small">Nothing yet.</p>`);
    } else if (sec === "about") {
      const D = G.about;
      h += `<div class="info">HA Local Screensaver <b>${esc(D.version)}</b><br>${D.screensavers} screensavers · ${D.tablets} tablets · ${D.templates} templates · ${D.schedules} schedules · access ${esc(D.access)}</div>
        <div class="btns"><a href="${esc(D.releases)}" target="_blank" rel="noopener"><button>What's new (releases)</button></a>${this.admin ? `<button id="m_diag">Download diagnostics</button>` : ""}</div>`;
    } else if (sec === "weather") {
      const D = G.weather, wn = (D.choices.find(x => x.id === D.default) || { name: "None" }).name;
      h += `<div class="f2">Weather for every screensaver${this.pkBtn("m_wx", wn, "Weather", ro)}</div>
        <p class="small">${D.own.length ? `These picked their own and keep it: ${esc(D.own.join(", "))}.` : "No screensaver picked its own."}</p>`;
    }
    m.innerHTML = h;
    const $ = id => m.querySelector("#" + id);
    $("mback").onclick = () => { this.mdetail = false; this.renderManage(); };
    if (ro) { this.wireManage2(m, sec, $, G, C); return; }
    if (sec === "general") {
      $("m_in").onchange = () => this.mset("general", "install_name", $("m_in").value);
      $("m_es").onchange = () => this.mset("general", "edit_starters", $("m_es").checked);
      $("m_td").onchange = () => this.mset("general", "trash_days", +$("m_td").value);
    } else if (sec === "calendars") {
      m.querySelectorAll("[data-cal]").forEach(c => c.onchange = () => this.mset("calendars", "use", null, { id: c.dataset.cal, on: c.checked }));
    } else if (sec === "photos") {
      const D = G.photos;
      $("m_rs").onclick = () => this.mact("photos", "rescan");
      $("m_rb").onclick = () => { if (confirm("Delete every copy and make them again? Your photos aren't touched, but screens may show fewer photos until it's done.")) this.mact("photos", "rebuild"); };
      $("m_nr").onchange = () => this.mset("photos", "nightly", $("m_nr").checked);
      $("m_nt").onchange = () => this.mset("photos", "nightly_time", $("m_nt").value);
      $("m_ko").onchange = () => this.mset("photos", "keep_originals", $("m_ko").checked);
      $("m_psz").onclick = () => this.pick({ title: "Photo size", cur: D.size, items: D.sizes.map(x => ({ id: x, name: x,
        detail: x === "4K" ? "3840 px long side (recommended)" : x === "1440p" ? "2560 px long side" : "1920 px long side" })),
        onPick: v => { if (v !== D.size && confirm(`Remake every photo copy at ${v}? This can take a while on a big library.`)) this.mset("photos", "size", v); } });
      $("m_us").onclick = () => this.pick({ title: "Upload size", cur: D.upload_size, items: D.upload_sizes.map(x => ({ id: x, name: x,
        detail: x === "4K" ? "3840 px long side (recommended)" : x === "8K" ? "7680 px long side" : "as big as they come" })), onPick: v => this.mset("photos", "upload_size", v) });
      const go = async f => { this.mbrowse = f; this.mg = await this.dws({ cmd: "m_list", value: f }); this.renderManage(); };
      m.querySelectorAll("[data-open]").forEach(b => b.onclick = () => go([G.photos.browse, b.dataset.open].filter(Boolean).join("/")));
      if ($("m_up")) $("m_up").onclick = () => go(G.photos.browse.split("/").slice(0, -1).join("/"));
      if ($("m_use")) $("m_use").onclick = () => this.mset("photos", "library", G.photos.browse);
    } else if (sec === "alarm") {
      const D = G.alarm;
      $("m_ap").onclick = () => this.pick({ title: "Alarm panel", cur: D.panel || "", items: [{ id: "", name: "None", detail: "no alarm on the screensavers" }, ...D.panels.map(x => ({ id: x.id, name: x.name, detail: x.id }))], onPick: v => this.mset("alarm", "panel", v) });
      D.modes.forEach(x => { $("m_ic_" + x.id).onclick = () => this.pick({ title: `${x.name} icon`, cur: x.icon, items: D.icons.map(i => ({ id: i.id, name: i.name })), onPick: v => this.mset("alarm", "icon", null, { mode: x.id, icon: v }) }); });
    } else if (sec === "access") {
      m.querySelectorAll("[data-acc]").forEach(b => b.onclick = () => { if (b.dataset.acc !== G.access.mode && confirm(b.dataset.acc === "pairing" ? "Switch to Pairing? Tablets that aren't paired yet show a code until you approve them in Devices." : "Switch to Open? Any device on the home network can show a screensaver, and paired tablets are forgotten.")) this.mset("access", "mode", b.dataset.acc); });
      $("m_dp").onchange = () => this.mset("access", "dashboard_pairing", $("m_dp").checked);
      $("m_sc").onchange = () => this.mset("access", "show_codes", $("m_sc").checked);
      if ($("m_pw")) $("m_pw").onclick = () => this.mact("access", "password_link");
    } else if (sec === "weather") {
      $("m_wx").onclick = () => this.pick({ title: "Weather", cur: G.weather.default, items: [{ id: "", name: "None" }, ...G.weather.choices.map(x => ({ id: x.id, name: x.name, detail: x.id }))], onPick: v => this.mset("weather", "default", v) });
    }
    if (sec === "calendars" || sec === "photos") this.wireManageNew(m, sec, $);
    this.wireManage2(m, sec, $, G, C);
    this.mPoll(sec);
  }
  /* 0.9.17: while a rescan runs, Management › Photos shows its progress */
  mPoll(sec) {
    clearTimeout(this._mpoll);
    if (sec !== "photos" || !this.mg.photos || this.mg.photos.rescan.state === "Idle") return;
    this._mpoll = setTimeout(async () => {
      if (this.msec !== "photos" || !this.$("#mgmtpane") || !this.$("#mgmtpane").offsetParent) return;
      try { this.mg = await this.dws({ cmd: "m_list", value: this.mbrowse }); this.renderManage(); } catch (e) {}
    }, 2000);
  }
  /* 0.9.14 Users in Management, laid out like every other tab: picker bar, the grid, the login on the right */
  async renderManageUsers(m) {
    if (!this.users) { try { this.users = await this.dws({ cmd: "u_list" }); } catch (e) { this.say(e.message || String(e)); return; } }
    const U = this.users, mine = new Set(U.mine);
    if (!U.users.find(u => u.id === this.usel)) this.usel = (U.users.find(u => !u.admin && !u.self) || U.users[0] || {}).id;
    const u = U.users.find(x => x.id === this.usel) || {}, others = U.users.filter(x => x.id !== u.id && !x.self);
    const fixed = u.admin || u.self || !mine.has("users.save");
    if (u.id && (!this.udraft || this.udraft.id !== u.id)) this.uTake(u);
    this.keepScroll(m, () => this.drawUsers(m, U, u, mine, fixed, others));
  }
  /* 0.10.0b2: the Users page edits a copy (groups, display name, home network only); Save sends it */
  uTake(u) {
    const d = { id: u.id, name: u.name, local_only: !!u.local_only, groups: u.groups.map(g => ({ ...g })) };
    d.base = JSON.stringify(this.uPlain(d)); this.udraft = d;
  }
  uPlain(d) { return { name: (d.name || "").trim(), local_only: d.local_only, groups: d.groups.map(g => g.id).sort() }; }
  udirty() { const d = this.udraft; return !!d && JSON.stringify(this.uPlain(d)) !== d.base; }
  async uSave(u) {
    const d = this.udraft, was = JSON.parse(d.base), now = this.uPlain(d), login = {};
    if (u.made && now.name !== was.name) login.name = now.name;
    if (u.made && now.local_only !== was.local_only) login.local_only = now.local_only;
    try {
      if (Object.keys(login).length) this.users = await this.dws({ cmd: "u_login", key: u.id, data: login });
      if (now.groups.join() !== was.groups.join()) this.users = await this.dws({ cmd: "u_groups", key: u.id, data: { groups: now.groups } });
      this.udraft = null; this.say(`Saved ${now.name || u.name}.`);
    } catch (e) { this.say(e.message || String(e)); }
    this.grp = null; this.renderManage();
  }
  drawUsers(m, U, u, mine, fixed, others) {
    m.innerHTML = `<button class="linkbtn back" id="mback">‹ Management</button>
      <div class="ucols"><div class="ucol"><div class="cbar ubar">${this.pkBtn("u_pk", u.name || "Users", "User")}${mine.has("users.new") ? `<button id="unew">+<span class="wtxt"> New</span></button>` : ""}
<span class="grow"></span>
        ${fixed ? `<span class="small">${u.admin ? "admin: always has everything" : u.self ? "you: someone else changes your groups" : ""}</span>`
          : `<span class="savebar"><span class="${this.udirty() ? "dot" : "ok"}">${this.udirty() ? "● Unsaved changes" : "All saved"}</span><button id="u_disc" ${this.udirty() ? "" : "disabled"}>Discard</button><button class="primary" id="u_save" ${this.udirty() ? "" : "disabled"}>Save</button></span>`}</div>
      <div id="ug" class="ugw"></div></div><aside id="ur" class="urw"></aside></div>`;
    m.querySelector("#mback").onclick = () => { if (!this.leaveOk()) return; this.mdetail = false; this.renderManage(); };
    m.querySelector("#u_pk").onclick = () => this.pick({ title: "Users", cur: this.usel,
      items: U.users.map(x => ({ id: x.id, name: x.name, detail: [x.admin ? "admin" : x.made ? "made here" : "", x.summary].filter(Boolean).join(" · ") })),
      onPick: id => { if (id === this.usel || !this.leaveOk()) return; this.usel = id; this.udraft = null; this.renderManage(); },
      actions: mine.has("users.new") ? [{ label: "+ New user", onClick: () => { if (this.leaveOk()) this.uNew(); } }] : [] });
    const nb = m.querySelector("#unew"); if (nb) nb.onclick = () => { if (this.leaveOk()) this.uNew(); };
    const sv = m.querySelector("#u_save"); if (sv) sv.onclick = () => this.uSave(u);
    const dc = m.querySelector("#u_disc"); if (dc) dc.onclick = () => { this.uTake(u); this.renderManage(); };
    void others;
    this.renderUserGrid(); this.renderUserRight();
  }
  /* ---------------- 0.10.0 Management › Permission groups ---------------- */
  /* 0.10.0b2: Management pages redraw without jumping back to the top */
  keepScroll(m, draw) {
    const at = [m, ...m.querySelectorAll(".ugw,.urw")].map(e => [e === m ? null : e.className, e.scrollTop]);
    draw();
    at.forEach(([c, y]) => { const e = c === null ? m : m.querySelector("." + c.split(" ")[0]); if (e) e.scrollTop = y; });
  }
  /* 0.10.0b2: unsaved group / user changes ask before they're thrown away */
  leaveOk() {
    const what = this.gdirty() ? (this.gdraft && this.gdraft.name) : this.udirty() ? (this.udraft && this.udraft.name) : null;
    if (what === null) return true;
    if (!confirm(`Discard your unsaved changes to ${what}?`)) return false;
    this.gdraft = null; this.udraft = null; return true;
  }
  gTake(g) {                                           // the page edits a copy; Save sends it all
    const d = { id: g.id, name: g.name, studio_only: g.studio_only,
      dashboards: { scope: g.dashboards.scope, items: g.dashboards.items.map(i => ({ ...i })) },
      rows: Object.fromEntries(g.rows.map(r => [r.kind, { scope: r.scope, can: [...r.can], items: r.items.map(i => ({ ...i })) }])),
      install: Object.fromEntries(g.install.map(a => [a.area, [...a.can]])), members: g.members.map(p => ({ ...p })) };
    d.base = JSON.stringify(this.gPlain(d)); this.gdraft = d;
  }
  gPlain(d) {
    return { name: d.name.trim(), studio_only: d.studio_only, members: d.members.map(p => p.id),
      dashboards: { scope: d.dashboards.scope, items: d.dashboards.scope === "some" ? d.dashboards.items.map(i => i.id) : [] },
      install: Object.fromEntries(Object.entries(d.install).filter(([, v]) => v.length)),
      rows: Object.fromEntries(Object.entries(d.rows).map(([k, r]) => [k, { scope: r.scope, can: r.scope === "none" ? [] : r.can, items: r.items.map(i => i.id) }])) };
  }
  gdirty() { const d = this.gdraft; return !!d && JSON.stringify(this.gPlain(d)) !== d.base; }
  async gcall(m) {
    try { const r = await this.dws(m); this.grp = r; if (r.group) { this.gsel = r.group.id; this.gTake(r.group); } else this.gdraft = null;
      if (r.note) this.say(r.note); this.users = null; this.renderManage(); return r; }
    catch (e) { this.say(e.message || String(e)); this.renderManage(); return null; }
  }
  async renderManageGroups(m) {
    if (!this.grp || (this.gsel && this.grp.group && this.grp.group.id !== this.gsel)) {
      try { this.grp = await this.dws({ cmd: "g_list", key: this.gsel || "" }); } catch (e) { this.say(e.message || String(e)); return; }
      this.gdraft = null;
    }
    const R = this.grp, g = R.group;
    if (g && (!this.gdraft || this.gdraft.id !== g.id)) this.gTake(g);
    this.keepScroll(m, () => this.drawGroups(m, R, g));
  }
  drawGroups(m, R, g) {
    const d = this.gdraft, ro = !g || !g.editable, dis = ro ? "disabled" : "", dirty = this.gdirty();
    const redraw = () => this.keepScroll(m, () => this.drawGroups(m, R, g));
    this.gopen = this.gopen || {};
    m.innerHTML = `<button class="linkbtn back" id="mback">‹ Management</button>
      <div class="ucols"><div class="ucol"><div class="cbar ubar">${this.pkBtn("g_pk", g ? g.name : "Permission groups", "Group")}${R.can_new ? `<button id="gnew">+<span class="wtxt"> New</span></button>` : ""}
        ${g && (g.editable || R.can_new) ? `<span class="more"><button id="gmore" aria-label="More">⋯</button><span id="gmenu" class="menu" hidden>${g.editable ? `<button id="gren">Rename…</button>` : ""}${R.can_new ? `<button id="gcopy">Copy…</button>` : ""}${g.deletable ? `<button id="gdel" class="danger">Delete…</button>` : ""}</span></span>` : ""}
        <span class="grow"></span>${g ? (ro ? `<span class="small">Gives more than you have: look only</span>`
          : `<span class="savebar"><span class="${dirty ? "dot" : "ok"}">${dirty ? "● Unsaved changes" : "All saved"}</span><button id="g_disc" ${dirty ? "" : "disabled"}>Discard</button><button class="primary" id="g_save" ${dirty ? "" : "disabled"}>Save</button></span>`) : ""}</div>
      ${g ? `<div class="ugw" id="gg"></div></div><aside class="urw" id="gr"></aside></div>` : `<div class="empty">No permission groups yet.${R.can_new ? " Make one with + New." : ""}</div></div></div>`}`;
    const $ = id => m.querySelector("#" + id);
    $("mback").onclick = () => { if (!this.leaveOk()) return; this.mdetail = false; this.renderManage(); };
    $("g_pk").onclick = () => this.pick({ title: "Permission groups", cur: g && g.id, items: R.groups.map(x => ({ id: x.id, name: x.name, detail: `${x.members} ${x.members === 1 ? "person" : "people"}` })),
      onPick: id => { if (id === (g && g.id) || !this.leaveOk()) return; this.gsel = id; this.grp = null; this.gdraft = null; this.renderManage(); },
      actions: R.can_new ? [{ label: "+ New group", onClick: () => this.gNew() }] : [] });
    if ($("gnew")) $("gnew").onclick = () => { if (this.leaveOk()) this.gNew(); };
    if ($("gmore")) { const menu = $("gmenu"); $("gmore").onclick = () => { menu.hidden = !menu.hidden; }; }
    if ($("gren")) $("gren").onclick = () => { $("gmenu").hidden = true; const n = prompt("New name for the group:", d.name); if (n) { d.name = n; redraw(); } };
    if ($("gcopy")) $("gcopy").onclick = () => { if (this.leaveOk()) this.gNew(g); };
    if ($("gdel")) $("gdel").onclick = () => this.gDelete(g);
    if (!g) return;
    if ($("g_disc")) $("g_disc").onclick = () => { this.gTake(g); redraw(); };
    if ($("g_save")) $("g_save").onclick = () => this.gcall({ cmd: "g_save", key: g.id, data: this.gPlain(d) });
    const LV = { view: "View", save: "Save", new: "New", delete: "Delete", setup: "Setup" }, ALLV = ["view", "save", "new", "delete", "setup"];
    const NEED = { view: [], save: ["view"], new: ["view", "save"], delete: ["view", "save"], setup: ["view", "save"] };
    const tick = (list, lv, on, offered) => {                 // same as the server: ticking needs View/Save, unticking View drops the rest
      let out = new Set(list);
      if (on) { out.add(lv); NEED[lv].forEach(x => out.add(x)); } else { out.delete(lv); ALLV.forEach(x => { if (NEED[x].includes(lv)) out.delete(x); }); }
      return offered.filter(x => out.has(x));
    };
    const ticks = (levels, can, attr, off) => `<span class="lvs">${ALLV.map(l => levels.includes(l) ? `<label class="${off ? "off" : ""}"><input type="checkbox" ${attr}="${l}" ${can.includes(l) ? "checked" : ""} ${off || ro ? "disabled" : ""}>${LV[l]}</label>` : `<label class="ghost">${LV[l]}</label>`).join("")}</span>`;
    const seg = (label, sc) => `<span class="seg3" role="group" aria-label="${esc(label)} scope">${[["none", "None"], ["some", "Only these"], ["all", "All"]].map(([v, t]) => `<button data-sc="${v}" class="${sc === v ? "on" : ""}" ${dis}>${t}</button>`).join("")}</span>`;
    const count = (r, x) => x.scope === "all" ? `all ${r.total}, and new ones` : x.scope === "none" ? "none" : `${x.items.length} of ${r.total}`;
    const rowHtml = r => {
      const x = d.rows[r.kind], open = x.scope === "some" && this.gopen[r.kind] !== false, n = x.items.length, show = this.gopen[r.kind + ":all"] ? n : 8;
      return `<div class="scope" data-kind="${r.kind}"><div class="hd"><b>${esc(r.label)}</b><small>${count(r, x)}${r.kind === "folders" && x.scope !== "none" ? " · + own folders of its screensavers" : ""}</small>${ticks(r.levels, x.scope === "none" ? [] : x.can, "data-lv", x.scope === "none")}${seg(r.label, x.scope)}
        <button class="chev" data-tg aria-label="Show or hide">${x.scope === "some" ? (open ? "▾" : "▸") : ""}</button></div>
        ${open ? `<div class="bd">${x.items.slice(0, show).map(i => `<span class="chip2">${esc(i.name)}${ro ? "" : `<button data-rm="${esc(i.id)}" aria-label="Remove ${esc(i.name)}">✕</button>`}</span>`).join("")}
          ${n > show ? `<button class="linkbtn" data-all>Show all ${n}</button>` : ""}${ro ? "" : `<span class="grow"></span><button class="linkbtn" data-add>+ Add…</button>`}</div>` : ""}</div>`;
    };
    const dashRow = () => {                             // 0.10.0b5: the dashboards Studio only members keep
      const x = d.dashboards, open = x.scope === "some", n = x.items.length, tot = g.dashboards.total;
      return `<div class="scope" data-dash><div class="hd"><b>Dashboards</b><small>${x.scope === "all" ? `all ${tot}, and new ones` : x.scope === "none" ? "none: the Studio full screen" : `${n} of ${tot}`} · Studio only</small>
        <span class="grow"></span>${seg("Dashboards", x.scope)}<button class="chev" aria-hidden="true">${open ? "▾" : ""}</button></div>
        ${open ? `<div class="bd">${x.items.map(i => `<span class="chip2">${esc(i.name)}${ro ? "" : `<button data-drm="${esc(i.id)}" aria-label="Remove ${esc(i.name)}">✕</button>`}</span>`).join("")}
          ${ro ? "" : `<span class="grow"></span><button class="linkbtn" data-dadd>+ Add…</button>`}</div>` : ""}</div>`;
    };
    const gg = $("gg");
    gg.innerHTML = `<h3>What this group covers and can do</h3><p class="small">For each kind: none, only the ones picked, or all (including ones added later), and what members can do with them. Nothing changes until Save.</p>
      ${g.rows.map(rowHtml).join("")}
      ${d.studio_only ? dashRow() : ""}
      <h3>Install-wide</h3>${g.install.map(a => `<div class="scope inst" data-area="${a.area}"><div class="hd"><b>${esc(a.label)}</b><small></small>${ticks(a.levels, d.install[a.area] || [], "data-il", false)}</div></div>`).join("")}
      <p class="small">You can only give what you can do yourself. Nobody can change their own groups, and admins always have everything.</p>`;
    gg.querySelectorAll(".scope[data-kind]").forEach(el => {
      const kind = el.dataset.kind, r = g.rows.find(y => y.kind === kind), x = d.rows[kind];
      el.querySelectorAll("[data-sc]").forEach(b => b.onclick = () => { x.scope = b.dataset.sc; if (x.scope !== "none" && !x.can.length) x.can = ["view"]; redraw(); });
      el.querySelectorAll("[data-lv]").forEach(c => c.onchange = () => { x.can = tick(x.can, c.dataset.lv, c.checked, r.levels); redraw(); });
      const tg = el.querySelector("[data-tg]"); if (tg) tg.onclick = () => { this.gopen[kind] = !(x.scope === "some" && this.gopen[kind] !== false); redraw(); };
      const all = el.querySelector("[data-all]"); if (all) all.onclick = () => { this.gopen[kind + ":all"] = true; redraw(); };
      el.querySelectorAll("[data-rm]").forEach(b => b.onclick = () => { x.items = x.items.filter(i => i.id !== b.dataset.rm); redraw(); });
      const add = el.querySelector("[data-add]"); if (add) add.onclick = () => {
        const pool = (R.pick[kind] || []).filter(i => !(kind === "groups" && i.id === g.id)), names = Object.fromEntries([...pool, ...x.items].map(i => [i.id, i.name]));
        this.pickMany({ title: `${r.label} for ${d.name}`, items: pool, cur: x.items.map(i => i.id), note: "Only ones you can use yourself are listed.",
          onDone: ids => { const keep = x.items.filter(i => !pool.some(p => p.id === i.id)); x.items = [...keep, ...ids.map(id => ({ id, name: names[id] }))]; redraw(); } });
      };
    });
    const dr = gg.querySelector("[data-dash]");
    if (dr) {
      const x = d.dashboards;
      dr.querySelectorAll("[data-sc]").forEach(b => b.onclick = () => { x.scope = b.dataset.sc; redraw(); });
      dr.querySelectorAll("[data-drm]").forEach(b => b.onclick = () => { x.items = x.items.filter(i => i.id !== b.dataset.drm); redraw(); });
      const add = dr.querySelector("[data-dadd]"); if (add) add.onclick = () => {
        const pool = R.pick_dashboards || [], names = Object.fromEntries([...pool, ...x.items].map(i => [i.id, i.name]));
        this.pickMany({ title: `Dashboards for ${d.name}`, items: pool, cur: x.items.map(i => i.id),
          note: "Dashboards set to Admin only in Settings › Dashboards aren't listed: no regular login can open those.",
          onDone: ids => { const keep = x.items.filter(i => !pool.some(p => p.id === i.id)); x.items = [...keep, ...ids.map(id => ({ id, name: names[id] }))]; redraw(); } });
      };
    }
    gg.querySelectorAll(".scope[data-area]").forEach(el => el.querySelectorAll("[data-il]").forEach(c => c.onchange = () => {
      const a = g.install.find(y => y.area === el.dataset.area); d.install[a.area] = tick(d.install[a.area] || [], c.dataset.il, c.checked, a.levels); redraw(); }));
    const gr = $("gr");
    gr.innerHTML = `<label class="f2">Name<input id="g_name" value="${esc(d.name)}" ${dis}></label>
      <h3>Members <span class="small">${d.members.length}</span></h3>
      ${d.members.map(p => `<div class="mem"><span>${esc(p.name)}</span>${ro ? "" : `<button class="x" data-gm="${esc(p.id)}" aria-label="Take ${esc(p.name)} out">✕</button>`}</div>`).join("") || `<p class="small">Nobody yet.</p>`}
      ${ro ? "" : `<button class="linkbtn" id="g_addp">+ Add people…</button>`}
      <h3>Studio only</h3><label class="tg2"><span>Members only see the Studio</span><input type="checkbox" id="g_so" ${d.studio_only ? "checked" : ""} ${dis}></label>
      <p class="small">The Studio becomes their Home Assistant home page, on every device they sign in on. Pick the dashboards they keep under <b>Dashboards</b>: with none, the Studio is full screen (no sidebar or menu) and has Change my password and Sign out. If they change their home page or sidebar, it's put back. Someone also in a group without this keeps full Home Assistant. Nothing to install.</p>
      ${g.deletable ? `<h3>Group</h3><button class="danger" id="g_del2">Delete group…</button><p class="small">Members lose what this group gave them.</p>` : ""}`;
    const q = id => gr.querySelector("#" + id);
    if (!ro) {
      q("g_name").oninput = () => { const was = this.gdirty(); d.name = q("g_name").value; if (was !== this.gdirty()) { const pos = q("g_name").selectionStart; redraw(); const i = m.querySelector("#g_name"); i.focus(); i.setSelectionRange(pos, pos); } };
      q("g_so").onchange = () => { d.studio_only = q("g_so").checked; redraw(); };
      gr.querySelectorAll("[data-gm]").forEach(b => b.onclick = () => { d.members = d.members.filter(p => p.id !== b.dataset.gm); redraw(); });
      q("g_addp").onclick = () => {
        const names = Object.fromEntries([...R.people, ...d.members].map(p => [p.id, p.name]));
        this.pickMany({ title: `Members of ${d.name}`, items: R.people.map(p => ({ id: p.id, name: p.name })), cur: d.members.map(p => p.id), note: "Admins aren't listed: they always have everything.",
          onDone: ids => { const keep = d.members.filter(p => !R.people.some(x => x.id === p.id)); d.members = [...keep, ...ids.map(id => ({ id, name: names[id] }))]; redraw(); } });
      };
    }
    if (q("g_del2")) q("g_del2").onclick = () => this.gDelete(g);
  }
  gDelete(g) {
    if (confirm(`Delete ${g.name}? Its ${g.members.length} member${g.members.length === 1 ? "" : "s"} lose what it gives them.`)) { this.gdraft = null; this.gcall({ cmd: "g_delete", key: g.id }); }
  }
  gNew(from) {
    const box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>${from ? `Copy of ${esc(from.name)}` : "New permission group"}</h2>
      <label class="f2">Name<input id="gn_name" autocomplete="off" value="${from ? esc(`Copy of ${from.name}`) : ""}"></label>
      <p class="small">${from ? "Covers and can do the same; no members." : "Starts covering nothing. Pick what it covers and can do next."}</p>
      <div class="btns"><button id="gn_no">Cancel</button><button class="primary" id="gn_yes">Create</button></div></div></div>`;
    this.$("#gn_no").onclick = () => { box.innerHTML = ""; };
    this.$("#gn_yes").onclick = async () => {
      const groups = await this.askGroups("groups"); if (groups === undefined) return;
      const r = await this.gcall({ cmd: "g_new", data: { name: this.$("#gn_name").value, ...(from ? { copy_of: from.id } : {}), ...(groups ? { groups } : {}) } });
      if (r) box.innerHTML = "";
    };
    this.$("#gn_name").focus();
  }
  wireManage2(m, sec, $, G, C) {
    const pwDlg = (title, go) => {
      const box = this.$("#modal");
      box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>${esc(title)}</h2>
        <label class="f2">Password<input id="l_pw" type="password" autocomplete="new-password"></label><label class="f2">Again<input id="l_pw2" type="password" autocomplete="new-password"></label>
        <div class="btns"><button id="l_no">Cancel</button><button class="primary" id="l_yes">OK</button></div></div></div>`;
      this.$("#l_no").onclick = () => { box.innerHTML = ""; };
      this.$("#l_yes").onclick = async () => { const p1 = this.$("#l_pw").value, p2 = this.$("#l_pw2").value; box.innerHTML = ""; await go(p1, p2); };
    };
    if (sec === "logins") {
      m.querySelectorAll("[data-lmk]").forEach(b => b.onclick = () => pwDlg("Set up the login", (p1, p2) => this.mact("logins", "create", { role: b.dataset.lmk, password: p1, again: p2 })));
      m.querySelectorAll("[data-lpw]").forEach(b => b.onclick = () => pwDlg("Change password", (p1, p2) => this.mset("logins", "password", null, { role: b.dataset.lpw, password: p1, again: p2, sign_out: true })));
      m.querySelectorAll("[data-lrm]").forEach(b => b.onclick = () => { if (confirm("Delete this login? It's signed out everywhere, and tablets using it will need another login.")) this.mact("logins", "remove", { role: b.dataset.lrm }); });
      if ($("m_llo")) $("m_llo").onchange = () => this.mset("logins", "local_only", $("m_llo").checked);
      [["m_k1", "kiosk_mode"], ["m_k2", "kiosk_enabled"], ["m_k3", "manager_sidebar"]].forEach(([id, f]) => { if ($(id) && !$(id).disabled) $(id).onchange = () => this.mset("logins", f, $(id).checked); });
    } else if (sec === "dashboard") {
      G.dashboard.switches.forEach(x => { const e = $("m_d_" + x.id); if (e && !e.disabled) e.onchange = () => this.mset("dashboard", x.id, e.checked); });
    } else if (sec === "backup") {
      if ($("m_bexp")) $("m_bexp").onclick = async () => {
        const pick = { screensavers: [], templates: [], schedules: [], settings: $("m_bset").checked };
        m.querySelectorAll("[data-bk]:checked").forEach(c => pick[c.dataset.bk].push(c.value));
        try { const r = await this.dws({ cmd: "m_act", key: "backup", value: "export", data: pick }); this.download(r.file.name, r.file.text); this.say(`Exported ${r.file.name}.`); }
        catch (e) { this.say(e.message || String(e)); }
      };
      if ($("m_bopen")) $("m_bopen").onclick = async () => {
        const f = await this.readFile(".json,application/json"); if (!f) return;
        let r; try { r = await this.dws({ cmd: "m_act", key: "backup", value: "peek", data: { text: f.text } }); } catch (e) { this.say(e.message || String(e)); return; }
        const c = r.contents, list = (k, arr) => arr.length ? `<details open><summary>${k[0].toUpperCase() + k.slice(1)} (${arr.length})</summary>${arr.map((n, i) => `<label class="pkd"><input type="checkbox" data-bi="${k}" value="${i}" checked><span class="dn">${esc(n)}</span></label>`).join("")}</details>` : "";
        const pk = $("m_bpeek");
        pk.innerHTML = `<div class="info">${esc(f.name)}${c.version ? ` · from version ${esc(c.version)}` : ""}</div>${list("screensavers", c.screensavers)}${list("templates", c.templates)}${list("schedules", c.schedules)}
          ${c.settings ? `<label class="pkd"><input type="checkbox" id="m_biset" checked><span class="dn">Management settings</span></label>` : ""}<button class="primary wide" id="m_bimp">Import</button>`;
        pk.querySelector("#m_bimp").onclick = () => {
          const pick = { screensavers: [], templates: [], schedules: [], settings: !!(pk.querySelector("#m_biset") || {}).checked };
          pk.querySelectorAll("[data-bi]:checked").forEach(x => pick[x.dataset.bi].push(+x.value));
          this.mact("backup", "import", { text: f.text, pick });
        };
      };
    } else if (sec === "about") {
      if ($("m_diag")) $("m_diag").onclick = async () => {
        try {
          const r = await this._hass.fetchWithAuth(`/api/diagnostics/config_entry/${G.about.entry_id}`);
          if (!r.ok) throw new Error(r.status);
          this.download(`ha_local_screensaver diagnostics.json`, await r.text());
        } catch (e) { this.say("Couldn't download the diagnostics."); }
      };
    }
    void C;
  }
  wireManageNew(m, sec, $) {
    if (sec === "calendars") {
      if ($("m_oa")) $("m_oa").onclick = () => this.mact("calendars", "online_add", { name: $("m_on").value, link: $("m_ol").value });
      m.querySelectorAll("[data-orm]").forEach(b => b.onclick = () => { if (confirm("Remove this online calendar? Screensavers stop showing it.")) this.mact("calendars", "online_remove", { id: b.dataset.orm }); });
      if ($("m_rooms")) $("m_rooms").onclick = () => { const ids = [...m.querySelectorAll("[data-room]:checked")].map(c => c.dataset.room); if (ids.length) this.mact("calendars", "rooms", { ids }); else this.say("Pick calendars first."); };
    } else if ($("m_nfb")) $("m_nfb").onclick = async () => {
      const groups = await this.askGroups("folders"); if (groups === undefined) return;
      this.mact("photos", "folder", { name: $("m_nf").value, in: this.mbrowse ?? this.mg.photos.library, ...(groups ? { groups } : {}) });
    };
  }
  /* ---------------- 0.9.2 Catalog tab: the catalog page in a frame, for the open screensaver ---------------- */
  renderCatalog() {
    const st = this.st, pane = this.$("#catpane");
    const src = `/ha_local_screensaver/?editor=${encodeURIComponent(st.token)}&catalog=headers&studio=1`;
    const L = st.look || {};
    const tplNote = L.mode === "locked" ? ` Its look comes from the template <b>${esc(st.template.name)}</b>: using a header or footer asks whether to change the template or just ${esc(st.name)}.`
      : L.mode === "template" ? ` Header and footer changes go to the template <b>${esc(st.template.name)}</b>.` : "";
    if (!this.$("#catframe")) {
      pane.innerHTML = `<div class="using" id="using"></div><iframe id="catframe" title="Catalog"></iframe>`;
    }
    const u = this.$("#using");                   // 0.9.14: the standard picker in the content area, like every tab
    u.innerHTML = `${this.pkBtn("catpk", st.name, "Screensaver")}${st.look_only ? "" : `<span class="small">Use buttons put the picture in ${esc(st.name)}'s draft; nothing reaches the screens until Save.${tplNote}</span>`}`;
    u.querySelector("#catpk").onclick = () => this.pickScreensaver();
    const f = this.$("#catframe");
    if (f.dataset.src !== src) { f.dataset.src = src; f.src = src; }
  }
  async catalogMsg(e) {
    if (e.origin === location.origin && e.data && e.data.hals === "msgpos") { this.msgPos(e.data); return; }
    if (e.origin !== location.origin || !e.data || e.data.hals !== "use" || !this.st) return;
    const field = { header: "header_file", footer: "footer_file", logo: "logo_source" }[e.data.kind];
    if (!field) return;
    if (!this.st.can_edit) { this.say(`${this.st.locked_by || "Someone"} is editing ${this.st.name}.`); return; }
    if (field === "footer_file" && this.st.follow && this.st.follow.footer_file) { this.say("Footer matches header is on: turn it off to pick a footer."); return; }
    const r = await this.call({ cmd: "set", field, value: e.data.file });
    if (r) this.say(`Using ${e.data.file.replace(/\.[a-z0-9]+$/i, "")} as the ${e.data.kind} for ${this.st.name}. Save to keep it.`);
    const f = this.$("#catframe"); if (f && f.contentWindow) f.contentWindow.postMessage({ hals: "reload" }, location.origin);
  }
  /* 0.9.18: one size picker with ‹ › in the Screen | Message row (was a row of size buttons + More sizes) */
  sizeList() {
    const L = [...this.devGroups().map(g => ({ ...g, group: "Its devices" })), ...PRESETS.map(p => ({ ...p, group: "Standard" }))];
    return [...L, { id: "custom", label: "Custom…", group: "Custom", ...this.custom }];
  }
  renderSizes() {
    const st = this.st, box = this.$("#sizes"), L = this.sizeList();
    if (!this.size || !L.some(s => s.id === this.size.id)) this.size = { ...L[0] };
    const cur = this.size, custom = cur.id === "custom";
    const dim = s => `${s.w} × ${s.h}`;
    const sw = st.kind === "template" ? "" : `<span class="mvsw" role="group" aria-label="View"><button data-mv="0" class="${this.mview ? "" : "on"}" aria-pressed="${!this.mview}">Screen</button><button data-mv="1" class="${this.mview ? "on" : ""}" aria-pressed="${!!this.mview}">Message</button></span>`;
    const name = custom ? "Custom" : cur.label.replace(/ · \d+ tablets$/, "");
    const shared = !custom && / · \d+ tablets$/.test(cur.label);
    box.innerHTML = sw + `<span class="szp"><button class="sza" id="szprev" aria-label="Previous size">‹</button>
      <button class="szb" id="szpick" aria-haspopup="dialog" title="${esc(cur.title || dim(cur) + " px")}"><b>${esc(shared ? dim(cur) : name)}</b><small>· ${shared ? esc(cur.label.split(" · ")[1]) : dim(cur)}</small><i aria-hidden="true">▾</i></button>
      <button class="sza" id="sznext" aria-label="Next size">›</button></span>` +
      (custom ? `<span class="custom"><input id="cw" type="number" min="200" max="8000" value="${this.custom.w}" aria-label="Width"> × <input id="ch" type="number" min="200" max="8000" value="${this.custom.h}" aria-label="Height"> px
        <label>scale <select id="cd">${[1, 1.5, 2, 2.625, 3].map(v => `<option ${v === this.custom.dpr ? "selected" : ""}>${v}</option>`).join("")}</select></label></span>` : "") +
      `<span class="szcap">${esc(shared ? cur.label.split(" · ")[1] : dim(cur))}</span>`;   /* phone: the size under the row */
    box.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => this.setMview(b.dataset.mv === "1"));
    const go = id => { const s = L.find(x => x.id === id); this.size = id === "custom" ? { ...s, label: "Custom", ...this.custom } : { ...s }; this.renderSizes(); this.fit(); };
    const step = d => {                                  // the arrows skip Custom
      const R = L.filter(x => x.id !== "custom"), i = R.findIndex(x => x.id === cur.id);
      go(R[(i < 0 ? 0 : i + d + R.length) % R.length].id);
    };
    box.querySelector("#szprev").onclick = () => step(-1);
    box.querySelector("#sznext").onclick = () => step(1);
    box.querySelector("#szpick").onclick = () => this.pick({ title: "Preview size", cur: cur.id, always: true,
      items: L.map(x => ({ id: x.id, name: x.id === "custom" ? "Custom…" : x.group === "Its devices" && / · \d+ tablets$/.test(x.label) ? dim(x) : x.label,
        detail: x.id === "custom" ? "type a width and height" : x.group === "Its devices" ? (x.names.length > 1 ? `${x.names.length} tablets: ${x.names.join(", ")}` : `${dim(x)}${x.set ? " (set by hand)" : ""}`) : dim(x),
        group: x.group })), onPick: go });
    const upd = () => { this.custom = { w: +this.$("#cw").value || 1920, h: +this.$("#ch").value || 1080, dpr: +this.$("#cd").value || 1 }; this.size = { id: "custom", label: "Custom", ...this.custom }; this.renderSizes(); this.fit(); };
    ["#cw", "#ch", "#cd"].forEach(s => { const el = this.$(s); if (el) el.onchange = upd; });
  }
  /* ---------------- 0.9.8 Message view: the message board, edited like a template ---------------- */
  setMview(on, sec) {
    if (!!this.mview === !!on && !sec) return;
    this.mview = !!on; this.sel = null; this.selEl = null; this.mpos = null;
    this.render(); this.refreshFrame();
    if (sec) this.select(sec, null, null);
  }
  renderMsgLeft() {
    const st = this.st, f = n => this.field_(n) || {}, L = st.look || { mode: "own" }, ro = !st.can_edit;
    const label = v => (v && v !== "None" ? String(v) : "none");
    const where = id => {
      if (id === "m_background") { const s = f("board_style").value, two = f("board_color2").on; return `${s || ""} · ${two ? "2 colors" : "1 color"}`; }
      if (id === "m_header") return label(f("header_file").value).replace(/^.* - /, "");
      if (id === "m_title") return `${f("message_font").value || ""} · ${f("message_size").value || ""}`;
      if (id === "m_content") return f("message_content_font").value || "";
      if (id === "m_footer") { const fo = st.follow || {}; return (fo.footer_file ? "matches header" : label(f("footer_file").value).replace(/^.* - /, "")) + (fo.footer_color ? " · header color" : ""); }
      if (id === "m_card") return (st.msections.find(s => s.id === "m_card") || { parts: [{ fields: [{}] }] }).parts[0].fields[0].value || "";
      return "";
    };
    const bg = f("background").value, card = f("message_card").value;
    const shows = bg === "Message board" ? "board" : String(card || "").toLowerCase() === "rotate" ? "rotate" : "list";
    const says = [f("message_text").value, f("message_content").value].filter(Boolean).join(" · ") || "Nothing typed";
    const tname = st.template ? st.template.name : L.mode === "modified" && L.base ? L.base.name : "";
    const tag = L.mode === "modified" ? `<span class="b own">modified for ${esc(st.name)}</span>` : L.mode === "template" ? `<span class="b chg">changing the template</span>` : "";
    this.$("#left").innerHTML = `<h3>Message</h3>
      <button class="nb" data-sec="message" data-part="says"><span>What it says</span><small>${esc(says.length > 34 ? says.slice(0, 33) + "…" : says)}</small></button>
      <h3 style="margin-top:14px">Shows as</h3>
      <div class="seg" id="mshows"><button data-shows="board" class="${shows === "board" ? "on" : ""}" ${ro ? "disabled" : ""}>Message board</button><button data-shows="list" class="${shows === "list" ? "on" : ""}" ${ro ? "disabled" : ""}>Card · list</button><button data-shows="rotate" class="${shows === "rotate" ? "on" : ""}" ${ro ? "disabled" : ""}>Card · rotate</button></div>
      ${shows === "list" ? `<p class="small">A list card shows the words only: the look below is used on the Message board and by a Rotate card.</p>` : ""}
      <h3 style="margin-top:14px">Look</h3>
      <div class="lookbox">${tname ? `From <b>${esc(tname)}</b> ${tag}` : `Its own look <small>(no template)</small>`}
        <div class="btns"><button class="mini2" data-choose="message_template" ${ro ? "disabled" : ""}>Choose…</button>
        ${st.template ? `<button class="mini2" data-edittpl="${esc(st.template.id)}">Edit this template</button>` : ""}
        ${L.mode === "modified" && !ro ? `<button class="mini2" id="mback">↩ Back to the template</button>` : ""}</div>
        ${!ro ? `<button class="mini2 wide2" id="msavetpl">Save as new template…</button>` : ""}</div>
      <h3 style="margin-top:14px">Settings</h3>
      ${st.msections.map(s => `<button class="nb" data-sec="${s.id}"><span>${esc(s.title)}</span><small>${esc(where(s.id))}</small></button>`).join("")}`;
    this.$$("#left [data-sec]").forEach(b => b.onclick = () => this.select(b.dataset.sec, null, b.dataset.part || null));
    this.$$("#left [data-shows]").forEach(b => b.onclick = async () => {
      const v = b.dataset.shows;
      if (v === "board") { if (bg !== "Message board") await this.call({ cmd: "set", field: "background", value: "Message board" }); return; }
      if (bg === "Message board") await this.call({ cmd: "set", field: "background", value: "Photos" });
      await this.call({ cmd: "set", field: "message_card", value: v === "rotate" ? "Rotate" : "List" });
    });
    const ch = this.$("#left [data-choose]"); if (ch) ch.onclick = () => this.choose("message_template");
    const et = this.$("#left [data-edittpl]"); if (et) et.onclick = () => this.editTemplate(et.dataset.edittpl);
    const mb = this.$("#mback"); if (mb) mb.onclick = () => { if (confirm(`Go back to the template ${L.base.name}? ${st.name}'s own look changes go (on Save).`)) this.call({ cmd: "back_to_template" }); };
    const sv = this.$("#msavetpl"); if (sv) sv.onclick = () => this.saveTemplate();
    this.renderLeftActive();
  }
  msgPos(d) {
    const was = this.foreign();
    this.mpos = d;
    const p = this.$("#mpos");
    if (p) {   // 0.9.15: which message this is
      const tag = d.kind === "sample" ? ` · Sample ${d.sn}${d.template ? " · " + d.template : ""}` : d.kind === "calendar" ? ` · Calendar${d.template ? " · " + d.template : ""}`
        : d.kind === "default" ? " · from the Default" : d.kind === "placeholder" ? " · nothing typed yet" : "";
      p.textContent = (d.n > 1 ? `Message ${d.i + 1} of ${d.n}` : d.n === 1 ? "1 message" : "") + tag;
    }
    for (const id of ["mprev", "mnext", "mplay"]) { const b = this.$("#" + id); if (b) b.disabled = !(d.n > 1); }
    const pl = this.$("#mplay"); if (pl) { pl.setAttribute("aria-pressed", String(!!d.playing)); pl.innerHTML = d.playing ? "❚❚<span class=\"wtxt\"> Stop</span>" : "▶<span class=\"wtxt\"> Play</span>"; }
    if (was !== this.foreign()) this.renderSide();
    clearTimeout(this.ft); this.ft = setTimeout(() => this.drawPick(), 300);
  }
  frameMsg(m) { try { this.$("#frame").contentWindow.postMessage(m, location.origin); } catch (e) { /* loading */ } }
  /* 0.9.15: the message showing uses another template's look (a sample or a calendar event's): its parts aren't this screensaver's */
  foreign() { const m = this.mpos; return !!(this.mview && m && m.tid && (m.kind === "sample" || m.kind === "calendar")); }
  async setSamples(on) {
    this.samples = !!on;
    const b = this.$("#msamp"); if (b) { b.setAttribute("aria-pressed", String(this.samples)); b.classList.toggle("on", this.samples); }
    await this.call({ cmd: "samples_on", on: this.samples });
    this.refreshFrame();
  }
  async editSamples() {
    let r; try { r = await this.ws({ cmd: "samples" }); } catch (e) { this.say(e.message || String(e)); return; }
    const box = this.$("#modal"), rows = r.samples.map(x => ({ ...x })), T = r.templates, tname = id => (T.find(t => t.id === id) || {}).name;
    const draw = () => {
      box.innerHTML = `<div class="scrim"><div class="dlg wide" role="dialog" aria-modal="true" aria-label="Sample messages"><h2>Sample messages</h2>
        <p class="small">They show after this screensaver's own message when Samples is on, here and with Show on a screen. Each can use a template's look.</p>
        ${rows.map((x, i) => `<div class="smp"><h3>Sample ${i + 1}</h3>
          <label class="f2">Title<input data-i="${i}" data-f="text" maxlength="120" value="${esc(x.text)}"></label>
          <label class="f2">Content<input data-i="${i}" data-f="sub" maxlength="255" value="${esc(x.sub)}"></label>
          <div class="f2">Template ${this.pkBtn("smt" + i, tname(x.template) || "This screensaver's look", "Sample " + (i + 1) + " template")}</div></div>`).join("")}
        <div class="btns"><button class="danger" id="sm_clear">Clear samples</button><span class="grow"></span><button id="sm_no">Cancel</button><button class="primary" id="sm_yes">Save</button></div></div></div>`;
      box.querySelectorAll("[data-f]").forEach(f => f.oninput = () => { rows[+f.dataset.i][f.dataset.f] = f.value; });
      rows.forEach((x, i) => { this.$("#smt" + i).onclick = () => this.pick({ title: `Sample ${i + 1}: template`, cur: x.template || "",
        items: [{ id: "", name: "This screensaver's look" }, ...T], onPick: id => { x.template = id; draw(); } }); });
      this.$("#sm_no").onclick = () => { box.innerHTML = ""; };
      this.$("#sm_clear").onclick = async () => { if (!confirm("Clear all three sample messages?")) return; await this.call({ cmd: "samples_clear" }); box.innerHTML = ""; this.refreshFrame(); this.say("Sample messages cleared."); };
      this.$("#sm_yes").onclick = async () => { await this.call({ cmd: "samples_set", samples: rows }); box.innerHTML = ""; this.refreshFrame();
        this.say(this.samples ? "Sample messages saved." : "Sample messages saved. Turn on Samples to see them."); };
    };
    draw();
  }
  renderLeft() {
    const st = this.st, L = st.layout, ro = !st.can_edit;
    const placed = new Set([...L.cards, ...L.corners.left, ...L.corners.right].map(s => s.item).filter(i => i && i !== "None"));
    const off = Object.values(ITEMS).filter(lbl => lbl !== "Clock" && !placed.has(lbl));
    const where = id => {
      if (id === "screen") return (this.field_("background") || {}).value || "";
      if (id === "clock") { const s = this.slotOf("clock"); return s ? s.label : (L.clock ? L.clock.value : ""); }
      if (id === "cards") { const f = this.field_("card_side"), g = this.field_("card_look"); return [f && f.value, g && g.value].filter(Boolean).join(" · "); }
      if (id === "message") { const s = this.slotOf("message"), bg = (this.field_("background") || {}).value; return bg === "Message board" ? "Full screen" : s ? s.label : "off"; }
      const s = this.slotOf(id); return ITEMS[id] ? (s ? s.label.replace("Bottom ", "") : "off") : "";
    };
    const slot = s => `<div class="slot ${s.item && s.item !== "None" ? "full" : ""}" data-slot="${s.slot}" data-opts="${esc(s.options.join("|"))}">
        <span class="sl">${esc(s.label.replace("Bottom ", ""))}</span>${s.item && s.item !== "None" ? `<span class="card" data-item="${esc(s.item)}">${esc(s.item)}</span>` : `<span class="emptyslot">empty</span>`}</div>`;
    this.$("#left").innerHTML = `
      <h3>Settings</h3>
      ${st.sections.map((s, i) => `<button class="nb ${i === 0 ? "first" : ""} ${where(s.id) === "off" ? "off" : ""}" data-sec="${s.id}"><span>${esc(s.title)}</span><small>${esc(where(s.id))}</small></button>${i === 0 ? '<div class="sep"></div>' : ""}`).join("")}
      <h3 style="margin-top:16px">Card layout</h3>
      <div class="row"><label for="clockpos">Clock</label><select id="clockpos" ${ro ? "disabled" : ""}>${(L.clock ? L.clock.options : []).map(o => `<option ${L.clock && L.clock.value === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></div>
      <div class="slots">${L.cards.map(slot).join("")}</div>
      <h4>Bottom corners</h4>
      <div class="corners"><div>${L.corners.left.map(slot).join("")}</div><div>${L.corners.right.map(slot).join("")}</div></div>
      <h4>Not on the screen</h4>
      <div class="pool" data-slot="remove">${off.length ? off.map(lbl => `<span class="card" data-item="${esc(lbl)}">${esc(lbl)}</span>`).join("") : `<span class="emptyslot">Everything is on the screen</span>`}</div>
      <p class="tip">${this.hasAttribute("touch") ? "Tap a card, then tap where it goes" : "Drag a card to a spot"}: the cards there move down one. Here takes it off the screen.</p>`;
    const cp = this.$("#clockpos"); if (cp) cp.onchange = e => this.call({ cmd: "clock", value: e.target.value });
    this.$$("#left [data-sec]").forEach(b => b.onclick = () => this.select(b.dataset.sec, null, null));
    this.renderLeftActive();
    if (!ro) this.wireDrag();
  }
  renderLeftActive() { this.$$("#left [data-sec]").forEach(b => b.classList.toggle("on", b.dataset.sec === this.sel)); }
  wireDrag() {
    const cards = this.$$("#left .card");
    const touch = this.hasAttribute("touch");
    cards.forEach(c => c.onpointerdown = e => {
      e.preventDefault();
      const item = c.dataset.item; let moved = false;
      const mv = ev => {
        if (touch) return;                                           // 0.9.8: a finger never drags (0.9.6 taps, no drag)
        if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) > 6) { moved = true; this.ghostLabel(item, ev); c.classList.add("dragging"); }
        if (!moved) return;
        this.moveGhost(ev);
        this.$$("#left .slot, #left .pool").forEach(s => s.classList.remove("over", "no"));
        const t = this.dropTarget(ev);
        if (t) t.classList.add(this.fits(t, item) ? "over" : "no");
      };
      const stop = () => {
        window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", stop);
        c.classList.remove("dragging"); this.dropGhost();
        this.$$("#left .slot, #left .pool").forEach(s => s.classList.remove("over", "no"));
      };
      const up = async ev => {
        stop();
        if (!moved) {
          if (this.hasAttribute("touch")) {                          // 0.9.6: tap a card, then tap where it goes
            if (this.picked && this.picked !== item) {               // tapped another card: that's where (it moves down)
              if (performance.now() - (this.pickAt || 0) < 500) return;   // 0.9.9: the pick's own tap, after the bar came up
              const t = c.closest(".slot, .pool"), it = this.picked; this.pickCard(null);
              if (t && this.fits(t, it)) await this.moveTo(it, t.dataset.slot); else this.say(`${it} can't go there.`);
              return;
            }
            this.pickCard(this.picked === item ? null : item); return;
          }
          const it = LABEL_TO_ITEM[item]; if (it) this.select(it, null); return;
        }
        const t = this.dropTarget(ev);
        if (t && this.fits(t, item)) await this.moveTo(item, t.dataset.slot);
        else if (t) this.say(`${item} can't go there.`);
      };
      window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", stop);
    });
  }
  pickCard(item) {
    this.picked = item; this.pickAt = performance.now();
    this.$$("#left .card").forEach(c => c.classList.toggle("picked", c.dataset.item === item));
    this.$$("#left .slot, #left .pool").forEach(t => t.classList.toggle("tgt", !!item && this.fits(t, item)));
    const left = this.$("#left"); if (left) left.classList.toggle("picking", !!item);   // room under the list for the bar
    let bar = this.$("#left .pickbar");
    if (!item) { if (bar) bar.remove(); return; }
    // 0.9.9: the bar floats at the bottom: it never pushes the slots (the slot that slid under your finger got the card)
    if (!bar) { bar = document.createElement("div"); bar.className = "pickbar"; this.$("#left").appendChild(bar); }
    bar.innerHTML = `<b>${esc(item)}</b> picked: tap where it goes · <button class="mini2" id="pickno">Cancel</button>`;
    this.$("#pickno").onclick = () => this.pickCard(null);
    this.$$("#left .slot, #left .pool").forEach(t => t.onclick = async ev => {
      if (!this.picked || ev.target.closest(".card")) return;     // a tap on a card is handled by the card
      if (performance.now() - (this.pickAt || 0) < 500) return;   // 0.9.9: not the pick's own tap
      const it = this.picked; this.pickCard(null);
      if (this.fits(t, it)) await this.moveTo(it, t.dataset.slot); else this.say(`${it} can't go there.`);
    });
  }
  ghostLabel(item, e) { const g = document.createElement("div"); g.className = "ghost"; g.textContent = item; this.shadowRoot.appendChild(g); this.g = g; this.moveGhost(e); }
  dropTarget(ev) { const el = this.shadowRoot.elementFromPoint(ev.clientX, ev.clientY); return el && el.closest ? el.closest(".slot, .pool") : null; }
  fits(t, item) { return t.dataset.slot === "remove" || (t.dataset.opts || "").split("|").includes(item); }

  renderSide() {
    const st = this.st, box = this.$("#right"); if (!box) return;
    const sec = this.sel && [...st.sections, ...(st.msections || [])].find(s => s.id === this.sel);
    if (!sec) this.toggleAttribute("sheet", false);
    if (sec && this.foreign() && String(this.sel).startsWith("m_")) {   // 0.9.15: a sample's / event's look is its template's
      const m = this.mpos, what = m.kind === "sample" ? `Sample ${m.sn}` : "This calendar message";
      box.innerHTML = `<div class="grab" aria-hidden="true"></div><div class="ihead"><h2>${esc(m.kind === "sample" ? `Sample ${m.sn}` : "Calendar message")}</h2><button class="x" id="fx" aria-label="Close">✕</button></div><div class="intro">
        <p>${esc(what)} uses the template <b>${esc(m.template)}</b>, so its look comes from there. Changes here go to ${esc(st.name)}'s own message (message 1).</p>
        <div class="btns">${this.tabset && this.tabset.has("templates") ? `<button id="fedit">Edit that template</button>` : ""}<button class="primary" id="fback">Back to message 1</button></div></div>`;
      this.toggleAttribute("sheet", true);
      const fe = this.$("#fedit"); if (fe) fe.onclick = () => this.editTemplate(m.tid);
      this.$("#fback").onclick = () => this.frameMsg({ hals: "msggo", i: 0 });
      this.$("#fx").onclick = () => this.select(null);
      return;
    }
    if (!sec && st.kind === "template") {
      box.innerHTML = `<div class="intro"><h2>${esc(st.name)}</h2><p>Click the header, title, content, footer or background on the screen, or pick a setting on the left.</p>
        <p class="small">Type your own message under Try it with to see it in this template.</p></div>`;
      return;
    }
    if (!sec) {
      box.innerHTML = `<div class="intro"><h2>${esc(st.name)}</h2><p>Click anything on the screen, or pick a setting on the left. Start with <b>Screen</b>: what the background is.</p>
        ${st.is_default ? `<p class="small">This is the <b>Default</b>: every screensaver follows it for the settings it hasn't changed.</p>` : `<p class="small"><span class="b own">own</span> settings are this screensaver's; the rest follow the <span class="b fol">Default</span>. Tap <span class="b chg">changed</span> to undo a change.</p>`}</div>`;
      return;
    }
    const slot = this.slotOf(this.sel), numbered = sec.parts.length > 1 && sec.id === "message";
    const rank = x => x.id === "board" ? 1 : x.title ? 2 : 0;   // 0.9.20: Background first, then the board, then its photos
    const open = sec.parts.find(p => p.id === this.openPart && p.shown);
    const want = (open || sec.parts.find(p => p.shown && p.title) || sec.parts[0] || {}).id;
    if (!sec.parts.some(p => p.shown && this.openParts.has(p.id)) && want) this.openParts.add(want);
    // 0.9.2: a field saves when you leave it (Tab): keep your place, what's open and the scroll while it redraws
    const ae = this.shadowRoot.activeElement, fid = ae && box.contains(ae) ? ae.id : null, scroll = box.scrollTop;
    this.toggleAttribute("sheet", true); this.dropGhost();
    if (this.getAttribute("layout") === "phone") {                // 0.9.7: pin the preview at the top while the sheet is open
      const root = this.$("#root"), stage = this.$("#stage");
      if (root && stage) { const d = stage.getBoundingClientRect().top - root.getBoundingClientRect().top; if (d > 1) root.scrollTop += d; } }
    box.innerHTML = `<div class="grab" aria-hidden="true"></div><div class="ihead"><h2>${esc(sec.title)}</h2>${slot ? `<span class="small">${esc(slot.label)}</span>` : ""}
        ${!st.is_default && st.can_edit && st.kind !== "template" && !sec.id.startsWith("m_") ? `<button class="mini" id="resetall" title="Every setting this screensaver has changed follows the Default again (on Save)">Reset all to Default</button>` : ""}
        <button class="x" id="unsel" aria-label="Close">✕</button></div>
      ${sec.id === "screen" ? `<div class="small">General settings for ${esc(st.name)}</div>` : ""}
      ${sec.id.startsWith("m_") ? this.mnote() : ""}
      ${st.kind === "template" ? (st.starter ? `<p class="tplnote starter">Ships with the integration and protected. Change anything, then <b>Save as new…</b> to keep it as your own.</p>`
        : st.used_by.length ? `<p class="tplnote">Used by <b>${esc(st.used_by.join(" and "))}</b>: Save changes ${st.used_by.length === 1 ? "it" : "both"}.</p>` : "") : ""}
      ${st.kind === "template" && sec.id === "card" ? `<p class="small">How cards (calendar, clock, Room Controls) look on this template's board, and a message card set to Rotate. Turn on Sample cards on the left to see them.</p>` : ""}
      ${sec.id === "alarm" ? `<p class="small">The alarm shows the panel picked in Configure, with its mode icons. Move it with Card layout or by dragging it.</p>` : ""}
      ${slot && st.can_edit && sec.id !== "clock" ? `<button class="linkbtn danger" id="takeoff">Take ${esc(sec.title)} off the screen</button>` : ""}
      ${sec.parts.filter(p => p.shown || p.id === "look").sort((a, b) => rank(a) - rank(b)).map((p, i) => this.part(p, i, numbered, sec, want)).join("")}`;
    const unsel = () => { this.sel = null; this.selEl = null; this.renderLeftActive(); this.renderSide(); this.drawPick(); };
    this.$("#unsel").onclick = unsel;
    const grab = this.$("#right .grab");        // 0.9.6 phone: swipe the panel down to close it
    if (grab) grab.onpointerdown = e => {
      const y0 = e.clientY, box = this.$("#right");
      const mv = ev => { const dy = Math.max(0, ev.clientY - y0); box.style.transform = `translateY(${dy}px)`; };
      const up = ev => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); window.removeEventListener("pointercancel", up);
        box.style.transform = ""; if (ev.type === "pointerup" && ev.clientY - y0 > 60) unsel(); };
      window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); window.addEventListener("pointercancel", up);
    };
    const ra = this.$("#resetall"); if (ra) ra.onclick = () => { if (confirm(`Make every setting of ${st.name} follow the Default again? (Nothing changes until Save.)`)) this.call({ cmd: "reset_all" }); };
    const to = this.$("#takeoff"); if (to) to.onclick = () => this.call({ cmd: "move", item: ITEMS[this.sel], slot: "remove" });
    const tb = this.$("#savetpl"); if (tb) tb.onclick = () => this.saveTemplate();
    this.$$("#right details").forEach(d => d.ontoggle = () => { if (d.open) { this.openPart = d.dataset.p; this.openParts.add(d.dataset.p); } else this.openParts.delete(d.dataset.p); });
    const mo = this.$("#modify"); if (mo) mo.onclick = () => this.modifyDialog();
    const el = this.$("#editlook"); if (el) el.onclick = () => this.setMview(true);
    const of = this.$("#ownfolder"); if (of) of.onclick = async () => {      // 0.9.17
      try { const r = await this.dws({ cmd: "ss_own_folder", key: st.key }); await this.call({ cmd: "set", field: "photo_folder", value: r.folder }); this.say(r.note + " Save to keep it."); }
      catch (e) { this.say(e.message || String(e)); }
    };
    const bt = this.$("#backtpl"); if (bt) bt.onclick = () => { if (confirm(`Go back to the template ${st.look.base.name}? ${st.name}'s own look changes go (on Save).`)) this.call({ cmd: "back_to_template" }); };
    this.$$("#right [data-goto]").forEach(a => a.onclick = () => this.select(a.dataset.goto, null, a.dataset.part));
    this.wireFields();
    box.scrollTop = scroll;
    if (fid) { const el = this.shadowRoot.getElementById(fid); if (el && !el.disabled) el.focus({ preventScroll: true }); }
  }
  part(p, i, numbered, sec, want) {
    const st = this.st;
    const head = p.title ? `${numbered ? `<span class="n">${i + 1}</span>` : ""}${esc(p.title)}${p.id === "look" && st.template ? ` <span class="b tpl">${esc(st.template.name)}</span>` : ""}` : "";
    const others = st.template ? st.template.used_by.filter(n => n !== st.name) : [];
    const L = st.look || { mode: "own" };
    const tplNote = p.id === "look" && L.mode === "template" && p.shown ? `<p class="tplnote">Changes here go to the template <b>${esc(st.template.name)}</b>${others.length ? `, which ${esc(others.join(", "))} also use${others.length === 1 ? "s" : ""}` : ""} (on Save).</p>` : "";
    const phot = p.id === "board" && p.shown && sec.parts.some(x => x.id === "photos" && x.shown);   // 0.9.20: board falls back to photos
    const extra = p.id === "board" && p.shown ? (phot ? `<p class="hint">With no message the screen shows photos: <a data-goto="screen" data-part="photos">Photo settings ↓</a></p>` : "") + `<p class="hint">How the board looks (template, fonts, colors, header and footer) is set in <a data-goto="message" data-part="look">Message › How it looks →</a></p>` : "";
    const save = p.id === "look" && p.shown && st.can_edit && L.mode !== "locked" && L.mode !== "template" ? `<div class="tplbar"><button id="savetpl">Save this look as a new template…</button></div>` : "";
    const fol = st.follow || {};
    let fields = p.fields;
    if (p.id === "look") fields = fields.filter(f => !(f.field === "footer_color" && fol.footer_color));
    let rows = fields.map(f => f.heading ? `<div class="sub2">${esc(f.heading)}</div>` : f.field === "message_template" ? this.tplRow(f) : this.field(f, sec)).join("");
    if (p.id === "look") {          // 0.9.8: the template here; colors, fonts, header and footer in Message view
      const tf = p.fields.find(f => f.field === "message_template");
      rows = (tf ? this.tplRow(tf) : "") + `<button class="wide primary2" id="editlook">✎ Edit the look →</button>` +
        `<p class="small">Opens the Message view: the message board full size. Click its header, title, content, footer or background to change them, like on the Templates tab.</p>` +
        (p.shown ? "" : `<p class="dim">${esc(p.why || "")}</p>`);
      p = { ...p, shown: true };                          // always here: the way into the Message view
    }
    if (p.id === "photos" && p.shown) {                  // 0.9.17: a folder that's gone; its own folder
      if (st.folder_missing) rows = `<div class="pwarn">The folder <b>${esc(st.folder_missing)}</b> isn't there any more (moved, renamed, or the NAS is away). Its screens keep the photos they had. Pick another folder, or give it its own.</div>` + rows;
      if (st.can_edit && !st.is_default && !st.own_folder) rows += `<div class="btns"><button class="mini2" id="ownfolder">📁 Give it its own folder</button></div><p class="small">Makes Screensavers/${esc(st.name)} in the photo library and picks it (on Save). Its photos then don't show on other screensavers.</p>`;
    }
    if (!p.shown) return "";                             // 0.9.20: parts not in use are hidden (were "not used now")
    const body = `${tplNote}${rows}${extra}${save}`;
    if (!p.title) return `<div class="part0">${body}</div>`;
    return `<details data-p="${p.id}" ${this.openParts.has(p.id) ? "open" : ""}><summary>${head}</summary>${body}</details>`;
  }
  mnote() {
    const st = this.st, L = st.look || { mode: "own" }, others = st.template ? st.template.used_by.filter(n => n !== st.name) : [];
    if (L.mode === "locked") return `<p class="tplnote">From the template <b>${esc(st.template.name)}</b>. Your first change asks: just for ${esc(st.name)}, or change the template${others.length ? ` (also used by ${esc(others.join(", "))})` : ""}.</p>`;
    if (L.mode === "template") return `<p class="tplnote">Changes go to the template <b>${esc(st.template.name)}</b>${others.length ? `, which ${esc(others.join(", "))} also use${others.length === 1 ? "s" : ""}` : ""} (on Save).</p>`;
    if (L.mode === "modified") return `<p class="tplnote">Changing the look for <b>${esc(st.name)}</b> only (from ${esc(L.base.name)}).</p>`;
    return "";
  }
  tplRow(f) {
    const st = this.st, L = st.look || { mode: "own" }, ro = !st.can_edit;
    const name = L.mode === "modified" ? L.base.name : (f.value && f.value !== "None" ? f.value : "None (its own look)");
    const others = st.template ? st.template.used_by.filter(n => n !== st.name) : [];
    const badges = (L.changed ? `<button class="b chg" data-undo="message_template" title="Undo the template change">changed · undo</button>` : "") +
      (L.mode === "modified" ? `<span class="b own">modified for ${esc(st.name)}</span>` : "") +
      (!L.changed && L.mode !== "modified" && !st.is_default ? (f.own ? `<span class="b own">own</span>` : `<span class="b fol">Default</span>`) : "");
    const reset = !st.is_default && f.own && !f.reset && st.can_edit && L.mode !== "modified" ? `<button class="rs" data-reset="${f.field}" title="Follow the Default again (on Save)">↺ Default</button>` : "";
    return `<div class="f" data-field="${f.field}"><div class="fl"><label for="f_${f.field}">Template</label>${badges}${reset}</div>
      <div class="pickrow"><input id="f_${f.field}" readonly value="${esc(name)}" title="${others.length ? "Also used by " + esc(others.join(", ")) : ""}"><button data-choose="message_template" ${ro ? "disabled" : ""}>Choose…</button></div>
      ${L.mode === "locked" && others.length ? `<div class="small">Also used by ${esc(others.join(", "))}</div>` : ""}
      ${L.mode === "modified" && st.can_edit ? `<div class="btns"><button class="mini2" id="backtpl">↩ Back to the template</button></div>` : ""}
      ${st.template ? `<div class="btns"><button class="mini2" data-edittpl="${esc(st.template.id)}">✎ Edit this template in Templates</button></div>` : ""}</div>`;
  }
  short(name, sec) {
    const words = { clock: "Clock ", weather: "Weather ", calendar: "Calendar ", logo: "Logo ", cards: "Card ", controls: "Controls ", screen: "Photo " };
    let n = name;
    const p = words[sec.id];
    if (p && n.startsWith(p) && n.length > p.length) n = n.slice(p.length);
    if (sec.id === "screen") n = n.replace(/^Color background /, "Color ").replace(/^Message default 1 /, "").replace(/^Message default 2 /, "").replace("Background when no message", "When there's no message");
    if (sec.id === "message") n = n.replace(/^Message /, "").replace(/^Background /, "").replace(/^image 1 header/, "Header").replace(/^image 2 footer/, "Footer").replace(/^text 1 /, "").replace(/^text 2 /, "").replace(/^font 1 title/, "Title font").replace(/^font 2 content/, "Content font").replace(/^color 1 title/, "Title color").replace(/^color 2 content/, "Content color");
    if (this.st.kind === "template" || sec.id.startsWith("m_")) n = n.replace(/^Message /, "").replace(/^font [12] (title|content)/, "Font").replace(/^color [12] (title|content)/, "Color")
      .replace(/^image 1 header/, "Header").replace(/^image 2 footer/, "Footer").replace(/^Background color /, "Color ").replace(/^Background style/, "Style")
      .replace(/^Header (color|size)/, "$1").replace(/^Footer (color|size|position)/, "$1").replace(/^Footer color same as header/, "Color same as header");
    return n.charAt(0).toUpperCase() + n.slice(1);
  }
  field(f, sec) {
    const st = this.st, ro = !st.can_edit || !f.available, id = "f_" + f.field;
    const badges = (f.changed ? `<button class="b chg" data-undo="${f.field}" title="Undo this change">${f.reset ? "back to Default · undo" : "changed · undo"}</button>` : "") +
      (f.template && !f.changed ? `<button class="b tpl" data-gotpl title="Open Message › How it looks">${esc(f.template)}</button>` : "") +
      (f.from_template && st.look && st.look.base ? `<button class="b tpl" data-gotpl title="Open Message › How it looks">from ${esc(st.look.base.name)}</button>` : "") +
      (st.kind !== "template" && !st.is_default && !f.live && !f.template && !f.changed && !f.from_template ? (f.own ? `<span class="b own">own</span>` : `<span class="b fol">Default</span>`) : "") +
      (f.live ? `<span class="b live">shows right away</span>` : "");
    const reset = st.kind !== "template" && !st.is_default && f.own && !f.reset && !f.live && st.can_edit ? `<button class="rs" data-reset="${f.field}" title="Follow the Default again (on Save)">↺ Default</button>` : "";
    let input = "";
    const dis = ro ? "disabled" : "";
    if (f.field === "message_font" || f.field === "message_content_font") {   // 0.9.3: the font, drawn in itself
      this.fontsReady();
      input = `<div class="pickrow"><input id="${id}" readonly value="${esc(f.value)}" style="font-family:${esc(this.fontFamily(f.value))};font-size:17px;${f.field === "message_font" ? "font-weight:700" : ""}"><button data-choose="${f.field}" ${ro ? "disabled" : ""}>Choose…</button></div>`;
    } else if (f.pick) {                                          // 0.9.2: the name, read-only, and Choose…
      const fol = st.follow || {};
      let shown = f.value && f.value !== "None" ? f.value : "None", lock = false;
      if (f.field === "footer_file" && fol.footer_file) {
        lock = true;
        shown = fol.partner ? fol.partner.replace(/\.[a-z0-9]+$/i, "") + " (matches the header)" : `No matching footer · shows ${f.value || "None"}`;
      }
      input = `<div class="pickrow"><input id="${id}" readonly value="${esc(shown)}" title="${esc(shown)}"><button data-choose="${f.field}" ${ro || lock ? "disabled" : ""}>Choose…</button></div>`;
    } else if (f.type === "select" && (f.field === "background" || (this.hasAttribute("touch") && f.options.length <= 3))) {
      input = `<div class="seg">${f.options.map(o => `<button data-seg="${f.field}" data-v="${esc(o)}" class="${o === f.value ? "on" : ""}" ${dis}>${esc(o)}</button>`).join("")}</div>`;
    } else if (f.type === "select") {
      if (f.options.length > 15) {
        input = `<input id="${id}" list="${id}_l" value="${esc(f.value)}" ${dis} data-kind="search" placeholder="Type to search"><datalist id="${id}_l">${f.options.map(o => `<option value="${esc(o)}">`).join("")}</datalist>`;
      } else input = `<select id="${id}" ${dis}>${f.options.map(o => `<option ${o === f.value ? "selected" : ""}>${esc(o)}</option>`).join("")}</select>`;
    } else if (f.type === "number") {
      // 0.10.0b7: every slider has − and + (one step a tap), like the Schedules brightness
      input = `<div class="num"><button class="pmb" data-nd="-1" ${dis} aria-label="Less">−</button><input type="range" id="${id}" min="${f.min}" max="${f.max}" step="${f.step}" value="${f.value ?? f.min}" ${dis}><button class="pmb" data-nd="1" ${dis} aria-label="More">+</button><output>${f.value ?? ""}${f.unit ? " " + esc(f.unit) : ""}</output></div>`;
    } else if (f.type === "switch") {
      input = `<label class="sw"><input type="checkbox" id="${id}" ${f.value ? "checked" : ""} ${dis}><span></span></label>`;
    } else if (f.type === "text") {
      input = `<input id="${id}" value="${esc(f.value)}" maxlength="${f.max || 255}" ${dis}>`;
    } else if (f.type === "color") {
      input = `<div class="col"><input type="color" id="${id}" value="${f.value || "#d9b76a"}" ${dis} ${f.on ? "" : 'class="off"'}>${f.can_off ? `<label class="sw small"><input type="checkbox" data-onoff="${f.field}" ${f.on ? "checked" : ""} ${dis}><span></span></label>` : ""}</div>`;
    } else if (f.type === "datetime") {
      const v = f.value ? new Date(f.value) : null, local = v ? new Date(v.getTime() - v.getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
      input = `<input type="datetime-local" id="${id}" value="${local}" ${dis}>`;
    }
    const inline = f.type === "switch" || f.type === "color";
    return `<div class="f ${inline ? "inline" : ""}" data-field="${f.field}" data-type="${f.type}" ${f.plain ? 'data-plain="1"' : ""}><div class="fl"><label for="${id}">${esc(this.short(f.name, sec))}</label>${badges}${reset}</div>${input}</div>`;
  }
  wireFields() {
    const send = (row, field, value) => this.call({ cmd: "set", field, value, ...(row && row.dataset.plain ? { target: "plain" } : {}) });
    this.$$("#right .f").forEach(row => {
      const f = row.dataset.field, t = row.dataset.type, el = row.querySelector("#f_" + f);
      row.querySelectorAll("[data-seg]").forEach(b => b.onclick = () => send(row, f, b.dataset.v));
      if (!el) return;
      if (row.querySelector("[data-choose]") || el.readOnly) return;   // Choose… rows (pictures, fonts)
      if (t === "select" && el.dataset.kind === "search") {
        // 0.9.2: the whole list shows when you click in (the name comes back if you pick nothing)
        el.onfocus = () => { el.dataset.was = el.value; el.value = ""; };
        el.onblur = () => { if (!el.value) el.value = el.dataset.was || ""; };
        el.onchange = () => { const opts = [...row.querySelectorAll("datalist option")].map(o => o.value); if (opts.includes(el.value)) send(row, f, el.value); else this.say("Pick one from the list."); };
      } else if (t === "select") el.onchange = () => send(row, f, el.value);
      else if (t === "number") {
        const out = row.querySelector("output"), unit = out.textContent.replace(/^[-\d.]+/, "");
        el.oninput = () => { out.textContent = el.value + unit; }; el.onchange = () => send(row, f, +el.value);
        row.querySelectorAll("[data-nd]").forEach(b => b.onclick = () => {          // 0.10.0b7: − / +
          const st = +el.step || 1, v = Math.min(+el.max, Math.max(+el.min, +el.value + st * +b.dataset.nd));
          const r = Math.round(v / st) * st, fix = (String(el.step).split(".")[1] || "").length;
          el.value = fix ? r.toFixed(fix) : r; out.textContent = el.value + unit; send(row, f, +el.value);
        });
      }
      else if (t === "switch") el.onchange = () => send(row, f, el.checked);
      else if (t === "text") el.onchange = () => send(row, f, el.value);
      else if (t === "color") { el.onchange = () => send(row, f, el.value); const oo = row.querySelector("[data-onoff]"); if (oo) oo.onchange = () => send(row, f, oo.checked ? el.value : null); }
      else if (t === "datetime") el.onchange = () => send(row, f, el.value ? new Date(el.value).toISOString() : null);
    });
    this.$$("#right [data-reset]").forEach(b => b.onclick = () => this.call({ cmd: "reset", field: b.dataset.reset }));
    this.$$("#right [data-choose]").forEach(b => b.onclick = () => this.choose(b.dataset.choose));
    this.$$("#right [data-gotpl]").forEach(b => b.onclick = () => this.mview ? this.select("m_background") : this.select("message", null, "look"));
    this.$$("#right [data-edittpl]").forEach(b => b.onclick = () => this.editTemplate(b.dataset.edittpl));
    this.$$("#right [data-undo]").forEach(b => b.onclick = () => this.call({ cmd: "undo", field: b.dataset.undo }));
  }
  async moveTo(item, slot) {
    const r = await this.call({ cmd: "move", item, slot });
    if (r && r.bumped_off) this.say(`The cards moved down one. ${r.bumped_off} didn't fit and is now off the screen (put it back from Not on the screen).`);
    return r;
  }
  /* ---------------- 0.9.3 fonts: each Message font, drawn in itself ---------------- */
  fontsReady() {
    if (this.fontsDone || !this.st || !this.st.fonts) return;
    this.fontsDone = true;
    const tok = encodeURIComponent(this.st.token), css = this.st.fonts.filter(f => f.file).map(f =>
      `@font-face{font-family:"hals-${f.file}";src:url("/ha_local_screensaver/fonts/${f.file}.woff2?editor=${tok}") format("woff2");font-weight:400;font-display:swap}` +
      (f.bold ? `@font-face{font-family:"hals-${f.file}";src:url("/ha_local_screensaver/fonts/${f.file}-700.woff2?editor=${tok}") format("woff2");font-weight:700;font-display:swap}` : "")).join("");
    let el = document.getElementById("hals-fonts");
    if (!el) { el = document.createElement("style"); el.id = "hals-fonts"; document.head.appendChild(el); }
    el.textContent = css;                                     // 0.9.4: one style, whatever the times the Studio opens
  }
  fontFamily(name) { const f = (this.st.fonts || []).find(x => x.name === name); return f && f.file ? `"hals-${f.file}", sans-serif` : "inherit"; }
  /* ---------------- 0.9.2 Choose…: a small catalog to search, look at full size and pick from ---------------- */
  fileUrl(kind, name) { return `/api/ha_local_screensaver/catalog_file?` + new URLSearchParams({ editor: this.st.token, kind, name }); }
  ownColors(name) { const n = (name || "").toLowerCase(); return n === "@logo" || n.includes("(color)") || !n.endsWith(".svg"); }
  art(kind, file, color) {
    if (!file) return "";
    const url = this.fileUrl(kind, file);
    if (kind === "image" && color && !this.ownColors(file)) return `<div class="mask" data-mask="${esc(url)}" style="background:${esc(color)}"></div>`;
    return `<img loading="lazy" src="${esc(url)}" alt="">`;
  }
  bgOf(b) { return !b ? "#1f3350" : b.style === "solid" || !b.color2 ? b.color : b.style === "radial" ? `radial-gradient(circle, ${b.color2}, ${b.color})` : `linear-gradient(${b.style === "vertical" ? "180deg" : b.style === "diagonal2" ? "225deg" : "135deg"}, ${b.color}, ${b.color2})`; }
  lazyMasks(root) {
    const els = [...root.querySelectorAll(".mask[data-mask]")]; if (!els.length) return;
    const set = el => { const u = `url('${el.dataset.mask}')`; el.style.webkitMaskImage = u; el.style.maskImage = u; el.removeAttribute("data-mask"); };
    if (this.io) this.io.disconnect();
    this.io = new IntersectionObserver(es => es.forEach(e => { if (e.isIntersecting) { set(e.target); this.io.unobserve(e.target); } }), { root, rootMargin: "400px 0px" });
    els.forEach(el => this.io.observe(el));
  }
  async choose(field) {
    const kind = { header_file: "header", footer_file: "footer", logo_source: "logo", message_template: "template",
      message_font: "font", message_content_font: "font", __browse: "template" }[field];
    if (!kind) return;
    let r;
    if (kind === "font") {                                  // 0.9.3: the fonts, each drawn in itself
      const fd = this.field_(field) || { options: [] }, said = this.st.kind === "template" ? (this.st.sample || {}).text : (this.field_("message_text") || {}).value;
      r = { look: {}, current: fd.value, items: fd.options.map(n => ({ name: n })), sample: (said || "").trim() || "Welcome", bold: field === "message_font" };
    } else try { r = await this.ws({ cmd: "choices", value: kind }); } catch (e) { this.say(e.message || String(e)); return; }
    const color = kind === "header" ? r.look.header_color : kind === "footer" ? r.look.footer_color : "";
    let items;
    if (kind === "font") {
      items = r.items.map(i => ({ value: i.name, name: i.name, cat: "", font: true }));
    } else if (kind === "template") {
      items = r.items.map(t => ({ value: t.name, name: t.name + (t.starter ? " 🔒" : ""), cat: t.category, t }));
      if (field !== "__browse") items.unshift({ value: "None", name: "None", cat: "", none: "Its own look (no template)" });
    } else {
      items = kind === "header" ? [{ value: "", name: "None", cat: "", none: "No header" }, { value: "@logo", name: "Screensaver logo", cat: "", none: "The logo from Logo" }]
        : [{ value: kind === "logo" ? "None" : "", name: "None", cat: "", none: kind === "logo" ? "No logo" : "No footer" }];
      items = items.concat(r.items.map(i => ({ value: i.file, name: i.name, cat: i.category, file: i.file })));
    }
    const cur = kind === "template" ? (r.current || "None") : kind === "logo" ? (r.current || "None") : r.current;
    if (kind === "font") this.fontsReady();
    const cats = [...new Set(items.map(i => i.cat).filter(Boolean))];
    const mem = "hals_pick_" + kind;
    const pk = this.pk = { field, kind, items, cur, sel: cur, q: "", cat: sessionStorage.getItem(mem) || "All", color, look: r.look, sample: r.sample, bold: r.bold };
    if (pk.cat !== "All" && !cats.includes(pk.cat)) pk.cat = "All";
    const what = field === "__browse" ? "a template to edit" : { header: "the header", footer: "the footer", logo: "the logo", template: "a message template",
      font: field === "message_font" ? "the title font" : "the content font" }[kind];
    const box = this.$("#modal"); this.dropGhost();
    box.innerHTML = `<div class="scrim"><div class="pk" role="dialog" aria-modal="true" aria-label="Choose ${what}">
      <div class="pkh"><h2>Choose ${what}</h2><span class="small">${esc(this.st.name)}</span></div>
      ${kind === "font" ? "" : `<div class="pks"><input type="search" id="pkq" placeholder="Search ${items.length - 1} ${kind === "template" ? "templates" : kind === "logo" ? "logos" : "pictures"}" aria-label="Search"></div>`}
      ${cats.length > 1 ? `<div class="pkc">${["All", ...cats].map(c => `<button class="chip ${c === pk.cat ? "on" : ""}" data-cat="${esc(c)}">${esc(c)}</button>`).join("")}</div>` : ""}
      <div class="pkg ${kind === "template" ? "tpls" : kind === "font" ? "fonts" : ""}" id="pkg"></div>
      <div class="pkf"><span id="pksel" class="small"></span><span class="grow"></span><button id="pkno">Cancel</button><button class="primary" id="pkuse">${field === "__browse" ? "Open" : "Use"}</button></div>
    </div></div>`;
    const close = () => { box.innerHTML = ""; this.pk = null; document.removeEventListener("keydown", this.pkKey); if (this.io) { this.io.disconnect(); this.io = null; } };
    const use = async () => {
      const v = pk.sel; close();
      if (v === pk.cur) return;
      if (pk.field === "__browse") { const it = pk.items.find(i => i.value === v); if (it && it.t) await this.openTemplate(it.t.id).catch(e => this.say(e.message)); return; }
      const r = await this.call({ cmd: "set", field: pk.field, value: v });
      if (r && pk.field === "message_template" && this.st.kind !== "template" && !this.mview) this.setMview(true);   // 0.9.8
    };
    this.pkKey = e => { if (e.key === "Escape") { if (this.$(".zv")) this.$(".zv").remove(); else close(); } };
    document.addEventListener("keydown", this.pkKey);
    this.$("#pkno").onclick = close; this.$("#pkuse").onclick = use;
    this.$(".scrim").onclick = e => { if (e.target.classList.contains("scrim")) close(); };
    if (this.$("#pkq")) this.$("#pkq").oninput = e => { pk.q = e.target.value; this.drawPicks(use); };
    this.$$(".pkc [data-cat]").forEach(b => b.onclick = () => { pk.cat = b.dataset.cat; sessionStorage.setItem(mem, pk.cat); this.$$(".pkc [data-cat]").forEach(x => x.classList.toggle("on", x === b)); this.drawPicks(use); });
    this.drawPicks(use, true);
    (this.$("#pkq") || this.$("#pkg .tile.cur") || this.$("#pkuse")).focus();
  }
  drawPicks(use, first) {
    const pk = this.pk, g = this.$("#pkg"); if (!pk || !g) return;
    const q = pk.q.trim().toLowerCase();
    const list = pk.items.filter(i => (!q || `${i.cat} ${i.name}`.toLowerCase().includes(q)) && (q || pk.cat === "All" || !i.cat || i.cat === pk.cat));
    pk.shown = list;
    g.innerHTML = list.length ? list.map((i, n) => this.pickTile(i, n)).join("") : `<p class="small">Nothing matches “${esc(pk.q)}”.</p>`;
    g.querySelectorAll("[data-n]").forEach(el => {
      const i = list[+el.dataset.n];
      el.onclick = e => { if (e.target.closest(".zoom")) return; pk.sel = i.value; this.markPick(); };
      el.ondblclick = e => { if (e.target.closest(".zoom")) return; pk.sel = i.value; use(); };
      el.onkeydown = e => { if (e.key === "Enter") { pk.sel = i.value; use(); } else if (e.key === " ") { e.preventDefault(); pk.sel = i.value; this.markPick(); } };
      const z = el.querySelector(".zoom"); if (z) z.onclick = () => this.zoom(+el.dataset.n, use);
    });
    this.lazyMasks(g); this.markPick();
    if (first) { const c = g.querySelector(".tile.cur"); if (c) c.scrollIntoView({ block: "center" }); }
  }
  pickTile(i, n) {
    const pk = this.pk, cur = i.value === pk.cur;
    let pic;
    if (i.font) pic = `<div class="fs" style="font-family:${esc(this.fontFamily(i.value))};${pk.bold ? "font-weight:700" : ""}">${esc(pk.sample)}</div>`;
    else if (i.none) pic = `<div class="none">${esc(i.none)}</div>`;
    else if (pk.kind === "template") pic = this.tplPreview(i.t, false);
    else pic = `<div class="art" style="background:${this.bgOf(pk.look)}">${this.art(pk.kind === "logo" ? "logo" : "image", i.file, pk.color)}</div>`;
    const sub = pk.kind === "template" && i.t ? `<small>${i.t.used_by.length ? "Used by " + esc(i.t.used_by.join(", ")) : i.cat === "Yours" ? "Not used" : "Not used"}${i.t.shipped ? ` · <span class="b ship">ships with it</span>` : ""}</small>` : "";
    return `<div class="tile ${cur ? "cur" : ""}" data-n="${n}" tabindex="0" role="button" aria-label="${esc(i.name)}">${pic}
      <div class="nm" title="${esc(i.name)}">${esc(i.name)}${sub}</div>${cur ? `<span class="inuse">${pk.field === "__browse" ? "open now" : "in use"}</span>` : ""}${i.none || i.font ? "" : '<button class="zoom" aria-label="Full size">🔍</button>'}</div>`;
  }
  tplPreview(t, big) {
    const b = t.board;
    const img = (file, color) => file ? (file === "@logo" ? `<span class="small">logo</span>` : this.art("image", file, color)) : "";
    return `<div class="tp ${big ? "big" : ""}" style="background:${this.bgOf(b)}"><div class="h">${img(t.header, b.header_color)}</div>
      <div class="ttl" style="color:${esc(b.text_color)}">Welcome</div><div class="ct" style="color:${esc(b.content_color || b.text_color)}">Dinner is served at 6</div>
      <div class="ft">${img(t.footer, b.footer_color)}</div></div>`;
  }
  markPick() {
    const pk = this.pk; if (!pk) return;
    this.$$("#pkg [data-n]").forEach(el => el.classList.toggle("sel", pk.shown[+el.dataset.n].value === pk.sel && pk.sel !== pk.cur));
    const nm = v => { const i = pk.items.find(x => x.value === v); return i ? i.name : (v || "None"); };
    this.$("#pksel").innerHTML = pk.sel !== pk.cur ? `Selected: <b>${esc(nm(pk.sel))}</b> · now: ${esc(nm(pk.cur))} · double-tap also uses it` : `${pk.field === "__browse" ? "Open now" : "In use now"}: <b>${esc(nm(pk.cur))}</b>`;
    this.$("#pkuse").disabled = pk.sel === pk.cur;
  }
  zoom(n, use) {
    const pk = this.pk; if (!pk) return;
    const list = pk.shown.filter(i => !i.none); let idx = list.indexOf(pk.shown[n]);
    let fit = true, bg = "screen";
    const wrap = document.createElement("div"); wrap.className = "zv"; this.$(".pk").appendChild(wrap);
    const draw = async () => {
      const i = list[idx];
      wrap.innerHTML = `<div class="zbar"><button id="zback">← Back</button><b>${esc(i.name)}</b><span class="grow"></span>
        ${pk.kind === "template" ? "" : `<span class="seg2">${[["fit", "Fit"], ["one", "1:1"]].map(([k, l]) => `<button data-fit="${k}" class="${(k === "fit") === fit ? "on" : ""}">${l}</button>`).join("")}</span>
        <span class="seg2">${[["screen", "Screensaver"], ["dark", "Dark"], ["light", "Light"]].map(([k, l]) => `<button data-bg="${k}" class="${k === bg ? "on" : ""}">${l}</button>`).join("")}</span>`}
        <button id="zprev" ${idx ? "" : "disabled"} aria-label="Previous">‹</button><span class="small">${idx + 1} / ${list.length}</span><button id="znext" ${idx < list.length - 1 ? "" : "disabled"} aria-label="Next">›</button>
        <button class="primary" id="zuse" ${i.value === pk.cur ? "disabled" : ""}>Use</button></div><div class="zst" id="zst"></div>`;
      wrap.querySelector("#zback").onclick = () => wrap.remove();
      wrap.querySelector("#zprev").onclick = () => { idx--; draw(); };
      wrap.querySelector("#znext").onclick = () => { idx++; draw(); };
      wrap.querySelector("#zuse").onclick = () => { pk.sel = i.value; use(); };
      wrap.querySelectorAll("[data-fit]").forEach(b => b.onclick = () => { fit = b.dataset.fit === "fit"; draw(); });
      wrap.querySelectorAll("[data-bg]").forEach(b => b.onclick = () => { bg = b.dataset.bg; draw(); });
      const st = wrap.querySelector("#zst");
      if (pk.kind === "template") { st.innerHTML = this.tplPreview(i.t, true); st.querySelectorAll(".mask[data-mask]").forEach(m => { const u = `url('${m.dataset.mask}')`; m.style.webkitMaskImage = m.style.maskImage = u; }); return; }
      st.style.background = bg === "screen" ? this.bgOf(pk.look) : bg === "dark" ? "#111418" : "#f4f1ea";
      const kindF = pk.kind === "logo" ? "logo" : "image", url = this.fileUrl(kindF, i.file);
      const im = new Image(); im.src = url;
      await new Promise(ok => { im.onload = ok; im.onerror = ok; });
      const w = im.naturalWidth || 400, h = im.naturalHeight || 100, dpr = window.devicePixelRatio || 1;
      const k = fit ? Math.min((st.clientWidth - 60) / w, (st.clientHeight - 40) / h) : 1 / dpr;
      const cw = Math.round(w * k) + "px", ch = Math.round(h * k) + "px";
      if (kindF === "image" && pk.color && !this.ownColors(i.file)) st.innerHTML = `<div style="width:${cw};height:${ch};background:${esc(pk.color)};-webkit-mask:url('${esc(url)}') center/contain no-repeat;mask:url('${esc(url)}') center/contain no-repeat"></div>`;
      else st.innerHTML = `<img src="${esc(url)}" alt="" style="width:${cw};height:${ch}">`;
    };
    draw();
  }
  lookDialog(title) {
    const t = this.st.template, others = t.used_by.filter(n => n !== this.st.name), n = t.used_by.length;
    return `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>${title}</h2>
      <p><b>${esc(this.st.name)}</b> uses the message template <b>${esc(t.name)}</b>${others.length ? `, which ${esc(others.join(", "))} also use${others.length === 1 ? "s" : ""}` : ""}.</p>
      <button class="primary big" id="c_own">Just for ${esc(this.st.name)}<small>Keeps the template's name with a “modified” tag · Back to the template undoes it</small></button>
      <button class="big" id="c_tpl">Change the template<small>${n > 1 ? `${esc(t.used_by.join(" and "))} all change` : `${esc(this.st.name)} changes`} (on Save)</small></button>
      <button id="c_no">Cancel</button></div></div>`;
  }
  modifyDialog() {
    const box = this.$("#modal");
    box.innerHTML = this.lookDialog("Modify the look");
    const done = async mode => { box.innerHTML = ""; if (mode) await this.call({ cmd: "modify", value: mode }); };
    this.$("#c_own").onclick = () => done("own"); this.$("#c_tpl").onclick = () => done("template"); this.$("#c_no").onclick = () => done(null);
  }
  templateChoice(m) {
    const box = this.$("#modal");
    box.innerHTML = this.lookDialog("This look comes from a template");
    return new Promise(res => {
      const done = async target => {
        box.innerHTML = "";
        if (!target) { this.renderSide(); res(null); return; }
        if (target === "template") { try { await this.ws({ cmd: "modify", value: "template" }); } catch (e) { this.say(e.message || String(e)); res(null); return; } res(await this.send(m)); return; }   // 0.9.8: asked once
        res(await this.send({ ...m, target }));
      };
      this.$("#c_tpl").onclick = () => done("template"); this.$("#c_own").onclick = () => done("own"); this.$("#c_no").onclick = () => done(null);
    });
  }
  async saveTemplate() {
    const name = prompt("Name for the new template:", ""); if (!name) return;
    const r = await this.call({ cmd: "save_template", name });
    if (r && r.saved_template) this.say(`Saved the look as the template ${r.saved_template}, and picked it for ${this.st.name}. Press Save to keep that pick.`);
  }
}

const CSS = `
:host { display: block; height: 100%; --bg: var(--primary-background-color, #111); --card: var(--card-background-color, #1c1c1c);
  --tx: var(--primary-text-color, #e1e1e1); --tx2: var(--secondary-text-color, #9e9e9e); --line: var(--divider-color, #2c2c2c);
  --acc: var(--primary-color, #03a9f4); color: var(--tx); background: var(--bg); font-family: var(--paper-font-body1_-_font-family, Roboto, sans-serif); }
#root { display: flex; flex-direction: column; height: 100vh; height: 100dvh; }
.empty { padding: 40px; color: var(--tx2); }
header { display: flex; align-items: center; gap: 10px; padding: 0 14px; height: 56px; border-bottom: 1px solid var(--line); background: var(--app-header-background-color, var(--card)); flex-wrap: wrap; }
h1 { font-size: 20px; font-weight: 400; margin: 0 14px 0 0; } .beta { font-size: 11px; background: #ff9800; color: #111; border-radius: 4px; padding: 1px 6px; vertical-align: middle; }
nav { display: flex; gap: 4px; } nav b, nav span { padding: 7px 12px; border-radius: 8px; font-size: 14px; font-weight: 400; color: var(--tx2); }
nav b.on { background: var(--acc); color: #fff; } nav span { opacity: .5; cursor: default; }
.grow { flex: 1; }
button, select, input { font: inherit; color: var(--tx); background: var(--secondary-background-color, #2b2b2b); border: 1px solid var(--line); border-radius: 8px; padding: 7px 12px; }
button { cursor: pointer; } button:disabled { opacity: .45; cursor: default; } button.primary { background: #2e7d32; border-color: #2e7d32; color: #fff; }
button.on { background: var(--acc); border-color: var(--acc); color: #fff; }
.dot { color: #ffb74d; font-size: 13px; } .ok { color: var(--tx2); font-size: 13px; }
.lockbar { background: #3a2a12; border-bottom: 1px solid #7a5a22; color: #ffe2b0; padding: 8px 16px; display: flex; gap: 12px; align-items: center; }
.lockbar.note { background: #1f2a35; border-color: #2f4a63; color: #cfe8ff; }
#body { flex: 1; display: flex; min-height: 0; }
aside { width: 270px; flex: none; overflow: auto; padding: 12px 14px; border-right: 1px solid var(--line); background: var(--card); box-sizing: border-box; }
#right { width: 350px; border-right: 0; border-left: 1px solid var(--line); }
h3 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); font-weight: 500; margin: 8px 0 8px; }
h4 { font-size: 12px; color: var(--tx2); font-weight: 500; margin: 14px 0 6px; }
.row { display: flex; align-items: center; gap: 8px; margin-bottom: 8px; } .row label { width: 50px; color: var(--tx2); font-size: 13px; } .row select { flex: 1; }
.slots, .corners > div { display: flex; flex-direction: column; gap: 5px; } .corners { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; }
.slot { display: flex; align-items: center; gap: 6px; border: 1px dashed var(--line); border-radius: 9px; padding: 5px 6px; min-height: 34px; box-sizing: border-box; }
.slot.full { border-style: solid; } .slot.over, .pool.over { border-color: var(--acc); background: rgba(3,169,244,.12); } .slot.no { border-color: #e57373; }
.sl { font-size: 11px; color: var(--tx2); width: 44px; flex: none; }
.card { background: #2b3a4a; border-radius: 7px; padding: 4px 9px; font-size: 13px; cursor: grab; user-select: none; touch-action: none; }
.card.dragging { opacity: .4; } .emptyslot { font-size: 12px; color: var(--tx2); opacity: .6; }
.pool { display: flex; flex-wrap: wrap; gap: 5px; border: 1px dashed var(--line); border-radius: 9px; padding: 7px; min-height: 36px; }
.tip { font-size: 12px; color: var(--tx2); margin: 6px 0 14px; }
.linkbtn { display: block; width: 100%; text-align: left; margin-bottom: 6px; background: transparent; }
.linkbtn.danger { color: #ef9a9a; }
#stage { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: safe center; gap: 12px; padding: 12px; min-width: 0; background: #0b0b0b; position: relative; }
#sizes { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; justify-content: center; margin-bottom: 12px; }   /* 0.9.10: clear of the frame */
.szp { display: inline-flex; align-items: center; gap: 4px; min-width: 0; } .sza { padding: 3px 8px; font-size: 14px; line-height: 1; border-radius: 6px; }
.szb { display: inline-flex; align-items: center; gap: 0; max-width: 340px; padding: 4px 10px; font-size: 13px; border-radius: 6px; white-space: nowrap; }
.szb b { font-weight: 500; overflow: hidden; text-overflow: ellipsis; } .szb small { color: var(--tx2); margin-left: 5px; } .szb i { font-style: normal; color: var(--tx2); margin-left: 8px; font-size: 11px; }
.szcap { display: none; } .pkgh { font-size: 11px; letter-spacing: .08em; text-transform: uppercase; color: var(--tx2); padding: 12px 18px 4px; }
.chip { border-radius: 16px; padding: 4px 12px; font-size: 13px; } .chip small { color: var(--tx2); } .chip.on small { color: #e3f2fd; }
.lbl { font-size: 12px; color: var(--tx2); } .sep { width: 10px; } .custom input { width: 80px; padding: 4px 6px; } .custom select { padding: 3px; }
#smenu button { white-space: nowrap; }
.scope { border: 1px solid var(--line); border-radius: 10px; background: #161616; margin-bottom: 8px; }
.scope .hd { display: flex; align-items: center; gap: 12px; padding: 9px 12px; flex-wrap: wrap; } .scope .hd b { font-weight: 500; min-width: 140px; }
.scope .hd small { color: var(--tx2); flex: 1; min-width: 120px; } .scope .chev { background: none; border: 0; color: var(--tx2); width: 22px; padding: 0; }
.scope .lvs { display: flex; gap: 12px; font-size: 12px; color: var(--tx2); } .scope .lvs label { display: flex; gap: 4px; align-items: center; } .scope .lvs .off { opacity: .35; } .scope .lvs .ghost { visibility: hidden; }
.seg3 { display: inline-flex; background: #1f1f1f; border: 1px solid #333; border-radius: 16px; padding: 2px; } .seg3 button { border: 0; background: none; border-radius: 13px; padding: 3px 10px; font-size: 12px; color: var(--tx2); }
.seg3 button.on { background: var(--acc); color: #fff; } .seg3 button:disabled { opacity: .6; }
.scope .bd { border-top: 1px solid var(--line); padding: 8px 12px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.chip2 { display: inline-flex; align-items: center; gap: 6px; background: #222; border-radius: 7px; padding: 4px 8px; font-size: 13px; } .chip2 button { border: 0; background: none; color: var(--tx2); padding: 0 2px; }
.scope.inst .hd small { flex: 1; } .mem { display: flex; justify-content: space-between; align-items: center; padding: 6px 2px; border-bottom: 1px solid #222; }
.note2 { background: #15283b; border: 1px solid #23415f; color: #a9cdee; border-radius: 8px; padding: 8px 10px; font-size: 12px; margin-top: 10px; }
.wcan td.cv { text-align: left; color: var(--tx2); font-size: 12px; } .wcan tr.dim td { color: var(--tx2); }
.pmt { display: flex; gap: 14px; align-items: center; padding: 0 18px 6px; font-size: 12px; } .pmt > * { flex: none; width: auto; } .pmt span { margin-left: auto; color: var(--tx2); }
.pkr.pmr { display: flex !important; flex-direction: row !important; gap: 10px; align-items: center; justify-content: flex-start; } .pkr.pmr .pkn { flex: 1; } .pkr.pmr input { flex: none; width: auto; margin: 0; }
.ngl { max-height: 200px; overflow: auto; }
.mewrap { margin-left: auto; position: relative; } .mebtn { display: flex; align-items: center; gap: 8px; background: none; border: 0; padding: 4px 6px; }
.mebtn i { font-style: normal; width: 30px; height: 30px; border-radius: 50%; background: var(--acc); color: #fff; display: grid; place-items: center; font-weight: 500; }
.menu { position: absolute; right: 0; top: 40px; z-index: 30; display: flex; flex-direction: column; gap: 4px; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 6px; min-width: 170px; }
.menu[hidden] { display: none; } .menu button { text-align: left; white-space: nowrap; } .menu .danger { color: #ef9a9a; }
.mewrap .menu { top: 46px; }
.savebar { flex-wrap: nowrap; display: flex; align-items: center; gap: 8px; } .savebar .ok { color: var(--tx2); font-size: 13px; } .savebar .dot { color: #f0b429; font-size: 13px; }
#pklist { overflow-x: hidden; } .pkr.pmr { box-sizing: border-box; max-width: 100%; min-width: 0; } .pkr.pmr .pkn { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
:host([layout=phone]) .ubar .savebar .ok, :host([layout=phone]) .ubar .savebar .dot { display: none; }
:host([layout=phone]) .scope .hd b { min-width: 0; width: 100%; } :host([layout=phone]) .scope .lvs { flex-wrap: wrap; gap: 8px; }
.fuse { padding: 8px 2px; border-bottom: 1px solid var(--line); } .fuse > div { display: flex; justify-content: space-between; gap: 10px; }
.fuse small { color: var(--tx2); font-size: 12px; } .fuse > small { display: block; margin-top: 2px; color: #9fc3e6; } .fuse > small.nu { color: var(--tx2); font-style: italic; }
#device { position: relative; border-radius: 14px; box-shadow: 0 0 0 10px #000, 0 0 0 12px #2b2b2b; overflow: hidden; flex: none; background: #000; }
#frame, #overlay { position: absolute; left: 0; top: 0; border: 0; transform-origin: 0 0; }
#overlay { cursor: pointer; }
.pick, .hov { position: absolute; border-radius: 12px; pointer-events: none; box-sizing: border-box; }
/* 0.9.7: borders, not outlines: a dashed outline inside the scaled preview lost pieces in Chrome. --ik = 1 / the preview's scale */
.pick, .hov { --bw: 2px; box-sizing: content-box; padding: calc(3px * var(--ik, 1)); border: calc(var(--bw) * var(--ik, 1)) dashed rgba(255,255,255,.75);
  margin: calc(-1 * (3px + var(--bw)) * var(--ik, 1)) 0 0 calc(-1 * (3px + var(--bw)) * var(--ik, 1)); }
.pick { --bw: 3px; border-style: solid; border-color: var(--acc); }
.hov.drop { --bw: 3px; border-style: solid; border-color: #81c784; background: rgba(129,199,132,.18); }
.pick span, .hov span { position: absolute; top: -34px; left: -3px; background: var(--acc); color: #fff; font-size: 18px; padding: 3px 10px; border-radius: 7px; white-space: nowrap; }
.hov.drop span { background: #43a047; }
.hint { font-size: 12px; color: var(--tx2); text-align: center; }
.ghost { position: fixed; z-index: 99; pointer-events: none; background: var(--acc); color: #fff; padding: 6px 12px; border-radius: 8px; font-size: 13px; box-shadow: 0 8px 20px rgba(0,0,0,.5); }
.intro h2, .ihead h2 { font-size: 18px; font-weight: 500; margin: 4px 0; } .intro p { font-size: 14px; color: var(--tx2); }
.ihead { display: flex; align-items: center; gap: 8px; } .ihead .x { margin-left: auto; padding: 3px 9px; }
.small { font-size: 12px; color: var(--tx2); }
.warn { color: #f0b429; } .pwarn { border: 1px solid #f0b42966; background: #2a220d; color: #f5d27a; border-radius: 10px; padding: 8px 10px; font-size: 13px; margin: 6px 0; }
details { border-top: 1px solid var(--line); padding: 6px 0; } summary { cursor: pointer; font-weight: 500; padding: 6px 0; }
.f { margin: 10px 0; } .f.inline { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.fl { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; font-size: 13px; color: var(--tx2); } .f.inline .fl { margin: 0; }
.f select, .f input:not([type=checkbox]):not([type=range]):not([type=color]) { width: 100%; box-sizing: border-box; }
.b { font-size: 10px; border-radius: 4px; padding: 1px 5px; } .b.own { color: #ffb74d; border: 1px solid #6b4e1f; } .b.fol { color: #81c784; border: 1px solid #2e5a33; }
.b.chg { background: #ffb74d; color: #222; } .b.tpl { color: #ce93d8; border: 1px solid #5c3b66; } .b.live { color: #90caf9; border: 1px solid #2f4a63; }
.rs { padding: 0 6px; font-size: 13px; margin-left: auto; background: transparent; }
.num { display: flex; align-items: center; gap: 8px; } .num input { flex: 1; min-width: 0; } .num output { width: 52px; text-align: right; font-size: 13px; }
.num .pmb, .pm button { width: 40px; height: 36px; padding: 0; font-size: 18px; flex: none; }   /* 0.10.0b7: − / + on every slider */
.col { display: flex; align-items: center; gap: 8px; } .col input[type=color] { width: 44px; height: 30px; padding: 2px; } .col input.off { opacity: .35; }
.sw { position: relative; display: inline-block; width: 38px; height: 22px; } .sw input { opacity: 0; width: 0; height: 0; }
.sw span { position: absolute; inset: 0; background: #555; border-radius: 11px; transition: .15s; }
.sw span::before { content: ""; position: absolute; width: 16px; height: 16px; left: 3px; top: 3px; background: #fff; border-radius: 50%; transition: .15s; }
.sw input:checked + span { background: var(--acc); } .sw input:checked + span::before { transform: translateX(16px); }
.tplnote { font-size: 12px; color: #ce93d8; background: rgba(206,147,216,.08); border-radius: 8px; padding: 8px; }
.tplbar { border-top: 1px solid var(--line); padding-top: 10px; } .tplbar button { width: 100%; }
#msg { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); background: #2b3138; padding: 10px 16px; border-radius: 10px; z-index: 50; max-width: 70vw; }
.scrim { position: fixed; inset: 0; background: rgba(0,0,0,.6); display: grid; place-items: center; z-index: 60; }
.dlg { background: var(--card); border-radius: 14px; padding: 18px 20px; max-width: 460px; display: flex; flex-direction: column; gap: 8px; }
.dlg h2 { font-size: 18px; font-weight: 500; margin: 0; } .dlg p { color: var(--tx2); margin: 0 0 6px; }


.nb { display: flex; align-items: center; gap: 8px; width: 100%; text-align: left; margin-bottom: 5px; padding: 8px 10px; background: #222; border-radius: 10px; }
.nb small { margin-left: auto; color: var(--tx2); font-size: 12px; } .nb.on { border-color: var(--acc); background: #1f3550; } .nb.off span { opacity: .6; }
.nb.first { border-color: #4a5a3a; } .sep { height: 1px; background: var(--line); margin: 8px 0 10px; }
.seg { display: flex; gap: 4px; } .seg button { flex: 1; padding: 8px 4px; font-size: 13px; } .seg button.on { background: #1f3550; border-color: var(--acc); color: #90caf9; }
.mini { margin-left: auto; font-size: 12px; padding: 4px 8px; }
.part0 { padding: 4px 0 8px; } details.unused summary { color: var(--tx2); } details.unused summary::after { content: " · not used now"; font-weight: 400; font-size: 12px; }
summary .n { display: inline-grid; place-items: center; width: 20px; height: 20px; border-radius: 50%; background: var(--acc); color: #fff; font-size: 12px; margin-right: 6px; }
.sub2 { font-size: 11px; color: var(--tx2); text-transform: uppercase; letter-spacing: .06em; margin: 14px 0 2px; }
.dim { font-size: 12px; color: var(--tx2); font-style: italic; } .hint { font-size: 12px; color: #90caf9; background: #1f2a35; border-radius: 8px; padding: 8px; }
.hint a { color: #fff; text-decoration: underline; cursor: pointer; }
button.b { cursor: pointer; border: 0; font: inherit; font-size: 10px; } .rs { font-size: 11px; padding: 1px 6px; border-radius: 6px; }
.hov.bad { --bw: 3px; border-style: solid; border-color: #e57373; background: rgba(229,115,115,.15); } .hov.bad span { background: #c62828; }
.pick.under span, .hov.under span { top: auto; bottom: -34px; }
.pick.whole { margin: 0; padding: 0; box-sizing: border-box; } .pick.whole span { top: 8px; left: 8px; }
/* 0.9.6: phone (under 600 px) and two columns (600–1100 px); widths are the Studio's own, in CSS pixels */
.pickrow2 { display: contents; } .acts { display: contents; }
.cbar { align-self: stretch; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; } .cbar .grow { flex: 1; }
/* 0.10.0b7: bars wrap instead of squeezing: buttons keep their size and never overlap; when they don't fit on one row,
   the Save group drops to a second row on the right (a wide screen still has one row) */
.cbar > button, .cbar > .more, .cbar > .acts > button, .cbar > .savebar > button, .ubar > button, .ubar > .more, .ubar .savebar button { flex: none; white-space: nowrap; }
.cbar > .pkbtn, .ubar > .pkbtn { flex: 0 1 auto; min-width: 150px; }
.cbar > .acts, .cbar > .savebar, .ubar > .savebar { margin-left: auto; flex: none; }
:host([layout=phone]) .cbar .grow, :host([layout=two]) .cbar .grow { display: none; }
:host([layout=phone]) #root, :host([layout=two]) #root { padding-bottom: calc(62px + env(safe-area-inset-bottom, 0px)); box-sizing: border-box; }
:host([layout=phone]) header, :host([layout=two]) header { height: auto; padding: 6px 12px 10px; gap: 8px; }
:host([layout=phone]) header .grow, :host([layout=two]) header .grow { display: none; }
:host([layout=phone]) nav, :host([layout=two]) nav { order: 2; width: 100%; overflow-x: auto; scrollbar-width: none; }
:host([layout=phone]) nav b, :host([layout=phone]) nav span, :host([layout=two]) nav b, :host([layout=two]) nav span { border: 1px solid var(--line); border-radius: 16px; white-space: nowrap; flex: none; }
:host([layout=phone]) .pickrow2, :host([layout=two]) .pickrow2 { order: 3; display: flex; gap: 6px; width: 100%; }
:host([layout=phone]) .pickrow2 select, :host([layout=two]) .pickrow2 select { flex: 1; min-width: 0; }
:host([layout=phone]) .acts, :host([layout=two]) .acts { position: fixed; left: var(--hl, 0); right: 0; bottom: 0; z-index: 40; display: flex; align-items: center; gap: 8px;
  padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px)); background: var(--app-header-background-color, var(--card)); border-top: 1px solid var(--line); }
:host([layout=phone]) #unsaved, :host([layout=two]) #unsaved { flex: 1; }
:host([layout=phone]) .wtxt { display: none; }
:host([layout=phone]) .acts { gap: 6px; padding: 10px 8px calc(10px + env(safe-area-inset-bottom, 0px)); } :host([layout=phone]) .acts button { white-space: nowrap; padding: 7px 10px; flex: none; }
:host([layout=phone]) #unsaved { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-size: 12px; }
:host([layout=phone]) #tmenu, :host([layout=two]) #tmenu { top: auto; bottom: 44px; }
:host([layout=phone]) #msg, :host([layout=two]) #msg { bottom: 74px; max-width: 90vw; }
:host([layout=phone]) #root { display: block; overflow: auto; }      /* 0.9.7: the whole page scrolls: the top bar goes away, the preview stays */
:host([layout=phone]) #body { display: flex; flex-direction: column; overflow: visible; }
:host([layout=phone]) #stage { order: 0; flex: none; } :host([layout=phone]) #left { order: 1; flex: none; }
:host([layout=phone]) #stage { position: sticky; top: 0; z-index: 3; padding: 8px 10px; gap: 6px; }
:host([layout=phone]) #sizes { flex-wrap: wrap; justify-content: flex-start; width: 100%; row-gap: 2px; }
:host([layout=phone]) .szp { flex: 1; } :host([layout=phone]) .szb { flex: 1; min-width: 0; max-width: none; justify-content: space-between; } :host([layout=phone]) .szb small { display: none; }
:host([layout=phone]) .mvsw { margin-right: 4px; } :host([layout=phone]) .szcap { display: block; width: 100%; text-align: right; font-size: 11px; color: var(--tx2); }
:host([layout=phone]) #sizes .chip { flex: none; } :host([layout=phone]) .hint { display: none; }
:host([layout=phone]) #device, :host([layout=two]) #device { box-shadow: 0 0 0 4px #000, 0 0 0 5px #2b2b2b; border-radius: 10px; }
:host([layout=phone]) #left { width: auto; border: 0; padding: 10px 12px 20px; overflow: visible; }
:host([layout=phone]) .nb { padding: 12px; font-size: 15px; }
:host([layout=phone]) #right { position: fixed; left: var(--hl, 0); right: 0; bottom: calc(62px + env(safe-area-inset-bottom, 0px)); width: auto; max-height: 58vh; max-height: var(--sheetmax, 58dvh); z-index: 30; border: 0;
  border-radius: 16px 16px 0 0; box-shadow: 0 -8px 24px rgba(0,0,0,.5); transform: translateY(calc(100% + 70px)); transition: transform .2s; }
:host([layout=phone][sheet]) #right { transform: none; }
.grab { display: none; } :host([layout=phone]) .grab { display: block; width: 42px; height: 5px; border-radius: 3px; background: #666; margin: 0 auto 8px; padding: 6px 0; background-clip: content-box; touch-action: none; cursor: grab; }
:host([layout=two]) #body { display: grid; grid-template-columns: minmax(0, 58fr) minmax(0, 42fr); grid-template-rows: auto minmax(0, 1fr); }
:host([layout=two]) #stage { grid-area: 1 / 1; padding: 8px 10px; } :host([layout=two]) .hint { display: none; }
:host([layout=two]) #left { grid-area: 2 / 1; width: auto; border-right: 1px solid var(--line); display: grid; grid-template-columns: 1fr 1fr; gap: 0 6px; align-content: start; }
:host([layout=two]) #left > :not(.nb) { grid-column: 1 / -1; } :host([layout=two]) #left .sep { display: none; }
:host([layout=two]) #right { grid-area: 1 / 2 / 3 / 3; width: auto; }
/* 0.9.7: Choose… popups full screen on phones and a Fold (two columns); dvh = the height you can see */
:host([layout=phone]) .pk, :host([layout=two]) .pk { width: 100vw; height: 100vh; height: 100dvh; border-radius: 0; border: 0; }
:host([layout=phone]) .pkf, :host([layout=two]) .pkf { padding-bottom: calc(12px + env(safe-area-inset-bottom, 0px)); }
:host([layout=phone]) .pkc, :host([short]) .pkc { max-height: 70px; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; } :host([layout=phone]) .pkc .chip, :host([short]) .pkc .chip { flex: none; }
/* 0.9.7 short screens (under 700 px you can see): no title, one-line top bar; in two columns the actions go back up top */
:host([short]) h1 { display: none; }
:host([short]) header { padding-top: 4px; padding-bottom: 6px; gap: 6px; }
:host([short][layout=two]) header { flex-wrap: nowrap; }
:host([short][layout=two]) nav { order: 0; width: auto; flex: 1 1 auto; min-width: 120px; }
:host([short][layout=two]) .pickrow2 { order: 0; width: auto; flex: 0 1 auto; min-width: 0; }
.pickrow2 > button, .pickrow2 > .more { flex: none; } .pickrow2 > .pkbtn { flex: 0 1 auto; min-width: 130px; }   /* 0.10.0b7: nothing spills out */
:host([short][layout=two]) .acts { position: static; display: flex; padding: 0; border: 0; background: none; gap: 6px; flex: none; }
:host([short][layout=two]) .acts button { white-space: nowrap; padding: 6px 9px; } :host([short][layout=two]) .wtxt, :host([short][layout=two]) #unsaved { display: none; }
:host([short][layout=two]) #root { padding-bottom: 0; } :host([short][layout=two]) #tmenu { top: 40px; bottom: auto; }
:host([short][layout=two]) #msg { bottom: 18px; }
:host([short]) #sizes .chip { padding: 2px 10px; font-size: 12px; }
:host([layout=phone]) .pkg { grid-template-columns: 1fr 1fr; } :host([layout=phone]) .pkg.fonts { grid-template-columns: 1fr; }
:host([touch]) .card { padding: 7px 11px; font-size: 14px; } :host([touch]) .slot { min-height: 44px; }
.card.picked { outline: 2px solid #ffb74d; background: #3a2a12; } .slot.tgt, .pool.tgt { border-color: var(--acc); border-style: dashed; background: rgba(3,169,244,.12); }
.pickbar { position: fixed; z-index: 45; left: calc(var(--hl, 0px) + 10px); right: 10px; bottom: 16px; max-width: 520px; margin: 0 auto;
  background: #3a2a12; color: #ffe2b0; border: 1px solid #7a5a22; border-radius: 10px; padding: 9px 12px; font-size: 14px; box-shadow: 0 6px 18px rgba(0,0,0,.5); }
:host([layout=phone]) .pickbar, :host([layout=two]) .pickbar { bottom: calc(70px + env(safe-area-inset-bottom, 0px)); }
:host([short][layout=two]) .pickbar { bottom: 12px; }
#left.picking { padding-bottom: 80px; }
/* 0.9.5 */
.more { position: relative; } #tmenu { position: absolute; right: 0; top: 40px; z-index: 30; display: flex; flex-direction: column; gap: 4px; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 6px; min-width: 140px; }
#tmenu[hidden] { display: none; } #tmenu .danger, .dangerbtn { color: #ef9a9a; } .dangerbtn { background: #c62828; color: #fff; border-color: #c62828; }
.info { font-size: 13px; line-height: 1.5; border: 1px solid var(--line); border-radius: 10px; padding: 8px 10px; background: #161616; } .info small { color: var(--tx2); }
#left input { width: 100%; box-sizing: border-box; } .tplnote.starter { color: #ffe2b0; background: #3a2a12; }
.mvsw { display: inline-flex; background: #222; border: 1px solid #333; border-radius: 18px; padding: 2px; margin-right: 22px; }
.mvsw button { border: 0; background: none; border-radius: 15px; padding: 4px 14px; font-size: 13px; color: var(--tx2); } .mvsw button.on { background: var(--acc); color: #fff; }
#mstep { display: flex; flex-wrap: wrap; justify-content: center; align-items: center; gap: 8px 10px; background: #1f2a35; color: #cfe8ff; border-radius: 10px; padding: 4px 8px; font-size: 13px; } #mstep[hidden] { display: none; }
#mstep button { padding: 2px 12px; } #mstep button.on { background: #1f3550; border-color: var(--acc, #03a9f4); color: #90caf9; }
.dlg.wide { width: min(640px, 94vw); } .smp { border-top: 1px solid var(--line); padding: 8px 0 4px; } .smp h3 { margin: 4px 0; }
.lookbox { border: 1px solid #5c3b66; border-radius: 10px; padding: 9px 10px; background: #1d1620; font-size: 13px; } .lookbox b { color: #ce93d8; font-weight: 500; }
.lookbox .btns { flex-wrap: wrap; } .wide2 { width: 100%; margin-top: 8px; } button.primary2 { background: #1f3550; border-color: var(--acc); color: #cfe8ff; margin-top: 10px; }
:host([layout=phone]) .mvsw { flex: none; } :host([layout=phone]) #mstep { font-size: 12px; padding: 2px 6px; }
.b.ship { color: #a5d6a7; border: 1px solid #2e5a33; } .shipline { margin: 0 0 6px; }
/* 0.9.2 */
#catpane { flex: 1; display: flex; flex-direction: column; min-height: 0; } #catpane[hidden], #body[hidden] { display: none; }
/* 0.9.10 Devices / Users */
#devpane, #userpane, #schedpane, #mgmtpane { flex: 1; min-height: 0; } #devpane[hidden], #userpane[hidden], #schedpane[hidden], #mgmtpane[hidden] { display: none; }
.dv.mv { grid-template-columns: 300px minmax(0, 1fr); } .mm { padding: 22px 30px; overflow: auto; max-width: 760px; }
.mm.wide { max-width: none; padding: 0; margin: 0; display: flex; flex-direction: column; } .ubar { padding: 12px 22px; border-bottom: 1px solid var(--line); flex-wrap: wrap; row-gap: 8px; }
.ucols { flex: 1; display: flex; min-height: 0; } .ucol { flex: 1; display: flex; flex-direction: column; min-width: 0; min-height: 0; } .ugw { flex: 1; overflow: auto; padding: 16px 24px; background: #0b0b0b; min-width: 0; } .urw { width: 360px; border-left: 1px solid var(--line); padding: 18px 16px; overflow: auto; }
.ugw h3, .urw h3 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); font-weight: 500; margin: 4px 0 10px; }
:host([layout=phone]) .mm.wide .back { margin: 10px 14px 0; width: auto; box-sizing: border-box; } :host([layout=phone]) .ubar { padding: 10px 12px; flex-wrap: wrap; } :host([layout=phone]) .ubar .grow { display: none; }
:host([layout=phone]) .ucols, :host([layout=two]) .ucols { flex-direction: column; } :host([layout=phone]) .urw, :host([layout=two]) .urw { width: auto; border-left: 0; border-top: 1px solid var(--line); }
:host([layout=phone]) .ugw { padding: 10px 12px; } .mm h2 { font-weight: 400; font-size: 24px; margin: 0 0 8px; }
.mm h3 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); font-weight: 500; margin: 20px 0 8px; } .mm .info { margin-top: 6px; } .mm .info .dvi { margin-top: 5px; }
.rooms { max-height: 260px; overflow: auto; margin-bottom: 8px; } .lgn { margin-bottom: 8px; } .mm details { margin: 6px 0; } .mm summary { cursor: pointer; padding: 6px 0; color: var(--tx); } .ugg td { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); padding-top: 18px !important; border-top: 0 !important; }
:host([layout=phone]) .mv:not([data-detail]) .mm { display: none; } :host([layout=phone]) .mv[data-detail] .dvl { display: none; }
:host([layout=phone]) .mv .back { display: block; } :host([layout=phone]) .mm { padding: 12px 14px 30px; } :host([layout=phone]) #mgmtpane, :host([layout=two]) #mgmtpane { overflow: auto; }
/* 0.10.0b7: on a tablet-width screen (an unfolded Fold) Management works like on a phone: the list, then a section full
   width with ‹ Management; Users and Permission groups scroll as one page (rows, then the right column's part) */
:host([layout=two]) .dv.mv { display: block; height: auto; }
:host([layout=two]) .mv:not([data-detail]) .mm { display: none; } :host([layout=two]) .mv[data-detail] .dvl { display: none; }
:host([layout=two]) .mv .dvl { border-right: 0; overflow: visible; max-width: 640px; } :host([layout=two]) .mv .back { display: block; }
:host([layout=two]) .mm.wide .back { margin: 10px 22px 0; width: auto; box-sizing: border-box; } :host([layout=two]) .mm, :host([layout=phone]) .mm { overflow-x: hidden; } :host([layout=two]) .mm:not(.wide) { max-width: none; }
:host([layout=two]) .mm.wide, :host([layout=phone]) .mm.wide { display: block; }
:host([layout=two]) .ucols, :host([layout=phone]) .ucols, :host([layout=two]) .ucol, :host([layout=phone]) .ucol { display: block; }
:host([layout=two]) .ugw, :host([layout=phone]) .ugw, :host([layout=two]) .urw, :host([layout=phone]) .urw { overflow: visible; }
:host([paneview]) .pickrow2, :host([paneview]) .acts, :host([paneview]) #lock { display: none !important; }
:host([paneview]) #root { padding-bottom: 0 !important; }
.dv { display: grid; grid-template-columns: 300px minmax(0, 1fr) 370px; height: 100%; min-height: 0; }
.dvl, .dvr { overflow: auto; padding: 12px 14px; background: var(--card); width: auto !important; min-width: 0; box-sizing: border-box; }
#body[hidden], #catpane[hidden] { display: none !important; } .dvl { border-right: 1px solid var(--line); } .dvr { border-left: 1px solid var(--line); }
.dvl #dq { width: 100%; box-sizing: border-box; margin-bottom: 10px; } .fl2 { display: block; font-size: 12px; color: var(--tx2); margin: 6px 0; }
.fl2 select { width: 100%; margin-top: 4px; }
.dvl h3, .dvr h3 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); font-weight: 500; margin: 14px 0 8px; }
.dvr h2 { font-size: 18px; font-weight: 500; margin: 4px 0 2px; }
.dvi { display: flex; align-items: center; gap: 8px; width: 100%; text-align: left; margin-bottom: 5px; border-radius: 10px; background: #222; }
.dvi small { margin-left: auto; color: var(--tx2); font-size: 12px; white-space: nowrap; } .dvi.on { border-color: var(--acc); background: #1f3550; }
.dvi .dn { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.sd { width: 9px; height: 9px; border-radius: 50%; flex: none; } .sd.showing { background: #66bb6a; } .sd.awake { background: #ffb74d; } .sd.offline { background: #e57373; }
.dreq { border: 1px solid #6b4e1f; background: #2a2113; border-radius: 10px; padding: 9px 10px; margin: 8px 0; font-size: 13px; } .dreq b { color: #ffcc80; }
.dreq input, .dreq select { width: 100%; box-sizing: border-box; margin-top: 6px; }
.dvm { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; background: #0b0b0b; padding: 12px; min-width: 0; overflow: hidden; }
.dvdev { position: relative; overflow: hidden; border-radius: 12px; box-shadow: 0 0 0 8px #000, 0 0 0 10px #2b2b2b; margin: 10px; }
#dframe { border: 0; transform-origin: 0 0; position: absolute; top: 0; left: 0; pointer-events: none; background: #000; }
.dstat { background: #1f2a35; color: #cfe8ff; border-radius: 10px; padding: 7px 12px; font-size: 13px; text-align: center; }
.f2 { display: block; font-size: 12px; color: var(--tx2); margin: 10px 0; } .f2 input, .f2 select { display: block; width: 100%; box-sizing: border-box; margin-top: 4px; font-size: 14px; }
.tg2 { display: flex; align-items: center; justify-content: space-between; margin: 10px 0; font-size: 14px; } .tg2 input { width: 20px; height: 20px; }
.dsteps { background: #1a2230; border: 1px solid #26344a; border-radius: 8px; padding: 8px 10px; font-size: 12px; color: #b0c4de; line-height: 1.7; margin-top: -4px; }
.addr { display: flex; align-items: center; gap: 8px; background: #222; border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; margin-bottom: 5px; font-size: 13px; }
.addr small { color: var(--tx2); } .addr .x { margin-left: auto; padding: 1px 8px; } .addrow { display: flex; gap: 6px; margin: 6px 0 10px; } .addrow input { flex: 1; min-width: 0; }
.shot { width: 100%; border-radius: 8px; margin: 8px 0; background: #000; }
.ut { padding: 22px 30px; overflow: auto; height: 100%; box-sizing: border-box; } .ut h2 { font-weight: 400; margin: 0 0 4px; }
.utw { overflow-x: auto; } .ugw .utw { overflow: visible; }
.ugrid tr:first-child th { position: sticky; top: -16px; z-index: 2; background: #0b0b0b; box-shadow: 0 1px 0 var(--line); }   /* 0.9.15: stays up top */
:host([layout=phone]) .ugw, :host([layout=phone]) #mgmtpane, :host([layout=phone]) .mm.wide, :host([layout=phone]) .dv.mv { overflow: visible; } :host([layout=phone]) .ugrid tr:first-child th { top: 0; } .ut table { border-collapse: collapse; width: 100%; max-width: 1100px; margin-top: 14px; }
.ut th { font-size: 12px; font-weight: 500; color: var(--tx2); padding: 8px; text-align: center; } .ut th:first-child, .ut td:first-child { text-align: left; }
.ut td { padding: 10px 8px; border-top: 1px solid var(--line); text-align: center; white-space: nowrap; } .ut tr.fixed td { opacity: .6; }
.ut input[type=checkbox] { width: 18px; height: 18px; }
:host([layout=phone]) .dv, :host([layout=two]) .dv { display: flex; flex-direction: column; height: auto; }
:host([layout=phone]) #devpane, :host([layout=two]) #devpane, :host([layout=phone]) #userpane, :host([layout=two]) #userpane, :host([layout=phone]) #schedpane, :host([layout=two]) #schedpane { overflow: auto; }
:host([layout=phone]) .dvm { order: -1; } :host([layout=phone]) .dvl, :host([layout=phone]) .dvr, :host([layout=two]) .dvl, :host([layout=two]) .dvr { border: 0; overflow: visible; }
:host([layout=phone]) .ut { padding: 14px; }
/* 0.9.12 the standard picker, ⋯ menus, new screensaver */
.pkbtn { display: inline-flex; align-items: center; gap: 10px; min-width: 200px; max-width: 340px; justify-content: space-between; text-align: left; background: #222; }
.pkbtn span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .pkbtn i { font-style: normal; color: var(--tx2); font-size: 12px; }
.f2 .pkbtn { display: flex; width: 100%; max-width: none; margin-top: 4px; font-size: 14px; box-sizing: border-box; }
.sbar .pkbtn { min-width: 180px; }
.pk.pkl { width: min(520px, 94vw); height: auto; max-height: min(720px, 86vh); max-height: min(720px, 86dvh); }
.pklist { overflow: auto; padding: 6px 10px 10px; min-height: 0; flex: 1; }
.pkr { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 4px; border-radius: 10px; background: #222; position: relative; }
.pkr.on { border-color: var(--acc); background: #1f3550; } .pkr small { color: var(--tx2); font-size: 12px; } .pkr .pkc { position: absolute; right: 12px; top: 50%; transform: translateY(-50%); color: #90caf9; font-style: normal; }
.pkr .pkn { padding-right: 24px; } .pkf .wide { margin: 0; }
#smenu { position: absolute; right: 0; top: 40px; z-index: 30; display: flex; flex-direction: column; gap: 4px; background: var(--card); border: 1px solid var(--line); border-radius: 10px; padding: 6px; min-width: 140px; }
#smenu[hidden], .more[hidden] { display: none; } #smenu .danger { color: #ef9a9a; }
.nsrc { display: flex; flex-direction: column; gap: 10px; margin-top: 8px; color: var(--tx); font-size: 14px; } .nsrc small { color: var(--tx2); margin-left: 4px; }
.nsrc label { display: flex; align-items: baseline; gap: 8px; cursor: pointer; } .nsrc input[type=radio] { width: auto; margin: 0; flex: none; } .using[hidden] { display: none; }
.tip { max-height: 50vh; overflow: auto; }
:host([layout=phone]) .pk.pkl { width: 100vw; height: 100vh; height: 100dvh; max-height: none; border-radius: 0; border: 0; }
:host([layout=phone]) .pkbtn { min-width: 0; flex: 1; max-width: none; } :host([layout=phone]) .sbar .pkbtn { min-width: 0; }
:host([layout=phone]) .shead { display: flex; gap: 6px; }
:host([layout=phone]) #catframe, :host([layout=two]) #catframe { flex: none; height: calc(100vh - 150px); height: calc(100dvh - 150px); }
.shead { display: flex; align-items: center; gap: 8px; } .shead .sbar { flex: 1; }
/* 0.9.11 Users / Schedules */
button.danger { color: #ef9a9a; border-color: #6b2d2d; } .uv #uq { width: 100%; box-sizing: border-box; margin-bottom: 10px; }
.sg { display: flex; align-items: center; justify-content: center; font-size: 11px; overflow: hidden; white-space: nowrap; }
.linkbtn { background: none; border: 0; color: var(--acc); padding: 4px 0; cursor: pointer; } .back, .phoneonly { display: none; }
.urow { align-items: flex-start; } .urow .un { display: flex; flex-direction: column; gap: 3px; min-width: 0; flex: 1; }
.urow .un small { margin: 0; white-space: normal; line-height: 1.35; } .chev { color: #777; align-self: center; }
.ug { padding: 22px 30px; overflow: auto; min-width: 0; } .ugh { display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap; } .ugh h2 { font-weight: 400; margin: 0; font-size: 24px; }
.ugrid { border-collapse: collapse; width: 100%; max-width: 900px; margin-top: 16px; } .ugrid th { font-size: 12px; font-weight: 500; color: var(--tx2); padding: 8px; }
.ugrid th:first-child, .ugrid td:first-child { text-align: left; } .ugrid td { padding: 11px 8px; border-top: 1px solid var(--line); text-align: center; }
.ugrid input { width: 20px; height: 20px; } .ugrid .na { color: #555; } .ugnote { max-width: 900px; margin-top: 14px; }
.dlg.wide3 { width: min(460px, 92vw); } .two2 { display: flex; gap: 10px; } .two2 > * { flex: 1; } .dlg select { width: 100%; }
.sm { display: flex; flex-direction: column; gap: 12px; padding: 16px 24px; overflow: auto; background: #0b0b0b; min-width: 0; }
.sbar { display: flex; align-items: center; gap: 8px; } .sbar .dot { color: #ffb74d; font-size: 13px; } .sbar .ok { color: #81c784; font-size: 13px; }
.sdays { display: flex; gap: 4px; flex-wrap: wrap; justify-content: center; } .sdays button { border-radius: 16px; padding: 5px 12px; font-size: 13px; }
.sdays button.on { background: var(--acc); border-color: var(--acc); color: #fff; } .sm > .small { text-align: center; }
.tl { display: grid; grid-template-columns: 96px minmax(0, 1fr); gap: 10px 12px; align-items: center; background: #151a22; border: 1px solid #26344a; border-radius: 12px; padding: 18px 20px 10px 14px; }
.tll { font-size: 12px; color: var(--tx2); line-height: 1.3; } .lane { position: relative; height: 64px; border-radius: 6px; overflow: hidden; background: #0e1218; }
.lane.tab { display: grid; place-items: center; background: repeating-linear-gradient(45deg, #12161c 0 8px, #0e1218 8px 16px); } .lane.tab span { font-size: 12px; color: var(--tx2); }
.sg { position: absolute; top: 0; bottom: 0; border-right: 2px solid #0b0b0b; cursor: pointer; box-sizing: border-box; } .sg.on { box-shadow: inset 0 0 0 2px var(--acc); }
.hrs { position: relative; height: 18px; } .hrs span { position: absolute; transform: translateX(-50%); font-size: 11px; color: #777; } .hrs span:first-child { transform: none; } .hrs span:last-of-type { transform: translateX(-100%); }
.hrs .now { position: absolute; bottom: 18px; height: 170px; width: 2px; background: #ff5252; pointer-events: none; }
.tl { position: relative; overflow: hidden; }
.ssum { background: #1f2a35; color: #cfe8ff; border-radius: 10px; padding: 9px 12px; font-size: 13px; }
.sprob { border: 1px solid #6b2d2d; background: #2a1515; border-radius: 8px; padding: 7px 10px; font-size: 12px; color: #ffcdd2; }
.stp { display: flex; align-items: center; gap: 10px; width: 100%; text-align: left; padding: 9px 10px; margin-bottom: 5px; background: #222; border-radius: 10px; }
.stp small { margin-left: auto; color: var(--tx2); text-align: right; font-size: 12px; line-height: 1.35; } .stp.on { border-color: var(--acc); background: #1f3550; } .stp.off { opacity: .4; }
.ssh { display: flex; align-items: center; gap: 8px; } .ssh h2 { flex: 1; }
.sdc { display: flex; gap: 4px; } .sdc button { flex: 1; padding: 7px 0; font-size: 13px; } .sdc button.on { background: #1f3550; border-color: var(--acc); color: #cfe8ff; }
.sdq { display: flex; gap: 4px; margin-top: 6px; } .sdq button { font-size: 12px; padding: 4px 8px; }
.lv { float: right; color: var(--tx); } .pm { display: flex; align-items: center; gap: 8px; margin-top: 6px; } .pm input { flex: 1; } .pm button { width: 40px; height: 36px; padding: 0; font-size: 18px; flex: none; }
.sdl { display: flex; align-items: center; gap: 8px; padding: 7px 4px; border-bottom: 1px solid #262626; font-size: 13px; } .sdl small { margin-left: auto; color: var(--tx2); white-space: nowrap; }
.sdl .dn { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; } .sdl .x { padding: 1px 8px; font-size: 12px; }
.sd2 { width: 9px; height: 9px; border-radius: 50%; flex: none; background: #777; } .sd2.g { background: #66bb6a; } .sd2.y { background: #ffb74d; } .sd2.r { background: #e57373; }
#sdevs input[type=search] { width: 100%; box-sizing: border-box; margin-bottom: 6px; }
.sadd { width: min(640px, 94vw); height: min(720px, 90vh); height: min(720px, 90dvh); } .sadds { display: flex; gap: 8px; } .sadds input { flex: 1; } .sadds select { width: auto; }
.sal { flex: 1; overflow: auto; padding: 4px 18px; min-height: 0; } .sal h3 { display: flex; align-items: center; font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--tx2); font-weight: 500; margin: 14px 0 4px; }
.pkd { display: flex; align-items: center; gap: 10px; padding: 9px 4px; border-bottom: 1px solid #262626; font-size: 14px; cursor: pointer; } .pkd small { margin-left: auto; color: var(--tx2); font-size: 12px; } .pkd input { width: 20px; height: 20px; }
:host([layout=phone]) .phoneonly { display: block; } :host([layout=phone]) .deskonly { display: none; } :host([layout=phone]) .ssh .phoneonly { display: inline-block; }
:host([layout=phone]) .srow { display: flex; gap: 6px; } :host([layout=phone]) .srow select { flex: 1; min-width: 0; }
:host([layout=phone]) .uv:not([data-detail]) .ug, :host([layout=phone]) .uv:not([data-detail]) #ur { display: none; } :host([layout=phone]) .uv[data-detail] .dvl { display: none; }
:host([layout=phone]) .uv .back { display: block; } :host([layout=phone]) .ug { padding: 12px 14px; } :host([layout=phone]) .ugh h2 { font-size: 20px; }
:host([layout=phone]) .ugh .grow { display: none; } :host([layout=phone]) .ugh button { width: 100%; } :host([layout=phone]) .ugrid th, :host([layout=phone]) .ugrid td { padding: 9px 3px; }
:host([layout=phone]) .sm { order: -1; padding: 10px 12px; } :host([layout=phone]) .tl { grid-template-columns: 1fr; gap: 4px; padding: 10px 12px 8px; } :host([layout=phone]) .lane { height: 34px; }
:host([layout=phone]) .tll br, :host([layout=phone]) .tll small { display: none; } :host([layout=phone]) .tl > div:empty { display: none; }
:host([layout=phone]) .sbar { position: fixed; left: var(--hl, 0); right: 0; bottom: 0; z-index: 40; padding: 10px 12px calc(10px + env(safe-area-inset-bottom, 0px)); background: var(--app-header-background-color, var(--card)); border-top: 1px solid var(--line); }
:host([layout=phone]) #schedpane { padding-bottom: 70px; } :host([layout=phone]) .sdays { flex-wrap: nowrap; overflow-x: auto; justify-content: flex-start; scrollbar-width: none; } :host([layout=phone]) .sdays button { flex: none; }
:host([layout=phone]) #sstep { position: fixed; left: var(--hl, 0); right: 0; bottom: 0; z-index: 45; max-height: 78vh; max-height: 78dvh; overflow: auto; background: var(--card); border-radius: 16px 16px 0 0;
  box-shadow: 0 -8px 24px rgba(0,0,0,.6); padding: 8px 14px calc(14px + env(safe-area-inset-bottom, 0px)); transform: translateY(105%); transition: transform .2s; }
:host([layout=phone][ssheet]) #sstep { transform: none; }
:host([layout=phone]) .sadd { width: 100vw; height: 100vh; height: 100dvh; border-radius: 0; border: 0; }
:host([layout=two]) .sv .sm { order: -1; } :host([layout=two]) .uv .ug { padding: 14px; }
.using { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin: 10px 14px 0; padding: 8px 12px; background: #0b2a3a; border: 1px solid #1e5a85; border-radius: 10px; }
.using .small { max-width: 900px; } #catframe { flex: 1; border: 0; width: 100%; min-height: 0; }
nav b[data-view] { cursor: pointer; }
.pickrow { display: flex; gap: 6px; } .pickrow input { flex: 1; min-width: 0; background: #181818; color: var(--tx); } .pickrow button { flex: none; background: var(--acc); border-color: var(--acc); color: #fff; padding: 6px 10px; }
.pickrow button:disabled { background: #333; border-color: #333; }
.wide { width: 100%; margin: 10px 0 4px; } .btns { display: flex; gap: 6px; margin-top: 8px; } .mini2 { font-size: 12px; padding: 5px 9px; }
.dlg button.big { display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 10px; } .dlg button.big small { font-size: 12px; opacity: .8; }
.pk { position: relative; width: min(980px, 94vw); height: min(820px, 92vh); height: min(820px, 92dvh); background: var(--card); border-radius: 14px; display: flex; flex-direction: column; overflow: hidden; border: 1px solid var(--line); }
.pkh { display: flex; align-items: baseline; gap: 12px; padding: 16px 18px 8px; } .pkh h2 { font-size: 19px; font-weight: 400; margin: 0; flex: 1; }
.pks { padding: 0 18px; } .pks input { width: 100%; box-sizing: border-box; padding: 10px 12px; font-size: 15px; }
.pkc { display: flex; flex-wrap: wrap; gap: 5px; padding: 10px 18px 4px; max-height: 76px; overflow: auto; } .pkc .chip { padding: 3px 10px; font-size: 12px; }
.pkg { flex: 1; overflow: auto; padding: 10px 18px; display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 10px; align-content: start; grid-auto-rows: max-content; min-height: 0; }
.pkg.tpls { grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); }
.pkg.fonts { grid-template-columns: 1fr 1fr; } .pkg.fonts .tile { min-height: 0; }
.fs { height: 76px; display: flex; align-items: center; justify-content: center; padding: 6px 14px; font-size: 30px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; background: #1f3350; color: #fff; }
button.b.tpl { background: transparent; border: 1px solid #5c3b66; color: #ce93d8; } button.b.tpl:hover { background: #3a2442; }
.tile { position: relative; display: flex; flex-direction: column; min-height: 118px; border: 1px solid var(--line); border-radius: 10px; overflow: hidden; background: #161616; cursor: pointer; outline: none; }
.tile:focus-visible { outline: 2px solid var(--acc); } .tile.cur { border: 2px solid var(--acc); } .tile.sel { border: 2px solid #ffb74d; background: #2a2410; }
.tile .art { height: 84px; flex: none; display: flex; align-items: center; justify-content: center; padding: 8px 12px; box-sizing: border-box; }
.tile .art img { max-width: 100%; max-height: 100%; } .mask { width: 100%; height: 100%; -webkit-mask: center / contain no-repeat; mask: center / contain no-repeat; }
.tile .none { height: 84px; display: grid; place-items: center; color: var(--tx2); font-size: 13px; }
.tile .nm { font-size: 12px; padding: 6px 8px; border-top: 1px solid var(--line); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; display: flex; flex-direction: column; }
.tile .nm small { color: var(--tx2); font-size: 11px; }
.inuse { position: absolute; top: 6px; left: 6px; background: var(--acc); color: #fff; font-size: 10px; padding: 1px 6px; border-radius: 4px; }
.zoom { position: absolute; top: 5px; right: 5px; padding: 2px 6px; font-size: 13px; background: rgba(0,0,0,.6); border-color: #555; }
.tp { height: 150px; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 4px; padding: 8px; box-sizing: border-box; }
.tp .h { width: 78%; height: 30px; display: flex; justify-content: center; } .tp .h img, .tp .ft img { max-height: 100%; max-width: 100%; }
.tp .ttl { font-size: 17px; font-weight: 600; } .tp .ct { font-size: 10px; opacity: .85; } .tp .ft { width: 50%; height: 12px; display: flex; justify-content: center; }
.tp.big { height: 100%; width: 100%; gap: 18px; } .tp.big .h { height: 110px; } .tp.big .ttl { font-size: 64px; } .tp.big .ct { font-size: 26px; } .tp.big .ft { height: 46px; }
.pkf { display: flex; align-items: center; gap: 10px; padding: 12px 18px; border-top: 1px solid var(--line); }
.pk:has(.sst) { width: min(1400px, 96vw); } .pkg.sst { grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; }
.st { position: relative; aspect-ratio: 16 / 10; container-type: inline-size; overflow: hidden; background: #000; flex: none; }
.stl { position: absolute; inset: 0; display: grid; place-items: center; color: #666; font-size: 12px; background: #151515; }
.stile, .stb {   /* 0.9.17: was .stp, which is also the Schedules step button */  position: absolute; inset: 0; overflow: hidden; color: #fff; font-family: Roboto, "Segoe UI", system-ui, sans-serif; }
.sbg { position: absolute; inset: -6%; background-size: cover; background-position: center; filter: blur(10px) brightness(.45) saturate(1.2); }
.sz { position: absolute; top: 1.9cqw; bottom: 1.9cqw; } .sz img { position: absolute; opacity: 0; filter: drop-shadow(0 .5cqw 1.5cqw rgba(0,0,0,.55)); }
.snp { position: absolute; inset: 0; display: grid; place-items: center; color: #777; font-size: 3cqw; }
.sclk .tm { font-size: calc(5.6cqw * var(--k)); font-weight: 300; line-height: 1; } .sclk .tm small { font-size: .36em; } .sclk .dt { font-size: calc(1.8cqw * var(--k)); color: #d6dde8; margin-top: .4cqw; }
.sclk.over { position: absolute; top: 0; left: 1.5cqw; text-shadow: 0 1px 4px rgba(0,0,0,.8); z-index: 2; } .stb .sclk.over { top: 1.9cqw; left: 2.4cqw; text-align: left; }
.ss { position: absolute; top: 1.9cqw; bottom: 1.9cqw; display: flex; flex-direction: column; gap: 1cqw; }
.sc { background: rgba(14, 18, 28, .62); border: 1px solid rgba(255,255,255,.08); border-radius: 1.4cqw; padding: 1.3cqw 1.6cqw; }
.sc.light { background: rgba(255,255,255,.82); color: #1d2430; } .sc.light .ch { color: #3d5a80; } .sc.light .sclk .dt { color: #44536a; }
.sc .ch { font-size: 1.3cqw; letter-spacing: .12em; text-transform: uppercase; color: #9fc3e8; margin-bottom: .4cqw; }
.sc .cl { font-size: 1.6cqw; line-height: 1.45; } .sc .cm { font-size: 2.1cqw; font-weight: 500; } .sc .wx { font-size: 3.2cqw; font-weight: 300; }
.scn { position: absolute; bottom: 1.9cqw; background: rgba(14, 18, 28, .62); border-radius: 1.2cqw; padding: .8cqw 1.4cqw; font-size: 1.6cqw; } .scn.l { left: 2.2cqw; } .scn.r { right: 2.2cqw; }
.stb { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1.2cqw; padding: 4cqw; box-sizing: border-box; }
.stb .h { width: 60%; height: 14cqw; display: flex; justify-content: center; } .stb .h img, .stb .ft img { max-height: 100%; max-width: 100%; } .stb .h .mask, .stb .ft .mask { width: 100%; }
.stb .ttl { font-size: 7cqw; font-weight: 700; line-height: 1.1; } .stb .ct { font-size: 3cqw; opacity: .9; } .stb .ft { width: 40%; height: 5cqw; display: flex; justify-content: center; }
.sst .tile .nm span { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; font-size: 13px; }
:host([layout=phone]) .pkg.sst { grid-template-columns: 1fr 1fr; gap: 8px; padding: 8px; }
.zv { position: absolute; inset: 0; background: var(--card); display: flex; flex-direction: column; z-index: 2; }
.zbar { display: flex; align-items: center; gap: 8px; padding: 12px 16px; flex-wrap: wrap; } .zbar b { font-weight: 500; }
.seg2 { display: flex; gap: 3px; } .seg2 button { padding: 4px 9px; font-size: 12px; }
.zst { flex: 1; margin: 0 16px 16px; border-radius: 12px; display: flex; align-items: center; justify-content: center; overflow: auto; border: 1px solid var(--line); }
`;
customElements.define("screensaver-studio", ScreensaverStudio);
