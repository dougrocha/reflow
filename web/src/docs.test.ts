import { describe, expect, test } from "bun:test";
import { collectionOf } from "./docs";

describe("collectionOf", () => {
  test("names the collection by the source's top folder", () => {
    expect(collectionOf("azblue/site/hipaa-npp.pdf")).toBe("azblue");
    expect(collectionOf("azblue/ma-provider-directory-pima.pdf")).toBe("azblue");
    expect(collectionOf("docaccess/01-chem-math.pdf")).toBe("docaccess");
  });
});
