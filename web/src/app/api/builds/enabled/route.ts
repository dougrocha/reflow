import { buildsProbe } from "@/lib/builds/api";

// Whether builds are on: 200 {enabled} either way. The pages ask once after loading (builds-provider.tsx).
export const GET = () => buildsProbe();
