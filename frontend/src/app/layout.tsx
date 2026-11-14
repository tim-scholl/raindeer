import type { Metadata } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getLocale } from "next-intl/server";
import { Inter, Manrope } from "next/font/google";
import { cookies } from "next/headers";

import { ServiceWorker } from "@/components/shell/service-worker";
import { QueryProvider } from "@/lib/api/query-provider";
import { pickTheme, THEME_COOKIE } from "@/lib/theme/theme";
import { ThemeProvider } from "@/lib/theme/theme-provider";
import { cn } from "@/lib/utils";

import "./globals.css";
import "./reduced-motion.css";

// ADR-0032 (owner, 2026-11-12): Manrope for headings and display figures, Inter for the body and
// the wordmark (the logo file's typeface). Both variable, the latin subset.
const manrope = Manrope({
  subsets: ["latin"],
  variable: "--font-manrope",
});
const inter = Inter({
  subsets: ["latin"],
  variable: "--font-inter",
});

export const metadata: Metadata = {
  title: "rAIndeer",
  // Built from the logo by scripts/build-icons.mjs.
  icons: {
    icon: [
      { url: "/icons/icon.svg", type: "image/svg+xml" },
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
    ],
    apple: "/icons/icon-192.png",
  },
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  // Rendered by the server, so the chosen theme paints first; without the cookie the CSS
  // follows the system (ADR-0031).
  const theme = pickTheme((await cookies()).get(THEME_COOKIE)?.value);
  return (
    <html
      lang={await getLocale()}
      data-theme={theme ?? undefined}
      className={cn(manrope.variable, inter.variable)}
    >
      <body>
        <ServiceWorker />
        <NextIntlClientProvider>
          <ThemeProvider initial={theme}>
            <QueryProvider>{children}</QueryProvider>
          </ThemeProvider>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
