import { h } from "./dom.ts";

/** A YouTube video in the page. It comes from YouTube's address that sets no cookies before the video is played, and only loads when it's near. */
export function video(id: string, title: string): HTMLElement {
  return h("div", { class: "video" }, h("iframe", { src: `https://www.youtube-nocookie.com/embed/${id}?rel=0`, title, loading: "lazy", allow: "autoplay; encrypted-media; fullscreen; picture-in-picture", referrerpolicy: "strict-origin-when-cross-origin" }));
}
