/**
 * Build-time constants of the Tesla-only viewer (AutoPlay, 2026-10-26). They replace the `carMusic`/`tesla` fields the
 * box used to write into receiver-access.json (DashPlay car_music / car_voice / tesla_mode): one product, one mode.
 *
 * Sound has no flag any more (1.3.0): the receiver offers the iPhone no audio at all, so music, navigation prompts,
 * calls and Siri play on the Tesla's Bluetooth and this page is silent. The page-audio path of 1.0.0–1.2.0
 * (CAR_MUSIC, PAGE_PLAYS_MUSIC, PROMPT_BOOST, audio.ts, the uci key audio_route_navigation) is in git history up to
 * v1.2.0; docs/AUDIO.md says why it went.
 */

/** The Tesla browser's ways: no DOM fullscreen (the page stays in the browser's window; the video-site hop to a page
 *  without the address bar, 「无边框模式」, went in 1.6.6: it did nothing for driving), the tab frozen in reverse gear or
 *  another app (the revive path in main.ts). */
export const TESLA = true;

/** Whether a page runs on a phone, by its browser's name (review 2026-12-27): such a page looks on, and the shape of
 *  CarPlay's picture stays the car's (WebHub.watchedElsewhere). An Android car browser does not call itself Mobile. */
export function onPhone(userAgent: string): boolean { return /iPhone|iPod|Android.*\bMobile\b/.test(userAgent); }
