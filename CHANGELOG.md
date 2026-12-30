# Changelog

## 0.0.1 (unreleased)

- First version of the theme: post list with search, filters and paging, posts
  with galleries and code, podcast episodes with chapters and transcript, the
  transcript, subscribe, newsletter, theme chooser and error pages.
- Custom elements that also work on other pages: `cast-player`, `cast-dock`,
  `cast-timeline`, `cast-gallery` and `cast-stamp`. Episode pages offer the code
  to put their player elsewhere.
- One player for the whole site that keeps running between pages. A link to a
  time (`?t=`) moves it there as well if that episode is already running, but going
  back to a page with such a link does not. Whoever goes back to the beginning, also
  with `?t=0`, starts there the next time instead of at the place saved before.
- If an audio file is missing or damaged, the player goes on with the next format
  at the same place. If none can be played, or the connection breaks later, it
  says so, and play tries again from where it stopped. This also happens after
  20 seconds without any data, and when Safari reports a broken connection as the
  end of the recording: the player no longer forgets the place then.
- Going to the next page keeps the keyboard's place, and the address and
  description in the head are those of the page that is shown. A slow page
  announces itself with a line at the top.
- The title in the bar at the bottom leads to the player. If that is on the same
  page, the page stays as it is, with a comment one has begun to write.
- Menus and the lists of filters close with Escape and with a click beside them.
- The search button goes to the results where they begin below the screen, as on
  a phone.
- Pictures, videos and embedded pages below the first screen load when the
  reader gets near them. Embedded pages without a title get one with the
  name of the site they come from.
- Comments with replies, and changing and deleting one's own. What is written while
  a comment is being sent or a change is being saved stays in its form, and a
  comment can also be sent from a page that has been open for hours. Whoever goes
  to another page before the answer comes finds the right comments on both.
- The filter by month begins with the newest month, in whichever order django-cast
  lists them.
- Light and dark appearance, English and German.
- Reading, searching, filtering, commenting and listening work without
  JavaScript.
- The list keeps working when the media storage does not answer while a size of
  the cover is still missing: it shows the other size, or no cover.
- Very long words in names, titles, tags, categories, chapters and captions
  break, so no page can be moved sideways and nothing is cut off.
- Recordings inside a text have the same form as those of an episode, the
  transcript keeps off the edge of its field, and a video has its room before the
  browser knows its size.
