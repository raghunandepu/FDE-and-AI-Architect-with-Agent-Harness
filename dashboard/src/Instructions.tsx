import { getInstructions } from "./api";
import { useLoad } from "./hooks";

export function Instructions() {
  const { data, failed } = useLoad(getInstructions, null);

  return (
    <>
      <h1>Agent instructions</h1>
      <p className="muted">What the UnderCover Agent is told. Read only.</p>
      <section className="panel">
        {data ? (
          <pre className="instructions">{data.text}</pre>
        ) : (
          <p>
            {failed ? "The instructions could not be loaded." : "Loading..."}
          </p>
        )}
      </section>
    </>
  );
}
