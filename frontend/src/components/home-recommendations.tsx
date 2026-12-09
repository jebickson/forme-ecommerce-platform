"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";

const RecommendationShelf = dynamic(() => import("@/components/recommendation-shelf").then((module) => module.RecommendationShelf));

export function HomeRecommendations() {
  const boundary = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const element = boundary.current;
    if (!element) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: "240px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return <div ref={boundary}>
    {visible && <>
      <RecommendationShelf mode="home" description="A small edit shaped by what you browse, save and have enjoyed before." />
      <RecommendationShelf mode="recently-viewed" />
    </>}
  </div>;
}
