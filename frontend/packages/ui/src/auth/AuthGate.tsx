import type { ReactNode } from "react";

import { LoadingScreen } from "../components/Screen";
import { AuthProvider, useAuth } from "./AuthProvider";
import { AuthScreen } from "./AuthScreen";

function Gate({ children }: { children: ReactNode }) {
  const { ready, user } = useAuth();
  if (!ready) {
    return <LoadingScreen />;
  }
  return user ? <>{children}</> : <AuthScreen />;
}

/** Shows the login screen until there is a session, then the app. */
export function AuthGate({ apiBaseUrl, children }: { apiBaseUrl: string; children: ReactNode }) {
  return (
    <AuthProvider apiBaseUrl={apiBaseUrl}>
      <Gate>{children}</Gate>
    </AuthProvider>
  );
}
