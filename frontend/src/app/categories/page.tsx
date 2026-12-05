import { CategoryCards } from "@/components/category-cards";
import { SectionHeading } from "@/components/section-heading";

export default function CategoriesPage() {
  return (
    <div className="page-container py-12 sm:py-16">
      <SectionHeading
        description="A thoughtful edit for every corner of your home, and every part of your day."
        eyebrow="Find your focus"
        title="Browse by category"
      />
      <CategoryCards />
    </div>
  );
}
