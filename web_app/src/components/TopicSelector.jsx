import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, FolderTree } from 'lucide-react';

function buildTopicTree(topics) {
  const nodes = new Map(
    topics.map((topic) => [
      topic.id,
      {
        ...topic,
        children: [],
      },
    ]),
  );

  const roots = [];

  for (const topic of nodes.values()) {
    if (topic.parent_id && nodes.has(topic.parent_id)) {
      nodes.get(topic.parent_id).children.push(topic);
    } else {
      roots.push(topic);
    }
  }

  const sortNodes = (items) => {
    items.sort((a, b) => {
      const orderDiff = (a.sort_order ?? 0) - (b.sort_order ?? 0);
      if (orderDiff !== 0) {
        return orderDiff;
      }
      return a.id - b.id;
    });
    items.forEach((item) => sortNodes(item.children));
  };

  sortNodes(roots);
  return roots;
}

function TopicNode({ topic, selectedTopicId, onSelect, level = 0 }) {
  const [expanded, setExpanded] = useState(level < 1);
  const hasChildren = topic.children.length > 0;
  const isSelected = selectedTopicId === topic.id;

  return (
    <div>
      <button
        type="button"
        onClick={() => onSelect(topic.id)}
        className={`flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-left transition ${
          isSelected
            ? 'bg-violet-500/20 text-violet-100 ring-1 ring-violet-500/40'
            : 'text-slate-300 hover:bg-slate-800/80'
        }`}
        style={{ paddingLeft: `${12 + level * 14}px` }}
      >
        {hasChildren ? (
          <span
            role="button"
            tabIndex={0}
            onClick={(event) => {
              event.stopPropagation();
              setExpanded((value) => !value);
            }}
            onKeyDown={(event) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                event.stopPropagation();
                setExpanded((value) => !value);
              }
            }}
            className="rounded p-0.5 text-slate-400 hover:text-white"
          >
            {expanded ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
          </span>
        ) : (
          <span className="w-5" />
        )}

        <span className="min-w-0 flex-1 truncate text-sm">{topic.name}</span>
        <span className="shrink-0 rounded-full bg-slate-800 px-2 py-0.5 text-[11px] text-slate-400">
          {topic.task_count}
        </span>
      </button>

      {hasChildren && expanded && (
        <div className="mt-1 space-y-1">
          {topic.children.map((child) => (
            <TopicNode
              key={child.id}
              topic={child}
              selectedTopicId={selectedTopicId}
              onSelect={onSelect}
              level={level + 1}
            />
          ))}
        </div>
      )}
    </div>
  );
}

export default function TopicSelector({
  topics,
  selectedTopicId,
  onSelect,
  loading,
  error,
}) {
  const tree = useMemo(() => buildTopicTree(topics), [topics]);

  return (
    <section className="space-y-3 rounded-3xl border border-white/5 bg-slate-900/60 p-4">
      <div className="flex items-center gap-2">
        <FolderTree className="h-4 w-4 text-violet-300" />
        <p className="text-xs font-semibold uppercase tracking-wider text-violet-300">
          Темы ФИПИ
        </p>
      </div>

      {loading && (
        <div className="space-y-2">
          {Array.from({ length: 4 }).map((_, index) => (
            <div key={index} className="h-10 animate-pulse rounded-xl bg-slate-800/80" />
          ))}
        </div>
      )}

      {!loading && error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {!loading && !error && tree.length === 0 && (
        <div className="rounded-2xl border border-dashed border-slate-700 px-4 py-6 text-center text-sm text-slate-400">
          Темы пока не загружены. Запустите парсер ФИПИ.
        </div>
      )}

      {!loading && !error && tree.length > 0 && (
        <div className="max-h-64 space-y-1 overflow-y-auto pr-1">
          {tree.map((topic) => (
            <TopicNode
              key={topic.id}
              topic={topic}
              selectedTopicId={selectedTopicId}
              onSelect={onSelect}
            />
          ))}
        </div>
      )}
    </section>
  );
}
