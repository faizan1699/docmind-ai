import type { Metadata } from "next";

import { Providers } from "@/components/providers";

import "./globals.css";

export const metadata: Metadata = {
  title: {
    default: "DocMind AI — Your documents, understood",
    template: "%s · DocMind AI",
  },
  description:
    "Ask questions across your PDFs with grounded answers, page-level citations, collections and study tools.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
