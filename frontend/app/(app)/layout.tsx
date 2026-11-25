import { redirect } from "next/navigation";
import { Shell } from "@/components/layout/shell";
import { ApiError, apiFetch } from "@/lib/api/server";
import type { User } from "@/lib/api/types";

/** Every signed-in page goes through here: the backend says who you are, or you go to the sign-in screen. */
export default async function AppLayout({ children }: { children: React.ReactNode }) {
  let user: User;
  try {
    user = await apiFetch<User>("/api/v1/auth/me/");
  } catch (error) {
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
      const status = await apiFetch<{ needs_setup: boolean }>("/api/v1/auth/status/").catch(() => ({ needs_setup: false }));
      redirect(status.needs_setup ? "/setup" : "/login");
    }
    throw error;
  }
  return <Shell user={user}>{children}</Shell>;
}
