// A production build must never serve fixtures: refuse `vite build` with VITE_MOCK_API=1
// unless ALLOW_MOCK_BUILD=1 says an offline fallback build is wanted on purpose.
export function assertNoMockBuild(command, env) {
  if (command === "build" && env.VITE_MOCK_API === "1" && env.ALLOW_MOCK_BUILD !== "1") {
    throw new Error(
      "VITE_MOCK_API=1 is set for a production build: the site would show sample data. " +
      "Unset it, or set ALLOW_MOCK_BUILD=1 for an offline fallback build (it shows the SAMPLE DATA banner)."
    );
  }
}
