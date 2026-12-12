import { expect, test } from "bun:test";
import { absentSources } from "./freshness";

test("absentSources names the documents whose source PDF is not on disk", () => {
  const docs = [{ slug: "here", source: "here.pdf" }, { slug: "gone", source: "gone.pdf" }];
  expect(absentSources(docs, (path) => path.endsWith("here.pdf")).map((d) => d.slug)).toEqual(["gone"]);
});
