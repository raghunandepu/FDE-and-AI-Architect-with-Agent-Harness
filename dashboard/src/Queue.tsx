import { listClaims } from "./api";
import { money, label, STATUSES, STATUS_LABELS } from "./format";
import { useLoad } from "./hooks";
import { StatusBadge } from "./StatusBadge";

export function Queue() {
  const { data: claims, failed } = useLoad(listClaims, 3000);

  if (!claims) {
    return <p>{failed ? "The queue could not be loaded." : "Loading..."}</p>;
  }

  return (
    <>
      <h1>Claims queue</h1>
      <div className="counts">
        {STATUSES.map((status) => (
          <div key={status} className={`panel count ${status}`}>
            <span className="number">
              {claims.filter((claim) => claim.status === status).length}
            </span>
            <span>{STATUS_LABELS[status]}</span>
          </div>
        ))}
      </div>
      <table className="queue">
        <thead>
          <tr>
            <th>Claim</th>
            <th>Customer</th>
            <th>Type</th>
            <th>Summary</th>
            <th className="right">Claimed</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {claims.map((claim) => (
            <tr key={claim.claim_id}>
              <td className="mono">
                <a href={`#/claims/${claim.claim_id}`}>{claim.claim_id}</a>
              </td>
              <td>{claim.customer_name}</td>
              <td>{label(claim.claim_type)}</td>
              <td>{claim.summary}</td>
              <td className="mono right">{money(claim.amount_claimed)}</td>
              <td>
                <StatusBadge status={claim.status} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
