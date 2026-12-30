// Shared by the server layout (<head>) and the client Intro. Static code only.
export const INTRO_KEY = "intro-seen";
export const INTRO_DONE = "intro-done";
/** Window event fired when the intro closes, so deferred work (3D scenes) can start. */
export const INTRO_EVENT = "intro-finished";

/**
 * Runs before the first paint: visitors who have already seen the intro, or who ask for reduced
 * motion, get the `intro-done` class on <html>, which hides the intro so it never flashes.
 */
export const INTRO_SCRIPT = `(function(){try{if(localStorage.getItem("${INTRO_KEY}")||window.matchMedia("(prefers-reduced-motion: reduce)").matches)document.documentElement.classList.add("${INTRO_DONE}")}catch(e){document.documentElement.classList.add("${INTRO_DONE}")}})();`;
