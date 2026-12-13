/** The hint under the status line as a function of the page's state (viewer audit V3). Pure, so check-car.mjs can
 *  assert it: `key` is the i18n string to show (null for none), `seconds` the elapsed time to append, when any. */
export type StatusHint = { key: string | null; seconds: number | null; boxLink: boolean };

/** Elapsed seconds without a link before the hint names the box as the problem (a normal connect takes well under 1 s). */
export const SLOW_LINK_S = 3;
/** The time waited, as the hint shows it (2026-12-13): none for the first 10 s, then in steps of 5 s, then whole
 *  minutes. It went up every second, a number moving at the edge of the driver's view (CarPlay: as little to watch as
 *  possible). null: say no time. */
export const SHOW_WAIT_S = 10;
export function waitShown(seconds: number): number | null {
  if (!(seconds >= SHOW_WAIT_S)) return null;
  return seconds < 60 ? Math.floor(seconds / 5) * 5 : Math.floor(seconds / 60) * 60;
}

export function statusHint(state: string, linkDownSeconds: number): StatusHint {
  switch (state) {
    case 'access': return { key: 'accessHint', seconds: null, boxLink: true };
    // Waiting and starting say nothing under their title (1.6.0, as the settings panel says nothing standing): the
    // way to pair is the box page's 「添加 iPhone」, one row below; starting said its title again.
    case 'waiting': return { key: null, seconds: null, boxLink: true };
    case 'starting': return { key: null, seconds: null, boxLink: true };
    case 'renegotiating': return { key: null, seconds: null, boxLink: true };   // 1.6.0: no time estimate under the title
    case 'connecting':
      // The first seconds of a connect say nothing; past them it is the box that is not answering.
      return linkDownSeconds < SLOW_LINK_S ? { key: null, seconds: null, boxLink: false }
        : { key: 'reconnectingHint', seconds: waitShown(linkDownSeconds), boxLink: false };
    case 'reconnecting':
      // A link that was up and dropped: the box, not the iPhone, is the question, and its own page is no help now.
      return { key: 'reconnectingHint', seconds: waitShown(linkDownSeconds), boxLink: false };
    default: return { key: null, seconds: null, boxLink: true };
  }
}
