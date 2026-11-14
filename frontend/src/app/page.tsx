import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { Landing } from "./(landing)/landing";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("landing.meta");
  return { title: t("title"), description: t("description") };
}

/** Public (ADR-0030): the proxy shows it signed out and sends a signed-in visit to Now. */
export default function Page() {
  return <Landing />;
}
