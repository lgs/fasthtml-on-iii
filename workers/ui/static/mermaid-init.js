const diagrams = document.querySelectorAll("pre.mermaid");

if (diagrams.length) {
  try {
    const { default: mermaid } = await import(
      "https://cdn.jsdelivr.net/npm/mermaid@11.12.2/dist/mermaid.esm.min.mjs"
    );
    mermaid.initialize({
      startOnLoad: false,
      securityLevel: "strict",
      theme: "neutral",
      flowchart: { useMaxWidth: true },
    });
    await mermaid.run({ nodes: diagrams });
    diagrams.forEach((diagram) => diagram.classList.add("diagram-ready"));
  } catch {
    diagrams.forEach((diagram) => diagram.classList.add("diagram-failed"));
  }
}
