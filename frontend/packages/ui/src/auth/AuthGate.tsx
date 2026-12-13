import type { ReactNode } from "react";
import { ActivityIndicator, View } from "react-native";

import { AuthProvider, useAuth } from "./AuthProvider";
import { AuthScreen } from "./AuthScreen";

function Gate({ children }: { children: ReactNode }) {
  const { ready, user } = useAuth();
  if (!ready) {
    return (
      <View className="flex-1 items-center justify-center bg-abyss-950 web:min-h-screen">
        <ActivityIndicator />
      </View>
    );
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
