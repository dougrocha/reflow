const r = await Bun.build({ entrypoints: ["/tmp/ollama-r5/scripts/sup-probe.ts"], outdir: "/tmp/ollama-r5/sup-build", target: "node" });
if (!r.success) { console.error(r.logs.join("\n")); process.exit(1); }
console.log("built", r.outputs.map((o) => o.path));
