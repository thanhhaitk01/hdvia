// This function is serialized into the page by Playwright. Keep it self-contained.
// A transparent CSS background reveals the layers underneath, not opaque black.
function measureText(root) {
  function rgba(value) {
    if (!value.startsWith("rgb")) throw new Error("Unsupported computed color: " + value);
    const values = value.match(/[\d.]+/g).map(Number);
    return [...values.slice(0, 3), values[3] ?? 1];
  }
  function paint(foreground, background) {
    return background.map((channel, index) => foreground[index] * foreground[3] + channel * (1 - foreground[3]));
  }
  function luminance(channels) {
    return channels.reduce((total, channel, index) => {
      const value = channel / 255;
      return total + [0.2126, 0.7152, 0.0722][index] *
        (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    }, 0);
  }
  function background(element) {
    const layers = [];
    for (let node = element; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.backgroundImage !== "none") return null;
      const color = rgba(style.backgroundColor);
      layers.push(color);
      if (color[3] === 1) break;
    }
    return layers.reverse().reduce((composite, layer) => paint(layer, composite), [255, 255, 255]);
  }
  return [...root.querySelectorAll("*")].flatMap(element => {
    const text = [...element.childNodes].filter(node => node.nodeType === Node.TEXT_NODE)
      .map(node => node.textContent).join("").trim();
    if (!text || !element.getClientRects().length) return [];
    const style = getComputedStyle(element);
    if (style.visibility !== "visible") return [];
    const base = background(element);
    const ink = rgba(style.color);
    const size = parseFloat(style.fontSize);
    const large = size >= 24 || (size >= 18.667 && Number(style.fontWeight) >= 700);
    const foreground = base && luminance(paint(ink, base));
    const surface = base && luminance(base);
    const ratio = base && (Math.max(foreground, surface) + 0.05) / (Math.min(foreground, surface) + 0.05);
    return [{
      element: element.tagName.toLowerCase(),
      id: element.id,
      className: typeof element.className === "string" ? element.className : "",
      text: text.slice(0, 110),
      ink: style.color,
      background: base?.map(channel => Math.round(channel)),
      ratio,
      minimum: large ? 3 : 4.5,
    }];
  });
}

module.exports = measureText;
