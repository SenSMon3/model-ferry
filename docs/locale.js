"use strict";

// The URL carries the language so a shared demo opens in the same language.
const locale = (() => {
  const url = new URL(location.href);
  const button = document.getElementById("language");
  let chinese = /^(?:cn|zh(?:[-_]cn|[-_]hans)?)$/i.test(url.searchParams.get("lang") || "");
  const text = (en, zh) => chinese ? zh : en;
  const pairs = [];
  for (const [key, attr] of [["cn", null], ["cnLabel", "aria-label"], ["cnTitle", "title"]]) {
    const dataAttr = key.replace(/[A-Z]/g, c => "-" + c.toLowerCase());
    for (const el of document.querySelectorAll("[data-" + dataAttr + "]")) {
      const en = attr ? el.getAttribute(attr) : el.textContent;
      pairs.push(() => {
        const value = text(en, el.dataset[key]);
        if (attr) el.setAttribute(attr, value);
        else el.textContent = value;
      });
    }
  }

  function apply() {
    document.documentElement.lang = text("en", "zh-CN");
    button.textContent = text("中文", "EN");
    button.lang = text("zh-CN", "en");
    button.setAttribute("aria-label", text("切换到简体中文", "Switch to English"));
    button.title = button.getAttribute("aria-label");
    for (const update of pairs) update();
  }
  button.addEventListener("click", () => {
    chinese = !chinese;
    const link = new URL(location.href);
    link.searchParams.set("lang", text("en", "zh"));
    // Some browsers restrict replaceState when the file is opened from disk.
    try { history.replaceState(history.state, "", link.href); } catch { /* offline file */ }
    apply();
    document.dispatchEvent(new Event("languagechange"));
  });
  apply();
  return { text, get zh() { return chinese; } };
})();
