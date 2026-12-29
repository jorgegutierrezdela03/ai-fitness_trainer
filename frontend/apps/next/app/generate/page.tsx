"use client";

import dynamic from "next/dynamic";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";

const AuthGate = dynamic(() => import("@fitevidence/ui").then((module) => module.AuthGate), {
  ssr: false,
});

const TrainerScreen = dynamic(
  () => import("@fitevidence/ui").then((module) => module.TrainerScreen),
  { ssr: false },
);

const DAY = /^\d{4}-\d{2}-\d{2}$/;

function Generate() {
  const router = useRouter();
  const params = useSearchParams();
  const day = params.get("day");
  const routineId = params.get("routine") ?? undefined;
  return (
    <AuthGate apiBaseUrl="">
      <TrainerScreen
        // A new key resets the form when the URL changes to another day or routine.
        key={`${day ?? ""}-${routineId ?? ""}`}
        apiBaseUrl=""
        day={day && DAY.test(day) ? day : undefined}
        routineId={routineId}
        onBack={() => router.push("/")}
      />
    </AuthGate>
  );
}

/** Form to generate a routine for a day (`?day=`) or to modify one (`?routine=`). */
export default function GeneratePage() {
  // useSearchParams needs a Suspense boundary so the page can still be prerendered.
  return (
    <Suspense>
      <Generate />
    </Suspense>
  );
}
