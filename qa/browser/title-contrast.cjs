// Only the approved white title has this contract. Other text on images stays
// unmeasured until its rendering can be checked separately.
function inspectTitle([background, white, black, repeat]) {
  const {width, height, data} = background;
  for (const frame of [background, white, black, repeat]) {
    if (width !== frame.width || height !== frame.height || frame.data.length !== width * height * 4)
      throw new Error('Inconsistent title geometry');
  }
  const linear = Array.from({length: 256}, (_, i) => {
    const s = i / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  });
  // The rasterizer may round a gradient channel by one level between
  // frames. Take the brighter value for white text and reject larger shifts.
  for (let i = 0; i < data.length; i++) {
    if (Math.abs(data[i] - repeat.data[i]) > 1)
      throw new Error('Background moved during title measurement');
  }
  const channel = i => linear[Math.max(data[i], repeat.data[i])];
  let pixels = 0, ratio = Infinity, x, y;
  for (let i = 0; i < data.length; i += 4) {
    // The difference between white and black ink isolates the glyphs, even
    // over white artwork. Use the original ink, not antialiased edge colors.
    if (white.data[i] - black.data[i] <= 1) continue;
    if (data[i + 3] !== 255) throw new Error('Transparent title background');
    const luminance = 0.2126 * channel(i) + 0.7152 * channel(i+1) + 0.0722 * channel(i+2);
    const contrast = 1.05 / (luminance + 0.05);
    pixels++;
    if (contrast < ratio) {
      ratio = contrast;
      x = i / 4 % width;
      y = Math.floor(i / 4 / width);
    }
  }
  if (!pixels) throw new Error('Missing title glyphs');
  return {pixels, ratio, x, y, width, height};
}

async function measureTitle(page, title, output) {
  const heading = page.locator('#hdvia-home-title');
  await heading.evaluate(async el => {
    await document.fonts.ready;
    const style = getComputedStyle(el);
    if (style.color !== 'rgb(255, 255, 255)' || el.childElementCount || style.opacity !== '1')
      throw new Error('Unexpected title ink');
    const images = getComputedStyle(el.parentElement).backgroundImage;
    const urls = [...images.matchAll(/url\("([^"]+)"\)/g)].map(m => m[1]);
    if (!urls.length) throw new Error('Missing hero artwork');
    await Promise.all(urls.map(src => {
      const image = new Image();
      image.src = src;
      return image.decode();
    }));
  });
  const frames = [];
  for (const color of ['transparent', 'white', 'black', 'repeat']) {
    // Playwright removes each temporary rule at the end of the capture.
    const png = await heading.screenshot({
      animations: 'disabled', path: output + '-' + color + '.png',
      style: 'body .page .hdvia-home-hero #hdvia-home-title {color:' + (color === 'repeat' ? 'transparent' : color) +
             ' !important; text-shadow:none !important; transition:none !important}',
    });
    frames.push(png.toString('base64'));
  }
  const decoded = await page.evaluateHandle(async frames => Promise.all(frames.map(async encoded => {
    const bytes = Uint8Array.from(atob(encoded), c => c.charCodeAt(0));
    const bitmap = await createImageBitmap(new Blob([bytes], {type:'image/png'}));
    const {width, height} = bitmap;
    const ctx = new OffscreenCanvas(width, height).getContext('2d');
    ctx.drawImage(bitmap, 0, 0);
    bitmap.close();
    return ctx.getImageData(0, 0, width, height);
  })), frames);
  try {
    return {...await page.evaluate(inspectTitle, decoded), minimum: title.minimum};
  } finally {
    await decoded.dispose();
  }
}

module.exports = {inspectTitle, measureTitle};
