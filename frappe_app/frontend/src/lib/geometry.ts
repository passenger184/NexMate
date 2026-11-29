export const DRAWER_MIN_WIDTH = 360;
export const DRAWER_MAX_WIDTH = 560;
export const DRAWER_MIN_HEIGHT = 420;
export const DRAWER_DEFAULT_WIDTH = 440;

export function clampDrawerWidth(width: unknown): number {
  if (typeof width !== "number" || Number.isNaN(width)) return DRAWER_DEFAULT_WIDTH;
  return Math.max(DRAWER_MIN_WIDTH, Math.min(DRAWER_MAX_WIDTH, width));
}

export function clampDrawerHeight(height: unknown, viewportHeight?: number): number | null {
  if (typeof height !== "number" || Number.isNaN(height)) return null;
  const viewport = typeof viewportHeight === "number" ? viewportHeight : window.innerHeight;
  return Math.max(DRAWER_MIN_HEIGHT, Math.min(viewport - 24, height));
}
