/*
 * <cast-gallery>: links to pictures open on the whole screen, with arrow keys, swipes and captions.
 * Works around any list of links to pictures:
 *
 *   <cast-gallery><a href="large.jpg"><img src="small.jpg" alt="A cat"></a> …</cast-gallery>
 *
 * A link may offer more files: data-srcset, data-avif (a srcset too), data-width and data-height.
 * The caption is the <figcaption> beside the link. Looks: --cast-gallery-paper, -ink, -entry.
 */

const TEXTS = {
  "en": { "gallery": "Image gallery", "previous": "Previous", "next": "Next", "close": "Close" },
  "de": { "gallery": "Bildergalerie", "previous": "Zurück", "next": "Weiter", "close": "Schließen" }
};

const STYLE = /* css */ `
  :host { display: block }
  dialog { --paper: var(--cast-gallery-paper, #10173a); --ink: var(--cast-gallery-ink, #a9b9ff); --entry: var(--cast-gallery-entry, #e8ecff); width: 100vw; max-width: none; height: 100dvh; max-height: none; box-sizing: border-box; margin: 0; padding: 0; background: var(--paper); border: 0; color: var(--entry); color-scheme: dark }
  dialog[open] { display: grid; grid-template-rows: minmax(0, 1fr) auto auto }
  .picture { touch-action: pan-y pinch-zoom; position: relative; min-height: 0 }
  /* Out of the flow, so that its limit is the box and not its own height. */
  img { position: absolute; inset: 0; margin: auto; max-width: 100%; max-height: 100%; width: auto; height: auto; object-fit: contain }
  p { overflow-wrap: anywhere; margin: 0; padding: .6rem clamp(1rem, 4vw, 4rem); font: 1.0625rem/1.4 var(--cast-entry-font, "Vordruck Entry", Georgia, serif) }
  p:empty { display: none }
  .controls { display: flex; border-top: 1px solid var(--ink) }
  button { flex: 1; min-height: 3.5rem; margin: 0; padding: .5rem; background: none; border: solid var(--ink); border-width: 0 0 0 1px; color: var(--entry); font: 1.0625rem/1.2 var(--cast-label-font, "Vordruck Label", "Arial Narrow", Arial, sans-serif); cursor: pointer }
  button:first-child { border-left: 0 }
  button:hover:enabled { background: #0008 }
  button:disabled { color: var(--ink); cursor: default }
  button:focus-visible { outline: 3px solid var(--entry); outline-offset: -4px }
`;

class CastGallery extends HTMLElement {
  #dialog;
  #index = 0;
  #startX = null;

  connectedCallback() {
    this.addEventListener("click", this);
    if (this.shadowRoot) return;
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(STYLE);
    const root = this.attachShadow({ mode: "open" });
    root.adoptedStyleSheets = [sheet];
    root.innerHTML = "<slot></slot>";
  }

  disconnectedCallback() {
    this.removeEventListener("click", this);
    this.#dialog?.close();
  }

  get links() { return [...this.querySelectorAll("a[href]")].filter((link) => link.querySelector("img")); }

  handleEvent(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    const index = this.links.indexOf(event.target.closest("a"));
    if (index < 0) return;
    event.preventDefault();
    this.show(index);
  }

  /** Open the picture with this number. */
  show(index) {
    const { links } = this;
    if (!links[index]) return;
    this.#index = index;
    const dialog = (this.#dialog ??= this.#build());
    const [picture, caption] = [dialog.querySelector(".picture"), dialog.querySelector("p")];
    picture.replaceChildren(this.#picture(links[index]));
    caption.textContent = links[index].closest("figure")?.querySelector("figcaption")?.textContent.trim() ?? "";
    const [previous, next] = dialog.querySelectorAll("button");
    const stepped = this.shadowRoot.activeElement;
    previous.disabled = index === 0;
    next.disabled = index === links.length - 1;
    if (!dialog.open) {
      dialog.showModal();
      // On the document: after a click on the picture nothing in the dialog has the focus.
      document.addEventListener("keydown", this.#onKey);
    }
    // The button that brought us to the end is off now; the keyboard goes on with the other one.
    if (!stepped || stepped.disabled) (next.disabled ? (previous.disabled ? dialog.querySelector("[data-close]") : previous) : next).focus();
    // The next one is there when it is wanted.
    if (links[index + 1]) this.#picture(links[index + 1]);
  }

  #step(by) {
    if (this.links[this.#index + by]) this.show(this.#index + by);
  }

  #onKey = (event) => {
    if (event.key === "ArrowLeft") this.#step(-1);
    if (event.key === "ArrowRight") this.#step(1);
  };

  #picture(link) {
    const picture = document.createElement("picture");
    const { avif, srcset, width, height } = link.dataset;
    if (avif) picture.append(Object.assign(document.createElement("source"), { type: "image/avif", sizes: "100vw", srcset: avif }));
    const image = document.createElement("img");
    image.alt = link.querySelector("img").alt;
    if (width) image.width = width;
    if (height) image.height = height;
    picture.append(image);
    image.sizes = "100vw";
    if (srcset) image.srcset = srcset;
    image.src = link.href;
    return picture;
  }

  #build() {
    const texts = TEXTS[this.closest("[lang]")?.lang.slice(0, 2)] ?? TEXTS.en;
    const dialog = document.createElement("dialog");
    dialog.setAttribute("aria-label", texts.gallery);
    dialog.innerHTML = '<div class="picture"></div><p></p><div class="controls"><button type="button"></button><button type="button"></button><button type="button" data-close></button></div>';
    const [previous, next, close] = dialog.querySelectorAll("button");
    previous.textContent = texts.previous;
    next.textContent = texts.next;
    close.textContent = texts.close;
    previous.addEventListener("click", () => this.#step(-1));
    next.addEventListener("click", () => this.#step(1));
    close.addEventListener("click", () => dialog.close());
    dialog.addEventListener("pointerdown", (event) => (this.#startX = event.pointerType === "touch" ? event.clientX : null));
    dialog.addEventListener("pointerup", (event) => {
      const moved = this.#startX === null ? 0 : event.clientX - this.#startX;
      if (Math.abs(moved) > 50) this.#step(moved > 0 ? -1 : 1);
    });
    dialog.querySelector(".picture").addEventListener("click", (event) => event.target === event.currentTarget && dialog.close());
    // Clicks in here are not clicks on the links outside.
    dialog.addEventListener("click", (event) => event.stopPropagation());
    dialog.addEventListener("close", () => {
      document.removeEventListener("keydown", this.#onKey);
      dialog.querySelector(".picture").replaceChildren();
      this.links[this.#index]?.focus();
    });
    this.shadowRoot.append(dialog);
    return dialog;
  }
}

if (!customElements.get("cast-gallery")) customElements.define("cast-gallery", CastGallery);
