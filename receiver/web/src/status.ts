/** The hint under the status line as a function of the page's state (viewer audit V3). Pure, so check-car.mjs can
 *  assert it: `key` is the i18n string to show (null for none), `seconds` the elapsed time to append, when any. */
export type StatusHint = { key: string | null; seconds: number | null; boxLink: boolean };

/** Elapsed seconds without a link before the screen says why (a normal connect takes well under 1 s). */
export const SLOW_LINK_S = 3;
/** From then on the box is the question (review 2026-12-27). Before that the likeliest reason by far is that everything
 *  is just starting: the box takes some 22 s from the car's power to its first answer, and the car joins its Wi-Fi after
 *  that. A tab the car had kept said 「请检查盒子电源和 AutoPlay 热点」 from the third second of every start. */
export const STARTING_S = 60;
/** The time waited, as the hint shows it: whole minutes, once the hint names the box (null before that). It went up every
 *  second until 2026-12-13, a number moving at the edge of the driver's view. */
export function waitShown(seconds: number): number | null {
  return seconds >= STARTING_S ? Math.floor(seconds / 60) * 60 : null;
}

export function statusHint(state: string, linkDownSeconds: number): StatusHint {
  switch (state) {
    case 'access': return { key: 'accessHint', seconds: null, boxLink: true };
    // Waiting and starting say nothing under their title (1.6.0, as the settings panel says nothing standing): the
    // way to pair is the box page's 「添加 iPhone」, one row below; starting said its title again.
    case 'waiting': return { key: null, seconds: null, boxLink: true };
    case 'starting': return { key: null, seconds: null, boxLink: true };
    case 'renegotiating': return { key: null, seconds: null, boxLink: true };   // 1.6.0: no time estimate under the title
    // No link, never up yet or dropped: the first seconds say nothing, the first minute what is probably going on, and
    // then it is the box that does not answer. Its own page is no help meanwhile.
    case 'connecting':
    case 'reconnecting':
      return linkDownSeconds < SLOW_LINK_S ? { key: null, seconds: null, boxLink: false }
        : linkDownSeconds < STARTING_S ? { key: 'startingHint', seconds: null, boxLink: false }
        : { key: 'reconnectingHint', seconds: waitShown(linkDownSeconds), boxLink: false };
    default: return { key: null, seconds: null, boxLink: true };
  }
}
