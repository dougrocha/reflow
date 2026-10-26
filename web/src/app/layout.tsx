import type { Metadata } from "next";
import "./globals.css";
import { Geist, Geist_Mono } from "next/font/google";
import { cn } from "@/lib/utils";
import { SkipLink } from "@/components/app/skip-link";
import { BuildsProvider } from "@/components/builds/builds-provider";
import { BuildsSwitch } from "@/components/builds/builds-switch";

const geist = Geist({ subsets: ["latin"], variable: "--font-sans" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono" });

export const metadata: Metadata = {
  title: { default: "reflow", template: "%s · reflow" },
  description: "Accessible HTML transcripts of PDF documents",
};

// Build tracking (docs/builds.md) sits here, around the one content tree of every page, so it lasts
// across client navigations between the site and the workspace. The page stays static: only the
// BuildsSwitch island is rendered per request, and it is empty when builds are off.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={cn("font-sans", geist.variable, geistMono.variable)}>
      <body>
        <BuildsProvider>
          <SkipLink />
          {children}
          <BuildsSwitch />
        </BuildsProvider>
      </body>
    </html>
  );
}
