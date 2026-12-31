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
const PAGE_IDS = [["clock", "clock"], ["clockzone", "clock"], ["weather", "weather"], ["agenda", "calendar"],
  ["msg", "message"], ["board", "board"], ["logo", "logo"], ["alarm", "alarm"], ["ctl", "controls"]];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

class ScreensaverStudio extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this.st = null; this.list = []; this.sel = null; this.size = null; this.custom = { w: 1920, h: 1080, dpr: 1 };
    this.open = new Set(); this.busy = false; this.msg = "";
  }
  set hass(h) { const first = !this._hass; this._hass = h; if (first) this.start(); }
  get hass() { return this._hass; }
  set narrow(n) { this._narrow = n; this.toggleAttribute("narrow", !!n); }
  connectedCallback() {
    this.beat = setInterval(() => this.heartbeat(), 30000);
    this.onResize = () => this.fit(); window.addEventListener("resize", this.onResize);
  }
  disconnectedCallback() {
    clearInterval(this.beat); window.removeEventListener("resize", this.onResize);
    if (this.token) this.ws({ cmd: "close" }).catch(() => {});
  }
  ws(m) { return this._hass.callWS(Object.assign({ type: "ha_local_screensaver/studio" }, this.token ? { token: this.token } : {}, m)); }

  async start() {
    this.shell();
    try {
      const r = await this.ws({ cmd: "start" });
      this.list = r.screensavers; this.version = r.version;
      const want = sessionStorage.getItem("hals_studio_key");
      await this.load(this.list.find(s => s.key === want) ? want : this.list[0].key);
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
  async call(m, quiet) {
    if (this.busy && !quiet) return;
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
  devSize(d) { return { label: `${d.name}`, w: d.width, h: d.height, dpr: d.dpr || 1 }; }
  async heartbeat() {
    if (!this.token || document.hidden) return;
    try {
      const r = await this.ws({ cmd: "heartbeat" });
      if (r.can_edit !== this.st.can_edit || r.locked_by !== this.st.locked_by || r.note !== this.st.note) {
        const st = await this.ws({ cmd: "state" }); this.apply(st);
      }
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
    const src = `/ha_local_screensaver/?editor=${encodeURIComponent(this.st.token)}&studio=1`;
    if (!f.dataset.src || f.dataset.src !== src) { f.dataset.src = src; f.src = src; return; }
    try { f.contentWindow.pollSettings && f.contentWindow.pollSettings(); } catch (e) { /* loading */ }
    clearTimeout(this.ft); this.ft = setTimeout(() => this.drawPick(), 700);
  }
  fit() {
    const stage = this.$("#stage"), dev = this.$("#device"), f = this.$("#frame"), ov = this.$("#overlay");
    if (!stage || !this.size) return;
    const cw = Math.round(this.size.w / (this.size.dpr || 1)), ch = Math.round(this.size.h / (this.size.dpr || 1));
    const aw = stage.clientWidth - 60, ah = stage.clientHeight - 70;
    const k = Math.min(aw / cw, ah / ch, 1.5);
    for (const el of [f, ov]) { el.style.width = cw + "px"; el.style.height = ch + "px"; el.style.transform = `scale(${k})`; }
    dev.style.width = Math.round(cw * k) + "px"; dev.style.height = Math.round(ch * k) + "px";
    this.k = k;
    this.drawPick();
  }
  pageDoc() { try { return this.$("#frame").contentDocument; } catch (e) { return null; } }
  itemAt(x, y) {
    const d = this.pageDoc(); if (!d) return null;
    let el = d.elementFromPoint(x, y);
    while (el && el !== d.body) {
      const hit = PAGE_IDS.find(([id]) => el.id === id);
      if (hit && !el.classList.contains("hidden")) return { item: hit[1], el };
      el = el.parentElement;
    }
    return { item: "photos", el: null };
  }
  rectOf(el) { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height }; }
  drawPick() {
    const ov = this.$("#overlay"); if (!ov) return;
    ov.querySelectorAll(".pick,.hov").forEach(n => n.remove());
    if (!this.sel || !this.selEl || !this.selEl.isConnected) {
      if (this.sel && this.sel !== "photos") this.selEl = this.findEl(this.sel);
    }
    if (this.sel && this.selEl && this.selEl.isConnected) {
      const r = this.rectOf(this.selEl), b = document.createElement("div");
      b.className = "pick"; Object.assign(b.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" });
      b.innerHTML = `<span>${esc(this.itemName(this.sel))}${this.slotOf(this.sel) ? " · " + esc(this.slotOf(this.sel).label) : ""}</span>`;
      ov.appendChild(b);
    }
  }
  findEl(item) {
    const d = this.pageDoc(); if (!d) return null;
    for (const [id, it] of PAGE_IDS) { const el = d.getElementById(id); if (it === item && el && !el.classList.contains("hidden") && el.offsetParent !== null) return el; }
    return null;
  }
  itemName(i) { return i === "photos" ? "Photos & background" : i === "board" ? "Message board" : ITEMS[i] || i; }
  slotOf(item) {
    const L = this.st.layout, lbl = ITEMS[item]; if (!lbl) return null;
    return [...L.cards, ...L.corners.left, ...L.corners.right].find(s => s.item === lbl) || null;
  }
  wireOverlay() {
    const ov = this.$("#overlay");
    let down = null;
    const pt = e => { const r = ov.getBoundingClientRect(); return { x: (e.clientX - r.left) / this.k, y: (e.clientY - r.top) / this.k }; };
    ov.onpointermove = e => {
      const p = pt(e);
      if (down) {
        if (!down.drag && Math.hypot(p.x - down.x, p.y - down.y) > 10 && ITEMS[down.item] && this.st.can_edit) { down.drag = true; this.ghost(down.item, e); }
        if (down.drag) { this.moveGhost(e); const t = this.itemAt(p.x, p.y); this.hover(t && t.el && t.item !== down.item ? t : null, true); }
        return;
      }
      const t = this.itemAt(p.x, p.y); this.hover(t && t.el ? t : null);
    };
    ov.onpointerleave = () => this.hover(null);
    ov.onpointerdown = e => { ov.setPointerCapture(e.pointerId); const p = pt(e), t = this.itemAt(p.x, p.y); down = { ...p, item: t.item, el: t.el }; };
    ov.onpointerup = async e => {
      const d = down; down = null; this.dropGhost(); this.hover(null);
      if (!d) return;
      const p = pt(e);
      if (d.drag) {
        const t = this.itemAt(p.x, p.y), slot = t && t.el && this.slotOf(t.item);
        if (slot && t.item !== d.item) await this.call({ cmd: "move", item: ITEMS[d.item], slot: slot.slot });
        return;
      }
      this.select(d.item, d.el);
    };
  }
  hover(t, drop) {
    const ov = this.$("#overlay"); ov.querySelectorAll(".hov").forEach(n => n.remove());
    if (!t || !t.el || (t.item === this.sel && !drop)) return;
    const r = this.rectOf(t.el), b = document.createElement("div");
    b.className = "hov" + (drop ? " drop" : "");
    Object.assign(b.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px" });
    if (drop) b.innerHTML = `<span>Swap with ${esc(this.itemName(t.item))}</span>`;
    ov.appendChild(b);
  }
  ghost(item, e) { const g = document.createElement("div"); g.className = "ghost"; g.textContent = this.itemName(item); this.shadowRoot.appendChild(g); this.g = g; this.moveGhost(e); }
  moveGhost(e) { if (this.g) { this.g.style.left = e.clientX + 12 + "px"; this.g.style.top = e.clientY + 12 + "px"; } }
  dropGhost() { if (this.g) { this.g.remove(); this.g = null; } }
  select(item, el) {
    this.sel = item; this.selEl = el || this.findEl(item);
    const groups = (this.st.items[item] || []);
    this.open = new Set(groups.slice(0, 1)); this.focusGroups = groups;
    this.renderSide(); this.drawPick();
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
        <nav><b class="on">Screensavers</b><span title="Coming in a later build">Templates</span><span title="Coming in a later build">Devices</span><span title="Coming in a later build">Schedules</span></nav>
        <span class="grow"></span>
        <select id="pick" aria-label="Screensaver">${this.list.map(s => `<option value="${esc(s.key)}">${esc(s.name)}${s.editing ? " (🔒 " + esc(s.editing) + ")" : ""}</option>`).join("")}</select>
        <span id="unsaved"></span>
        <button id="show">Show on a screen</button><button id="discard">Discard</button><button id="save" class="primary">Save</button>
      </header>
      <div id="lock"></div>
      <div id="body">
        <aside id="left"></aside>
        <main id="stage">
          <div id="sizes"></div>
          <div id="device"><iframe id="frame" title="Screensaver"></iframe><div id="overlay"></div></div>
          <div class="hint">Click anything on the screen to change it · drag a card onto another to swap them · nothing changes on the screens until Save</div>
        </main>
        <aside id="right"></aside>
      </div>
      <div id="msg" hidden></div><div id="modal"></div>`;
      this.$("#frame").onload = () => { this.fit(); setTimeout(() => this.drawPick(), 900); };
      this.$("#pick").onchange = e => this.load(e.target.value).catch(err => this.say(err.message));
      this.$("#save").onclick = async () => { const r = await this.call({ cmd: "save" }); if (r && r.saved) this.say(r.saved.length ? `Saved: ${r.saved.join(", ")}.` : "Nothing to save."); };
      this.$("#discard").onclick = () => this.call({ cmd: "discard" });
      this.$("#show").onclick = async () => { const on = !this.st.showing; const r = await this.call({ cmd: "show", on }); if (r && on) this.say(`${st.name}'s screens show your changes for 2 minutes.`); };
      const mb = this.$("ha-menu-button"); if (mb) { mb.hass = this._hass; mb.narrow = this._narrow; }
      this.wireOverlay();
    }
    this.$("#pick").value = st.key;
    this.$("#unsaved").innerHTML = st.unsaved ? `<span class="dot">● ${st.unsaved} unsaved change${st.unsaved === 1 ? "" : "s"}</span>` : `<span class="ok">All saved</span>`;
    for (const id of ["save", "discard", "show"]) this.$("#" + id).disabled = !st.can_edit || (id !== "show" && !st.unsaved);
    this.$("#show").classList.toggle("on", !!st.showing); this.$("#show").textContent = st.showing ? "Showing on its screens" : "Show on a screen";
    this.$("#lock").innerHTML = st.locked_by ? `<div class="lockbar">🔒 <b>${esc(st.locked_by)}</b> is editing ${esc(st.name)}. You can look, but not change it.
        <button id="take">Take over</button></div>` : st.note ? `<div class="lockbar note">${esc(st.note)}</div>` : "";
    const take = this.$("#take"); if (take) take.onclick = () => this.call({ cmd: "take_over" });
    this.renderSizes(); this.renderLeft(); this.renderSide(); this.fit();
  }
  renderSizes() {
    const st = this.st, box = this.$("#sizes");
    const devs = st.sizes.map((d, i) => ({ id: "dev" + i, ...this.devSize(d), dev: d }));
    const all = [...devs, ...PRESETS];
    const chip = s => `<button class="chip ${this.size && this.size.id === s.id ? "on" : ""}" data-size="${s.id}" title="${s.w} × ${s.h} px">${esc(s.label)}${s.dev ? ` <small>${s.w}×${s.h}</small>` : ""}</button>`;
    box.innerHTML = (devs.length ? `<span class="lbl">Its devices</span>${devs.map(chip).join("")}<span class="sep"></span>` : "") +
      PRESETS.map(chip).join("") +
      `<button class="chip ${this.size && this.size.id === "custom" ? "on" : ""}" data-size="custom">Custom</button>` +
      (this.size && this.size.id === "custom" ? `<span class="custom"><input id="cw" type="number" min="200" max="8000" value="${this.custom.w}" aria-label="Width"> × <input id="ch" type="number" min="200" max="8000" value="${this.custom.h}" aria-label="Height"> px
        <label>scale <select id="cd">${[1, 1.5, 2, 2.625, 3].map(v => `<option ${v === this.custom.dpr ? "selected" : ""}>${v}</option>`).join("")}</select></label></span>` : "");
    box.querySelectorAll("[data-size]").forEach(b => b.onclick = () => {
      const id = b.dataset.size;
      this.size = id === "custom" ? { id, label: "Custom", ...this.custom } : { id, ...all.find(s => s.id === id) };
      this.renderSizes(); this.fit();
    });
    const upd = () => { this.custom = { w: +this.$("#cw").value || 1920, h: +this.$("#ch").value || 1080, dpr: +this.$("#cd").value || 1 }; this.size = { id: "custom", label: "Custom", ...this.custom }; this.fit(); };
    ["#cw", "#ch", "#cd"].forEach(s => { const el = this.$(s); if (el) el.onchange = upd; });
  }
  renderLeft() {
    const st = this.st, L = st.layout, ro = !st.can_edit;
    const placed = new Set([...L.cards, ...L.corners.left, ...L.corners.right].map(s => s.item).filter(i => i && i !== "None"));
    const off = Object.values(ITEMS).filter(lbl => lbl !== "Clock" && !placed.has(lbl));
    const slot = s => `<div class="slot ${s.item && s.item !== "None" ? "full" : ""}" data-slot="${s.slot}" data-opts="${esc(s.options.join("|"))}">
        <span class="sl">${esc(s.label.replace("Bottom ", ""))}</span>${s.item && s.item !== "None" ? `<span class="card" data-item="${esc(s.item)}" ${ro ? "" : 'draggable="false"'}>${esc(s.item)}</span>` : `<span class="emptyslot">empty</span>`}</div>`;
    this.$("#left").innerHTML = `
      <h3>Card layout</h3>
      <div class="row"><label for="clockpos">Clock</label><select id="clockpos" ${ro ? "disabled" : ""}>${(L.clock ? L.clock.options : []).map(o => `<option ${L.clock && L.clock.value === o ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></div>
      <div class="slots">${L.cards.map(slot).join("")}</div>
      <h4>Bottom corners</h4>
      <div class="corners"><div>${L.corners.left.map(slot).join("")}</div><div>${L.corners.right.map(slot).join("")}</div></div>
      <h4>Not on the screen</h4>
      <div class="pool" data-slot="remove">${off.length ? off.map(lbl => `<span class="card" data-item="${esc(lbl)}">${esc(lbl)}</span>`).join("") : `<span class="emptyslot">Everything is on the screen</span>`}</div>
      <p class="tip">Drag a card to a spot. Drop it here to take it off the screen.</p>
      <h3>Look</h3>
      ${[["photos", "Photos & background"], ["cards_", "Cards"], ["board", "Message board"], ["message", "Message"]].map(([i, n]) =>
        `<button class="linkbtn" data-open="${i}">${n}</button>`).join("")}`;
    const cp = this.$("#clockpos"); if (cp) cp.onchange = e => this.call({ cmd: "clock", value: e.target.value });
    this.$$("#left [data-open]").forEach(b => b.onclick = () => {
      const i = b.dataset.open;
      if (i === "cards_") { this.sel = "cards"; this.selEl = null; this.focusGroups = ["cards"]; this.open = new Set(["cards"]); this.renderSide(); this.drawPick(); }
      else this.select(i, null);
    });
    if (!ro) this.wireDrag();
  }
  wireDrag() {
    const cards = this.$$("#left .card");
    cards.forEach(c => c.onpointerdown = e => {
      e.preventDefault();
      const item = c.dataset.item; let moved = false;
      const mv = ev => {
        if (!moved && Math.hypot(ev.clientX - e.clientX, ev.clientY - e.clientY) > 6) { moved = true; this.ghostLabel(item, ev); c.classList.add("dragging"); }
        if (!moved) return;
        this.moveGhost(ev);
        this.$$("#left .slot, #left .pool").forEach(s => s.classList.remove("over", "no"));
        const t = this.dropTarget(ev);
        if (t) t.classList.add(this.fits(t, item) ? "over" : "no");
      };
      const up = async ev => {
        window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up);
        c.classList.remove("dragging"); this.dropGhost();
        this.$$("#left .slot, #left .pool").forEach(s => s.classList.remove("over", "no"));
        if (!moved) { const it = LABEL_TO_ITEM[item]; if (it) this.select(it, null); return; }
        const t = this.dropTarget(ev);
        if (t && this.fits(t, item)) await this.call({ cmd: "move", item, slot: t.dataset.slot });
        else if (t) this.say(`${item} can't go there.`);
      };
      window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up);
    });
  }
  ghostLabel(item, e) { const g = document.createElement("div"); g.className = "ghost"; g.textContent = item; this.shadowRoot.appendChild(g); this.g = g; this.moveGhost(e); }
  dropTarget(ev) { const el = this.shadowRoot.elementFromPoint(ev.clientX, ev.clientY); return el && el.closest ? el.closest(".slot, .pool") : null; }
  fits(t, item) { return t.dataset.slot === "remove" || (t.dataset.opts || "").split("|").includes(item); }

  renderSide() {
    const st = this.st, box = this.$("#right"); if (!box) return;
    const want = this.focusGroups && this.focusGroups.length ? this.focusGroups : null;
    const groups = want ? st.groups.filter(g => want.includes(g.id)).sort((a, b) => want.indexOf(a.id) - want.indexOf(b.id)) : [];
    if (!this.sel) {
      box.innerHTML = `<div class="intro"><h2>${esc(st.name)}</h2><p>Click the clock, a card, the message or the photo to change it. Use <b>Card layout</b> on the left to move cards around.</p>
        ${st.is_default ? `<p class="small">This is the <b>Default</b>: every screensaver follows it for the settings it hasn't changed.</p>` : `<p class="small">Settings marked <span class="b own">own</span> are this screensaver's; the rest <span class="b fol">follow the Default</span>.</p>`}</div>`;
      return;
    }
    const title = this.sel === "cards" ? "Cards" : this.itemName(this.sel), slot = this.slotOf(this.sel);
    box.innerHTML = `<div class="ihead"><h2>${esc(title)}</h2>${slot ? `<span class="small">${esc(slot.label)}</span>` : ""}
        <button class="x" id="unsel" aria-label="Close">✕</button></div>
      ${this.sel === "alarm" ? `<p class="small">The alarm follows the panel picked in Configure. Move it with Card layout.</p>` : ""}
      ${slot && st.can_edit ? `<button class="linkbtn danger" id="takeoff">Take ${esc(title)} off the screen</button>` : ""}
      ${groups.map(g => this.group(g)).join("")}
      ${groups.some(g => g.id === "look") && st.can_edit ? `<div class="tplbar"><button id="savetpl">Save this look as a new template…</button></div>` : ""}`;
    this.$("#unsel").onclick = () => { this.sel = null; this.selEl = null; this.focusGroups = null; this.renderSide(); this.drawPick(); };
    const to = this.$("#takeoff"); if (to) to.onclick = () => this.call({ cmd: "move", item: ITEMS[this.sel], slot: "remove" });
    const tb = this.$("#savetpl"); if (tb) tb.onclick = () => this.saveTemplate();
    this.$$("#right details").forEach(d => d.ontoggle = () => { d.open ? this.open.add(d.dataset.g) : this.open.delete(d.dataset.g); });
    this.wireFields();
  }
  group(g) {
    const st = this.st;
    const others = st.template ? st.template.used_by.filter(n => n !== st.name) : [];
    const tplNote = g.id === "look" && st.template ? `<p class="tplnote">This look comes from the template <b>${esc(st.template.name)}</b>${others.length ? ` (also used by ${esc(others.join(", "))})` : ""}. Changing it asks whether to change the template or make the look this screensaver's own.</p>` : "";
    return `<details data-g="${g.id}" ${this.open.has(g.id) ? "open" : ""}><summary>${esc(g.title)}</summary>${tplNote}${g.fields.map(f => this.field(f, g)).join("")}</details>`;
  }
  short(name, g) {
    const words = { clock: "Clock ", weather: "Weather ", calendar: "Calendar ", logo: "Logo ", photos: "Photo ", cards: "Card ", board: "Background ", controls: "Controls " };
    const p = words[g.id]; let n = name;
    if (p && n.startsWith(p) && n.length > p.length) n = n.slice(p.length);
    if (g.id === "look" || g.id === "message") n = n.replace(/^Message /, "");
    return n.charAt(0).toUpperCase() + n.slice(1);
  }
  field(f, g) {
    const st = this.st, ro = !st.can_edit || !f.available, id = "f_" + f.field;
    const badges = (f.changed ? `<span class="b chg">${f.reset ? "back to Default" : "changed"}</span>` : "") +
      (f.template && !f.changed ? `<span class="b tpl">template</span>` : "") +
      (!st.is_default && !f.live && !f.template && !f.changed ? (f.own ? `<span class="b own">own</span>` : `<span class="b fol">Default</span>`) : "") +
      (f.live ? `<span class="b live">shows right away</span>` : "");
    const reset = !st.is_default && f.own && !f.reset && !f.live && st.can_edit ? `<button class="rs" data-reset="${f.field}" title="Follow the Default again (on Save)">↺</button>` : "";
    let input = "";
    const dis = ro ? "disabled" : "";
    if (f.type === "select") {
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
    return `<div class="f ${inline ? "inline" : ""}" data-field="${f.field}" data-type="${f.type}"><div class="fl"><label for="${id}">${esc(this.short(f.name, g))}</label>${badges}${reset}</div>${input}</div>`;
  }
  wireFields() {
    const send = (field, value) => this.call({ cmd: "set", field, value });
    this.$$("#right .f").forEach(row => {
      const f = row.dataset.field, t = row.dataset.type, el = row.querySelector("#f_" + f);
      if (!el) return;
      if (t === "select" && el.dataset.kind === "search") {
        el.onchange = () => { const opts = [...row.querySelectorAll("datalist option")].map(o => o.value); if (opts.includes(el.value)) send(f, el.value); else this.say("Pick one from the list."); };
      } else if (t === "select") el.onchange = () => send(f, el.value);
      else if (t === "number") { const out = row.querySelector("output"); el.oninput = () => { out.textContent = el.value; }; el.onchange = () => send(f, +el.value); }
      else if (t === "switch") el.onchange = () => send(f, el.checked);
      else if (t === "text") el.onchange = () => send(f, el.value);
      else if (t === "color") { el.onchange = () => send(f, el.value); const oo = row.querySelector("[data-onoff]"); if (oo) oo.onchange = () => send(f, oo.checked ? el.value : null); }
      else if (t === "datetime") el.onchange = () => send(f, el.value ? new Date(el.value).toISOString() : null);
    });
    this.$$("#right [data-reset]").forEach(b => b.onclick = () => this.call({ cmd: "reset", field: b.dataset.reset }));
  }
  templateChoice(m) {
    const t = this.st.template, box = this.$("#modal"), others = t.used_by.filter(n => n !== this.st.name);
    box.innerHTML = `<div class="scrim"><div class="dlg" role="dialog" aria-modal="true"><h2>This look comes from a template</h2>
      <p><b>${esc(this.st.name)}</b> uses the message template <b>${esc(t.name)}</b>${others.length ? `, which is also used by ${esc(others.join(", "))}` : ""}.</p>
      <button class="primary" id="c_tpl">Change the template ${t.used_by.length ? `(${t.used_by.length} screensaver${t.used_by.length === 1 ? "" : "s"})` : ""}</button>
      <button id="c_own">Make it ${esc(this.st.name)}'s own look</button><button id="c_no">Cancel</button></div></div>`;
    return new Promise(res => {
      const done = async target => { box.innerHTML = ""; if (target) { this.busy = false; res(await this.call({ ...m, target })); } else { this.renderSide(); res(null); } };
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
#root { display: flex; flex-direction: column; height: 100vh; }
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
#stage { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 12px; padding: 12px; min-width: 0; background: #0b0b0b; position: relative; }
#sizes { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; justify-content: center; }
.chip { border-radius: 16px; padding: 4px 12px; font-size: 13px; } .chip small { color: var(--tx2); } .chip.on small { color: #e3f2fd; }
.lbl { font-size: 12px; color: var(--tx2); } .sep { width: 10px; } .custom input { width: 80px; padding: 4px 6px; } .custom select { padding: 3px; }
#device { position: relative; border-radius: 14px; box-shadow: 0 0 0 10px #000, 0 0 0 12px #2b2b2b; overflow: hidden; flex: none; background: #000; }
#frame, #overlay { position: absolute; left: 0; top: 0; border: 0; transform-origin: 0 0; }
#overlay { cursor: pointer; }
.pick, .hov { position: absolute; border-radius: 12px; pointer-events: none; box-sizing: border-box; }
.pick { outline: 3px solid var(--acc); outline-offset: 3px; } .hov { outline: 2px dashed rgba(255,255,255,.7); outline-offset: 3px; }
.hov.drop { outline: 3px solid #81c784; background: rgba(129,199,132,.18); }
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
:host([narrow]) #body { flex-direction: column; overflow: auto; } :host([narrow]) aside { width: auto; border: 0; }
:host([narrow]) #stage { min-height: 60vh; }
`;
customElements.define("screensaver-studio", ScreensaverStudio);
