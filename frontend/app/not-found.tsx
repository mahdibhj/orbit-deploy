import Link from "next/link";
import { Logo } from "@/components/layout/logo";

export default function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center px-4 text-center">
      <div>
        <div className="mx-auto mb-6 w-fit"><Logo size={44} /></div>
        <h1 className="text-xl font-semibold">Lost in orbit</h1>
        <p className="mt-2 text-sm text-muted-foreground">This page does not exist, or was deleted.</p>
        <Link href="/" className="mt-6 inline-block text-sm font-medium text-primary hover:underline">Back to the overview</Link>
      </div>
    </div>
  );
}
