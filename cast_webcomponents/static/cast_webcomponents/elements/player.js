/*
 * <cast-player>: the player of one recording. Works on any page:
 *
 *   <script type="module" src="…/cast_webcomponents/elements/player.js"></script>
 *   <cast-player heading="Python 3.8" show="Python Podcast" href="/show/python-3-8/" seconds="4763">
 *     <audio controls preload="none" src="episode.mp3"></audio>
 *   </cast-player>
 *
 * The <audio> inside names the files and is what readers without a script get.
 *
 *   heading, show, href, poster, seconds   what is played; all optional
 *   key            the same recording has the same key on every page (default: its first file)
 *   compact        only the play button
 *   bare           without the line with show and heading, for pages that have them already
 *   from-address   begin at ?t=<seconds> of the page's address
 *   state          set by the element: idle, loading, playing, paused or error
 *
 * <cast-dock>: a bar at the bottom of the window with whatever is playing. Optional. All players
 * of a page share one <audio>, so moving a player, or taking it out of the page, does not stop it.
 *
 * Looks: --cast-paper, --cast-ink, --cast-entry, --cast-blank, --cast-stamp, --cast-label-font,
 * --cast-entry-font, and ::part(play), ::part(track), ::part(skip), ::part(rate), ::part(title).
 */

// Django reads these two constants as well: it renders the same markup into the page, see
// cast_webcomponents/elements.py. So the texts have to be JSON.
const TEXTS = {
  "en": {
    "play": "Play",
    "playThis": "Play {heading}",
    "pause": "Pause",
    "pauseThis": "Pause {heading}",
    "position": "Position",
    "back": "Back 15 seconds",
    "forward": "Forward 30 seconds",
    "speed": "Speed",
    "playing": "In the player",
    "close": "Close the player",
    "error": "The audio could not be loaded. Press play to try again."
  },
  "de": {
    "play": "Abspielen",
    "playThis": "{heading} abspielen",
    "pause": "Pause",
    "pauseThis": "{heading} anhalten",
    "position": "Position",
    "back": "15 Sekunden zurück",
    "forward": "30 Sekunden vor",
    "speed": "Tempo",
    "playing": "Im Player",
    "close": "Player schließen",
    "error": "Die Aufnahme konnte nicht geladen werden. Abspielen versucht es noch einmal."
  }
};

const PLAYER = /* html */ `
  <link rel="stylesheet" href="%css%">
  <div class="title" part="title"><span class="label">%show%</span><a href="%href%">%heading%</a></div>
  <div class="controls">
    <button type="button" class="play" part="play" data-act="toggle" aria-label="%play%"></button>
    <div class="track" part="track">
      <span data-time>0:00</span>
      <input type="range" data-seek min="0" max="%max%" step="1" value="0" aria-label="%position%" autocomplete="off">
      <span data-duration>%duration%</span>
    </div>
    <button type="button" class="skip" part="skip" data-act="back" aria-label="%back%">−15</button>
    <button type="button" class="skip" part="skip" data-act="forward" aria-label="%forward%">+30</button>
    <label class="rate" part="rate"><span class="label">%speed%</span>
      <select data-rate autocomplete="off">
        <option value="0.75">0.75×</option>
        <option value="1" selected>1×</option>
        <option value="1.25">1.25×</option>
        <option value="1.5">1.5×</option>
        <option value="1.75">1.75×</option>
        <option value="2">2×</option>
      </select>
    </label>
  </div>
  <p class="error" role="alert" hidden>%error%</p>
  <slot></slot>
`;

const COMPACT = /* html */ `
  <link rel="stylesheet" href="%css%">
  <div class="controls"><button type="button" class="play" part="play" data-act="toggle" aria-label="%playThis%"></button></div>
  <slot></slot>
`;

const CLOSE = '<button type="button" class="close" part="close" data-act="close" aria-label="%close%">×</button>';

// A page that has the stylesheet already may know it under a name with a hash.
const CSS = document.querySelector('link[href*="/elements/player."]')?.href ?? new URL("player.css", import.meta.url).href;
const FONTS = [["Vordruck Entry", "vordruck-entry.woff2"], ["Vordruck Label", "vordruck-label.woff2"]];

const store = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* private mode */ }
  },
};
const positionKey = (key) => `cast-position-${key}`;
const savedPosition = (key) => Number(store.get(positionKey(key))) || 0;
const savedRate = () => Number(store.get("cast-rate")) || 1;

