import type { Metadata } from "next";
import { Suspense } from "react";
import { AuthGate } from "@/components/AuthGate";
import { AddJob } from "@/components/AddJob";

export const metadata: Metadata = { title: "Add a job" };

export default function AddPage() {
  return (
    <AuthGate>
      <Suspense fallback={null}>
        <AddJob />
      </Suspense>
    </AuthGate>
  );
}
