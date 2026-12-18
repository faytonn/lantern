import { Check, ChevronDown, LogOut, Moon, Palette, Sun, User as UserIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link, useNavigate } from "react-router";

import { IconButton, Menu } from "@/components/ui";
import { useAuth } from "@/hooks/useAuth";
import { PALETTES, usePalette, useTheme } from "@/hooks/useTheme";

export function Logo({ compact }: { compact?: boolean }) {
  return (
    <Link to="/" className="flex h-full items-center gap-2.5 border-r border-line pr-4 pl-4" aria-label="Lantern home">
      <span aria-hidden className="size-2.5 bg-ink" />
      {!compact && <span className="font-mono text-[13px] font-bold tracking-[0.18em]">LANTERN</span>}
    </Link>
  );
}

export function TopBar({ children, right }: { children?: ReactNode; right?: ReactNode }) {
  const { user, logout } = useAuth();
  const { dark, toggle } = useTheme();
  const { palette, setPalette } = usePalette();
  const navigate = useNavigate();
  return (
    <header className="app-header flex h-[50px] shrink-0 items-stretch border-b-2 border-ink bg-surface pr-2">
      <Logo />
      <div className="flex min-w-0 flex-1 items-stretch">{children}</div>
      <div className="flex items-center gap-2 pl-3">{right}</div>
      <div className="flex items-center"><IconButton label={dark ? "Light theme" : "Dark theme"} onClick={toggle} icon={dark ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />} /></div>
      {user && (
        <Menu
          trigger={
            <button className="flex h-full items-center gap-1.5 self-stretch border-l border-line px-3 font-mono text-[11px] hover:bg-surface-2">
              <span>{user.username}</span>
              <ChevronDown className="size-3" />
            </button>
          }
          items={[
            { label: <span className="flex items-center gap-2"><UserIcon className="size-3.5" /> Profile</span>, onSelect: () => navigate("/profile") },
            "separator",
            ...PALETTES.map((p) => ({
              label: (
                <span className="flex w-72 items-center gap-2">
                  {palette === p.id ? <Check className="size-3.5" /> : <Palette className="size-3.5 opacity-40" />}
                  <span>{p.name}</span>
                  <span className="ml-auto text-[10.5px] opacity-60">{p.hint}</span>
                </span>
              ),
              onSelect: () => setPalette(p.id),
            })),
            "separator",
            { label: <span className="flex items-center gap-2"><LogOut className="size-3.5" /> Sign out</span>, onSelect: () => { logout(); navigate("/login"); } },
          ]}
        />
      )}
    </header>
  );
}
