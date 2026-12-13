"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { bootstrapSession } from "@/lib/auth";
import { useAuthStore } from "@/store/auth";

export function Providers({ children }: { children: React.ReactNode }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 15_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );

  useEffect(() => {
    const handleUnauthorized = () => {
      queryClient.clear();
      useAuthStore.getState().setUnauthenticated();
    };
    window.addEventListener("docmind:unauthorized", handleUnauthorized);
    return () => window.removeEventListener("docmind:unauthorized", handleUnauthorized);
  }, [queryClient]);

  useEffect(() => {
    let active = true;
    bootstrapSession()
      .then((session) => {
        if (!active) return;
        if (session) {
          useAuthStore.getState().setAuthenticated(session.user);
        } else {
          useAuthStore.getState().setUnauthenticated();
        }
      })
      .catch(() => {
        if (active) useAuthStore.getState().setUnauthenticated();
      });
    return () => {
      active = false;
    };
  }, []);

  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}
