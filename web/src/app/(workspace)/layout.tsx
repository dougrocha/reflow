import { BuildsGate } from "@/components/builds/builds-gate";
// Full-height tools (viewer, inspector). Nothing here scrolls the window: panels scroll inside.
export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  const content = <div className="flex h-dvh flex-col overflow-hidden bg-background text-foreground">{children}</div>;
  return <BuildsGate otherwise={content} fallback={content}>{content}</BuildsGate>;
}
