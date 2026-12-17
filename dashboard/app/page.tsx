import { Suspense } from "react";
import { AuthGate } from "@/components/AuthGate";
import { Feed } from "@/components/Feed";

export default function Home() {
  return (
    <AuthGate>
      <Suspense fallback={null}>
        <Feed />
      </Suspense>
    </AuthGate>
  );
}
