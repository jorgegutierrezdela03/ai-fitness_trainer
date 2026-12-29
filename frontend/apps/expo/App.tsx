import "./global.css";

import { AuthGate, CalendarScreen, MetricsScreen, TrainerScreen } from "@fitevidence/ui";
import { StatusBar } from "expo-status-bar";
import { colorScheme } from "nativewind";
import { useState } from "react";

// Dark is the primary theme. Remove this line to follow the system setting.
colorScheme.set("dark");

// iOS simulator and web: localhost. Android emulator: http://10.0.2.2:8000.
// Physical device: your computer's LAN address, e.g. http://192.168.1.20:8000.
const API_URL = process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000";

type Route =
  | { name: "calendar" }
  | { name: "metrics" }
  | { name: "generate"; day?: string; routineId?: string };

export default function App() {
  // The calendar is the home screen after login.
  const [route, setRoute] = useState<Route>({ name: "calendar" });
  const home = () => setRoute({ name: "calendar" });
  return (
    <AuthGate apiBaseUrl={API_URL}>
      {route.name === "metrics" ? (
        <MetricsScreen apiBaseUrl={API_URL} onBack={home} />
      ) : route.name === "generate" ? (
        <TrainerScreen apiBaseUrl={API_URL} day={route.day} routineId={route.routineId} onBack={home} />
      ) : (
        <CalendarScreen
          apiBaseUrl={API_URL}
          onGenerate={(day) => setRoute({ name: "generate", day })}
          onModify={(routineId) => setRoute({ name: "generate", routineId })}
          onOpenMetrics={() => setRoute({ name: "metrics" })}
        />
      )}
      <StatusBar style="light" />
    </AuthGate>
  );
}
