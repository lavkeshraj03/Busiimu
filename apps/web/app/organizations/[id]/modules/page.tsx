import { ModulesPage } from "@/components/platform/modules";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return <ModulesPage key={id} id={id} session={await requireSession()} />;
}
