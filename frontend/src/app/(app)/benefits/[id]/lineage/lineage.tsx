"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { LineageGraph } from "@/components/lineage/lineage-graph";
import { useValueFormat } from "@/components/objects/format";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

type S = components["schemas"];

/**
 * `GET /v1/benefits/{id}/lineage`: how we know a benefit's amount, from the Benefits card's "How
 * we know this". A benefit with no calculation to trace shows why, and no graph.
 */
export function BenefitLineage({ id }: { id: string }) {
  const t = useTranslations("benefits.lineage");
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["benefits", id, "lineage"],
    queryFn: () =>
      unwrap(
        api.GET("/v1/benefits/{benefit_id}/lineage", {
          params: { path: { benefit_id: id } },
        }),
      ),
  });
  const view = query.data;
  const back = (
    <Link
      href={view ? `/benefits#benefit-${view.benefit_code}` : "/benefits"}
      className="w-fit text-sm"
    >
      {t("back")}
    </Link>
  );
  if (!view)
    return (
      <div className="flex flex-col gap-6">
        {back}
        {query.isError ? (
          <p role="alert">{tErrors(errorKey(query.error))}</p>
        ) : (
          <PageSkeleton label={t("loading")} />
        )}
      </div>
    );
  return (
    <div className="motion-stagger flex flex-col gap-6">
      {back}
      <LineageView view={view} />
    </div>
  );
}

function LineageView({ view }: { view: S["LineageView"] }) {
  const t = useTranslations("benefits.lineage");
  const tTrace = useTranslations("benefits.trace");
  const tObjects = useTranslations("objects");
  const format = useValueFormat();
  const header = (
    <PageHeader
      band
      eyebrow={tObjects(`benefit.${view.benefit_code}`)}
      title={t("title")}
      description={t("intro")}
    />
  );
  if (view.reason !== null)
    return (
      <>
        {header}
        <p className="max-w-prose">
          {view.reason === "not_computed" && view.trace_reason
            ? tTrace(`reason.${view.trace_reason}`)
            : t(`reason.${view.reason}`)}
        </p>
      </>
    );
  return (
    <>
      {header}
      {view.month && (
        <p className="text-sm text-muted-foreground">
          {tTrace("intro", { month: format.month(view.month) })}
        </p>
      )}
      <div className="flex flex-col gap-6">
        <LineageGraph view={view} />
      </div>
    </>
  );
}
