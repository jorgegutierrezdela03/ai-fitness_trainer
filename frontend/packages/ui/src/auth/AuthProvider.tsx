import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Platform } from "react-native";

import { fetchMe, login as loginRequest, logout as logoutRequest, register as registerRequest, setAuthToken, type User } from "../trainer/api";

const STORAGE_KEY = "fitevidence.auth-token";

/**
 * Keeps the login token between visits on the web. Native apps keep it in memory only, so
 * they ask for the password again after a restart; secure storage needs expo-secure-store.
 */
const tokenStorage = {
  read(): string | null {
    return Platform.OS === "web" && typeof localStorage !== "undefined" ? localStorage.getItem(STORAGE_KEY) : null;
  },
  write(token: string | null): void {
    if (Platform.OS !== "web" || typeof localStorage === "undefined") return;
    if (token) localStorage.setItem(STORAGE_KEY, token);
    else localStorage.removeItem(STORAGE_KEY);
  },
};

export interface AuthState {
  /** False until a stored session has been checked with the server. */
  ready: boolean;
  user: User | null;
  isAdmin: boolean;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

/** The session of the current user. Outside an AuthProvider nobody is logged in. */
export function useAuth(): AuthState {
  return (
    useContext(AuthContext) ?? {
      ready: true,
      user: null,
      isAdmin: false,
      login: async () => undefined,
      register: async () => undefined,
      logout: async () => undefined,
    }
  );
}

export function AuthProvider({ apiBaseUrl, children }: { apiBaseUrl: string; children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);

  const clear = useCallback(() => {
    setAuthToken(null);
    tokenStorage.write(null);
    setUser(null);
  }, []);

  const start = useCallback(
    (token: string, loggedIn: User) => {
      setAuthToken(token, clear);
      tokenStorage.write(token);
      setUser(loggedIn);
    },
    [clear],
  );

  useEffect(() => {
    const stored = tokenStorage.read();
    if (!stored) {
      setReady(true);
      return;
    }
    setAuthToken(stored, clear);
    fetchMe(apiBaseUrl)
      .then((loaded) => start(stored, loaded))
      .catch(() => clear())
      .finally(() => setReady(true));
  }, [apiBaseUrl, clear, start]);

  const value = useMemo<AuthState>(
    () => ({
      ready,
      user,
      isAdmin: user?.role === "admin",
      login: async (email, password) => {
        const response = await loginRequest(apiBaseUrl, email, password);
        start(response.token, response.user);
      },
      register: async (email, password) => {
        const response = await registerRequest(apiBaseUrl, email, password);
        start(response.token, response.user);
      },
      logout: async () => {
        await logoutRequest(apiBaseUrl).catch(() => undefined);
        clear();
      },
    }),
    [apiBaseUrl, clear, ready, start, user],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
