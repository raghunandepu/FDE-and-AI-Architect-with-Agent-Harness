import { useCallback, useState } from "react";
import {
  getClaim,
  getPolicy,
  listHandlers,
  signOff,
  type ClaimDetail,
  type Decision,
  type Handler,
} from "./api";
import { label, money, time } from "./format";
import { useLoad } from "./hooks";
import { StatusBadge } from "./StatusBadge";

function PolicyPanel({ policyId }: Readonly<{ policyId: string }>) {
  const load = useCallback(() => getPolicy(policyId), [policyId]);
  const { data: policy } = useLoad(load, null);
  if (!policy) return null;
  return (
    <section className="panel">
      <h2>Policy</h2>
      <p>
        <span className="mono">{policy.policy_id}</span>, {label(policy.plan)}{" "}
        plan, bought {policy.purchased_on}
      </p>
      <p>
        {policy.trip.destination}, {policy.trip.departs_on} to{" "}
        {policy.trip.returns_on}. Trip cost{" "}
        <span className="mono">{money(policy.trip.trip_cost)}</span>.
      </p>
      <p>Travelers: {policy.travelers.join(", ")}</p>
      <p>
        Add-ons:{" "}
        {policy.add_ons.length
          ? policy.add_ons.map((addOn) => addOn.name).join(", ")
          : "none"}
      </p>
    </section>
  );
}

function SignOff({
  claim,
  handlers,
  onDone,
}: Readonly<{
  claim: ClaimDetail;
  handlers: Handler[];
  onDone: (claim: ClaimDetail) => void;
}>) {
  const [handlerId, setHandlerId] = useState("");
  const [failed, setFailed] = useState(false);

  const submit = () => {
    signOff(claim.claim_id, handlerId)
      .then(onDone)
      .catch(() => {
        setFailed(true);
      });
  };

  return (
    <div className="signoff">
      <p>
        This payout is over the $1,000 limit. A handler must sign off before it
        is paid.
      </p>
      <label>
        Handler{" "}
        <select
          value={handlerId}
          onChange={(event) => {
            setHandlerId(event.target.value);
          }}
        >
          <option value="">Choose a handler</option>
          {handlers.map((handler) => (
            <option key={handler.handler_id} value={handler.handler_id}>
              {handler.name}
            </option>
          ))}
        </select>
      </label>{" "}
      <button type="button" disabled={!handlerId} onClick={submit}>
        Sign off and pay
      </button>
      {failed && <p className="alert">Sign-off failed.</p>}
    </div>
  );
}

function DecisionPanel({
  claim,
  handlers,
  onDone,
}: Readonly<{
  claim: ClaimDetail;
  handlers: Handler[];
  onDone: (claim: ClaimDetail) => void;
}>) {
  const decision: Decision | null = claim.decision;
  const signedBy = handlers.find((h) => h.handler_id === claim.signed_off_by);
  return (
    <section className="panel">
      <h2>Decision</h2>
      {!decision && <p className="muted">No decision yet.</p>}
      {decision && (
        <>
          <p>
            <span className={`badge outcome ${decision.outcome}`}>
              {label(decision.outcome)}
            </span>{" "}
            <span className="mono">{money(decision.payout)}</span>
          </p>
          <p>{decision.reason}</p>
          <p>
            <strong>Policy:</strong> {decision.policy_section}
          </p>
          <p>
            <strong>Calculation:</strong>{" "}
            <span className="mono">{decision.calculation}</span>
          </p>
          {claim.status === "awaiting_signoff" && (
            <SignOff claim={claim} handlers={handlers} onDone={onDone} />
          )}
          {signedBy && <p>Signed off by {signedBy.name}.</p>}
          {claim.paid_amount !== null && (
            <p>
              Paid <span className="mono">{money(claim.paid_amount)}</span>.
            </p>
          )}
        </>
      )}
    </section>
  );
}

const KIND_LABELS: Record<string, string> = {
  status: "Status",
  tool_call: "Step",
  tool_result: "Result",
  message: "Agent",
};

function Activity({ claim }: Readonly<{ claim: ClaimDetail }>) {
  return (
    <section className="panel">
      <h2>Agent activity</h2>
      {claim.events.length === 0 && <p className="muted">Nothing yet.</p>}
      <ol className="activity">
        {claim.events.map((event) => (
          <li key={event.id} className={event.kind}>
            <span className="mono muted">{time(event.at)}</span>{" "}
            <strong>{KIND_LABELS[event.kind] ?? event.kind}</strong>
            <div className="mono event-text">{event.text}</div>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function ClaimPage({ claimId }: Readonly<{ claimId: string }>) {
  const load = useCallback(() => getClaim(claimId), [claimId]);
  const { data: claim, failed, setData } = useLoad(load, 2000);
  const { data: handlers } = useLoad(listHandlers, null);

  if (!claim) {
    return (
      <p>{failed ? `Claim ${claimId} could not be loaded.` : "Loading..."}</p>
    );
  }

  return (
    <>
      <p>
        <a href="#/">Back to the queue</a>
      </p>
      <h1>
        <span className="mono">{claim.claim_id}</span>{" "}
        <StatusBadge status={claim.status} />
      </h1>
      <p className="muted">
        {claim.customer_name}, {label(claim.claim_type)}, filed{" "}
        {claim.submitted_on}. Incident on {claim.incident_date} in{" "}
        {claim.incident_location}.
      </p>
      <div className="columns">
        <div>
          <section className="panel">
            <h2>Customer's story</h2>
            <p>{claim.story}</p>
            <table className="items">
              <tbody>
                {claim.items.map((item) => (
                  <tr key={item.description}>
                    <td>{item.description}</td>
                    <td>{label(item.category)}</td>
                    <td className="mono right">{money(item.amount)}</td>
                  </tr>
                ))}
                <tr>
                  <th colSpan={2}>Total claimed</th>
                  <td className="mono right">{money(claim.amount_claimed)}</td>
                </tr>
              </tbody>
            </table>
          </section>
          <section className="panel">
            <h2>Documents</h2>
            {claim.documents.map((doc) => (
              <div key={doc.name} className="document">
                <strong>{doc.name}</strong>{" "}
                <span className="muted">{label(doc.type)}</span>
                <p>{doc.content}</p>
              </div>
            ))}
          </section>
          <PolicyPanel policyId={claim.policy_id} />
        </div>
        <div>
          <DecisionPanel
            claim={claim}
            handlers={handlers ?? []}
            onDone={setData}
          />
          <Activity claim={claim} />
        </div>
      </div>
    </>
  );
}
