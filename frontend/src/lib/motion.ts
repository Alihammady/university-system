// Motion and 3D capability checks for the decorative layer (intro, 3D scenes). Everything here
// is presentation only: when a check fails the page keeps its static artwork and works the same.

type DeviceNavigator = Navigator & {
  deviceMemory?: number;
  connection?: { saveData?: boolean };
};

export function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

let capable: boolean | undefined;

/**
 * True when the device should render real-time 3D: motion is welcome, data saver is off, the
 * device is not low-end, and WebGL runs on a GPU. `failIfMajorPerformanceCaveat` refuses
 * software renderers, so machines without usable graphics acceleration keep the static artwork.
 */
export function can3D(): boolean {
  if (capable !== undefined) return capable;
  capable = probe();
  return capable;
}

function probe(): boolean {
  if (typeof window === "undefined" || prefersReducedMotion()) return false;
  const nav = navigator as DeviceNavigator;
  if (nav.connection?.saveData) return false;
  if (nav.deviceMemory !== undefined && nav.deviceMemory < 4) return false;
  if (nav.hardwareConcurrency && nav.hardwareConcurrency < 4) return false;
  try {
    const canvas = document.createElement("canvas");
    const options = { failIfMajorPerformanceCaveat: true };
    const gl = (canvas.getContext("webgl2", options) ?? canvas.getContext("webgl", options)) as WebGLRenderingContext | null;
    if (!gl) return false;
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return true;
  } catch {
    return false;
  }
}

/** Called when a scene could not keep a smooth frame rate, so later scenes start as fallbacks. */
export function markSlow3D() {
  capable = false;
}
