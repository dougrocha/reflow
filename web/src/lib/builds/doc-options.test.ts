import { describe, expect, test } from "bun:test";
import { existsSync } from "node:fs";
import { HAIKU_CANDIDATES, HAIKU_OPTIONS, SAMPLE_DOCS, variantsOf } from "../../docs";
import { buildOptions, convertArgs, docOptions, provenanceSpec, reflowEnv, samplePdf, usesAnthropic } from "../../../scripts/freshness";

describe("per-document convert options (#261)", () => {
  test("every candidate has a -haiku variant of the same PDF with the Haiku options", () => {
    expect(HAIKU_CANDIDATES).toHaveLength(10);
    for (const slug of HAIKU_CANDIDATES) {
      const base = SAMPLE_DOCS.find((d) => d.slug === slug);
      const variant = SAMPLE_DOCS.find((d) => d.slug === `${slug}-haiku`);
      expect(base?.options).toBeUndefined();
      expect(variant?.source).toBe(base!.source);
      expect(variant?.options).toEqual(HAIKU_OPTIONS);
      expect(existsSync(samplePdf(base!.source))).toBe(true);
      expect(variantsOf(variant!).map((d) => [d.slug, d.variant])).toEqual([[slug, undefined], [`${slug}-haiku`, "haiku"]]);
    }
    expect(new Set(SAMPLE_DOCS.map((d) => d.slug)).size).toBe(SAMPLE_DOCS.length);
    const defaults = SAMPLE_DOCS.filter((d) => !d.variant);
    expect(new Set(defaults.map((d) => d.source)).size).toBe(defaults.length); // a PDF has one default
  });

  test("a document's options go over the build's, and become convert-many flags", () => {
    const variant = SAMPLE_DOCS.find((d) => d.slug === "az-pharmacy-claim-haiku")!;
    const own = docOptions(variant, buildOptions({ REFLOW_ENGINE: "hybrid", REFLOW_ALT_TEXT: "local" } as unknown as NodeJS.ProcessEnv));
    expect(own.engine).toBe("hybrid");
    expect(own.alt_text).toBe("anthropic");
    expect(convertArgs(own)).toEqual([
      "--engine", "hybrid", "--alt-text", "anthropic", "--alt-text-model", "claude-haiku-5-5",
      "--assist-provider", "anthropic", "--assist-model", "claude-haiku-5-5",
      "--assist-labels", "--assist-structure", "--assist-scan-fields",
    ]);
    expect(convertArgs({})).toEqual([]);
  });

  test("only a conversion that asks the Anthropic API needs the key", () => {
    expect(usesAnthropic(HAIKU_OPTIONS)).toBe(true);
    expect(usesAnthropic({})).toBe(false);
    expect(usesAnthropic({ assist_provider: "anthropic" })).toBe(false); // no assist asked
    expect(usesAnthropic({ alt_text: "anthropic" })).toBe(true);
    expect(usesAnthropic({ assist_provider: "anthropic", assist_labels: true })).toBe(true);
  });

  test("no reflow process inherits ANTHROPIC_API_KEY, which Bun loads from .env", () => {
    const env = reflowEnv({ ANTHROPIC_API_KEY: "sk-test", PATH: "/bin" } as unknown as NodeJS.ProcessEnv);
    expect("ANTHROPIC_API_KEY" in env).toBe(false);
    expect(env.PATH).toBe("/bin");
  });

  test("the provenance spec carries a document's own options", () => {
    const spec = provenanceSpec(["az-pharmacy-claim", "az-pharmacy-claim-haiku"], { data: "/tmp/x" }, {});
    expect("options" in spec.docs[0]).toBe(false);
    expect((spec.docs[1] as { options?: object }).options).toEqual(HAIKU_OPTIONS);
  });
});
