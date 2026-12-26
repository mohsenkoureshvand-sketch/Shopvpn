/* چیدمان صفحه‌ی خانه برای تم لاکچری. تم‌های دیگر دست‌نخورده می‌مانند. */
(function () {
  if (document.documentElement.dataset.theme !== "luxury") return;

  const meta = document.getElementById("lux-meta");
  const brand = (meta && meta.dataset.brand) || document.title;
  const tagline = (meta && meta.dataset.tagline) || "";

  const intro = document.querySelector(".lux-intro");
  if (intro) intro.addEventListener("click", () => intro.remove());

  const svg = (d) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">${d}</svg>`;
  const SHIELD = svg('<path d="M12 2.5 4.5 6v5.5c0 4.8 3.1 8.4 7.5 10 4.4-1.6 7.5-5.2 7.5-10V6L12 2.5Z"/><path d="m8.7 12 2.3 2.3 4.3-4.6"/>');

  function tile(attrs, label, icon) {
    return `<button type="button" class="lux-action" ${attrs}><span class="lux-action-ic">${icon}</span><span class="lux-action-label">${label}</span></button>`;
  }

  async function luxuryHome() {
    content.innerHTML = skeleton(3);
    try {
      const [me, orders, customConfigs, expiring, referral, customBanners, testStatus, homeCfg, catalog] = await Promise.all([
        api("/api/me"),
        api("/api/orders"),
        api("/api/custom-configs").catch(() => []),
        api("/api/expiring").catch(() => []),
        api("/api/referral").catch(() => null),
        api("/api/banners").catch(() => []),
        api("/api/test-config").catch(() => null),
        api("/api/home-config").catch(() => ({ icons: {}, buttons: [] })),
        api("/api/catalog").catch(() => []),
      ]);
      const icons = (homeCfg && homeCfg.icons) || {};
      const custom = (homeCfg && homeCfg.buttons) || [];
      const canTest = !!(testStatus && testStatus.enabled && !testStatus.used &&
        ((testStatus.plans && testStatus.plans.length) || testStatus.available > 0));

      setHeaderWallet(me.wallet_credit);
      const adminBtn = document.getElementById("admin-tab-btn");
      if (adminBtn) adminBtn.style.display = me.is_admin ? "" : "none";
      const resellerBtn = document.getElementById("reseller-tab-btn");
      if (resellerBtn) resellerBtn.style.display = me.is_reseller_owner ? "" : "none";

      // میان‌برها: همان ترتیبی که مدیر چیده؛ خرید و تست بالای صفحه‌اند
      const tiles = {
        services: tile('data-nav="services"', "سرویس‌های من", homeTileIcon(icons, "services", ICON_SHIELD)),
        wallet: tile('data-nav="wallet"', "کیف پول", homeTileIcon(icons, "wallet", ICON_WALLET)),
        profile: tile('data-nav="profile"', "حساب کاربری", homeTileIcon(icons, "profile", ICON_PROFILE)),
        support: tile('data-nav="support"', "پشتیبانی", homeTileIcon(icons, "support", ICON_SUPPORT)),
        reseller: me.is_reseller_owner ? tile('data-nav="reseller"', "نمایندگی", homeTileIcon(icons, "reseller", ICON_CROWN)) : "",
      };
      custom.forEach((b) => {
        tiles["cm:" + b.id] = tile(`data-cm="${b.id}"`, escHtml(b.title), homeTileIcon(icons, "cm:" + b.id, ICON_REFERRAL));
      });
      const order = (homeCfg && Array.isArray(homeCfg.order) && homeCfg.order.length)
        ? homeCfg.order : ["services", "wallet", "profile", "support", "reseller", ...custom.map((b) => "cm:" + b.id)];
      const actions = order.map((k) => tiles[k] || "").join("") + tile('data-nav="game"', "بازی پین‌بال", ICON_GAME);

      // ویترین پلن‌ها
      window._storeProducts = {};
      const plans = [];
      catalog.forEach((c) => (c.products || []).forEach((p) => {
        window._storeProducts[p.id] = p;
        if (p.is_auto_provision || p.stock > 0) plans.push({ ...p, category: c.name });
      }));
      window._storeCategories = catalog;
      const planCards = plans.slice(0, 8).map((p, i) => `
        <article class="lux-plan${i === 0 ? " first" : ""}">
          <span class="lux-plan-cat">${escHtml(p.category)}</span>
          <h3>${escHtml(p.name)}</h3>
          <div class="price">${priceHtml(p.price, p.original_price)}</div>
          <button type="button" class="btn" data-plan="${Number(p.id)}">خرید این پلن</button>
        </article>`).join("");

      const active = orders.filter((o) => o.status === "approved" && !o.is_custom_config);
      const customCards = customConfigs.map((c) => ({
        id: `cc-${c.id}`,
        product_name: `🛠 کانفیگ شخصی «${c.username}» (${c.volume_gb} گیگ / ${c.duration_days} روز)`,
        quantity: 1, status: "approved", link: c.subscription_url,
        links: c.subscription_url ? [c.subscription_url] : [],
        expires_at: c.expires_at || null, start_on_first_use: !!c.start_on_first_use,
      }));
      const services = [...active, ...customCards];
      const slides = promoSlides({ me, expiring, referralLink: referral && referral.link, customBanners });

      content.innerHTML = `
        <section class="lux-hero">
          <div class="lux-orbit" aria-hidden="true"><i></i><i></i><i></i><span>${SHIELD}</span></div>
          <h1 class="lux-brand">${escHtml(brand)}</h1>
          <p class="lux-tagline">${escHtml(tagline)}</p>
          <div class="lux-cta">
            <button type="button" class="btn" data-nav="store">خرید سرویس</button>
            ${canTest ? `<button type="button" class="btn outline" data-nav="test">تست رایگان</button>` : ""}
          </div>
        </section>

        <section class="lux-account">
          <div class="lux-account-name">سلام ${escHtml(me.first_name)}</div>
          <div class="lux-account-grid">
            <div><span>موجودی کیف پول</span><b>${fmt(me.wallet_credit || 0)} تومان</b></div>
            <div><span>سرویس فعال</span><b>${fmt(services.length)}</b></div>
          </div>
          <button type="button" class="btn small" data-nav="wallet">افزایش موجودی</button>
        </section>

        <nav class="lux-actions">${actions}</nav>

        ${planCards ? `<h2 class="eyebrow">پلن‌های فروشگاه</h2><div class="lux-plans">${planCards}</div>` : ""}

        ${renderPromoCarousel(slides)}

        <h2 class="eyebrow">سرویس‌های من</h2>
        <div class="card">
          ${services.length ? services.map(serviceCompactRow).join("")
            : `<div class="state-msg">هنوز سرویسی ندارید.<br><button type="button" class="btn small" data-nav="store" style="margin-top:12px">دیدن پلن‌ها</button></div>`}
        </div>

        <h2 class="eyebrow">در سه قدم وصل شوید</h2>
        <ol class="lux-steps">
          <li><b>پلن را انتخاب کنید</b><span>حجم و مدت دلخواه خود را از فروشگاه بردارید.</span></li>
          <li><b>پرداخت کنید</b><span>با کیف پول یا روش‌های پرداخت فروشگاه.</span></li>
          <li><b>وصل شوید</b><span>لینک اشتراک را در برنامه‌ی خود وارد کنید.</span></li>
        </ol>

        <footer class="lux-footer">${SHIELD}<span>${escHtml(brand)}</span></footer>
      `;
      content.querySelectorAll("[data-nav]:not(.promo-slide)").forEach((el) => { el.onclick = () => switchTab(el.dataset.nav); });
      content.querySelectorAll("[data-cm]").forEach((el) => { el.onclick = () => openCustomHomeButton(el); });
      content.querySelectorAll("[data-plan]").forEach((el) => {
        el.onclick = () => {
          document.querySelectorAll("#tabbar button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "store"));
          content.scrollTop = 0;
          openProductPurchase(Number(el.dataset.plan));
        };
      });
      wirePromoCarousel(content);
      content.querySelectorAll("[data-svc-row]").forEach((el) => { el.onclick = () => openServiceDetail(el.dataset.svcRow); });
    } catch (e) {
      content.innerHTML = errorState(e.message);
    }
  }

  renderHome = luxuryHome;
  tabs.home = luxuryHome;
})();
