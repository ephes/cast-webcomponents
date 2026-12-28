/* cast-htmx: what the server cannot do. htmx fetches and swaps pages and parts;
   this file keeps the player running, opens the gallery and remembers the
   appearance. Every feature works on plain links and forms without it, except
   the shared player (native audio controls take over). */
(() => {
  "use strict";
  const root = document.documentElement;
  const $ = (selector, scope = document) => scope.querySelector(selector);
  const $$ = (selector, scope = document) => [...scope.querySelectorAll(selector)];
  const store = {
    get(key) {
      try { return localStorage.getItem(key); } catch { return null; }
    },
    set(key, value) {
      try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* private mode */ }
    },
  };

  /* ---- Moving between pages ---- */

  // htmx swaps the sheet of the next page into #content. A response without one
  // is another theme, a site page or a file: open it the ordinary way.
  const hasSheet = (html) => /<div[^>]+class="sheet[ "]/.test(html);
  const isFile = (path) => /\.[a-z0-9]{2,5}$/i.test(path.split(/[?#]/)[0]) && !/\.html?$/i.test(path);
  let refocus = false;

  // Files are no pages: the browser opens or saves them.
  document.addEventListener("htmx:beforeProcessNode", ({ target }) => {
    if (target.matches("a[href]") && (target.hasAttribute("download") || isFile(target.getAttribute("href")))) {
      target.setAttribute("data-hx-boost", "false");
    }
  });

  document.addEventListener("htmx:beforeSwap", (event) => {
    const detail = event.detail;
    const path = detail.pathInfo.finalRequestPath || detail.pathInfo.requestPath;
    if (detail.target?.id === "paging-area" && detail.shouldSwap && !detail.xhr.responseText.includes('class="entries"')) {
      // The reader has chosen another theme in a different tab.
      detail.shouldSwap = false;
      location.assign(path);
      return;
    }
    if (detail.target?.id !== "content") return;
    if (hasSheet(detail.xhr.responseText)) {
      // Error pages of the theme are pages too.
      detail.shouldSwap = true;
      detail.isError = false;
      refocus = true;
      return;
    }
    detail.shouldSwap = false;
    if (detail.requestConfig.verb === "get") {
      location.assign(detail.pathInfo.anchor && !path.includes("#") ? `${path}#${detail.pathInfo.anchor}` : path);
    } else {
      // A form answered with a page of another layout. It was sent once, so show this answer.
      document.open();
      document.write(detail.xhr.responseText);
      document.close();
    }
  });

  // No answer at all (offline, server restart): let the browser show what it shows.
  document.addEventListener("htmx:sendError", (event) => {
    const { boosted, requestConfig } = event.detail;
    if (boosted && requestConfig.verb === "get") location.assign(requestConfig.path);
  });

  const pageChanged = (moveFocus) => {
    const sheet = $("#content > .sheet");
    if (!sheet) return;
    if (sheet.lang) root.lang = sheet.lang;
    closeMenus();
    // Tell keyboard and screen reader users where they are, unless a field kept the focus.
    if (moveFocus && (document.activeElement === document.body || !document.activeElement)) {
      const heading = $("h1", sheet);
      if (heading && !location.hash) {
        heading.tabIndex = -1;
        heading.focus({ preventScroll: true });
      }
    }
    prepare();
  };

  // A new page starts at its top, or at the place its link names (htmx scrolls there itself).
  document.addEventListener("htmx:afterSwap", (event) => {
    if (event.detail.target?.id !== "content" || !refocus) return;
    if (!location.hash || !document.getElementById(decodeURIComponent(location.hash.slice(1)))) scrollTo(0, 0);
  });
  document.addEventListener("htmx:afterSettle", (event) => {
    if (event.detail.target?.id === "content") {
      pageChanged(refocus);
      refocus = false;
    } else {
      prepare();
    }
  });
  // The history holds the sheet, but not the navigation above it: the sheet remembers which entry was marked.
  const siteLinks = () => $$("#masthead .site-links a");
  document.addEventListener("htmx:beforeHistorySave", () => {
    const sheet = $("#content > .sheet");
    if (sheet) sheet.dataset.nav = JSON.stringify(siteLinks().map((link) => link.getAttribute("aria-current")));
  });
  document.addEventListener("htmx:historyRestore", () => {
    const marks = JSON.parse($("#content > .sheet")?.dataset.nav || "null");
    siteLinks().forEach((link, index) => {
      const mark = marks ? marks[index] : link.pathname === location.pathname ? "page" : null;
      if (mark) link.setAttribute("aria-current", mark);
      else link.removeAttribute("aria-current");
    });
    // A restored page has the text its search field was delivered with, not what belongs to its address.
    const search = $(".filter-form input[type=search]");
    if (search) search.value = new URLSearchParams(location.search).get("search") || "";
    pageChanged(false);
  });

  document.addEventListener("htmx:configRequest", (event) => {
    const { boosted, elt, parameters, path, target, verb } = event.detail;
    if (verb !== "get") return;
    // A page opened with ?theme= is a preview of this theme: it goes on with the next page.
    const preview = new URLSearchParams(location.search).get("theme");
    if (preview && (boosted || target?.id === "paging-area") && !/[?&]theme=/.test(path)) parameters.theme = preview;
    // Empty fields do not belong in the address.
    if (!elt.closest(".filter-form")) return;
    for (const name of Object.keys(parameters)) if (parameters[name] === "") delete parameters[name];
  });

  /* ---- Menus ---- */

  const closeMenus = (except) => {
    for (const menu of $$("details.menu[open]")) if (menu !== except) menu.open = false;
  };
  document.addEventListener("click", (event) => closeMenus(event.target.closest("details.menu")));
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const menu = event.target.closest?.("details.menu[open]");
    if (!menu) return;
    menu.open = false;
    $("summary", menu).focus();
  });

  /* ---- Appearance ---- */

  const appearance = () => {
    const saved = store.get("cast-theme");
    return saved === "dark" || saved === "light" ? saved : "auto";
  };
  const applyAppearance = () => {
    const value = appearance();
    if (value === "auto") delete root.dataset.theme;
    else root.dataset.theme = value;
    for (const input of $$("input[name=appearance]")) input.checked = input.value === value;
  };
  document.addEventListener("change", (event) => {
    if (event.target.name !== "appearance") return;
    store.set("cast-theme", event.target.value === "auto" ? null : event.target.value);
    applyAppearance();
  });
  addEventListener("storage", (event) => event.key === "cast-theme" && applyAppearance());

  /* ---- Player: one <audio> in the dock, outside #content ---- */

  const dock = $("#dock");
  const audio = dock && $("audio", dock);
  let current = null; // { id, title, url, show, poster, seconds, sources }
  let state = "idle";
  let seeking = false;

  const clock = (value) => {
    const seconds = Math.max(0, Math.floor(value || 0));
    const minutes = Math.floor(seconds / 60);
    const pad = (number) => String(number).padStart(2, "0");
    return minutes >= 60
      ? `${Math.floor(minutes / 60)}:${pad(minutes % 60)}:${pad(seconds % 60)}`
      : `${minutes}:${pad(seconds % 60)}`;
  };
  const read = (element) => ({
    id: element.dataset.audio,
    title: element.dataset.title,
    url: element.dataset.url,
    show: element.dataset.show || "",
    poster: element.dataset.poster || "",
    seconds: Number(element.dataset.seconds) || 0,
    sources: JSON.parse(element.dataset.sources),
  });
  const positionKey = (id) => `cast-htmx-position-${id}`;
  const savedPosition = (id) => Number(store.get(positionKey(id))) || 0;
  const duration = () => (Number.isFinite(audio.duration) && audio.duration) || current?.seconds || 0;
  // Before the metadata has arrived, the wanted time waits in `pending`.
  let pending = null;
  const position = () => pending ?? audio.currentTime;

  const load = (item, at) => {
    current = item;
    const source = item.sources.find((entry) => audio.canPlayType(entry.type)) || item.sources[0];
    pending = at;
    audio.src = source.src;
    audio.playbackRate = audio.defaultPlaybackRate = rate();
    dock.hidden = false;
    root.toggleAttribute("data-dock", true);
    const link = $("[data-dock-title]", dock);
    link.textContent = item.title;
    link.href = item.url;
    htmx.process(link); // it keeps the address it had when it was processed
    if ("mediaSession" in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: item.title,
        artist: item.show,
        artwork: item.poster ? [{ src: item.poster }] : [],
      });
    }
  };
  const play = () => {
    setState("loading");
    audio.play().catch((error) => {
      // A newer load or pause interrupts play(); only a real failure is worth a message.
      if (error.name !== "AbortError") setState(error.name === "NotAllowedError" ? "paused" : "error");
    });
  };
  const seek = (seconds) => {
    const limit = duration();
    const target = Math.max(0, limit ? Math.min(seconds, limit - 0.1) : seconds);
    if (audio.readyState >= 1) {
      audio.currentTime = target;
      pending = null;
    } else {
      pending = target;
    }
    render();
  };
  const start = (item, at) => {
    if (current?.id !== item.id) load(item, at ?? savedPosition(item.id));
    else if (at !== undefined) seek(at);
    // From here on the saved position counts, not the one chosen before.
    for (const player of $$(`#content [data-audio="${CSS.escape(item.id)}"]`)) delete player.dataset.at;
    play();
  };
  // Where a player that is not running would start: the time chosen on this page, or the saved one.
  const idlePosition = (scope) => (scope.dataset.at === undefined ? savedPosition(scope.dataset.audio) : Number(scope.dataset.at));
  const rate = () => Number(store.get("cast-htmx-rate")) || 1;

  const setState = (value) => {
    state = value;
    render();
  };

  const renderControls = (scope, active) => {
    const at = active ? position() : idlePosition(scope);
    const total = active ? duration() : Number(scope.dataset.seconds) || 0;
    const shown = active ? state : "idle";
    if (scope.dataset.state !== shown) {
      scope.dataset.state = shown;
      for (const button of $$("[data-act=toggle]", scope)) {
        const on = shown === "playing" || shown === "loading";
        button.setAttribute("aria-label", on ? button.dataset.labelPause : button.dataset.labelPlay);
      }
      const failed = $("[data-player-error]", scope);
      if (failed) failed.hidden = shown !== "error";
    }
    const slider = $("[data-seek]", scope);
    if (slider && !(seeking && slider === document.activeElement)) {
      if (total) slider.max = Math.floor(total);
      slider.value = Math.floor(at);
      slider.style.setProperty("--played", `${total ? Math.min(100, (at / total) * 100) : 0}%`);
      slider.setAttribute("aria-valuetext", `${clock(at)} / ${clock(total)}`);
    }
    const time = $("[data-time]", scope);
    if (time) time.textContent = clock(at);
    const left = $("[data-duration]", scope);
    if (left && total) left.textContent = clock(total);
  };

  const render = () => {
    if (!audio) return;
    for (const player of $$("#content [data-audio]")) renderControls(player, player.dataset.audio === current?.id);
    if (current) {
      renderControls(dock, true);
      markChapter();
    }
  };

  const markChapter = () => {
    for (const list of $$("[data-chapters]")) {
      const active = list.dataset.chapters === current?.id && state !== "idle";
      const links = $$("[data-seek-to]", list);
      const now = active ? links.findLast((link) => Number(link.dataset.seekTo) <= position() + 0.5) : null;
      for (const link of links) {
        if (link === now) link.setAttribute("aria-current", "true");
        else link.removeAttribute("aria-current");
      }
    }
  };

  // The episode a time link belongs to: the running one, or the one on its page.
  const playerFor = (element) => {
    const id = element.closest("[data-for-audio]")?.dataset.forAudio;
    return id ? $(`#content [data-audio="${CSS.escape(id)}"]`) : $("#content .player[data-audio]");
  };

  if (audio) {
    let lastSaved = 0;
    audio.addEventListener("loadedmetadata", () => {
      if (pending !== null) {
        audio.currentTime = pending >= audio.duration - 5 ? 0 : pending;
        pending = null;
      }
      render();
    });
    audio.addEventListener("playing", () => setState("playing"));
    audio.addEventListener("waiting", () => setState("loading"));
    audio.addEventListener("pause", () => {
      if (state !== "error") setState("paused");
      savePosition();
    });
    audio.addEventListener("error", () => current && setState("error"));
    audio.addEventListener("ended", () => {
      store.set(positionKey(current.id), null);
      setState("paused");
    });
    audio.addEventListener("timeupdate", () => {
      if (Math.abs(audio.currentTime - lastSaved) > 5) savePosition();
      render();
    });
    const savePosition = () => {
      if (!current || pending !== null || audio.ended) return;
      lastSaved = audio.currentTime;
      if (lastSaved > 5) store.set(positionKey(current.id), String(Math.floor(lastSaved)));
    };
    addEventListener("pagehide", savePosition);

    if ("mediaSession" in navigator) {
      const actions = {
        play,
        pause: () => audio.pause(),
        seekbackward: () => seek(position() - 15),
        seekforward: () => seek(position() + 30),
        seekto: (details) => seek(details.seekTime),
      };
      for (const [name, handler] of Object.entries(actions)) {
        try { navigator.mediaSession.setActionHandler(name, handler); } catch { /* not supported here */ }
      }
    }

    document.addEventListener("click", (event) => {
      const link = event.target.closest("[data-seek-to]");
      if (link && !(event.ctrlKey || event.metaKey || event.shiftKey || event.button)) {
        const player = playerFor(link);
        const at = Number(link.dataset.seekTo);
        // The transcript page has no player of its own; the episode may still be in the dock.
        const running = current && link.closest("[data-for-audio]")?.dataset.forAudio === current.id;
        if (player || running) {
          event.preventDefault();
          event.stopImmediatePropagation();
          start(player ? read(player) : current, at);
        }
        return;
      }
      const button = event.target.closest("[data-act]");
      if (!button) return;
      const scope = button.closest("[data-audio], #dock");
      const inDock = scope === dock;
      const mine = inDock || scope?.dataset.audio === current?.id;
      switch (button.dataset.act) {
        case "toggle":
          if (mine && (state === "playing" || state === "loading")) audio.pause();
          else if (mine && state === "error") {
            const at = position();
            load(current, at);
            play();
          } else if (mine) play();
          else start(read(scope), idlePosition(scope));
          break;
        case "back":
        case "forward": {
          const step = button.dataset.act === "back" ? -15 : 30;
          if (mine) seek(position() + step);
          else setIdlePosition(scope, idlePosition(scope) + step);
          break;
        }
        case "close":
          audio.pause();
          audio.removeAttribute("src");
          audio.load();
          current = null;
          state = "idle";
          pending = null;
          dock.hidden = true;
          root.toggleAttribute("data-dock", false);
          render();
          markChapter();
          break;
      }
    }, true);

    const setIdlePosition = (scope, at) => {
      scope.dataset.at = Math.min(Math.max(0, at), Number(scope.dataset.seconds) || at);
      renderControls(scope, false);
    };

    document.addEventListener("input", (event) => {
      const slider = event.target.closest("[data-seek]");
      if (!slider) return;
      seeking = true;
      const scope = slider.closest("[data-audio], #dock");
      slider.style.setProperty("--played", `${(slider.value / slider.max) * 100}%`);
      $("[data-time]", scope).textContent = clock(slider.value);
    });
    document.addEventListener("change", (event) => {
      const slider = event.target.closest("[data-seek]");
      if (slider) {
        seeking = false;
        const scope = slider.closest("[data-audio], #dock");
        if (scope === dock || scope.dataset.audio === current?.id) seek(Number(slider.value));
        else setIdlePosition(scope, Number(slider.value));
      }
      if (event.target.matches("[data-rate]")) {
        store.set("cast-htmx-rate", event.target.value);
        audio.playbackRate = audio.defaultPlaybackRate = Number(event.target.value);
        for (const select of $$("[data-rate]")) select.value = event.target.value;
      }
    });
  }

  /* ---- Gallery ---- */

  const lightbox = $("#lightbox");
  let opener = null;
  if (lightbox) {
    document.addEventListener("htmx:beforeRequest", (event) => {
      const link = event.detail.elt;
      if (!link.matches("[data-gallery]")) return;
      opener = link;
      lightbox.replaceChildren();
      lightbox.showModal();
    });
    // The original picture is one click away when the enlarged view cannot load.
    for (const name of ["htmx:responseError", "htmx:sendError"]) {
      document.addEventListener(name, (event) => {
        if (event.detail.target !== lightbox) return;
        lightbox.close();
        if (event.detail.elt.href) location.assign(event.detail.elt.href);
      });
    }
    document.addEventListener("htmx:afterSwap", (event) => {
      if (event.detail.target !== lightbox) return;
      const shown = $("[data-gallery-index]", lightbox);
      if (!shown) return;
      const thumb = $$(`[data-gallery="${CSS.escape(shown.dataset.galleryId)}"]`)[Number(shown.dataset.galleryIndex)];
      if (!thumb) return;
      opener = thumb;
      const caption = $("[data-caption]", lightbox);
      caption.textContent = thumb.dataset.captionText || "";
      caption.hidden = !caption.textContent;
      ($(`[data-step="${lightbox.dataset.lastStep || "next"}"]:not([disabled])`, lightbox) || $("[data-close]", lightbox)).focus();
    });
    lightbox.addEventListener("click", (event) => {
      const step = event.target.closest("[data-step]");
      if (step) lightbox.dataset.lastStep = step.dataset.step;
      if (event.target === lightbox || event.target.closest("[data-close]")) lightbox.close();
    });
    // On the document: while the next picture loads, the focus is nowhere.
    document.addEventListener("keydown", (event) => {
      if (!lightbox.open) return;
      const step = { ArrowLeft: "previous", ArrowRight: "next" }[event.key];
      if (step) $(`[data-step=${step}]:not([disabled])`, lightbox)?.click();
    });
    lightbox.addEventListener("close", () => {
      lightbox.replaceChildren();
      opener?.focus();
    });
  }

  /* ---- Comments: replies, and changing one's own ---- */

  const setReply = (form, id, name) => {
    form.elements.parent.value = id;
    const note = $("[data-reply-note]", form);
    note.hidden = !id;
    if (id) $("[data-reply-name]", note).textContent = name;
  };

  document.addEventListener("click", async (event) => {
    const reply = event.target.closest("[data-reply]");
    const form = $("#comment-form");
    if (reply && form?.elements.parent) {
      event.preventDefault();
      setReply(form, reply.dataset.reply, reply.dataset.name);
      form.scrollIntoView({ block: "center" });
      ($("input[name=name]", form)?.value === "" ? $("input[name=name]", form) : form.elements.comment).focus({ preventScroll: true });
    } else if (event.target.closest("[data-reply-cancel]")) {
      event.preventDefault();
      setReply(form, "", "");
      form.elements.comment.focus();
    }
    const edit = event.target.closest("[data-edit]");
    if (edit) $(`#edit-${CSS.escape(edit.dataset.edit)}`).hidden = !$(`#edit-${CSS.escape(edit.dataset.edit)}`).hidden;
    const remove = event.target.closest("[data-delete]");
    if (remove && confirm(remove.dataset.confirm)) {
      await changeComment(remove.dataset.action, { comment_id: remove.dataset.delete }, remove);
    }
  });
  document.addEventListener("submit", async (event) => {
    if (!event.target.matches("[data-edit-form]")) return;
    event.preventDefault();
    await changeComment(event.target.action, new FormData(event.target), event.target);
  });

  // django-cast answers these two with JSON; the list then comes from the server again.
  const changeComment = async (url, fields, element) => {
    const body = fields instanceof FormData ? fields : new FormData();
    if (!(fields instanceof FormData)) for (const [name, value] of Object.entries(fields)) body.set(name, value);
    const token = $("[name=csrfmiddlewaretoken]", element.closest(".comment")).value;
    let ok = false;
    try {
      const response = await fetch(url, {
        method: "POST",
        body,
        headers: { "X-CSRFToken": token, "X-Requested-With": "XMLHttpRequest" },
      });
      ok = response.ok && (await response.json()).success;
    } catch { /* reported below */ }
    if (ok) {
      const typed = $("#comment-form");
      const replyTo = typed && $("[data-reply-name]", typed).textContent;
      await htmx.ajax("GET", location.href, { source: "#comments", target: "#comments", select: "#comments", swap: "outerHTML" });
      // The answer brings an empty form; what the reader had begun to write stays.
      const form = $("#comment-form");
      if (!typed || !form) return;
      for (const field of $$("input:not([type=hidden]), textarea", typed)) form.elements[field.name].value = field.value;
      const parent = typed.elements.parent?.value;
      if (parent && document.getElementById(`c${parent}`)) setReply(form, parent, replyTo);
    } else {
      const note = element.closest(".comment").querySelector("[data-change-error]");
      note.hidden = false;
    }
  };

  // The stock comment view answers mistakes with a page of its own. Show them at the form instead.
  document.addEventListener("htmx:beforeSwap", (event) => {
    const { target, xhr } = event.detail;
    const elt = event.detail.requestConfig.elt;
    if (target?.id !== "comments" || elt.id !== "comment-form") return;
    const errors = $("[data-form-errors]", elt);
    if (xhr.status < 400 && xhr.responseText.includes('id="comments"')) return;
    event.detail.shouldSwap = false;
    const page = new DOMParser().parseFromString(xhr.responseText, "text/html");
    const found = $$(".errorlist li", page).map((item) => item.textContent.trim());
    errors.textContent = found.join(" ") || (xhr.status === 429 ? errors.dataset.labelLimit : errors.dataset.labelFailed);
    errors.hidden = false;
  });
  document.addEventListener("htmx:sendError", (event) => {
    if (event.detail.elt.id !== "comment-form") return;
    const errors = $("[data-form-errors]", event.detail.elt);
    errors.textContent = errors.dataset.labelFailed;
    errors.hidden = false;
  });

  // Without any text in the answer (another theme, no transcript) the link to the transcript stays.
  document.addEventListener("htmx:beforeSwap", (event) => {
    const { target, xhr } = event.detail;
    if (target?.matches(".transcript-body") && !xhr.responseText.includes('class="turns"')) event.detail.shouldSwap = false;
  });

  /* ---- Copy and share ---- */

  document.addEventListener("click", async (event) => {
    const copy = event.target.closest("[data-copy]");
    const share = event.target.closest("[data-share]");
    if (share) navigator.share({ title: share.dataset.title, url: share.dataset.share }).catch(() => {});
    if (!copy) return;
    const label = $("[data-copy-label]", copy) || copy;
    const before = copy.dataset.before || label.textContent;
    copy.dataset.before = before;
    try {
      await navigator.clipboard.writeText(copy.dataset.copy);
      label.textContent = copy.dataset.labelCopied;
    } catch {
      label.textContent = copy.dataset.labelFailed;
    }
    setTimeout(() => (label.textContent = before), 2000);
  });

  /* ---- Every new part of a page ---- */

  const prepare = () => {
    applyAppearance();
    for (const button of $$("[data-share][hidden]")) button.hidden = !navigator.share;
    if (!audio) return;
    for (const select of $$("[data-rate]")) select.value = String(rate());
    const wanted = Number(new URLSearchParams(location.search).get("t"));
    const own = $("#content section.player:not([data-prepared])");
    if (own) {
      own.dataset.prepared = "";
      if (wanted > 0) own.dataset.at = wanted;
    }
    render();
  };
  prepare();
})();
