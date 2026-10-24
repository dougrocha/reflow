import { NextResponse, type NextRequest } from "next/server";
import { buildsEnabled } from "@/lib/builds/gate";

// The gate of the /builds page, read before anything is rendered. A page cannot do it: under Cache
// Components it streams from inside a Suspense boundary, so by the time its code could call
// notFound() the status is already 200. Here it is a real 404 (the not-found page, for a path that
// does not exist). The API routes check the gate themselves (@/lib/builds/api).
export function proxy(request: NextRequest) {
  if (buildsEnabled()) return NextResponse.next();
  return NextResponse.rewrite(new URL("/builds-are-off", request.url));
}

export const config = { matcher: ["/builds", "/builds/:path*"] };
