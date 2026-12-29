/*
 * The elements that hold a page of the theme together. Each one wraps markup that works without it:
 *
 *   <cast-pages>       swaps the sheet of the next page in, so the player in the dock keeps running
 *   <cast-search>      updates the list while the reader types, and for filters and paging
 *   <cast-comments>    sends, answers, changes and deletes comments in place
 *   <cast-include>     fetches its content when the <details> around it opens
 *   <cast-menu>        each <details> in it closes like a menu
 *   <cast-appearance>  light, dark or as the system has it
 *   <cast-copy>, <cast-share>
 *
 * The elements for the content (player, timeline, stamp, gallery) are files of their own in
 * elements/, because they are of use on other pages too.
 */

const root = document.documentElement;
const $ = (selector, scope = document) => scope.querySelector(selector);
const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];

// Unlike DOMParser this one also builds the shadow roots that Django has written into the page.
const parse = (html) =>
  Document.parseHTMLUnsafe ? Document.parseHTMLUnsafe(html) : new DOMParser().parseFromString(html, "text/html");

const plainClick = (event) =>
  !(event.defaultPrevented || event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey);

/* ---- <cast-pages> ---- */

const isFile = (path) => /\.[a-z0-9]{2,5}$/i.test(path) && !/\.html?$/i.test(path);

// A page opened with ?theme= is a preview of this theme: it goes on with the next page.
const keepPreview = (url) => {
  const preview = new URLSearchParams(location.search).get("theme");
  if (preview && !url.searchParams.has("theme")) url.searchParams.set("theme", preview);
  return url;
};

// Each entry of the browser's history has a number. The sheets the reader has left stay as they
// are, with everything opened and typed, and return when the reader does.
const KEPT_SHEETS = 10;
const kept = new Map();
// How far down the reader was. This also outlives a reload.
const PLACES = "cast-places";
const places = new Map();
try {
  for (const [number, place] of JSON.parse(sessionStorage.getItem(PLACES)) ?? []) places.set(number, place);
} catch { /* no storage: back leads to the top of a page after a reload */ }
let entry = history.state?.cast ?? Date.now();
// The entry whose sheet is on the screen. While the page of another entry loads, it is the older one.
let shown = entry;

const remember = (url, { replace = false } = {}) => {
  if (!replace) {
    entry += 1;
    // Entries that the reader has gone back from are gone now.
    for (const list of [kept, places]) for (const number of list.keys()) if (number >= entry) list.delete(number);
  }
  history[replace ? "replaceState" : "pushState"]({ cast: entry }, "", url);
  shown = entry;
};

// What the head says about this one page. The rest of it, such as styles and scripts, stays.
const ABOUT_PAGE =
  "link:is([rel=canonical], [rel=alternate], [rel=webmention]), script[type='application/ld+json'], " +
  "meta:is([name], [property]):not([name=viewport], [name=color-scheme])";

// The keyboard and screen readers go on here.
const focus = (element, options) => {
  if (!element) return;
  if (element.tabIndex < 0) element.tabIndex = -1;
  element.focus(options);
};

class CastPages extends HTMLElement {
  #request = null;

  connectedCallback() {
    if (this.hasAttribute("off")) return; // Wagtail's preview shows one page
    history.replaceState({ ...history.state, cast: entry }, "");
    document.addEventListener("click", (event) => this.#follow(event));
    addEventListener("popstate", (event) => this.#travel(event.state?.cast));
    addEventListener("scroll", () => places.set(entry, scrollY), { passive: true });
    addEventListener("pagehide", () => {
      try { sessionStorage.setItem(PLACES, JSON.stringify([...places])); } catch { /* see above */ }
    });
  }

  #follow(event) {
    // Links in shadow roots, such as the title in the dock, are followed as well.
    const link = event.composedPath().find((node) => node.localName === "a" && node.href);
    if (!link || !plainClick(event) || link.target || link.hasAttribute("download") || link.closest("[data-reload]")) return;
    const url = new URL(link.href);
    if (url.origin !== location.origin || isFile(url.pathname)) return;
    if (url.hash && url.pathname === location.pathname && url.search === location.search) return;
    event.preventDefault();
    // The title in the dock leads to its player. Where that is on the screen already, so is what the reader has begun to write.
    if (link.getRootNode().host?.localName === "cast-dock" && url.pathname === location.pathname) {
      const player = $$("cast-player:not([compact])", this).find(({ active }) => active);
      if (player) {
        this.#request?.abort(); // the last click counts, not the page that still loads
        player.scrollIntoView({ block: "center" });
        focus(player, { preventScroll: true });
        return;
      }
    }
    this.go(url);
  }

  /** Show another page of the site. */
  async go(address) {
    const url = keepPreview(new URL(address, location.href));
    const page = await this.#fetch(url);
    if (!page) return;
    this.#keep();
    if (page.address.pathname === url.pathname) page.address.hash = url.hash;
    remember(page.address);
    this.#show(page);
    const target = url.hash && document.getElementById(decodeURIComponent(url.hash.slice(1)));
    if (target) {
      target.scrollIntoView();
      return;
    }
    scrollTo(0, 0);
    this.#focusTitle();
  }

  // Tell keyboard and screen reader users where they are.
  #focusTitle() {
    focus($("h1", this) ?? $("main", this), { preventScroll: true });
  }

