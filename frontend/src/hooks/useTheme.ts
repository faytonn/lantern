import { useCallback, useEffect, useState } from "react";

export function useTheme() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
  }, [dark]);
  const toggle = useCallback(() => {
    setDark((d) => {
      localStorage.setItem("lantern.theme", d ? "light" : "dark");
      return !d;
    });
  }, []);
  return { dark, toggle };
}

export const PALETTES = [
  { id: "terracotta", name: "Terracotta", hint: "sand, rust, teal" },
  { id: "dusk", name: "Dusk", hint: "paper, indigo ink, apricot" },
  { id: "studio", name: "Studio", hint: "warm paper, deep teal" },
] as const;
export type PaletteId = (typeof PALETTES)[number]["id"];

/** Colour theme, stored per browser (index.html applies it before first paint). Light mode only. */
export function usePalette() {
  const [palette, setState] = useState<PaletteId>(() => (document.documentElement.dataset.palette as PaletteId) || PALETTES[0].id);
  const setPalette = useCallback((p: PaletteId) => {
    localStorage.setItem("lantern.palette", p);
    document.documentElement.dataset.palette = p;
    setState(p);
  }, []);
  useEffect(() => {
    // keep in sync when something else (the light/dark toggle) changes the attribute
    const obs = new MutationObserver(() => setState((document.documentElement.dataset.palette as PaletteId) || PALETTES[0].id));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-palette"] });
    return () => obs.disconnect();
  }, []);
  return { palette, setPalette };
}

/** Re-render when the theme class changes (canvas colours are read from CSS variables). */
export function useThemeVersion(): number {
  const [v, setV] = useState(0);
  useEffect(() => {
    const obs = new MutationObserver(() => setV((x) => x + 1));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "data-palette"] });
    return () => obs.disconnect();
  }, []);
  return v;
}
