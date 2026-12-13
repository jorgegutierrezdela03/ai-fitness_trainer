"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const AuthGate = dynamic(() => import("@fitevidence/ui").then((module) => module.AuthGate), {
  ssr: false,
});

const MetricsScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.MetricsScreen),
  { ssr: false },
);

export default function MetricsPage() {
  const router = useRouter();
  return (
    <AuthGate apiBaseUrl="">
      <MetricsScreen apiBaseUrl="" onBack={() => router.push("/")} />
    </AuthGate>
  );
}
