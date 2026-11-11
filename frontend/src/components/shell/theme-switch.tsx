"use client";

import { Monitor, Moon, Sun } from "lucide-react";
import { useTranslations } from "next-intl";

import { SegmentedControl } from "@/components/ui/segmented-control";
import type { ThemeChoice } from "@/lib/theme/theme";
import { useTheme } from "@/lib/theme/theme-provider";

/** Light, dark or the system's; placed in the user menu (10.2) and Settings (10.12). */
export function ThemeSwitch({ className }: { className?: string }) {
  const t = useTranslations("shell.theme");
  const { choice, choose } = useTheme();
  return (
    <SegmentedControl<ThemeChoice>
      label={t("label")}
      value={choice}
      onValueChange={choose}
      className={className}
      options={[
        { value: "light", label: t("light"), icon: Sun },
        { value: "dark", label: t("dark"), icon: Moon },
        { value: "system", label: t("system"), icon: Monitor },
      ]}
    />
  );
}