const clock = (value) => {
  const seconds = Math.max(0, Math.floor(value || 0));
  const minutes = Math.floor(seconds / 60);
  const pad = (number) => String(number).padStart(2, "0");
  return minutes >= 60
    ? `${Math.floor(minutes / 60)}:${pad(minutes % 60)}:${pad(seconds % 60)}`
    : `${minutes}:${pad(seconds % 60)}`;
};
const escape = (text) => String(text).replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
const fill = (markup, values) =>
  markup.replace(/\n\s*/g, "").replace(/%(\w+)%/g, (match, name) => escape(values[name] ?? ""));

// Safari gives up on a broken connection without an "error", and may even say "playing" then. So many
// milliseconds in which no data comes and the recording stands still count as one.
const PATIENCE = 20000;
// Or it says "ended" where the data ends. So many seconds before the real end that is a broken line too.
const ENDING = 15;
// The first seconds are the beginning, no place worth remembering.
const BEGINNING = 5;

/* ---- The deck: one <audio> for all players of a page. Tells them with a "change" event. ---- */

class Deck extends EventTarget {
  audio = new Audio();
  item = null; // { key, heading, href, show, poster, seconds, sources }
  state = "idle";
  // Before the metadata has arrived, the wanted time waits here.
  #pending = null;
  // The files to try if the present one fails. None once it has played: then the reader decides.
  #others = [];
  // The longest duration the browser has told of the file: Safari cuts it down when the line breaks.
  #length = 0;
  #timer;
  #saved = 0;

