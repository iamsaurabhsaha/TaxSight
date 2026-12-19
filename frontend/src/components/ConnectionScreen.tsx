interface Props {
  message: string;
  /** True when the local service answered with an error, false when it could not be reached. */
  reachable: boolean;
  onRetry: () => void;
  onStart: () => void;
}

export function ConnectionScreen({ message, reachable, onRetry, onStart }: Props) {
  return (
    <main className="connection-screen">
      <a className="brand-lockup" href="#connection-title">
        <span className="brand-mark" aria-hidden="true">T</span><span>TaxSight</span>
      </a>
      <section className="panel">
        <span className="connection-screen__symbol" aria-hidden="true">···</span>
        {reachable ? <>
          <p className="eyebrow">Local data unavailable</p>
          <h1 id="connection-title">TaxSight couldn’t open your returns.</h1>
          <p>{message}</p>
          <p>General tax questions still work from Start here. No return data was sent elsewhere.</p>
        </> : <>
          <p className="eyebrow">Local service unavailable</p>
          <h1 id="connection-title">The private TaxSight service isn’t responding.</h1>
          <p>{message}</p>
          <p>Start TaxSight from Terminal with <code>taxsight ui</code>, then retry. No return data was sent elsewhere.</p>
        </>}
        <button className="button button--primary" type="button" onClick={onRetry}>Try again</button>{" "}
        <button className="text-button" type="button" onClick={onStart}>Start here</button>
      </section>
    </main>
  );
}