  // Back and forward.
  async #travel(number) {
    if (number === undefined) {
      // A link to a place on this page: the browser goes there itself.
      history.replaceState({ cast: entry }, "");
      return;
    }
    if (number === entry) return;
    const place = places.get(number) ?? 0;
    this.#request?.abort();
    this.#keep();
    entry = number;
    const page = kept.get(number) ?? (await this.#fetch(new URL(location.href)));
    if (!page || entry !== number) return;
    // Only a link moves a running recording to the time in the address, not the way back.
    const running = globalThis[Symbol.for("cast.deck")]?.item?.key;
    for (const player of $$("cast-player[from-address]", page.sheet)) {
      if (player.getAttribute("key") === running) player.removeAttribute("from-address");
    }
    // It is live again, and what the reader does to it now may belong to another entry.
    kept.delete(number);
    this.#show(page);
    shown = number;
    // Where the reader was, such as the link that led away.
    page.focus?.focus({ preventScroll: true });
    if (!this.contains(document.activeElement)) this.#focusTitle();
    scrollTo(0, place);
  }

  #keep() {
    kept.set(shown, {
      sheet: $(".sheet", this),
      title: document.title,
      about: $$(ABOUT_PAGE, document.head),
      links: $$(".site-links > *"),
      focus: this.contains(document.activeElement) ? document.activeElement : null,
    });
    if (kept.size > KEPT_SHEETS) kept.delete(kept.keys().next().value);
  }

  // The parts of the page at this address, or null if the browser has to open it itself.
  async #fetch(url) {
    this.#request?.abort();
    for (const search of $$("cast-search", this)) search.stop();
    const request = (this.#request = new AbortController());
    this.ariaBusy = "true";
    try {
      const response = await fetch(url, { signal: request.signal });
      const page = response.headers.get("Content-Type")?.includes("text/html") && parse(await response.text());
      const sheet = page && $("cast-pages > .sheet", page);
      if (sheet) {
        const [about, links] = [$$(ABOUT_PAGE, page.head), $$(".site-links > *", page)];
        return { sheet, address: new URL(response.url), title: page.title, about, links };
      }
      // Another theme, a page of the site without a sheet, or a file.
      location.assign(url);
    } catch (error) {
      // No answer at all: let the browser show what it shows then.
      if (error.name !== "AbortError") location.assign(url);
    } finally {
      if (this.#request === request) this.ariaBusy = null;
    }
    return null;
  }

  #show({ sheet, title, about, links }) {
    document.title = title;
    for (const old of $$(ABOUT_PAGE, document.head)) old.remove();
    document.head.append(...about);
    if (sheet.lang) root.lang = sheet.lang;
    $(".site-links")?.replaceChildren(...links);
    for (const menu of $$("cast-menu details[open]")) menu.open = false;
    // Scripts of embedded content do not run by themselves in a page that was parsed.
    const fresh = sheet.ownerDocument !== document;
    document.adoptNode(sheet);
    if (fresh) {
      for (const script of $$("script", sheet)) {
        const copy = document.createElement("script");
        for (const { name, value } of script.attributes) copy.setAttribute(name, value);
        copy.textContent = script.textContent;
        script.replaceWith(copy);
      }
    }
    root.classList.add("turned"); // fonts that were late for the first page, see theme.css
    this.replaceChildren(sheet);
    this.dispatchEvent(new CustomEvent("cast-page", { bubbles: true }));
  }
}

/* ---- <cast-search>: the form, the filters and the list they change ---- */

class CastSearch extends HTMLElement {
  #timer;
  #request = null;

  connectedCallback() {
    for (const name of ["input", "submit", "click"]) this.addEventListener(name, this);
  }

