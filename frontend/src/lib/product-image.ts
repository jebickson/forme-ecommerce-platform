import catalogImages from "./catalog-images.json";

const replacementImages: Readonly<Record<string, string>> = catalogImages;
const legacyPlaceholder = /^(?:https?:\/\/(?:3-26-206-124\.sslip\.io|(?:localhost|127\.0\.0\.1):(?:3000|3443)))?\/product-images\/(?:furniture|home-decor|kitchenware|lighting|stationery|accessories)\.jpg$/i;

export function productImageSrc(source: string, productId?: string): string {
  const replacement = productId && replacementImages[productId];
  if (replacement && (!source || legacyPlaceholder.test(source))) {
    return `/product-images/catalog/${replacement}`;
  }
  // Older catalog rows point at files shipped by this same storefront.
  const local = source.match(/^https?:\/\/(?:localhost|127\.0\.0\.1):(?:3000|3443)(\/product-images\/[\w.-]+)$/i);
  return local?.[1] ?? source;
}
