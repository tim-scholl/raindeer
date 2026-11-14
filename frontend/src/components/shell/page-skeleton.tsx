import { Skeleton } from "@/components/ui/skeleton";

/**
 * A screen's first load: placeholders in the shape of a page, announced by `label` (the screen's
 * "Loading…", kept as text for screen readers and the tests that wait for it).
 */
export function PageSkeleton({ label }: { label: string }) {
  return (
    <div role="status" className="flex w-full max-w-3xl flex-col gap-stack">
      <span className="sr-only">{label}</span>
      <Skeleton className="h-28 rounded-xl" />
      <Skeleton className="h-20 rounded-xl" />
      <Skeleton className="h-20 rounded-xl" />
    </div>
  );
}