  constructor() {
    super();
    const { audio } = this;
    audio.preload = "none";
    const on = (name, listener) => audio.addEventListener(name, listener);
    on("durationchange", () => {
      if (Number.isFinite(audio.duration)) this.#length = Math.max(this.#length, audio.duration);
    });
    on("loadedmetadata", () => {
      if (this.#pending !== null) {
        audio.currentTime = this.#pending >= audio.duration - 5 ? 0 : this.#pending;
        this.#pending = null;
      }
      this.#changed();
    });
    on("playing", () => {
      this.#others = [];
      this.#changed("playing");
    });
    on("waiting", () => this.#changed("loading"));
    on("pause", () => {
      this.#save();
      this.#changed(this.state === "error" ? "error" : "paused");
    });
    on("progress", () => this.#wait());
    on("error", () => this.item && this.#fail());
    on("ended", () => {
      if (!this.#finished) {
        this.#others = [];
        return this.#fail();
      }
      store.set(positionKey(this.item.key), null);
      this.#changed("paused");
    });
    on("timeupdate", () => {
      if (Math.abs(audio.currentTime - this.#saved) > 5) this.#save();
      this.#changed();
    });
    addEventListener("pagehide", () => this.#save());
    const actions = {
      play: () => this.play(),
      pause: () => audio.pause(),
      seekbackward: () => this.seek(this.position - 15),
      seekforward: () => this.seek(this.position + 30),
      seekto: (details) => this.seek(details.seekTime),
    };
    for (const [name, handler] of Object.entries(actions)) {
      try { navigator.mediaSession.setActionHandler(name, handler); } catch { /* not supported here */ }
    }
  }

  get position() { return this.#pending ?? this.audio.currentTime; }
  get duration() { return this.#length || this.item?.seconds || 0; }
  get running() { return this.state === "playing" || this.state === "loading"; }
  get #finished() {
    const length = Math.min(this.duration, this.item?.seconds || Infinity);
    return this.audio.ended && this.audio.currentTime >= length - ENDING;
  }

  start(item, at) {
    if (this.item?.key !== item.key) {
      this.#load(item, at ?? savedPosition(item.key));
      this.#forget(at);
    } else if (at !== undefined) {
      this.seek(at);
    }
    this.play();
  }

  play() {
    if (this.state === "error") this.#load(this.item, this.position);
    // While it runs, no "playing" event would come to end the loading.
    if (this.audio.paused) this.#changed("loading");
    this.audio.play().catch((error) => {
      // A newer load or pause interrupts play(), and a file that fails has its "error" event.
      if (error.name === "NotAllowedError") this.#changed("paused");
    });
  }

  seek(seconds) {
    const limit = this.duration;
    const target = Math.max(0, limit ? Math.min(seconds, limit - 0.1) : seconds);
    // After a failure only the next try knows the whole file again.
    if (this.audio.readyState >= 1 && this.state !== "error") {
      this.audio.currentTime = target;
      this.#pending = null;
    } else {
      this.#pending = target;
    }
    this.#forget(target);
    this.#changed();
  }

  setRate(rate) {
    store.set("cast-rate", rate);
    this.audio.playbackRate = this.audio.defaultPlaybackRate = rate;
    this.#changed();
  }

  close() {
    this.audio.pause();
    this.#save();
    this.item = null;
    this.#pending = null;
    this.audio.removeAttribute("src");
    this.audio.load();
    this.#changed("idle");
  }

  #load(item, at) {
    this.#save();
    this.item = item;
    const playable = item.sources.filter((entry) => !entry.type || this.audio.canPlayType(entry.type));
    this.#open(playable.length ? playable : item.sources, at);
    this.audio.playbackRate = this.audio.defaultPlaybackRate = savedRate();
    if ("mediaSession" in navigator) {
      navigator.mediaSession.metadata = new MediaMetadata({
        title: item.heading,
        artist: item.show,
        artwork: item.poster ? [{ src: item.poster }] : [],
      });
    }
  }

  #open([source, ...others], at) {
    this.#others = others;
    this.#pending = at;
    this.#length = 0;
    this.audio.src = source.src;
  }

  #fail() {
    if (this.#others.length) {
      this.#open(this.#others, this.position);
      if (this.running) this.play();
    } else {
      this.#changed("error");
      // Otherwise it would go on by itself if the data came after all.
      this.audio.pause();
    }
  }

  #wait() {
    clearTimeout(this.#timer);
    if (!this.running) return;
    const { currentTime } = this.audio;
    this.#timer = setTimeout(() => (this.audio.currentTime === currentTime ? this.#fail() : this.#wait()), PATIENCE);
  }

  #save() {
    if (!this.item || this.#pending !== null || this.#finished) return;
    this.#saved = this.audio.currentTime;
    if (this.#saved > BEGINNING) store.set(positionKey(this.item.key), String(Math.floor(this.#saved)));
  }

  // Who goes back to the beginning does not want to return to the old place. A recording that only
  // loads is there for a moment as well, so this is not for #save() to decide.
  #forget(at) {
    if (this.item && at <= BEGINNING) store.set(positionKey(this.item.key), null);
  }

  #changed(state = this.state) {
    this.state = state;
    this.#wait();
    this.dispatchEvent(new Event("change"));
  }
}

// Shared with timeline.js, and with a second copy of this file on the same page.
const deck = (globalThis[Symbol.for("cast.deck")] ??= new Deck());

/* ---- What player and dock have in common ---- */

class Transport extends HTMLElement {
  #seeking = false;
  #listener = () => this.render();
  // A slider that is back where it was tells no "change". One that has moved tells it first.
  #release = () => setTimeout(() => {
    if (!this.#seeking) return;
    this.#letGo();
    this.render();
  });
  #language = "";
  texts = TEXTS.en;

  connectedCallback() {
    if (!this.#language) {
      const language = (this.closest("[lang]")?.lang || navigator.language).slice(0, 2);
      this.#language = language in TEXTS ? language : "en";
      this.texts = TEXTS[this.#language];
      // Django has usually put the shadow root into the page already.
      if (!this.shadowRoot) this.attachShadow({ mode: "open" }).innerHTML = this.markup();
      this.#listen(this.shadowRoot);
      for (const [family, file] of FONTS) {
        if (![...document.fonts].some((font) => font.family.replace(/["']/g, "") === family)) {
          document.fonts.add(new FontFace(family, `url("${new URL(`../fonts/${file}`, import.meta.url)}")`, { display: "swap" }));
        }
      }
    }
    deck.addEventListener("change", this.#listener);
    this.render();
  }

  disconnectedCallback() {
    deck.removeEventListener("change", this.#listener);
  }

  #letGo() {
    this.#seeking = false;
    for (const name of ["pointerup", "pointercancel"]) removeEventListener(name, this.#release);
  }

  $(selector) { return this.shadowRoot.querySelector(selector); }

  #listen(root) {
    root.addEventListener("click", (event) => {
      const act = event.target.closest("[data-act]")?.dataset.act;
      if (act === "toggle") this.toggle();
      else if (act === "back") this.moveTo(this.position - 15);
      else if (act === "forward") this.moveTo(this.position + 30);
      else if (act === "close") deck.close();
    });
    root.addEventListener("input", ({ target }) => {
      if (!target.matches("[data-seek]")) return;
      if (!this.#seeking) {
        this.#seeking = true;
        for (const name of ["pointerup", "pointercancel"]) addEventListener(name, this.#release);
      }
      target.style.setProperty("--played", `${(target.value / target.max) * 100}%`);
      this.$("[data-time]").textContent = clock(target.value);
    });
    root.addEventListener("change", ({ target }) => {
      if (target.matches("[data-seek]")) {
        const seconds = Number(target.value);
        this.#letGo();
        this.moveTo(seconds);
      } else if (target.matches("[data-rate]")) {
        deck.setRate(Number(target.value));
      }
    });
  }

  render() {
    const state = this.active ? deck.state : "idle";
    if (this.getAttribute("state") !== state) {
      this.setAttribute("state", state);
      const label = this.texts[(state === "playing" || state === "loading" ? "pause" : "play") + (this.compact ? "This" : "")];
      this.$("[data-act=toggle]").setAttribute("aria-label", label.replace("{heading}", this.heading));
      const failed = this.$(".error");
      if (failed) failed.hidden = state !== "error";
    }
    const slider = this.$("[data-seek]");
    if (!slider) return;
    const { position, duration } = this;
    if (!this.#seeking) {
      if (duration) slider.max = Math.floor(duration);
      slider.value = Math.floor(position);
      slider.style.setProperty("--played", `${duration ? Math.min(100, (position / duration) * 100) : 0}%`);
      slider.setAttribute("aria-valuetext", `${clock(position)} / ${clock(duration)}`);
      this.$("[data-time]").textContent = clock(position);
    }
    if (duration) this.$("[data-duration]").textContent = clock(duration);
    this.$("[data-rate]").value = String(savedRate());
  }
}

/* ---- <cast-player> ---- */

class CastPlayer extends Transport {
  // The place chosen on this page before the recording runs; the saved one counts otherwise.
  #at;
  #placed = false;

  connectedCallback() {
    // Only once: the element may leave the page and come back when the listener is somewhere else.
    if (!this.#placed && this.hasAttribute("from-address")) {
      const at = Number(new URLSearchParams(location.search).get("t") || NaN);
      if (at >= 0) this.#at = at;
    }
    if (this.active) {
      // The reader has followed a link to a place in what is already in the player.
      if (!this.#placed && this.#at !== undefined) deck.seek(this.#at);
      this.#at = undefined;
    }
    this.#placed = true;
    super.connectedCallback();
  }

  get key() { return this.getAttribute("key") || this.sources[0]?.src || ""; }
  get compact() { return this.hasAttribute("compact"); }
  get heading() { return this.getAttribute("heading") || ""; }
  get sources() {
    const own = this.querySelector("audio");
    const found = own ? (own.src ? [own] : [...own.querySelectorAll("source")]) : [];
    return found.map(({ src, type }) => ({ src, type: type || "" }));
  }
  get item() {
    const { key, heading, sources } = this;
    const href = this.getAttribute("href") || "";
    const poster = this.getAttribute("poster") || "";
    return { key, heading, sources, href, poster, show: this.getAttribute("show") || "", seconds: this.seconds };
  }
  get seconds() { return Number(this.getAttribute("seconds")) || 0; }
  get active() { return deck.item !== null && deck.item.key === this.key; }
  get position() { return this.active ? deck.position : this.#at ?? savedPosition(this.key); }
  get duration() { return this.active ? deck.duration : this.seconds; }

  markup() {
    const { texts, heading, seconds } = this;
    return fill(this.compact ? COMPACT : PLAYER, {
      ...texts,
      playThis: texts.playThis.replace("{heading}", heading),
      css: CSS,
      heading,
      show: this.getAttribute("show"),
      href: this.getAttribute("href") || "#",
      max: seconds || 1,
      duration: seconds ? clock(seconds) : "",
    });
  }

  toggle() {
    if (this.active && deck.running) deck.audio.pause();
    else if (this.active) deck.play();
    else this.play();
  }

  /** Play from the given second, or from where the listener was. */
  play(at = this.active ? undefined : this.position) {
    deck.start(this.item, at);
    // From here on the saved position counts.
    this.#at = undefined;
  }

  pause() {
    if (this.active) deck.audio.pause();
  }

  moveTo(seconds) {
    if (this.active) {
      deck.seek(seconds);
    } else {
      this.#at = Math.min(Math.max(0, seconds), this.seconds || seconds);
      this.render();
    }
  }
}

/* ---- <cast-dock> ---- */

class CastDock extends Transport {
  compact = false;
  get heading() { return deck.item?.heading || ""; }
  get active() { return deck.item !== null; }
  get position() { return deck.position; }
  get duration() { return deck.duration; }

  markup() {
    const { texts } = this;
    return fill(PLAYER.replace("<slot></slot>", CLOSE), { ...texts, css: CSS, show: texts.playing, max: 1 });
  }

  toggle() {
    if (deck.running) deck.audio.pause();
    else deck.play();
  }

  moveTo(seconds) { deck.seek(seconds); }

  render() {
    const { item } = deck;
    this.hidden = !item;
    // So the page can leave room for the bar.
    document.documentElement.toggleAttribute("data-dock", Boolean(item));
    if (item) {
      const link = this.$(".title a");
      link.textContent = item.heading;
      link.href = item.href || "#";
    }
    super.render();
  }
}

if (!customElements.get("cast-player")) customElements.define("cast-player", CastPlayer);
if (!customElements.get("cast-dock")) customElements.define("cast-dock", CastDock);
