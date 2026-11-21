import { AnalystPage } from "@/components/platform/analyst";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await requireSession();
  const { id } = await params;
  return <AnalystPage key={id} id={id} email={session.email} />;
}
