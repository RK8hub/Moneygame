import type { SVGProps } from "react";

export type IconName =
  | "search"
  | "refresh"
  | "chevron-down"
  | "plus"
  | "x"
  | "arrow-up"
  | "arrow-down"
  | "pulse"
  | "clock"
  | "news"
  | "flag"
  | "target"
  | "wallet"
  | "candles"
  | "trend"
  | "sliders";

interface Props extends SVGProps<SVGSVGElement> {
  name: IconName;
  size?: number;
}

export function Icon({ name, size = 16, className, ...props }: Props) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
      {...props}
    >
      {name === "search" && (
        <>
          <circle cx="11" cy="11" r="6.5" />
          <path d="m16 16 4 4" />
        </>
      )}
      {name === "refresh" && (
        <>
          <path d="M20 7v5h-5" />
          <path d="M4 17v-5h5" />
          <path d="M6.1 9a7 7 0 0 1 11.7-2L20 9" />
          <path d="M17.9 15a7 7 0 0 1-11.7 2L4 15" />
        </>
      )}
      {name === "chevron-down" && <path d="m6 9 6 6 6-6" />}
      {name === "plus" && <path d="M12 5v14M5 12h14" />}
      {name === "x" && <path d="M6 6l12 12M18 6 6 18" />}
      {name === "arrow-up" && <path d="M12 19V5m0 0-6 6m6-6 6 6" />}
      {name === "arrow-down" && <path d="M12 5v14m0 0 6-6m-6 6-6-6" />}
      {name === "pulse" && <path d="M3 12h4l2.5-7 4 14 2.5-7H21" />}
      {name === "clock" && (
        <>
          <circle cx="12" cy="12" r="8" />
          <path d="M12 8v4l3 2" />
        </>
      )}
      {name === "news" && (
        <>
          <path d="M5 5h11a2 2 0 0 1 2 2v12H7a2 2 0 0 1-2-2V5Z" />
          <path d="M18 9h1a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2h-1" />
          <path d="M8 9h5M8 13h5M8 17h3" />
        </>
      )}
      {name === "flag" && (
        <>
          <path d="M5 21V4" />
          <path d="M5 4h11l-2 4 2 4H5" />
        </>
      )}
      {name === "target" && (
        <>
          <circle cx="12" cy="12" r="8" />
          <circle cx="12" cy="12" r="3" />
        </>
      )}
      {name === "wallet" && (
        <>
          <rect x="3" y="6" width="18" height="13" rx="2" />
          <path d="M3 9h18" />
          <path d="M16 14h2" />
        </>
      )}
      {name === "candles" && (
        <>
          <path d="M7 4v3M7 17v3M7 7h0M7 14h0" />
          <rect x="5" y="7" width="4" height="7" rx="0.7" />
          <path d="M17 3v3M17 18v3" />
          <rect x="15" y="6" width="4" height="12" rx="0.7" />
        </>
      )}
      {name === "trend" && (
        <>
          <path d="m4 16 5-5 4 3 7-8" />
          <path d="M15 6h5v5" />
        </>
      )}
      {name === "sliders" && (
        <>
          <path d="M4 7h10M18 7h2M4 17h2M10 17h10" />
          <circle cx="16" cy="7" r="2" />
          <circle cx="8" cy="17" r="2" />
        </>
      )}
    </svg>
  );
}
