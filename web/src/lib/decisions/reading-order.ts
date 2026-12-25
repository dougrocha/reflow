import type { BlockRef } from "./types";

type Places = { before: string[]; after: string[] };

export type PageOrder = Places & { blocks: Record<string, BlockRef & { not?: Places }> };

export function placesOf(orders: PageOrder[], id: string): { order: PageOrder; places: Places } | null {
  const order = orders.find((o) => Object.hasOwn(o.blocks, id));
  const not = order?.blocks[id]!.not;
  if (!order || !not) return null;
  const left = (side: keyof Places) => order[side].filter((b) => !not[side].includes(b));
  const places = { before: left("before"), after: left("after") };
  return places.before.length || places.after.length ? { order, places } : null;
}
