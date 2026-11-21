import { Workspace } from "@/components/platform/workspace";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await requireSession();
  const { id } = await params;
  return <Workspace key={id} id={id} email={session.email} />;
}
