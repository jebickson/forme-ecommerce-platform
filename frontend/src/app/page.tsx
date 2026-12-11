import { HomeRecommendations } from "@/components/home-recommendations";
import { MarketplaceHome, MarketplaceCollections } from "@/components/marketplace-home";
import { ProductShelf } from "@/components/product-grid";

export default function HomePage() {
  return (
    <div className="market-home space-y-4 pt-4 sm:space-y-5 sm:pt-5">
      <MarketplaceHome />
      <ProductShelf title="Featured products" filters={{ limit: 8 }} />
      <MarketplaceCollections />
      <ProductShelf title="New arrivals" filters={{ sort: "newest", limit: 8 }} href="/products?sort=newest" />
      <HomeRecommendations />
    </div>
  );
}
