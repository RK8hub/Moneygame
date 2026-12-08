import type { Account } from "../types";
import { fmtMoney } from "../format";

interface Props {
  account: Account | null;
  loading?: boolean;
}

export function AccountBar({ account, loading }: Props) {
  if (loading && !account) {
    return <div className="text-xs text-slate-500">Cargando cuenta…</div>;
  }
  if (!account) {
    return <div className="text-xs text-slate-500">Sin cuenta</div>;
  }

  const plColor =
    account.profit_loss > 0
      ? "text-emerald-400"
      : account.profit_loss < 0
        ? "text-rose-400"
        : "text-slate-300";

  return (
    <div className="flex items-center gap-4 rounded-xl border border-slate-800 bg-slate-900/60 px-3 py-2">
      <div>
        <p className="text-[10px] uppercase tracking-wide text-slate-500">Balance</p>
        <p className="text-sm font-semibold text-slate-100">
          {fmtMoney(account.balance, account.currency)}
        </p>
      </div>
      <div className="hidden sm:block">
        <p className="text-[10px] uppercase tracking-wide text-slate-500">Disponible</p>
        <p className="text-sm text-slate-300">{fmtMoney(account.available, account.currency)}</p>
      </div>
      <div>
        <p className="text-[10px] uppercase tracking-wide text-slate-500">P/L</p>
        <p className={`text-sm font-medium ${plColor}`}>
          {fmtMoney(account.profit_loss, account.currency)}
        </p>
      </div>
      <div className="hidden lg:block">
        <p className="text-[10px] uppercase tracking-wide text-slate-500">{account.account_type}</p>
        <p className="max-w-[120px] truncate text-xs text-slate-400" title={account.account_name}>
          {account.account_name || account.account_id}
        </p>
      </div>
    </div>
  );
}
