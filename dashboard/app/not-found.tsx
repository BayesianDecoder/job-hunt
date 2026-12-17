import Link from "next/link";

export default function NotFound() {
  return (
    <main className="gate">
      <p className="gate-note">There&apos;s no page at this address.</p>
      <Link className="btn" href="/">Go to the job list</Link>
    </main>
  );
}
