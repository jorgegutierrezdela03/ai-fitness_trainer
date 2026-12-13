"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const AuthGate = dynamic(() => import("@fitevidence/ui").then((module) => module.AuthGate), {
  ssr: false,
});

const CalendarScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.CalendarScreen),
  { ssr: false },
);

export default function CalendarPage() {
  const router = useRouter();
  return (
    <AuthGate apiBaseUrl="">
      <CalendarScreen apiBaseUrl="" onBack={() => router.push("/")} />
    </AuthGate>
  );
}