  disconnectedCallback() {
    for (const name of ["input", "submit", "click"]) this.removeEventListener(name, this);
    this.stop();
  }

  /** The reader leaves: an answer that comes now must not change the address of the next page. */
  stop() {
    clearTimeout(this.#timer);
    this.#request?.abort();
  }

  handleEvent(event) {
    if (event.type === "input" && event.target.type === "search") {
      clearTimeout(this.#timer);
      this.#timer = setTimeout(() => this.#search(), 300);
    } else if (event.type === "submit") {
      event.preventDefault();
      this.#search().then((done) => {
        // On a phone the list begins below the filters, and the button would seem to do nothing.
        const list = $("#paging-area", this);
        if (!done || list.getBoundingClientRect().top < innerHeight * 0.66) return;
        list.scrollIntoView();
        focus(list, { preventScroll: true });
      });
    } else if (event.type === "click" && plainClick(event)) {
      const link = event.target.closest(".facets a:not(.reset), .paging a");
      if (!link) return;
      event.preventDefault();
      const field = [...(link.closest(".facet, .field--order")?.classList ?? [])].at(-1);
      this.#update(new URL(link.href)).then((done) => {
        if (!done) return;
        // The link is gone. The keyboard goes on where the same choice is now.
        if (field) $(`.${field} :is(summary, a)`, this)?.focus({ preventScroll: true });
        else {
          const list = $("#paging-area", this);
          list.scrollIntoView();
          focus(list, { preventScroll: true });
        }
      });
    }
  }

  // The form replaces the address while the reader types; a filter is a step of its own to go back from.
  #search() {
    clearTimeout(this.#timer);
    const form = $("form", this);
    const url = new URL(form.action);
    // Empty fields do not belong in the address.
    for (const [name, value] of new FormData(form)) if (value) url.searchParams.set(name, value);
    return this.#update(url, { replace: true });
  }

  async #update(address, options) {
    const url = keepPreview(address);
    this.#request?.abort();
    const request = (this.#request = new AbortController());
    this.ariaBusy = "true";
    try {
      // django-cast answers these two headers with the list alone, see _list_of_posts_and_paging_controls.html.
      const headers = { "HX-Request": "true", "HX-Target": "paging-area" };
      const response = await fetch(url, { signal: request.signal, headers });
      const part = parse(await response.text());
      // The reader has chosen another theme in a different tab, or the site is in trouble.
      if (!response.ok || !$(".entries", part)) throw new Error("no list");
      const facets = $("#facets", part);
      if (facets) $("#facets", this).replaceWith(facets);
      $("#paging-area", this).replaceChildren(...part.body.childNodes);
      remember(url, options);
      // The answer does not say what the address of this list is for others. The old one is wrong now.
      for (const old of $$("link[rel=canonical], meta[property='og:url']", document.head)) old.remove();
      return true;
    } catch (error) {
      if (error.name !== "AbortError") location.assign(url);
      return false;
    } finally {
      if (this.#request === request) this.ariaBusy = null;
    }
  }
}

/* ---- <cast-include src="…" select="…">, with "always" every time the <details> opens ---- */

class CastInclude extends HTMLElement {
  #details = null;

  connectedCallback() {
    if (this.#details) return;
    this.#details = this.closest("details");
    this.#details?.addEventListener("toggle", () => this.#details.open && this.#load(), { once: !this.hasAttribute("always") });
  }

  async #load() {
    // The stylesheet makes room meanwhile: what follows moves with the click, not when the answer comes.
    this.ariaBusy = "true";
    try {
      // With this header django-cast answers with the theme's own list of themes instead of a page.
      const response = await fetch(this.getAttribute("src"), { headers: { "HX-Request": "true" } });
      const part = $(this.getAttribute("select"), parse(await response.text()));
      // Without it the link to the page with the content stays.
      if (part) this.replaceChildren(part);
    } catch { /* the link stays */ }
    this.ariaBusy = null;
  }
}

/* ---- <cast-menu> ---- */

// On an iPhone a tap on plain text or paper is no click, but it has a "pointerup". Scrolling has none.
const OUTSIDE = ["click", "pointerup"];

