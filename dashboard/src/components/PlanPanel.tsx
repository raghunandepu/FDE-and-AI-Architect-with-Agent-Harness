import { api } from "../api";
import { REFRESH_MS, useLoad } from "../useLoad";
import { TodoChip } from "./Chips";
import { Message } from "./Message";

export function PlanPanel() {
  const { data: run, error } = useLoad(api.getLatestRun, REFRESH_MS);

  return (
    <section className="panel plan" aria-labelledby="plan-title">
      <h2 id="plan-title">Agent's plan</h2>
      {run === undefined && <Message error={error} />}
      {run === null && (
        <p className="muted">No run yet. The agent's plan appears here.</p>
      )}
      {run && (
        <>
          <p className="muted small">
            Run <span className="mono">{run.run_id}</span>, up to{" "}
            <span className="mono">{run.cap}</span> claims
            {run.finished_at ? ", finished" : ""}
          </p>
          {run.todos.length === 0 && (
            <p className="muted">The agent has not made its plan yet.</p>
          )}
          <ul className="todos">
            {run.todos.map((todo) => (
              <li key={todo.text}>
                <TodoChip status={todo.status} />
                <span>{todo.text}</span>
              </li>
            ))}
          </ul>
          {run.summary && <p className="summary">{run.summary}</p>}
        </>
      )}
    </section>
  );
}
