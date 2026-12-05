import { ClaimPage } from "./ClaimPage";
import { useHash } from "./hooks";
import { Instructions } from "./Instructions";
import { Queue } from "./Queue";
import "./styles.css";

const CLAIM_ROUTE = /^#\/claims\/([\w-]+)$/;

export function App() {
  const hash = useHash();
  const claimId = CLAIM_ROUTE.exec(hash)?.[1];

  return (
    <>
      <header>
        <a className="brand" href="#/">
          UnderCover
        </a>
        <span className="tagline">Travel insurance claims</span>
        <nav>
          <a href="#/">Queue</a>
          <a href="#/instructions">Agent instructions</a>
        </nav>
      </header>
      <main>
        {hash === "#/instructions" && <Instructions />}
        {claimId && <ClaimPage key={claimId} claimId={claimId} />}
        {hash !== "#/instructions" && !claimId && <Queue />}
      </main>
    </>
  );
}
