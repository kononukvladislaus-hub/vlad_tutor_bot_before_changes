export function Skeleton({ className = '' }) {
  return (
    <div
      className={`animate-pulse rounded-2xl bg-slate-800/80 ${className}`}
      aria-hidden="true"
    />
  );
}

export function TopicSelectorSkeleton() {
  return (
    <div className="space-y-2">
      {Array.from({ length: 5 }).map((_, index) => (
        <Skeleton key={index} className="h-11 w-full" />
      ))}
    </div>
  );
}

export function TaskCardSkeleton() {
  return (
    <div className="space-y-4 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
      <Skeleton className="h-5 w-32" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-12 w-full" />
      <Skeleton className="h-12 w-full" />
    </div>
  );
}
