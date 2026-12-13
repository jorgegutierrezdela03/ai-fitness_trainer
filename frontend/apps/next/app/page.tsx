"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const AuthGate = dynamic(() => import("@fitevidence/ui").then((module) => module.AuthGate), {
  ssr: false,
});

// Reanimated needs browser APIs such as requestAnimationFrame, so animated
// screens render on the client only.
const TrainerScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.TrainerScreen),
  { ssr: false },
);

export default function Page() {
  const router = useRouter();
  // Empty base URL: requests go to /api on this origin and Next.js proxies them.
  return (
    <AuthGate apiBaseUrl="">
      <TrainerScreen
        apiBaseUrl=""
        onOpenMetrics={() => router.push("/metrics")}
        onOpenCalendar={() => router.push("/calendar")}
      />
    </AuthGate>
  );
}
