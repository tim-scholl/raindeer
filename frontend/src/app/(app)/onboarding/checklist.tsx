"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { PageHeader } from "@/components/ui/page-header";
import { buttonVariants } from "@/components/ui/button";
import type { components } from "@/lib/api/schema";

// The types intake extracts (docs/catalog/documents), all listed whatever the answers (owner,
// 2026-11-03).
const types = [
  "kela_decision",
  "incomes_register_extract",
  "rental_agreement",
  "payslip",
  "invoice",
] as const satisfies components["schemas"]["DocumentType"][];

/** What to bring and where to find it (concept, user flow step 3), leading to the upload. */
export function Checklist({ focus }: { focus: boolean }) {
  const t = useTranslations("onboarding.checklist");
  const title = useRef<HTMLHeadingElement>(null);
  // After the last answer the form is gone: the title takes focus so it is read.
  useEffect(() => {
    if (focus) title.current?.focus();
  }, [focus]);
  return (
    <div className="mx-auto flex max-w-xl flex-col gap-6">
      <PageHeader titleRef={title} title={t("title")} description={t("body")} />
      <ul className="flex flex-col gap-3">
        {types.map((type) => (
          <li
            key={type}
            className="flex flex-col gap-1 rounded-[10px] border border-border bg-card px-4 py-3"
          >
            <span className="font-medium">{t(`types.${type}.name`)}</span>
            <span className="text-sm text-muted-foreground">
              {t(`types.${type}.where`)}
            </span>
          </li>
        ))}
      </ul>
      <Link
        href="/documents"
        className={buttonVariants({ className: "self-start" })}
      >
        {t("upload")}
      </Link>
    </div>
  );
}
