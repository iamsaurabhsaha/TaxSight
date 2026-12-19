export function formatCurrency(value: number | null | undefined, digits = 0): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  }).format(Number.isFinite(value) ? Number(value) : 0);
}

export function formatSignedCurrency(value: number | null | undefined): string {
  const amount = Number.isFinite(value) ? Number(value) : 0;
  const prefix = amount > 0 ? "+" : amount < 0 ? "−" : "";
  return `${prefix}${formatCurrency(Math.abs(amount))}`;
}

export function formatPercent(value: number | null | undefined): string {
  return `${(Number.isFinite(value) ? Number(value) : 0).toFixed(1)}%`;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "Not yet";
  return new Intl.DateTimeFormat("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

export function humanize(value: string): string {
  return value
    .replaceAll("_", " ")
    .replace(/\b\w/g, (character) => character.toUpperCase())
    .replace(/Policyengine/g, "PolicyEngine")
    .replace(/\bApi\b/g, "API")
    .replace(/\bLlm\b/g, "LLM");
}
