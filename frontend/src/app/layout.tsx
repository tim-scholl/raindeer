import type { Metadata } from "next";
import { NextIntlClientProvider } from "next-intl";
import { getLocale } from "next-intl/server";
import { Newsreader, Public_Sans } from "next/font/google";

import { ServiceWorker } from "@/components/shell/service-worker";
import { QueryProvider } from "@/lib/api/query-provider";
import { cn } from "@/lib/utils";

import "./globals.css";

const publicSans = Public_Sans({
  subsets: ["latin"],
  variable: "--font-public-sans",
});
const newsreader = Newsreader({
  subsets: ["latin"],
  axes: ["opsz"],
  variable: "--font-newsreader",
});

export const metadata: Metadata = {
  title: "rAIndeer",
};

export default async function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang={await getLocale()}
      className={cn(publicSans.variable, newsreader.variable)}
    >
      <body>
        <ServiceWorker />
        <NextIntlClientProvider>
          <QueryProvider>{children}</QueryProvider>
        </NextIntlClientProvider>
      </body>
    </html>
  );
}
