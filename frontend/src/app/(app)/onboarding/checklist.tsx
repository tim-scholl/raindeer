"use client";

import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef } from "react";

import { TYPE_ICON } from "@/app/(app)/documents/document-groups";
import { PageHeader } from "@/components/ui/page-header";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { IconTile } from "@/components/ui/icon-tile";
import type { components } from "@/lib/api/schema";

import { SetupSteps } from "./setup-steps";

// The types intake extracts (docs/catalog/documents), all listed whatever the answers (owner,
// 2026-11-03).
const types = [
  "kela_decision",
  "incomes_register_extract",
  "rental_agreement",
  "payslip",
  "invoice",
] as const satisfies components["schemas"]["DocumentType"][];

/**
 * What to bring and where to find it (concept, user flow step 3), the setup's last step: a card
 * per type, and the upload as its one action.
 */
export function Checklist({ focus }: { focus: boolean }) {
  const t = useTranslations("onboarding.checklist");
  const title = useRef<HTMLHeadingElement>(null);
  // After the last answer the form is gone: the title takes focus so it is read.
  useEffect(() => {
    if (focus) title.current?.focus();
  }, [focus]);
  return (
    <div className="mx-auto flex max-w-xl flex-col gap-6">
      <SetupSteps current={3} />
      <PageHeader
        band
        titleRef={title}
        title={t("title")}
        description={t("body")}
      />
      <ul
        aria-label={t("title")}
        className="motion-stagger grid gap-3 sm:grid-cols-2"
      >
        {types.map((type) => (
          <li key={type}>
            <Card className="h-full flex-row items-start gap-3 p-card">
              <IconTile icon={TYPE_ICON[type]} size="sm" />
              <span className="flex min-w-0 flex-col gap-1">
                <span className="font-medium">{t(`types.${type}.name`)}</span>
                <span className="text-sm text-muted-foreground">
                  {t(`types.${type}.where`)}
                </span>
              </span>
            </Card>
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
