"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const AuthGate = dynamic(() => import("@fitevidence/ui").then((module) => module.AuthGate), {
  ssr: false,
});

// Reanimated needs browser APIs such as requestAnimationFrame, so animated
// screens render on the client only.
const CalendarScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.CalendarScreen),
  { ssr: false },
);

/** Home after login: the calendar of routines. */
export default function Page() {
  const router = useRouter();
  // Empty base URL: requests go to /api on this origin and Next.js proxies them.
  return (
    <AuthGate apiBaseUrl="">
      <CalendarScreen
        apiBaseUrl=""
        onGenerate={(day) => router.push(`/generate?day=${day}`)}
        onModify={(routineId) => router.push(`/generate?routine=${encodeURIComponent(routineId)}`)}
        onOpenMetrics={() => router.push("/metrics")}
      />
    </AuthGate>
  );
}
