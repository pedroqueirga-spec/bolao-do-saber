"use client";
import { use } from "react";
import { RoundView } from "@/components/RoundView";

export default function RodadaPage({ params }: { params: Promise<{ numero: string }> }) {
  const { numero } = use(params);
  return <RoundView number={Number(numero)} />;
}
