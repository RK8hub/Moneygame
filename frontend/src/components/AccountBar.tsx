import type { Account } from "../types";
import { fmtMoney } from "../format";
import { Icon } from "./Icon";

interface Props {
  account: Account | null;
  loading?: boolean;
}

export function AccountBar({ account, loading }: Props) {
  if (loading && !account) {
    return (
      <div className="flex h-8 items-center gap-2 rounded-md border border-[#202936] bg-[#10161f] px-2.5 text-[11px] text-slate-500">
        <span className="h-3 w-3 animate-spin rounded-full border border-slate-600 border-t-emerald-400" />
        <span className="hidden sm:inline">Cuenta…</span>
      </div>
    );
  }

  if (!account) {
    return (
      <div className="flex h-8 items-center gap-1.5 rounded-md border border-[#202936] bg-[#10161f] px-2.5 text-[11px] text-slate-500">
        <Icon name="wallet" size={13} />
        Sin cuenta
      </div>
    );
  }

  const plColor =
    account.profit_loss > 0
      ? "text-emerald-400"
      : account.profit_loss < 0
        ? "text-rose-400"
        : "text-slate-300";

  return (
    <div className="flex h-8 min-w-0 items-center gap-3 rounded-md border border-[#202936] bg-[#10161f] px-2.5">
      <div className="flex min-w-0 items-center gap-1.5">
        <Icon name="wallet" size={13} className="hidden shrink-0 text-slate-500 sm:block" />
        <span className="text-[9px] uppercase tracking-[0.12em] text-slate-500">Balance</span>
        <span className="whitespace-nowrap text-xs font-semibold tabular-nums text-slate-100">
          {fmtMoney(account.balance, account.currency)}
        </span>
      </div>
      <div className="hidden items-center gap-1.5 border-l border-[#202936] pl-3 md:flex">
        <span className="text-[9px] uppercase tracking-[0.12em] text-slate-500">Disp.</span>
        <span className="whitespace-nowrap text-xs tabular-nums text-slate-300">
          {fmtMoney(account.available, account.currency)}
        </span>
      </div>
      <div className="flex items-center gap-1.5 border-l border-[#202936] pl-3">
        <span className="text-[9px] uppercase tracking-[0.12em] text-slate-500">P/L</span>
        <span className={`whitespace-nowrap text-xs font-medium tabular-nums ${plColor}`}>
          {fmtMoney(account.profit_loss, account.currency)}
        </span>
      </div>
      <div
        className="hidden max-w-[130px] border-l border-[#202936] pl-3 leading-tight lg:block"
        title={`${account.account_name || account.account_id} · ${account.account_type}`}
      >
        <p className="text-[9px] uppercase tracking-[0.12em] text-slate-500">
          {account.account_type}
        </p>
        <p className="truncate text-[11px] text-slate-400">
          {account.account_name || account.account_id}
        </p>
      </div>
    </div>
  );
}
