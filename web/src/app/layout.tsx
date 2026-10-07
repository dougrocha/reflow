import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "reflow viewer",
  description: "Accessible HTML transcripts of PDF documents",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
