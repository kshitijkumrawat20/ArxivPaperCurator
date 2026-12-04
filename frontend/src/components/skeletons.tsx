function SkeletonLine({
  className = "",
}: Readonly<{ className?: string }>) {
  return <div className={`skeleton-shimmer rounded-md ${className}`} />;
}

export function PaperCardSkeleton() {
  return (
    <article
      aria-hidden="true"
      className="rounded-xl border border-zinc-800/80 bg-[#111113]/80 p-5"
    >
      <div className="mb-4 flex items-center justify-between">
        <SkeletonLine className="h-3 w-28" />
        <SkeletonLine className="h-3 w-8" />
      </div>
      <SkeletonLine className="mb-2 h-4 w-[88%]" />
      <SkeletonLine className="mb-4 h-4 w-[64%]" />
      <SkeletonLine className="mb-2 h-3 w-full" />
      <SkeletonLine className="mb-2 h-3 w-[92%]" />
      <SkeletonLine className="mb-5 h-3 w-[76%]" />
      <SkeletonLine className="mb-4 h-3 w-[48%]" />
      <div className="flex gap-2">
        <SkeletonLine className="h-5 w-14 rounded-md" />
        <SkeletonLine className="h-5 w-16 rounded-md" />
        <SkeletonLine className="h-5 w-12 rounded-md" />
      </div>
    </article>
  );
}

export function PaperReaderSkeleton() {
  return (
    <div aria-hidden="true" className="mx-auto max-w-[860px] animate-pulse">
      <div className="mb-6 flex gap-2">
        <SkeletonLine className="h-6 w-28 rounded-full" />
        <SkeletonLine className="h-6 w-20 rounded-full" />
      </div>
      <SkeletonLine className="mb-3 h-8 w-[88%] sm:h-10" />
      <SkeletonLine className="mb-2 h-8 w-[62%] sm:h-10" />
      <SkeletonLine className="mb-5 h-3 w-[70%]" />
      <div className="mb-7 flex gap-2">
        <SkeletonLine className="h-5 w-14 rounded-md" />
        <SkeletonLine className="h-5 w-16 rounded-md" />
        <SkeletonLine className="h-5 w-12 rounded-md" />
      </div>
      <div className="space-y-3 border-y border-zinc-800/80 py-6">
        <SkeletonLine className="mb-5 h-3 w-16" />
        <SkeletonLine className="h-3 w-full" />
        <SkeletonLine className="h-3 w-[95%]" />
        <SkeletonLine className="h-3 w-[91%]" />
        <SkeletonLine className="h-3 w-[78%]" />
      </div>
      <div className="mt-7 space-y-3">
        <SkeletonLine className="h-5 w-36" />
        <SkeletonLine className="h-28 w-full rounded-xl" />
        <SkeletonLine className="h-28 w-full rounded-xl" />
      </div>
    </div>
  );
}

export function DeepDiveSkeleton() {
  return (
    <div aria-hidden="true" className="space-y-3">
      <SkeletonLine className="h-36 w-full rounded-xl" />
      <SkeletonLine className="h-28 w-full rounded-xl" />
      <SkeletonLine className="h-24 w-full rounded-xl" />
      <SkeletonLine className="h-24 w-full rounded-xl" />
    </div>
  );
}
