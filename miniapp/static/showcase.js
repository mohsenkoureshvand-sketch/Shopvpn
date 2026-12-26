/* فضای تبلیغاتی صفحه‌ی خانه + مدیریت آن برای مالک و مدیر کامل. */
(function () {
  const h = (v) => escHtml(String(v || ""));
  const mediaUrl = (name) => withTenant("/showcase-media/" + encodeURIComponent(name));
  const hit = (id, kind) => api(`/api/showcase/${id}/${kind}`, { method: "POST" }).catch(() => {});
  const seen = new Set();
  let isAdmin = null;
  let timers = [];

  function view(id) { if (!seen.has(id)) { seen.add(id); hit(id, "view"); } }

  function follow(item) {
    hit(item.id, "click");
    if (!item.link) return;
    if (item.link.startsWith("https://")) openHomeLink(item.link);
    else switchTab(item.link);
  }

  function lines(item) {
    return String(item.text || item.title || "").split("\n").map((x) => x.trim()).filter(Boolean);
  }

  function slide(item) {
    const cta = item.link ? `<button type="button" class="sc-cta" data-go>${h(item.button || "مشاهده")}</button>` : "";
    if (item.kind === "text") {
      return `<article class="sc-slide sc-text" data-id="${h(item.id)}">
        ${item.text && item.title ? `<h3>${h(item.title)}</h3>` : ""}
        <div class="sc-lines">${lines(item).map((l, i) => `<p class="${i ? "" : "on"}">${h(l)}</p>`).join("")}</div>
        ${cta}</article>`;
    }
    const media = item.kind === "video"
      ? `<video src="${mediaUrl(item.media)}" muted loop playsinline preload="metadata"></video>
         <button type="button" class="sc-sound" aria-label="صدا">🔇</button>`
      : `<img src="${mediaUrl(item.media)}" alt="${h(item.title)}">`;
    const caption = item.title || item.text || cta
      ? `<div class="sc-caption"><div>${item.title ? `<h3>${h(item.title)}</h3>` : ""}${item.text ? `<small>${h(item.text)}</small>` : ""}</div>${cta}</div>` : "";
    return `<article class="sc-slide sc-media" data-id="${h(item.id)}">${media}${caption}</article>`;
  }

  function wire(root, items) {
    root.querySelectorAll(".sc-slide").forEach((el) => {
      const item = items.find((x) => x.id === el.dataset.id);
      const go = el.querySelector("[data-go]");
      if (go) go.onclick = (e) => { e.stopPropagation(); closePopup(); follow(item); };
      const video = el.querySelector("video");
      const sound = el.querySelector(".sc-sound");
      if (sound) sound.onclick = () => { video.muted = !video.muted; sound.textContent = video.muted ? "🔇" : "🔊"; video.play().catch(() => {}); };
      new IntersectionObserver(([entry]) => {
        const shown = entry.intersectionRatio > 0.6;
        if (shown) view(item.id);
        if (video) { if (shown) video.play().catch(() => {}); else video.pause(); }
      }, { threshold: [0, 0.6, 1] }).observe(el);
      const rows = el.querySelectorAll(".sc-lines p");
      if (rows.length > 1) {
        let i = 0;
        const t = setInterval(() => {
          if (!el.isConnected) return clearInterval(t);
          rows[i].classList.remove("on");
          i = (i + 1) % rows.length;
          rows[i].classList.add("on");
        }, 2600);
        timers.push(t);
      }
    });
  }

  function carousel(items) {
    const box = document.createElement("section");
    box.className = "sc-box";
    box.innerHTML = `<div class="sc-track">${items.map(slide).join("")}</div>` +
      (items.length > 1 ? `<div class="sc-dots">${items.map((_, i) => `<i class="${i ? "" : "on"}"></i>`).join("")}</div>` : "");
    wire(box, items);
    const track = box.querySelector(".sc-track");
    const slides = [...track.children];
    const dots = [...box.querySelectorAll(".sc-dots i")];
    let index = 0, touched = 0;
    if (dots.length) {
      slides.forEach((el) => {
        new IntersectionObserver(([e]) => {
          if (e.intersectionRatio > 0.6) { index = slides.indexOf(el); dots.forEach((d, i) => d.classList.toggle("on", i === index)); }
        }, { root: track, threshold: 0.6 }).observe(el);
      });
      track.addEventListener("touchstart", () => { touched = Date.now(); }, { passive: true });
      const t = setInterval(() => {
        if (!box.isConnected) return clearInterval(t);
        const video = slides[index].querySelector("video");
        if (Date.now() - touched < 10000 || (video && !video.muted)) return;
        const next = slides[(index + 1) % slides.length];
        track.scrollBy({ left: next.getBoundingClientRect().left - track.getBoundingClientRect().left, behavior: "smooth" });
      }, 6000);
      timers.push(t);
    }
    return box;
  }

  function ticker(items) {
    const bar = document.createElement("div");
    bar.className = "sc-ticker";
    const row = items.map((x) => `<button type="button" data-id="${h(x.id)}">${h(x.title || x.text)}</button>`).join("");
    bar.innerHTML = `<div style="animation-duration:${Math.max(12, items.map((x) => (x.title || x.text).length).reduce((a, b) => a + b, 0) / 4)}s">${row}</div>`;
    bar.querySelectorAll("button").forEach((b) => {
      const item = items.find((x) => x.id === b.dataset.id);
      view(item.id);
      b.onclick = () => follow(item);
    });
    return bar;
  }

  function closePopup() { const p = document.querySelector(".sc-popup"); if (p) p.remove(); }

  function popup(item) {
    const key = "sc-popup-" + item.id;
    const today = new Date().toDateString();
    try { if (localStorage.getItem(key) === today) return; } catch (e) {}
    if (seen.has("popup")) return;
    seen.add("popup");
    setTimeout(() => {
      try { localStorage.setItem(key, today); } catch (e) {}
      const wrap = document.createElement("div");
      wrap.className = "sc-popup";
      wrap.innerHTML = `<div class="sc-popup-card"><button type="button" class="sc-close" aria-label="بستن">✕</button>${slide(item)}</div>`;
      document.body.appendChild(wrap);
      wrap.querySelector(".sc-close").onclick = closePopup;
      wrap.onclick = (e) => { if (e.target === wrap) closePopup(); };
      wire(wrap, [item]);
    }, document.querySelector(".lux-intro") ? 4200 : 600);
  }

  async function mount() {
    timers.forEach(clearInterval);
    timers = [];
    const anchor = content.querySelector(".lux-hero, .home-greet");
    if (!anchor) return;
    const items = await api("/api/showcase").catch(() => []);
    if (isAdmin === null) isAdmin = await api("/api/admin/showcase").then(() => true).catch(() => false);
    if (!anchor.isConnected) return;
    const by = (place) => items.filter((x) => x.place === place);
    let after = anchor;
    if (by("main").length) { const c = carousel(by("main")); after.after(c); after = c; }
    if (by("ticker").length) anchor.before(ticker(by("ticker")));
    if (isAdmin) {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "btn outline sc-manage";
      b.textContent = "📣 مدیریت تبلیغات";
      b.onclick = manage;
      after.after(b);
    }
    if (by("popup").length) popup(by("popup")[0]);
  }

  const PLACE = { main: "بنر بزرگ صفحه خانه", popup: "پنجره بازشو (روزی یک بار)", ticker: "نوار متن متحرک" };
  const KIND = { video: "ویدیو", image: "عکس یا گیف", text: "متن متحرک" };
  const LINK = { "": "بدون دکمه", store: "فروشگاه", wallet: "کیف پول", test: "تست رایگان", referral: "دعوت دوستان", support: "پشتیبانی", url: "لینک دلخواه" };
  const options = (map) => Object.entries(map).map(([v, t]) => `<option value="${v}">${t}</option>`).join("");

  async function manage() {
    content.scrollTop = 0;
    content.innerHTML = skeleton(3);
    let items;
    try { items = await api("/api/admin/showcase"); } catch (e) { content.innerHTML = errorState(e.message); return; }
    content.innerHTML = `
      <button type="button" class="btn outline small" id="sc-back">→ بازگشت</button>
      <div class="card" style="margin-top:12px"><h3>تبلیغ تازه</h3>
        <form id="sc-form">
          <label>کجا نمایش داده شود؟<select class="input" name="place">${options(PLACE)}</select></label>
          <label id="sc-kind">نوع<select class="input" name="kind">${options(KIND)}</select></label>
          <label id="sc-file">فایل (ویدیو تا ۴۰ و عکس تا ۸ مگابایت)<input class="input" type="file" name="media" accept="video/mp4,video/webm,image/*"></label>
          <label>عنوان<input class="input" name="title" maxlength="80"></label>
          <label>متن (در متن متحرک، هر خط یک صحنه است)<textarea class="input" name="text" rows="3" maxlength="600"></textarea></label>
          <label>دکمه کجا ببرد؟<select class="input" name="target">${options(LINK)}</select></label>
          <label id="sc-url" hidden>لینک<input class="input" name="url" dir="ltr" placeholder="https://"></label>
          <label>متن دکمه<input class="input" name="button" maxlength="30" placeholder="مشاهده"></label>
          <label>تا چه تاریخی (میلادی، اختیاری)<input class="input" type="date" name="until"></label>
          <button class="btn" type="submit">انتشار تبلیغ</button>
          <div class="hint-text" id="sc-msg"></div>
        </form>
      </div>
      <h2 class="eyebrow">تبلیغ‌های من</h2>
      ${items.length ? items.map((x) => `<div class="card sc-row">
        <b>${h(x.title || x.text || KIND[x.kind])}</b>
        <div class="hint-text">${PLACE[x.place]} · ${KIND[x.kind]} · ${x.active ? "روشن" : "خاموش"}${x.until ? " · تا " + h(x.until) : ""}</div>
        <div class="hint-text">بازدید: ${fmt(x.views || 0)} · کلیک: ${fmt(x.clicks || 0)}</div>
        <div class="sc-row-actions">
          <button type="button" class="btn outline small" data-a="toggle" data-id="${h(x.id)}">${x.active ? "خاموش" : "روشن"}</button>
          <button type="button" class="btn outline small" data-a="up" data-id="${h(x.id)}">بالاتر</button>
          <button type="button" class="btn outline small" data-a="delete" data-id="${h(x.id)}">حذف</button>
        </div></div>`).join("") : `<div class="state-msg">هنوز تبلیغی ندارید. از فرم بالا اولین تبلیغ را بسازید.</div>`}`;

    document.getElementById("sc-back").onclick = () => switchTab("home");
    const form = document.getElementById("sc-form");
    const sync = () => {
      const tick = form.place.value === "ticker";
      document.getElementById("sc-kind").hidden = tick;
      document.getElementById("sc-file").hidden = tick || form.kind.value === "text";
      document.getElementById("sc-url").hidden = form.target.value !== "url";
    };
    form.addEventListener("change", sync);
    sync();
    form.onsubmit = async (e) => {
      e.preventDefault();
      const data = new FormData();
      ["place", "kind", "title", "text", "button", "until"].forEach((n) => data.append(n, form.elements[n].value));
      data.append("link", form.target.value === "url" ? form.url.value.trim() : form.target.value);
      const file = form.media.files[0];
      if (file && form.place.value !== "ticker" && form.kind.value !== "text") data.append("media", file);
      const msg = document.getElementById("sc-msg");
      const send = form.querySelector("[type=submit]");
      send.disabled = true;
      msg.textContent = "در حال آپلود… صفحه را نبندید.";
      try { await apiUpload("/api/admin/showcase", data); manage(); }
      catch (err) { msg.textContent = err.message; send.disabled = false; }
    };
    content.querySelectorAll("[data-a]").forEach((b) => {
      b.onclick = async () => {
        if (b.dataset.a === "delete" && b.textContent !== "مطمئنم، حذف شود") { b.textContent = "مطمئنم، حذف شود"; return; }
        try { await api(`/api/admin/showcase/${b.dataset.id}/${b.dataset.a}`, { method: "POST" }); } catch (e) {}
        manage();
      };
    });
  }

  const previous = renderHome;
  renderHome = async function () { await previous(); await mount(); };
  tabs.home = renderHome;
})();
