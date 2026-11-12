"use client";

import { useQuery } from "@tanstack/react-query";
import { FileUp, Inbox, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type ReactNode,
  type Ref,
} from "react";

import { useValueFormat } from "@/components/objects/format";
import { PageSkeleton } from "@/components/shell/page-skeleton";
import { Card } from "@/components/ui/card";
import { FilterChips } from "@/components/ui/filter-chips";
import { IconTile } from "@/components/ui/icon-tile";
import { LeavingList } from "@/components/ui/leaving-list";
import { PageHeader } from "@/components/ui/page-header";
import { api } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";
import { errorKey, unwrap } from "@/lib/api/use-command";

import {
  KIND_ICON,
  TYPE_ICON,
  arrange,
  kindCounts,
  type Kind,
} from "./document-groups";
import {
  DocumentName,
  DocumentStatus,
  DocumentStatusChip,
  POLL_MS,
  processing,
} from "./document-status";
import { UploadAction, UploadBox, usePageDrop, useUpload } from "./upload";

type S = components["schemas"];

/**
 * The Documents page: the upload in the header and over the whole page, then the user's documents
 * (`GET /v1/documents`, refetched while any is being read), what needs the user on top and the
 * rest by kind.
 */
export function Documents() {
  const t = useTranslations();
  const tErrors = useTranslations("errors");
  const query = useQuery({
    queryKey: ["documents"],
    queryFn: () => unwrap(api.GET("/v1/documents")),
    refetchInterval: (query) =>
      query.state.data?.documents.some((d) => processing(d)) ? POLL_MS : false,
  });
  const upload = useUpload();
  const dragging = usePageDrop((files) => {
    if (!upload.pending) upload.send(files);
  });
  return (
    <>
      <div className="motion-stagger flex flex-col gap-6">
        <PageHeader
          band
          title={t("shell.nav.documents")}
          actions={<UploadAction upload={upload} />}
          className="items-start"
        />
        {!query.data ? (
          query.isError ? (
            <p role="alert">{tErrors(errorKey(query.error))}</p>
          ) : (
            <PageSkeleton label={t("documents.list.loading")} />
          )
        ) : query.data.documents.length === 0 ? (
          <UploadBox upload={upload} />
        ) : (
          <Overview documents={query.data.documents} />
        )}
      </div>
      {/* Outside the stagger, so it appears at once; none while a file is sent, as the drop would
          be ignored. */}
      {dragging && !upload.pending && <DropOverlay />}
    </>
  );
}

/** What a file dragged over the page will do. The header's button is the way without a mouse. */
function DropOverlay() {
  const t = useTranslations("documents.upload");
  return (
    <div
      aria-hidden
      className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-page"
    >
      <div className="surface-float motion-enter flex size-full flex-col items-center justify-center gap-3 rounded-3xl border-2 border-dashed border-brand">
        <IconTile icon={FileUp} size="lg" />
        <p className="type-section">{t("drop")}</p>
      </div>
    </div>
  );
}

/** The filter, what needs the user, and the groups. */
function Overview({ documents }: { documents: S["DocumentItem"][] }) {
  const t = useTranslations("documents.list");
  const [filter, setFilter] = useState<Kind | "all">("all");
  const counts = kindCounts(documents);
  // Without the filter on screen, or once the chosen kind has no documents, all are shown, and
  // the choice is let go, so it doesn't come back with a later document of that kind.
  const filtering = counts.length > 1;
  const shown =
    filtering && counts.some((entry) => entry.kind === filter) ? filter : "all";
  if (shown !== filter) setFilter(shown);
  const { top, groups } = arrange(documents, shown);
  // The top stays while its last row leaves (`motion-leave`), and closes once it has gone.
  const [topOpen, setTopOpen] = useState(top.length > 0);
  if (top.length > 0 && !topOpen) setTopOpen(true);
  const topSection = useRef<HTMLElement>(null);
  const firstGroup = useRef<HTMLElement>(null);
  return (
    <>
      {/* With one kind, a filter would only repeat "All". */}
      {filtering && (
        <FilterChips
          label={t("filter")}
          value={shown}
          onValueChange={setFilter}
          options={[
            { value: "all", label: t("all"), count: documents.length },
            ...counts.map(({ kind, count }) => ({
              value: kind,
              label: t(`kind.${kind}`),
              count,
            })),
          ]}
        />
      )}
      {topOpen && (
        <Group
          ref={topSection}
          title={t("needsYou")}
          icon={Inbox}
          count={top.length}
        >
          <Card className="divide-y divide-border px-card">
            <LeavingList
              focusFallback={() => topSection.current}
              empty={
                <Closed
                  onClosed={() => {
                    // The focus follows the documents into the groups, not to the page's start.
                    if (topSection.current?.contains(document.activeElement))
                      firstGroup.current?.focus();
                    setTopOpen(false);
                  }}
                />
              }
              entries={top.map((document) => ({
                key: document.id,
                node: <DocumentRow document={document} />,
              }))}
            />
          </Card>
        </Group>
      )}
      {groups.map(({ kind, documents: kindDocuments }, index) => (
        <Group
          key={kind}
          ref={index === 0 ? firstGroup : undefined}
          title={t(`kind.${kind}`)}
          icon={KIND_ICON[kind]}
          count={kindDocuments.length}
        >
          <ul className="grid gap-3 @xl:grid-cols-2 @4xl:grid-cols-3">
            {kindDocuments.map((document) => (
              <li key={document.id} className="flex">
                <DocumentCard document={document} />
              </li>
            ))}
          </ul>
        </Group>
      ))}
    </>
  );
}

