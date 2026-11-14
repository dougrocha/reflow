import { dataRoot, resolverFile } from "@/lib/paths";
import { fileStore } from "@/lib/resolver";
import { manifestIsReady, resolveRequest } from "@/lib/resolver/resolve";

// Does a PDF link have a ready conversion? The answer and its rules are in @/lib/resolver/resolve.

const store = fileStore(resolverFile(dataRoot()));

export const GET = (req: Request) => resolveRequest(req, { store, isReady: (id) => manifestIsReady(id) });
