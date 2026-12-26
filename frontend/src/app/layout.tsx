import type { ReactNode } from "react";
import type { Metadata } from "next";
import { Navbar } from "@/components/Navbar";
import "./globals.css";

export const metadata: Metadata = {
  title: "Krikbuzz Live",
  description: "Live cricket scores, predictions, and match chat.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="bg-white text-neutral-900 antialiased">
        <Navbar />
        {children}
      </body>
    </html>
  );
}
