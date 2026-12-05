import type { Status } from "./api";

const dollars = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export const money = (amount: number) => dollars.format(amount);

export const label = (text: string) =>
  text.charAt(0).toUpperCase() + text.slice(1).replaceAll("_", " ");

export const STATUS_LABELS: Record<Status, string> = {
  waiting: "Waiting",
  in_progress: "In progress",
  awaiting_signoff: "Waiting for sign-off",
  decided: "Decided",
};

export const STATUSES = Object.keys(STATUS_LABELS) as Status[];

export const time = (iso: string) =>
  new Date(iso).toLocaleTimeString("en-US", { hour12: false });
