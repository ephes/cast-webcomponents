/*
 * <cast-timeline for="KEY">: links with ?t=<seconds> in it jump to their place in the recording of
 * the <cast-player key="KEY"> on the page, or of whatever plays under that key. The link of the
 * place that is playing carries aria-current. Needs player.js; without it the links are links.
 *
 *   <cast-timeline for="42"><ol><li><a href="?t=75">1:15 News</a></li></ol></cast-timeline>
 */

class CastTimeline extends HTMLElement {
  #links = [];
  #now = null;
  #listener = () => this.#mark();

  connectedCallback() {
    this.#links = [...this.querySelectorAll("a[href*='t=']")]
      .map((link) => ({ link, at: Number.parseFloat(link.dataset.at ?? new URL(link.href).searchParams.get("t")) }))
      .filter(({ at }) => Number.isFinite(at));
    this.addEventListener("click", this);
    // A module of its own may come before the player's.
    customElements.whenDefined("cast-player").then(() => {
      if (!this.isConnected) return;
      this.#deck?.addEventListener("change", this.#listener);
      this.#mark();
    });
  }

  disconnectedCallback() {
    this.removeEventListener("click", this);
    this.#deck?.removeEventListener("change", this.#listener);
  }

  get #deck() { return globalThis[Symbol.for("cast.deck")]; }
  get #running() { return this.#deck?.item?.key === this.getAttribute("for"); }

  handleEvent(event) {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.button) return;
    const found = this.#links.find(({ link }) => link === event.target.closest("a"));
    if (!found || !this.#deck) return;
    const player = document.querySelector(`cast-player[key="${CSS.escape(this.getAttribute("for"))}"]`);
    if (player) player.play(found.at);
    else if (this.#running) this.#deck.start(this.#deck.item, found.at);
    else return; // the link leads to a page with the player
    event.preventDefault();
  }

  #mark() {
    const position = this.#running && this.#deck.state !== "idle" ? this.#deck.position + 0.5 : -1;
    const now = this.#links.findLast(({ at }) => at <= position)?.link ?? null;
    if (now === this.#now) return;
    this.#now?.removeAttribute("aria-current");
    now?.setAttribute("aria-current", "true");
    this.#now = now;
  }
}

if (!customElements.get("cast-timeline")) customElements.define("cast-timeline", CastTimeline);