/** Calls `onClosed` once mounted: a list's last row has left. */
function Closed({ onClosed }: { onClosed: () => void }) {
  useEffect(() => onClosed(), [onClosed]);
  return null;
}

/**
 * A titled part of the list, its count beside the title. With `ref` it can take the focus from a
 * script, announced by its name.
 */
function Group({
  title,
  icon,
  count,
  ref,
  children,
}: {
  title: string;
  icon: LucideIcon;
  count: number;
  ref?: Ref<HTMLElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      ref={ref}
      aria-labelledby={id}
      tabIndex={ref ? -1 : undefined}
      // The grid's columns follow the space the shell leaves, not the window.
      className="@container flex flex-col gap-3 rounded-2xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
    >
      <div className="flex items-center gap-3">
        <IconTile icon={icon} size="sm" />
        <h2 id={id} className="type-section">
          {title}
        </h2>
        {/* Decoration: a list announces how many items it has. */}
        <span
          aria-hidden
          className="rounded-full bg-muted px-2 py-0.5 text-xs font-semibold text-muted-foreground tabular-nums"
        >
          {count}
        </span>
      </div>
      {children}
    </section>
  );
}

/** The date a document arrived, short; the full moment is in the element's `dateTime`. */
function Received({ document }: { document: S["DocumentItem"] }) {
  const format = useValueFormat();
  return (
    <time
      dateTime={document.received_at}
      className="type-small text-muted-foreground"
    >
      {format.shortTimestamp(document.received_at)}
    </time>
  );
}

/** A document that needs the user: its state, why, and the retry when one can help. */
function DocumentRow({ document }: { document: S["DocumentItem"] }) {
  const id = useId();
  return (
    <article aria-labelledby={id} className="flex gap-4 py-4">
      <IconTile icon={TYPE_ICON[document.type]} tone="neutral" />
      <div className="flex min-w-0 grow flex-col gap-2">
        <div className="flex flex-col">
          <h3 id={id} className="type-item first-letter:uppercase">
            <Link
              href={`/documents/${document.id}`}
              className="underline-offset-2 hover:underline"
            >
              <DocumentName document={document} />
            </Link>
          </h3>
          <Received document={document} />
        </div>
        <DocumentStatus document={document} />
      </div>
    </article>
  );
}

/** A document in its group: one link to it, the whole card the target. */
function DocumentCard({ document }: { document: S["DocumentItem"] }) {
  return (
    <Card
      interactive
      className="relative w-full flex-row items-start gap-3 p-card"
    >
      <IconTile icon={TYPE_ICON[document.type]} tone="neutral" />
      <div className="flex min-w-0 grow flex-col items-start gap-2">
        <div className="flex flex-col">
          <h3 className="type-item first-letter:uppercase">
            <Link
              href={`/documents/${document.id}`}
              // Stretched over the card, so the whole card opens the document.
              className="outline-none after:absolute after:inset-0 after:rounded-2xl focus-visible:after:ring-3 focus-visible:after:ring-ring/50"
            >
              <DocumentName document={document} />
            </Link>
          </h3>
          <Received document={document} />
        </div>
        <DocumentStatusChip document={document} />
      </div>
    </Card>
  );
}
