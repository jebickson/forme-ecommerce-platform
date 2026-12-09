export function productImageSrc(source: string): string {
  // Older catalog rows point at files shipped by this same storefront.
  const local = source.match(/^https?:\/\/(?:localhost|127\.0\.0\.1):(?:3000|3443)(\/product-images\/[\w.-]+)$/i);
  return local?.[1] ?? source;
}
