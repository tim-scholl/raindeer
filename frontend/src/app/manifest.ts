import type { MetadataRoute } from "next";
import { getTranslations } from "next-intl/server";

// The tokens' --primary and --background (globals.css).
export default async function manifest(): Promise<MetadataRoute.Manifest> {
  const t = await getTranslations("pwa");
  return {
    name: "rAIndeer",
    short_name: "rAIndeer",
    description: t("description"),
    start_url: "/now",
    display: "standalone",
    background_color: "#f4f1ea",
    theme_color: "#1d4f91",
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
