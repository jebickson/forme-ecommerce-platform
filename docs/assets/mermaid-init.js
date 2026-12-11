mermaid.initialize({ startOnLoad: false, securityLevel: "strict", suppressErrorRendering: true });
document$.subscribe(async () => {
  try {
    await mermaid.run({ querySelector: ".shop-mermaid", suppressErrors: true });
  } catch {
    // Diagram source remains readable when rendering is unavailable.
  }
});
