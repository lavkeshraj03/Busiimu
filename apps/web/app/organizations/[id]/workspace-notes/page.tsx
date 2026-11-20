import { WorkspaceNotesPage } from "@/components/platform/workspace-notes";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  return (
    <WorkspaceNotesPage key={id} id={id} session={await requireSession()} />
  );
}
