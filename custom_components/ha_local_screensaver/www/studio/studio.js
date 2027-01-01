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
  ws(m) { return this._hass.callWS(Object.assign({ type: "ha_local_screensaver/studio" }, this.token ? { token: this.token } : {}, m)); }

  async start() {
    this.shell();
    try {
      const me = await this.ws({ cmd: "me" });      // 0.9.10: only the tabs this login was given
      this.boxes = new Set(me.boxes); this.admin = me.admin;
      if (!this.boxes.size) { this.$("#root").innerHTML = `<div class="empty">Nothing here for your login yet.</div>`; return; }
      if (!this.boxes.has("screensavers") && !this.boxes.has("catalog")) {
        if (this.boxes.has("templates")) { await this.setView("templates"); return; }
        this.renderBare(); await this.setView(this.boxes.has("devices") ? "devices" : "users"); return;
      }
      const r = await this.ws({ cmd: "start" });
      this.list = r.screensavers; this.version = r.version;
      const want = sessionStorage.getItem("hals_studio_key");
      await this.load(this.list.find(s => s.key === want) ? want : this.list[0].key);
      if (!this.boxes.has("screensavers")) await this.setView("catalog");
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
    if (!this.size) this.size = st.sizes.length ? { id: "dev0", ...this.devSize(st.sizes[0]) } : { ...PRESETS[0] };
    this.render(fresh || keyChanged);
    this.refreshFrame();
  }
  async refreshList() {                                // 0.9.4: screensavers added or renamed since the Studio opened
    try {
      const r = await this.ws({ cmd: "start" }); this.list = r.screensavers;
      const sel = this.$("#pick"); if (!sel || this.shadowRoot.activeElement === sel) return;   // not while it's open
      const html = this.list.map(s => `<option value="${esc(s.key)}">${esc(s.name)}${s.editing ? " (🔒 " + esc(s.editing) + ")" : ""}</option>`).join("");
      if (sel.innerHTML !== html) { sel.innerHTML = html; sel.value = this.st.key; }
    } catch (e) { /* keep the old list */ }
  }
  devSize(d) { return { label: `${d.name}`, w: d.width, h: d.height, dpr: d.dpr || 1 }; }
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
      : `/ha_local_screensaver/?editor=${encodeURIComponent(this.st.token)}&studio=1${this.mview ? "&msgview=1" : ""}`;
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
    const used = 24 + (sz ? sz.offsetHeight + 24 : 0) + (hint && hint.offsetParent ? hint.offsetHeight + 12 : 0) + 26;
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
    ov.onpointerdown = e => { if (e.pointerType === "mouse") ov.setPointerCapture(e.pointerId); const p = pt(e), t = this.itemAt(p.x, p.y); down = { ...p, cx: e.clientX, cy: e.clientY, item: t.item, el: t.el, part: t.part }; };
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
    this.shadowRoot.innerHTML = `<style>${CSS}</style><div id="root"><div class="empty">Opening the Studio…</div></div>`;
  }
  render(full) {
    const st = this.st, root = this.$("#root");
    if (full || !this.$("#stage")) {
      root.innerHTML = `
      <header>
        <ha-menu-button></ha-menu-button>
        <h1>Screensaver Studio <span class="beta">beta</span></h1>
        ${this.navHtml()}
        <span class="grow"></span>
        ${st.kind === "template" ? `<span class="pickrow2"><select id="tpick" aria-label="Template">${st.templates.map(t => `<option value="${esc(t.id)}">${esc(t.name)}${t.starter ? " 🔒" : ""}</option>`).join("")}${st.is_new ? `<option value="" selected>New template (not saved)</option>` : ""}</select>
        <button id="tbrowse" title="Browse templates">▦<span class="wtxt"> Browse</span></button><button id="tnew" title="New template">+<span class="wtxt"> New</span></button></span>
        <span class="acts"><span id="unsaved"></span>
        <button id="show">Show<span class="wtxt"> on a screen</span></button><button id="discard">Discard</button><button id="saveas">Save as<span class="wtxt"> new</span>…</button><button id="save" class="primary">Save</button>
        <span class="more"><button id="tmore" aria-label="More">⋯</button><span id="tmenu" hidden><button id="treset">Reset to original</button><button id="trename">Rename…</button><button id="tdelete" class="danger">Delete…</button></span></span></span>`
        : `<span class="pickrow2"><select id="pick" aria-label="Screensaver">${this.list.map(s => `<option value="${esc(s.key)}">${esc(s.name)}${s.editing ? " (🔒 " + esc(s.editing) + ")" : ""}</option>`).join("")}</select></span>
        <span class="acts"><span id="unsaved"></span>
        <button id="show">Show<span class="wtxt"> on a screen</span></button><button id="discard">Discard</button><button id="save" class="primary">Save</button></span>`}
      </header>
      <div id="lock"></div>
      <div id="body">
        <aside id="left"></aside>
        <main id="stage">
          <div id="sizes"></div>
          <div id="device"><iframe id="frame" title="Screensaver"></iframe><div id="overlay"></div></div>
          <div id="mstep" hidden><button id="mprev" aria-label="Previous message">‹</button><span id="mpos"></span><button id="mnext" aria-label="Next message">›</button></div>
          <div class="hint">${st.kind === "template" ? "Click the header, title, content, footer or background · nothing changes on the screens until Save" : "Click anything on the screen to change it · drag a card onto another and the cards there move down · nothing changes on the screens until Save"}</div>
        </main>
        <aside id="right"></aside>
      </div>
      <div id="catpane" hidden></div><div id="devpane" hidden></div><div id="userpane" hidden></div>
      <div id="msg" hidden></div><div id="modal"></div>`;
      this.$("#frame").onload = () => { this.fit(); setTimeout(() => this.drawPick(), 900); };
      if (st.kind === "template") this.wireTemplateBar();
      else {
        this.$("#pick").onchange = e => this.load(e.target.value).catch(err => this.say(err.message));
        this.$("#save").onclick = async () => { const r = await this.call({ cmd: "save" }); if (r && r.saved) this.say(r.saved.length ? `Saved: ${r.saved.join(", ")}.` : "Nothing to save."); };
        this.$("#show").onclick = async () => { const on = !this.st.showing; const r = await this.call({ cmd: "show", on }); if (r && on) this.say(`${this.st.name}'s screens show your changes for 2 minutes.`); };
      }
      this.$("#discard").onclick = () => this.call({ cmd: "discard" });
      const step = d => { try { this.$("#frame").contentWindow.postMessage({ hals: "msgstep", d }, location.origin); } catch (e) { /* loading */ } };
      if (this.$("#mprev")) { this.$("#mprev").onclick = () => step(-1); this.$("#mnext").onclick = () => step(1); }
      const mb = this.$("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
      this.wireOverlay();
      this.$$("nav [data-view]").forEach(b => b.onclick = () => this.setView(b.dataset.view));   // see setView
    }
    if (this.$("#pick")) this.$("#pick").value = st.key;
    if (this.$("#tpick")) this.$("#tpick").value = st.id || "";
    this.$("#unsaved").innerHTML = st.is_new ? `<span class="dot">● Not saved yet</span>` : st.unsaved ? `<span class="dot">● ${st.unsaved} unsaved change${st.unsaved === 1 ? "" : "s"}</span>` : `<span class="ok">All saved</span>`;
    for (const id of ["save", "discard", "show"]) this.$("#" + id).disabled = !st.can_edit || (id !== "show" && !st.unsaved);
    if (st.kind === "template") {
      this.$("#save").disabled = !st.can_edit || st.starter || !st.unsaved;
      this.$("#save").title = st.starter ? "Default message templates are protected (Configure › Message templates): Save as new…" : "";
      this.$("#show").disabled = !st.can_edit || !st.used_by.length;
      this.$("#show").title = st.used_by.length ? `Show your draft on ${st.used_by.join(", ")} for 2 minutes` : "No screensaver uses this template yet";
      this.$("#saveas").disabled = !st.can_edit;
      const shipped = !!(st.shipped && st.shipped.starter);           // 0.9.8: ships with the integration
      this.$(".more").hidden = st.starter || st.is_new || (shipped && !st.can_reset);
      this.$("#treset").hidden = !st.can_reset; this.$("#trename").hidden = shipped; this.$("#tdelete").hidden = shipped;
    }
    this.$("#show").classList.toggle("on", !!st.showing); this.$("#show").innerHTML = st.showing ? `Showing<span class="wtxt"> on its screens</span>` : `Show<span class="wtxt"> on a screen</span>`;
    this.$("#lock").innerHTML = st.locked_by ? `<div class="lockbar">🔒 <b>${esc(st.locked_by)}</b> is editing ${esc(st.name)}. You can look, but not change it.
        <button id="take">Take over</button></div>` : st.note ? `<div class="lockbar note">${esc(st.note)}</div>`
      : st.starter ? `<div class="lockbar">🔒 <b>${esc(st.name)}</b> ships with the integration and is protected: try changes, then <button id="saveas2">Save as new…</button> to keep them as your own.</div>` : "";
    const take = this.$("#take"); if (take) take.onclick = () => this.call({ cmd: "take_over" });
    const sa2 = this.$("#saveas2"); if (sa2) sa2.onclick = () => this.tSaveAs();
    this.renderSizes(); if (st.kind === "template") this.renderTplLeft(); else if (this.mview) this.renderMsgLeft(); else this.renderLeft(); this.renderSide(); this.fit();
    const ms = this.$("#mstep"); if (ms) ms.hidden = !(this.mview && st.kind !== "template");
    const hint = this.$("#stage > .hint"); if (hint && st.kind !== "template") hint.textContent = this.mview
      ? "Click the header, title, content, footer or background · ‹ › steps through the messages · nothing changes on the screens until Save"
      : "Click anything on the screen to change it · drag a card onto another and the cards there move down · nothing changes on the screens until Save";
    this.showPane();
  }
  /* ---------------- 0.9.5 Templates tab ---------------- */
  showPane() {
    const v = this.view, body = this.$("#body");
    if (body) body.hidden = !(v === "edit" || v === "templates");
    for (const [id, on] of [["catpane", v === "catalog"], ["devpane", v === "devices"], ["userpane", v === "users"]]) {
      const p = this.$("#" + id); if (p) p.hidden = !on;
    }
    this.toggleAttribute("paneview", v === "devices" || v === "users");      // no screensaver picker or Save there
    this.$$("nav [data-view]").forEach(b => b.classList.toggle("on", b.dataset.view === v));
    clearInterval(this.dpoll); this.dpoll = null;
    if (v === "catalog") this.renderCatalog();
    else if (v === "devices") this.openDevices();
    else if (v === "users") this.openUsers();
    else this.fit();
  }
  navHtml() {
    const B = this.boxes || new Set(), t = [];
    if (B.has("screensavers")) t.push(`<b data-view="edit">Screensavers</b>`);
    if (B.has("templates")) t.push(`<b data-view="templates">Templates</b>`);
    if (B.has("devices")) t.push(`<b data-view="devices">Devices</b>`);
    if (B.has("schedules")) t.push(`<span title="Coming in a later build">Schedules</span>`);
    if (B.has("catalog")) t.push(`<b data-view="catalog">Catalog</b>`);
    if (B.has("users")) t.push(`<b data-view="users">Users</b>`);
    return `<nav>${t.join("")}</nav>`;
  }
  /* 0.9.10: a login with only Devices / Users: no screensaver session, just those tabs */
  renderBare() {
    this.$("#root").innerHTML = `<header><ha-menu-button></ha-menu-button><h1>Screensaver Studio <span class="beta">beta</span></h1>${this.navHtml()}<span class="grow"></span></header>
      <div id="devpane" hidden></div><div id="userpane" hidden></div><div id="msg" hidden></div><div id="modal"></div>`;
    const mb = this.$("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
    this.$$("nav [data-view]").forEach(b => b.onclick = () => this.setView(b.dataset.view));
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
    this.$("#tpick").onchange = e => { if (e.target.value) this.openTemplate(e.target.value).catch(err => this.say(err.message)); };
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
    const r = await this.call({ cmd: "save", name, on: true });
    if (r && r.saved) this.say(`Saved as ${r.saved}. Pick it for a screensaver in Message › How it looks.`);
  }
  tNew() {
    const st = this.st, box = this.$("#modal");
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>New template</h2>
      <p>Start from:</p><button class="primary big" id="n_copy">A copy of ${esc(st.name)}<small>Its colors, fonts and pictures</small></button>
      <button class="big" id="n_blank">The Default look<small>The Default screensaver's message look</small></button><button id="n_no">Cancel</button></div></div>`;
    const done = async how => { box.innerHTML = ""; if (how) await this.openTemplate(null, how === "copy" ? st.id || undefined : undefined).catch(e => this.say(e.message)); };
    this.$("#n_copy").onclick = () => done("copy"); this.$("#n_blank").onclick = () => done("blank"); this.$("#n_no").onclick = () => done(null);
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
    if (v === "devices" || v === "users" || (v === "catalog" && !(this.st && this.st.kind === "template"))) { this.view = v; this.showPane(); return; }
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
    if (rq) rq.innerHTML = D.setup ? ((D.requests || []).map(r => `<div class="dreq">New tablet wants to pair · <b>code ${esc(r.code)}</b><div class="small">${esc(r.ip)} · ${esc(r.ago)}</div>
        <input data-rn="${esc(r.id)}" placeholder="Tablet name" aria-label="Tablet name"><select data-rs="${esc(r.id)}" aria-label="Screensaver">${D.screensavers.map(s => `<option value="${esc(s.key)}">${esc(s.name)}</option>`).join("")}</select>
        <div class="btns"><button class="primary" data-ra="${esc(r.id)}">Approve</button><button data-rd="${esc(r.id)}">Deny</button></div></div>`).join("") ||
        (D.pairing ? `<p class="small">To pair a tablet, open the screensaver page on it: its code shows up here to approve.</p>` : "")) : "";
    if (rq) {
      rq.querySelectorAll("[data-ra]").forEach(b => b.onclick = () => { const id = b.dataset.ra;
        this.dcall({ cmd: "d_act", value: "approve", key: id, name: rq.querySelector(`[data-rn="${id}"]`).value, field: rq.querySelector(`[data-rs="${id}"]`).value }); });
      rq.querySelectorAll("[data-rd]").forEach(b => b.onclick = () => this.dcall({ cmd: "d_act", value: "deny", key: b.dataset.rd }));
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
        <label class="f2">Schedule<select id="a_sch">${D.schedules.map(s => `<option value="${esc(s.id)}" ${s.id === A.new_schedule ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></label>`;
      const on = (id, f) => { const e = r.querySelector("#" + id); e.onchange = () => this.dsetv(f, e.type === "checkbox" ? e.checked : e.value, "all"); };
      on("a_restart", "restart"); on("a_non", "non_fully"); on("a_ck", "new_checkin"); on("a_min", "new_minutes"); on("a_rf", "new_refresh"); on("a_hr", "new_hours"); on("a_sch", "new_schedule");
      return;
    }
    const d = this.curDev(); if (!d) { r.innerHTML = ""; return; }
    const S = D.setup, C = d.controls;
    const sched = d.schedule ? `<label class="f2">Schedule<select id="d_sch">${D.schedules.map(s => `<option value="${esc(s.id)}" ${s.id === d.schedule.id ? "selected" : ""}>${esc(s.name)}</option>`).join("")}<option value="None" ${d.schedule.id === "None" ? "selected" : ""}>None</option></select></label>
      ${d.schedule.steps.length ? `<div class="dsteps">${d.schedule.steps.map(x => `<div>${esc(x)}</div>`).join("")}</div>` : ""}` : "";
    r.innerHTML = `<h2>${esc(d.name)}</h2><div class="small">${d.paired ? `Paired ${esc(d.paired)}` : ""}${d.area ? ` · Area: ${esc(d.area)}` : ""}</div>
      <h3>Device</h3>
      ${S ? `<label class="f2">Name<input id="d_name" value="${esc(d.name)}"></label>` : ""}
      <label class="f2">Assigned screensaver<select id="d_scr">${D.screensavers.map(s => `<option value="${esc(s.key)}" ${s.key === d.screensaver ? "selected" : ""}>${esc(s.name)}</option>`).join("")}</select></label>
      ${S ? tg("d_uf", "Uses Fully Kiosk", d.uses_fully) : ""}
      ${sched}
      ${S ? `${tg("d_ck", "Check-in alerts", d.checkin.on)}<label class="f2">Alert after (minutes)<input type="number" id="d_min" min="5" step="5" value="${d.checkin.minutes}"></label>
        ${tg("d_rf", "Page refresh", d.refresh.on)}<label class="f2">Refresh every (hours of screensaver)<input type="number" id="d_hr" min="1" value="${d.refresh.hours}"></label>
        <label class="f2">Screen size <small>${d.size.w ? `reported ${d.size.w}×${d.size.h} @ ${d.size.dpr}×` : ""}</small><input id="d_size" placeholder="As reported (or type 1920x1200)" value="${d.size.override ? d.size.override.join("x") : ""}"></label>`
        : `<p class="small">Last check-in ${esc(d.last_seen)}</p>`}
      <div class="btns"><button id="d_refresh">⟳ Refresh now</button><button id="d_ident">◎ Identify</button>${S ? `<button id="d_unpair" class="danger">Unpair…</button>` : ""}</div>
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
    bind("d_name", "name"); bind("d_scr", "screensaver"); bind("d_uf", "uses_fully"); bind("d_sch", "schedule"); bind("d_ck", "checkin");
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
  /* ---------------- 0.9.10 Users tab ---------------- */
  async openUsers() {
    try { this.users = await this.dws({ cmd: "u_list" }); } catch (e) { this.say(e.message || String(e)); return; }
    this.renderUsers();
  }
  renderUsers() {
    const p = this.$("#userpane"), U = this.users; if (!p || !U) return;
    const mine = new Set(U.mine);
    p.innerHTML = `<div class="ut"><h2>Studio access</h2>
      <p class="small">Who gets which tabs. A user with no boxes gets no Studio. <b>Devices</b>: see tablets, change their screensaver and schedule, Identify, Refresh now. <b>Device setup</b>: pairing, renaming, check-ins, refresh, Fully Kiosk controls and addresses.</p>
      <div class="utw"><table><tr><th>User</th>${U.boxes.map(b => `<th>${esc(b.label)}</th>`).join("")}</tr>
      ${U.users.map(u => `<tr class="${u.admin || u.self ? "fixed" : ""}"><td>${esc(u.name)}${u.admin ? ` <span class="b ship">admin</span>` : u.login ? ` <span class="b ship">login</span>` : ""}${u.self ? ` <span class="small">· you</span>` : ""}</td>
        ${U.boxes.map(b => `<td><input type="checkbox" aria-label="${esc(u.name)}: ${esc(b.label)}" data-u="${esc(u.id)}" data-b="${b.id}" ${u.boxes.includes(b.id) ? "checked" : ""} ${u.admin || u.self || !mine.has(b.id) ? "disabled" : ""}></td>`).join("")}</tr>`).join("")}
      </table></div></div>`;
    p.querySelectorAll("[data-u]").forEach(c => c.onchange = async () => {
      try { this.users = await this.dws({ cmd: "u_set", key: c.dataset.u, field: c.dataset.b, on: c.checked }); }
      catch (e) { this.say(e.message || String(e)); }
      this.renderUsers();
    });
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
    this.$("#using").innerHTML = `<span>Using for:</span> <b>${esc(st.name)}</b> <span class="b own">screensaver</span>
      <span class="small">Use buttons put the picture in ${esc(st.name)}'s draft; nothing reaches the screens until Save.${tplNote}</span>
      <span class="grow"></span><label class="small" for="catfor">Change</label><select id="catfor">${this.list.map(x => `<option value="${esc(x.key)}" ${x.key === st.key ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>`;
    this.$("#catfor").onchange = e => this.load(e.target.value).catch(err => this.say(err.message));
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
  renderSizes() {
    const st = this.st, box = this.$("#sizes");
    const devs = st.sizes.map((d, i) => ({ id: "dev" + i, ...this.devSize(d), dev: d }));
    const all = [...devs, ...PRESETS];
    const chip = s => `<button class="chip ${this.size && this.size.id === s.id ? "on" : ""}" data-size="${s.id}" title="${s.w} × ${s.h} px">${esc(s.label)}${s.dev ? ` <small>${s.w}×${s.h}</small>` : ""}</button>`;
    const sw = st.kind === "template" ? "" : `<span class="mvsw" role="group" aria-label="View"><button data-mv="0" class="${this.mview ? "" : "on"}" aria-pressed="${!this.mview}">Screen</button><button data-mv="1" class="${this.mview ? "on" : ""}" aria-pressed="${!!this.mview}">Message</button></span>`;
    box.innerHTML = sw + (devs.length ? `<span class="lbl">Its devices</span>${devs.map(chip).join("")}<span class="sep"></span>` : "") +
      PRESETS.map(chip).join("") +
      `<button class="chip ${this.size && this.size.id === "custom" ? "on" : ""}" data-size="custom">Custom</button>` +
      (this.size && this.size.id === "custom" ? `<span class="custom"><input id="cw" type="number" min="200" max="8000" value="${this.custom.w}" aria-label="Width"> × <input id="ch" type="number" min="200" max="8000" value="${this.custom.h}" aria-label="Height"> px
        <label>scale <select id="cd">${[1, 1.5, 2, 2.625, 3].map(v => `<option ${v === this.custom.dpr ? "selected" : ""}>${v}</option>`).join("")}</select></label></span>` : "");
    box.querySelectorAll("[data-mv]").forEach(b => b.onclick = () => this.setMview(b.dataset.mv === "1"));
    box.querySelectorAll("[data-size]").forEach(b => b.onclick = () => {
      const id = b.dataset.size;
      this.size = id === "custom" ? { id, label: "Custom", ...this.custom } : { id, ...all.find(s => s.id === id) };
      this.renderSizes(); this.fit();
    });
    const upd = () => { this.custom = { w: +this.$("#cw").value || 1920, h: +this.$("#ch").value || 1080, dpr: +this.$("#cd").value || 1 }; this.size = { id: "custom", label: "Custom", ...this.custom }; this.fit(); };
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
    this.mpos = { i: d.i, n: d.n };
    const p = this.$("#mpos"); if (p) p.textContent = d.n > 1 ? `Message ${d.i + 1} of ${d.n}` : d.n === 1 ? "1 message" : "";
    for (const id of ["mprev", "mnext"]) { const b = this.$("#" + id); if (b) b.disabled = !(d.n > 1); }
    clearTimeout(this.ft); this.ft = setTimeout(() => this.drawPick(), 300);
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
      ${sec.parts.map((p, i) => this.part(p, i, numbered, sec, want)).join("")}`;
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
    const extra = p.id === "board" && p.shown ? `<p class="hint">How the board looks (template, fonts, colors, header and footer) is set in <a data-goto="message" data-part="look">Message › How it looks →</a></p>` : "";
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
    const body = p.shown ? `${tplNote}${rows}${extra}${save}` : `<p class="dim">${esc(p.why || "")}</p>`;
    if (!p.title) return `<div class="part0">${body}</div>`;
    return `<details data-p="${p.id}" class="${p.shown ? "" : "unused"}" ${this.openParts.has(p.id) && p.shown ? "open" : ""}><summary>${head}</summary>${body}</details>`;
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
      input = `<div class="num"><input type="range" id="${id}" min="${f.min}" max="${f.max}" step="${f.step}" value="${f.value ?? f.min}" ${dis}><output>${f.value ?? ""}${f.unit ? " " + esc(f.unit) : ""}</output></div>`;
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
      else if (t === "number") { const out = row.querySelector("output"); el.oninput = () => { out.textContent = el.value; }; el.onchange = () => send(row, f, +el.value); }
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
.chip { border-radius: 16px; padding: 4px 12px; font-size: 13px; } .chip small { color: var(--tx2); } .chip.on small { color: #e3f2fd; }
.lbl { font-size: 12px; color: var(--tx2); } .sep { width: 10px; } .custom input { width: 80px; padding: 4px 6px; } .custom select { padding: 3px; }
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
details { border-top: 1px solid var(--line); padding: 6px 0; } summary { cursor: pointer; font-weight: 500; padding: 6px 0; }
.f { margin: 10px 0; } .f.inline { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.fl { display: flex; align-items: center; gap: 6px; margin-bottom: 4px; font-size: 13px; color: var(--tx2); } .f.inline .fl { margin: 0; }
.f select, .f input:not([type=checkbox]):not([type=range]):not([type=color]) { width: 100%; box-sizing: border-box; }
.b { font-size: 10px; border-radius: 4px; padding: 1px 5px; } .b.own { color: #ffb74d; border: 1px solid #6b4e1f; } .b.fol { color: #81c784; border: 1px solid #2e5a33; }
.b.chg { background: #ffb74d; color: #222; } .b.tpl { color: #ce93d8; border: 1px solid #5c3b66; } .b.live { color: #90caf9; border: 1px solid #2f4a63; }
.rs { padding: 0 6px; font-size: 13px; margin-left: auto; background: transparent; }
.num { display: flex; align-items: center; gap: 8px; } .num input { flex: 1; } .num output { width: 52px; text-align: right; font-size: 13px; }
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
:host([layout=phone]) #sizes { flex-wrap: nowrap; overflow-x: auto; justify-content: flex-start; width: 100%; scrollbar-width: none; }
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
:host([short][layout=two]) .pickrow2 { order: 0; width: auto; flex: 0 1 260px; min-width: 140px; }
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
#mstep { display: flex; align-items: center; gap: 10px; background: #1f2a35; color: #cfe8ff; border-radius: 10px; padding: 4px 8px; font-size: 13px; } #mstep[hidden] { display: none; }
#mstep button { padding: 2px 12px; }
.lookbox { border: 1px solid #5c3b66; border-radius: 10px; padding: 9px 10px; background: #1d1620; font-size: 13px; } .lookbox b { color: #ce93d8; font-weight: 500; }
.lookbox .btns { flex-wrap: wrap; } .wide2 { width: 100%; margin-top: 8px; } button.primary2 { background: #1f3550; border-color: var(--acc); color: #cfe8ff; margin-top: 10px; }
:host([layout=phone]) .mvsw { flex: none; } :host([layout=phone]) #mstep { font-size: 12px; padding: 2px 6px; }
.b.ship { color: #a5d6a7; border: 1px solid #2e5a33; } .shipline { margin: 0 0 6px; }
/* 0.9.2 */
#catpane { flex: 1; display: flex; flex-direction: column; min-height: 0; } #catpane[hidden], #body[hidden] { display: none; }
/* 0.9.10 Devices / Users */
#devpane, #userpane { flex: 1; min-height: 0; } #devpane[hidden], #userpane[hidden] { display: none; }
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
.utw { overflow-x: auto; } .ut table { border-collapse: collapse; width: 100%; max-width: 1100px; margin-top: 14px; }
.ut th { font-size: 12px; font-weight: 500; color: var(--tx2); padding: 8px; text-align: center; } .ut th:first-child, .ut td:first-child { text-align: left; }
.ut td { padding: 10px 8px; border-top: 1px solid var(--line); text-align: center; white-space: nowrap; } .ut tr.fixed td { opacity: .6; }
.ut input[type=checkbox] { width: 18px; height: 18px; }
:host([layout=phone]) .dv, :host([layout=two]) .dv { display: flex; flex-direction: column; height: auto; }
:host([layout=phone]) #devpane, :host([layout=two]) #devpane, :host([layout=phone]) #userpane { overflow: auto; }
:host([layout=phone]) .dvm { order: -1; } :host([layout=phone]) .dvl, :host([layout=phone]) .dvr, :host([layout=two]) .dvl, :host([layout=two]) .dvr { border: 0; overflow: visible; }
:host([layout=phone]) .ut { padding: 14px; }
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
.zv { position: absolute; inset: 0; background: var(--card); display: flex; flex-direction: column; z-index: 2; }
.zbar { display: flex; align-items: center; gap: 8px; padding: 12px 16px; flex-wrap: wrap; } .zbar b { font-weight: 500; }
.seg2 { display: flex; gap: 3px; } .seg2 button { padding: 4px 9px; font-size: 12px; }
.zst { flex: 1; margin: 0 16px 16px; border-radius: 12px; display: flex; align-items: center; justify-content: center; overflow: auto; border: 1px solid var(--line); }
`;
customElements.define("screensaver-studio", ScreensaverStudio);
