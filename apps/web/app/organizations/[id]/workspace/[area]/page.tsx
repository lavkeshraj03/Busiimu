import { notFound } from "next/navigation";
import { Workspace } from "@/components/platform/workspace";
import { businessAreas, type BusinessArea } from "@/lib/business-areas";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string; area: string }>;
}) {
  const session = await requireSession();
  const { id, area } = await params;
  if (!Object.hasOwn(businessAreas, area)) notFound();
  return (
    <Workspace
      key={`${id}/${area}`}
      id={id}
      email={session.email}
      area={area as BusinessArea}
    />
  );
}