class CastMenu extends HTMLElement {
  #outside = ({ target }) => {
    for (const details of $$("details[open]", this)) if (!details.contains(target)) details.open = false;
  };
  // On the document: in Safari a click gives the keyboard neither to a summary nor to a radio button.
  #escape = ({ key }) => {
    const details = key === "Escape" && $("details[open]", this);
    if (!details) return;
    details.open = false;
    const { activeElement } = document;
    if (activeElement === document.body || this.contains(activeElement)) $("summary", details).focus();
  };

  connectedCallback() {
    for (const name of OUTSIDE) document.addEventListener(name, this.#outside);
    document.addEventListener("keydown", this.#escape);
  }

  disconnectedCallback() {
    for (const name of OUTSIDE) document.removeEventListener(name, this.#outside);
    document.removeEventListener("keydown", this.#escape);
  }
}

/* ---- <cast-appearance> ---- */

class CastAppearance extends HTMLElement {
  connectedCallback() {
    this.addEventListener("change", ({ target }) => {
      try {
        if (target.value === "auto") localStorage.removeItem("cast-theme");
        else localStorage.setItem("cast-theme", target.value);
      } catch { /* private mode: it holds for this page */ }
      this.#apply(target.value);
    });
    addEventListener("storage", (event) => event.key === "cast-theme" && this.#apply(event.newValue));
    this.#apply(root.dataset.theme); // head.js has read it
  }

  #apply(value) {
    const known = value === "dark" || value === "light";
    if (known) root.dataset.theme = value;
    else delete root.dataset.theme;
    for (const input of $$("input", this)) input.checked = input.value === (known ? value : "auto");
  }
}

/* ---- <cast-comments> ---- */

// Django accepts the signature of a comment form for two hours. After so many seconds it is renewed.
const SIGNATURE_AGE = 60 * 60;

class CastComments extends HTMLElement {
  // The page of these comments. The reader may be on another one when an answer comes.
  #address = null;

  connectedCallback() {
    this.#address ??= location.href;
    this.addEventListener("click", this);
    this.addEventListener("submit", this);
  }

  disconnectedCallback() {
    this.removeEventListener("click", this);
    this.removeEventListener("submit", this);
  }

  get #form() { return $("#comment-form", this); }

  handleEvent(event) {
    const { target } = event;
    if (event.type === "submit") {
      event.preventDefault();
      if (target === this.#form) this.#send(target);
      else this.#change(target.action, new FormData(target), target);
      return;
    }
    const button = target.closest("button");
    if (!button) return;
    const { reply, name, edit, delete: remove, confirm: question, action } = button.dataset;
    if (reply) {
      this.#answer(reply, name);
      this.#form.scrollIntoView({ block: "center" });
      (this.#form.elements.name?.value === "" ? this.#form.elements.name : this.#form.elements.comment).focus({ preventScroll: true });
    } else if (button.matches("[data-reply-cancel]")) {
      this.#answer("", "");
      this.#form.elements.comment.focus();
    } else if (edit) {
      const form = $(`#edit-${CSS.escape(edit)}`, this);
      form.hidden = !form.hidden;
    } else if (remove && confirm(question)) {
      const fields = new FormData();
      fields.set("comment_id", remove);
      this.#change(action, fields, button);
    }
  }

  #answer(id, name) {
    this.#form.elements.parent.value = id;
    const note = $("[data-reply-note]", this);
    note.hidden = !id;
    $("[data-reply-name]", note).textContent = name;
  }

  // Take over the comments as the server has them. This element stays, also while its page waits in the history:
  // other answers may be on their way to it. So do the forms the reader has begun to fill in, all but the one that
  // is done. Tells whether the keyboard is still in one of them.
  #update(updated, done) {
    const active = document.activeElement;
    const begun = $$("form", this).filter((form) => {
      const { defaultValue, value } = form.elements.comment;
      return form !== done && (form === this.#form || !form.hidden || value !== defaultValue);
    });
    for (const form of begun) $(`#${form.id}`, updated)?.replaceWith(form);
    this.replaceChildren(...updated.childNodes);
    const parent = this.#form?.elements.parent?.value;
    if (parent && !$(`#c${parent}`, this)) this.#answer("", "");
    if (!begun.some((form) => form.contains(active)) || !this.contains(active)) return false;
    active.focus();
    return true;
  }

  // The answer is the page with the new comment, or one that says what is wrong.
  async #send(form) {
    const errors = $("[data-form-errors]", form);
    const button = $("button[type=submit]", form);
    button.disabled = true;
    errors.hidden = true;
    const sent = new FormData(form);
    const text = form.elements.comment.value;
    try {
      await this.#renew(form, sent);
      const response = await fetch(form.action, { method: "POST", body: sent });
      const page = parse(await response.text());
      const updated = $("cast-comments", page);
      if (response.ok && updated) {
        // What the reader has written meanwhile stays.
        const more = [...new FormData(form)].some(([name, value]) => sent.get(name) !== value);
        if (more && form.elements.comment.value === text) form.elements.comment.value = "";
        button.disabled = false;
        if (this.#update(updated, more ? null : form)) return;
        // The new comment, or the note that it waits for approval. The address of the answer names it.
        const added = $(`#c${new URL(response.url).searchParams.get("c")}`, this);
        focus(added ?? $("[role=status]", this) ?? $("#comments-title", this));
        return;
      }
      const found = $$(".errorlist li", page).map((item) => item.textContent.trim());
      errors.textContent = found.join(" ") || (response.status === 429 ? errors.dataset.labelLimit : errors.dataset.labelFailed);
    } catch {
      errors.textContent = errors.dataset.labelFailed;
    }
    errors.hidden = false;
    button.disabled = false;
  }

  // A page that has been open for long, or has come back from the history, has an old signature. The same
  // page has a new one. Without it the comment is sent as it is, and the next try asks again.
  async #renew(form, sent) {
    if (Date.now() / 1000 - Number(sent.get("timestamp")) < SIGNATURE_AGE) return;
    try {
      const response = await fetch(this.#address, { cache: "no-store", signal: AbortSignal.timeout(15000) });
      const fresh = $("#comment-form", parse(await response.text()))?.elements;
      if (!fresh || ["content_type", "object_pk"].some((name) => fresh[name].value !== sent.get(name))) return;
      for (const name of ["timestamp", "security_hash"]) {
        form.elements[name].value = fresh[name].value;
        sent.set(name, fresh[name].value);
      }
    } catch { /* the server decides */ }
  }

  // django-cast answers these with JSON; the list then comes from the server again.
  async #change(url, body, element) {
    const comment = element.closest(".comment");
    const button = $("[type=submit]", element) ?? element;
    button.disabled = true;
    const field = element.elements?.comment;
    const text = field?.value;
    let updated = null;
    try {
      const token = $("[name=csrfmiddlewaretoken]", comment).value;
      const headers = { "X-CSRFToken": token, "X-Requested-With": "XMLHttpRequest" };
      const response = await fetch(url, { method: "POST", body, headers });
      const answer = response.ok && (await response.json());
      if (answer.success) {
        // What the reader goes on writing is a change to what has been saved now.
        if (field) element.elements.revision.value = answer.revision;
        updated = $("cast-comments", parse(await (await fetch(this.#address)).text()));
      }
    } catch { /* reported below */ }
    button.disabled = false;
    // Another answer may have renewed the list meanwhile.
    const now = $(`#${comment.id}`, this);
    if (!updated) {
      if (now) $("[data-change-error]", now).hidden = false;
      return;
    }
    // A deleted comment is gone: then the one after it, or before it.
    const near = [now, now?.nextElementSibling, now?.previousElementSibling].map((item) => item?.id);
    if (this.#update(updated, field?.value === text ? element : null)) return;
    const next = near.map((id) => id && $(`#${id}`, this)).find(Boolean);
    focus(next ?? $("#comments-title", this), { preventScroll: true });
  }
}

/* ---- <cast-copy value="…" copied="…" failed="…"> and <cast-share url="…" heading="…"> ---- */

class CastCopy extends HTMLElement {
  #ready = false;

  connectedCallback() {
    if (this.#ready) return;
    this.#ready = true;
    const label = $("[data-label]", this) || $("button", this);
    const before = label.textContent;
    $("button", this).addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(this.getAttribute("value"));
        label.textContent = this.getAttribute("copied");
      } catch {
        label.textContent = this.getAttribute("failed");
      }
      setTimeout(() => (label.textContent = before), 2000);
    });
  }
}

class CastShare extends HTMLElement {
  #ready = false;

  connectedCallback() {
    if (this.#ready) return;
    this.#ready = true;
    this.hidden = !navigator.share;
    const [title, url] = [this.getAttribute("heading"), this.getAttribute("url")];
    $("button", this).addEventListener("click", () => navigator.share({ title, url }).catch(() => {}));
  }
}

const elements = {
  "cast-pages": CastPages,
  "cast-search": CastSearch,
  "cast-include": CastInclude,
  "cast-menu": CastMenu,
  "cast-appearance": CastAppearance,
  "cast-comments": CastComments,
  "cast-copy": CastCopy,
  "cast-share": CastShare,
};
for (const [name, element] of Object.entries(elements)) customElements.define(name, element);
