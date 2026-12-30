module.exports = function testOrigin(target) {
  const raw = target || "https://hdvia.vn";
  const url = new URL(raw);
  if (url.protocol !== "https:" || url.username || url.password || url.port ||
      url.pathname !== "/" || url.search || url.hash ||
      !(/^(?:hdvia\.vn|www\.hdvia\.vn|hdvia-(?:1-0-staging-)?[a-z0-9]+-thanhhaitk01\.vercel\.app)$/.test(url.hostname))) {
    throw new Error("Unapproved HDVIA test origin.");
  }
  return url.hostname === "www.hdvia.vn" ? "https://hdvia.vn" : url.origin;
};
