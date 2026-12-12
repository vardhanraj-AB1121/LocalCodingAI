import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "LocalCodingAI",
  description: "A private local AI coding assistant running on your laptop",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
