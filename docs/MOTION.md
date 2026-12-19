# Motion and interaction design

All motion lives in `static/motion.css` and `static/motion.js`, loaded last on every page. It attaches by event delegation, so page scripts are untouched, and if either file fails to load the app still works. `prefers-reduced-motion` switches nearly all of it off.

Ideas come from two UI-motion tip lists. Where each one went (or why it did not):

| Tip | In CIPHER |
|---|---|
| Pulse to confirm | Green ring on Save preferences, Add note, Copy result, Send to chat. Not on Send, which is used constantly |
| Expand the same element | Spotlight search and Case Sheet grow out of the button that opened them |
| Crossfade icons with blur | Theme toggle and show-password icons swap with scale and blur |
| Rubber band past the edge | Chat list, case files, spotlight results, tool output and file list stretch and spring back at the ends |
| Reveal with masks | Landing page headings and cards reveal with a clip mask as you scroll |
| Stage the focus | The app behind a dialog dims, blurs and steps back |
| Frequency of use | Rule followed: frequent actions (send, navigation, spotlight keyboard use) stay unanimated |
| Fitts's law | Small icon buttons (theme, pin, delete, show-password) have a larger invisible hit area |
| Hick's law | Not done yet: group the tool grid by category |
| Doherty threshold | Instant button feedback, plus a thin progress line when a request takes over 300 ms |
| Toggle squash | Theme buttons squash on press and spring back (the app has no switches yet) |
| Hold to confirm | Clear history, clear memory and delete chat need a 0.9 s hold. Keyboard users keep the normal confirm dialog |
| Magnetic button | Primary buttons on the landing and login pages lean toward the pointer |
| Tap pill glide | One pill slides between the Sign up and Log in tabs |
| Skeleton handoff | Tool results show a shimmer skeleton, then the result blurs in |
| Button to progress | Run check and Analyze show a progress sweep while busy |
| Origin-aware menu | Covered by "expand the same element" (the app has no dropdown menus yet) |
| Search expand | Spotlight grows from the search button; search inputs get a focus glow |
| Velocity tilt | The slider value bubble leans with drag speed |
| Liquid heart | Squash-and-stretch pop on the pin button (the app has no like button) |

Tested in headless Chrome: pill glide, icon swap, hold-to-confirm (quick tap blocked, full hold works, keyboard unchanged), slider bubble, stage the focus, reveal on scroll, skeleton and progress bar with a delayed request, pulse. The Tailwind CDN was blocked in the test environment, so visual polish on a styled page still needs a human look.

## Moving between sections
- Pages are separate HTML files, so each section is a full page load. To make that feel smooth: cross-document view transitions (the sidebar stays put and the content crossfades, in browsers that support it), links are fetched as soon as the pointer is over them, and the six pages are cached by the browser for 30 seconds.
- Page content and tool tiles rise in once when a page opens. Nothing replays on frequent actions.
- The sidebar chat list scrolls inside its panel (it used to spill out when there were many chats).
