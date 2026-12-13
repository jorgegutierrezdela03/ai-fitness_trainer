"use client";

import dynamic from "next/dynamic";
import { useRouter } from "next/navigation";

const CalendarScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.CalendarScreen),
  { ssr: false },
);

export default function CalendarPage() {
  const router = useRouter();
  return <CalendarScreen apiBaseUrl="" onBack={() => router.push("/")} />;
}
