import type { ResolutionOption } from "../types";

interface Props {
  options: ResolutionOption[];
  value: string;
  disabled?: boolean;
  onChange: (key: string) => void;
}

/** Botones para cambiar la resolución (1m, 5m, 15m…) del gráfico y las banderas. */
export function ResolutionSwitcher({ options, value, disabled, onChange }: Props) {
  return (
    <div className="flex flex-wrap gap-0.5 rounded-lg border border-slate-800 p-0.5 text-xs" role="group" aria-label="Resolución">
      {options.map((o) => (
        <button
          key={o.key}
          type="button"
          disabled={disabled}
          onClick={() => o.key !== value && onChange(o.key)}
          className={`rounded-md px-2.5 py-1 font-medium transition disabled:cursor-wait ${
            o.key === value ? "bg-emerald-600 text-white" : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
