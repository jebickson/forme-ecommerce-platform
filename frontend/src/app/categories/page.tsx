import { CategoryCards } from "@/components/category-cards";
import { SectionHeading } from "@/components/section-heading";

export default function CategoriesPage() {
  return (
    <div className="page-container py-6 sm:py-8">
      <SectionHeading
        title="Shop by category"
      />
      <CategoryCards />
    </div>
  );
}
