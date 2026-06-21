import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function fmt(value: number | null | undefined) {
  return new Intl.NumberFormat("es-CL").format(value ?? 0);
}

export function pct(value: number | null | undefined) {
  return `${(value ?? 0).toLocaleString("es-CL", { maximumFractionDigits: 1 })}%`;
}

export function shortHash(value: string | null | undefined) {
  return value ? value.slice(0, 12) : "sin-hash";
}

