import { useEffect, useState } from "react";
import { Button } from "./ui/button";

const themes = [
  { value: "system", label: "自動" },
  { value: "light", label: "ライト" },
  { value: "dark", label: "ダーク" },
] as const;
const densities = [
  { value: "compact", label: "コンパクト" },
  { value: "standard", label: "標準" },
  { value: "comfortable", label: "ゆったり" },
] as const;

const themeKey = "auto-note.theme";
const densityKey = "auto-note.density";

export function Appearance() {
  const [theme, setTheme] = useState(() => {
    const saved = localStorage.getItem(themeKey);
    return themes.find(({ value }) => value === saved)?.value ?? "system";
  });
  const [density, setDensity] = useState(() => {
    const saved = localStorage.getItem(densityKey);
    return densities.find(({ value }) => value === saved)?.value ?? "standard";
  });

  useEffect(() => {
    const system = window.matchMedia("(prefers-color-scheme: dark)");
    function applyTheme() {
      document.documentElement.dataset.theme =
        theme === "system" ? (system.matches ? "dark" : "light") : theme;
    }

    applyTheme();
    if (theme === "system") {
      system.addEventListener("change", applyTheme);
      return () => {
        system.removeEventListener("change", applyTheme);
      };
    }
  }, [theme]);

  useEffect(() => {
    document.documentElement.dataset.density = density;
  }, [density]);

  return (
    <div className="appearance">
      <fieldset>
        <legend>テーマ</legend>
        <div className="theme-options">
          {themes.map(({ value, label }) => (
            <Button
              key={value}
              variant="ghost"
              aria-pressed={theme === value}
              className="theme-option"
              onClick={() => {
                setTheme(value);
                localStorage.setItem(themeKey, value);
              }}
            >
              {label}
            </Button>
          ))}
        </div>
      </fieldset>
      <label className="density-field">
        表示密度
        <select
          value={density}
          onChange={(event) => {
            const selected = densities.find(({ value }) => value === event.currentTarget.value);
            if (selected) {
              setDensity(selected.value);
              localStorage.setItem(densityKey, selected.value);
            }
          }}
        >
          {densities.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
    </div>
  );
}
