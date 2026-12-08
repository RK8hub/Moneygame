import type { NewsItem } from "../types";
import { fmtTime, sentimentLabel } from "../format";
import { Icon } from "./Icon";

function SentimentDot({ value }: { value: number }) {
  const color = value > 0.2 ? "bg-emerald-400" : value < -0.2 ? "bg-rose-400" : "bg-slate-500";
  return <span className={`inline-block h-1.5 w-1.5 rounded-full ${color}`} />;
}

export function NewsList({ news }: { news: NewsItem[] }) {
  if (news.length === 0) {
    return (
      <p className="rounded-md border border-dashed border-[#2a3546] px-3 py-4 text-center text-[11px] text-slate-500">
        Sin noticias recientes.
      </p>
    );
  }

  return (
    <ul className="divide-y divide-[#202936]">
      {news.map((item) => (
        <li key={item.id} className="py-2 first:pt-0 last:pb-0">
          <div className="flex items-center justify-between gap-2 text-[9px] text-slate-500">
            <span className="flex min-w-0 items-center gap-1.5">
              <SentimentDot value={item.sentiment} />
              <span className="truncate">{item.source || "fuente"}</span>
              <span className="shrink-0 text-slate-600">
                {sentimentLabel(item.sentiment)} ({item.sentiment.toFixed(2)})
              </span>
            </span>
            <span className="flex shrink-0 items-center gap-1">
              <Icon name="clock" size={9} />
              {fmtTime(item.published_at)}
            </span>
          </div>
          <p className="mt-1 text-[11px] leading-snug text-slate-300">
            {item.url ? (
              <a
                href={item.url}
                target="_blank"
                rel="noreferrer"
                className="transition hover:text-emerald-300"
              >
                {item.title}
              </a>
            ) : (
              item.title
            )}
          </p>
        </li>
      ))}
    </ul>
  );
}
