import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Purpose-Adaptive Strategic News Analysis Harness",
  description: "Modular research workspace combining evidence verification and game-theoretic strategic analysis.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
