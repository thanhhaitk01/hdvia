() => {
  const nodes = [...document.querySelectorAll("body *")];
  const colors = color => (color.match(/[\d.]+/g) || []).map(Number);
  const over = (top, back) => {
    const alpha = top[3] ?? 1;
    return back.map((channel, i) => channel * (1 - alpha) + top[i] * alpha);
  };
  const samples = [];
  const screenWidth = document.documentElement.clientWidth;
  const screenHeight = document.documentElement.clientHeight;
  for (const element of nodes) {
    if (element instanceof SVGElement || element.closest('svg,script,style,template,[aria-hidden="true"]')) continue;
    const closed = element.closest("details:not([open]),dialog:not([open])");
    if (closed && closed !== element && element.closest("summary")?.parentElement !== closed) continue;
    if (!element.checkVisibility?.({checkOpacity: true, checkVisibilityCSS: true}) && element.checkVisibility) continue;
    const name = element.localName;
    const placeholder = element.matches("input[placeholder],textarea[placeholder]") && !element.value;
    const field = element.matches("input:not([type=hidden],[type=checkbox],[type=radio],[type=file]),textarea,select");
    const control = field || element.matches("button,summary");
    const message = [...element.childNodes].find(node => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
    if (!message && !placeholder && !control) continue;
    const css = getComputedStyle(element);
    const bounds = element.getBoundingClientRect();
    if (css.visibility !== "visible" || !bounds.width || !bounds.height || element.matches(":disabled")) continue;
    if (element.closest(".hdvia-skip-link") && element !== document.activeElement) continue;
    const stack = [];
    for (let node = element; node; node = node.parentElement) stack.unshift(getComputedStyle(node));
    let background = [255, 255, 255];
    let painted = false;
    let opacity = 1;
    for (const style of stack) {
      const fill = colors(style.backgroundColor);
      if (fill.length >= 3) background = over(fill, background);
      if ((fill[3] ?? 1) === 1) painted = false;
      painted ||= style.backgroundImage !== "none";
      opacity *= Number(style.opacity);
    }
    if (opacity === 0) continue;
    let rect = bounds;
    if (message && !placeholder && !field) {
      const range = document.createRange();
      range.selectNodeContents(message);
      rect = range.getClientRects()[0] || bounds;
    }
    const x = Math.round(Math.max(0, rect.left + Math.min(rect.width / 2, field ? 14 : 32)));
    const y = Math.round(rect.top + rect.height / 2);
    const color = placeholder ? getComputedStyle(element, "::placeholder") : css;
    const fg = colors(color.color);
    if (fg.length < 3) continue;
    fg[3] = (fg[3] ?? 1) * opacity * (placeholder ? Number(color.opacity) : 1);
    const sample = {
      label: (placeholder ? element.placeholder : message?.textContent || element.selectedOptions?.[0]?.textContent || element.getAttribute("aria-label") || name).trim().slice(0, 72),
      selector: `${name}${element.id ? '#' + element.id : ''}${element.classList.length ? '.' + [...element.classList].slice(0, 2).join('.') : ''}`,
      group: field ? (placeholder ? "placeholder" : "field") : control ? "control" : name === "a" ? "link" : "text",
      foreground: fg,
      background,
      pixel: (painted || opacity < 1) && x < screenWidth && y >= 0 && y < screenHeight ? [x, y] : null,
      painted,
      threshold: parseFloat(css.fontSize) >= (parseInt(css.fontWeight, 10) >= 700 ? 18.67 : 24) ? 3 : 4.5,
    };
    samples.push(sample);
    if (field && parseFloat(css.borderTopWidth) > 0) {
      const border = colors(css.borderTopColor);
      if (border.length >= 3) samples.push({...sample, label: `${sample.label} · viền`, group: "boundary",
        foreground: border, threshold: 3, pixel: null});
    }
  }
  return {overflow: Math.max(0, document.documentElement.scrollWidth - innerWidth), samples};
}
