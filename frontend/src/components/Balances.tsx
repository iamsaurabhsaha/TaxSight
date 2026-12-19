import { formatCurrency } from "../lib/format";
import type { EstimateResult } from "../types";

export function Balances({ result }: { result: EstimateResult }) {
  const balances = [
    { name: "Federal", amount: result.federal_refund_or_owed },
    { name: result.state + " state", amount: result.state_refund_or_owed },
  ];
  return <section className="balances" aria-label="Separate balances">
    {balances.map(({ name, amount }) => <div key={name}>
      <span>{name} {amount < 0 ? "amount owed" : amount > 0 ? "refund" : "balance"}</span>
      <strong className={amount < 0 ? "debit" : ""}>{formatCurrency(Math.abs(amount), 2)}</strong>
    </div>)}
    <small>Federal and state balances are separate. A refund from one does not pay the other.</small>
  </section>;
}
