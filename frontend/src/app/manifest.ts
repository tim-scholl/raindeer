import type { MetadataRoute } from "next";
import { getTranslations } from "next-intl/server";

// The light theme's --background (the splash before the app paints) and the dark one's, which is
// the icons' ground, for the window's title bar (globals.css, ADR-0031).
export default async function manifest(): Promise<MetadataRoute.Manifest> {
  const t = await getTranslations("pwa");
  return {
    name: "rAIndeer",
    short_name: "rAIndeer",
    description: t("description"),
    start_url: "/now",
    display: "standalone",
    background_color: "#f3f3f8",
    theme_color: "#161826",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
