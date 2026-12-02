"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const MetricsScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.MetricsScreen),
  { ssr: false },
);

export default function MetricsPage() {
  const router = useRouter();
  return <MetricsScreen apiBaseUrl="" onBack={() => router.push("/")} />;
}
