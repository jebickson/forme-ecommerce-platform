import type { Metadata } from "next";
import Link from "next/link";

import { SectionHeading } from "@/components/section-heading";
import { Button } from "@/components/ui/button";

export const metadata: Metadata = {
  title: "About",
  description: "Meet JebicksonShop and explore our considered collection of homewares and everyday essentials.",
};

export default function AboutPage() {
  return (
    <div className="page-container max-w-4xl py-14 sm:py-20">
      <SectionHeading
        eyebrow="Our story"
        title="About JebicksonShop"
        description="Considered essentials for quieter, more intentional everyday living."
      />
      <section className="space-y-5 rounded-[28px] border border-border bg-card p-6 sm:p-10">
        <h2 className="font-heading text-2xl">Thoughtful objects, made to last</h2>
        <p className="max-w-xl leading-7 text-muted-foreground">
          We bring together useful, carefully designed pieces for the spaces and routines you return to every day.
        </p>
        <Button className="rounded-full" nativeButton={false} render={<Link href="/products" />}>
          Explore the collection
        </Button>
      </section>
    </div>
  );
}
