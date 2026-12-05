import Link from "next/link";
import { ArrowLeft } from "lucide-react";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <div className="page-container flex min-h-[60vh] flex-col items-center justify-center py-16 text-center">
      <p className="eyebrow">A quiet little detour</p>
      <h1 className="mt-4 font-heading text-5xl tracking-tight">Not found</h1>
      <p className="mt-3 max-w-md text-sm leading-6 text-muted-foreground">
        That page may have moved, or it may never have been here.
      </p>
      <Button
        className="mt-7 rounded-full"
        nativeButton={false}
        render={<Link href="/" />}
        variant="outline"
      >
        <ArrowLeft className="mr-1 size-4" /> Back to the storefront
      </Button>
    </div>
  );
}
