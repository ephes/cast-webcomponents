/*
 * <cast-stamp office="Python Podcast"><time datetime="2026-12-20">20 Dec 2026</time></cast-stamp>:
 * a received stamp around any short text. Looks: --cast-stamp, --cast-label-font, --cast-stamp-turn.
 */

const STAMP = /* html */ `
  <link rel="stylesheet" href="%css%">
  <span class="frame" part="frame"><span class="office" part="office" aria-hidden="true">%office%</span><slot></slot></span>
`;

class CastStamp extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot) return; // Django has put it into the page
    const root = this.attachShadow({ mode: "open" });
    root.innerHTML = STAMP.replace("%css%", new URL("stamp.css", import.meta.url).href).replace("%office%", "");
    root.querySelector(".office").textContent = this.getAttribute("office") || "";
  }
}

if (!customElements.get("cast-stamp")) customElements.define("cast-stamp", CastStamp);
