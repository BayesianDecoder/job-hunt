import type { Metadata } from "next";
import { AuthGate } from "@/components/AuthGate";
import { Coverage } from "@/components/Coverage";

export const metadata: Metadata = { title: "Coverage" };

export default function CoveragePage() {
  return (
    <AuthGate>
      <Coverage />
    </AuthGate>
  );
}
