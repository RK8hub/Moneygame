import type { NewsItem } from "../types";
import { fmtTime, sentimentLabel } from "../format";

function SentimentDot({ value }: { value: number }) {
  const color =
    value > 0.2 ? "bg-emerald-400" : value < -0.2 ? "bg-rose-400" : "bg-slate-500";
  return <span className={`inline-block h-2 w-2 rounded-full ${color}`} />;
}

export function NewsList({ news }: { news: NewsItem[] }) {
  if (news.length === 0) {
    return <p className="text-sm text-slate-500">Sin noticias recientes.</p>;
  }

  return (
    <ul className="space-y-2">
      {news.map((item) => (
        <li
          key={item.id}
          className="rounded-xl border border-slate-800 bg-slate-900/40 px-3 py-2"
        >
          <div className="flex items-center justify-between gap-2 text-[11px] text-slate-500">
            <span className="flex items-center gap-1.5">
              <SentimentDot value={item.sentiment} />
              {item.source || "fuente"} · sentimiento {sentimentLabel(item.sentiment)}{" "}
              ({item.sentiment.toFixed(2)})
            </span>
            <span>{fmtTime(item.published_at)}</span>
          </div>
          <p className="mt-1 text-sm text-slate-200">
            {item.url ? (
              <a href={item.url} target="_blank" rel="noreferrer" className="hover:underline">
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
