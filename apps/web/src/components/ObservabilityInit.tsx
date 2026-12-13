"use client";

import { useEffect } from "react";
import { initBrowserSentry } from "@/lib/sentry";

export function ObservabilityInit() {
  useEffect(() => {
    initBrowserSentry();
  }, []);
  return null;
}
