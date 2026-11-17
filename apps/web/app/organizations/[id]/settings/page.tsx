import { OrganizationPage } from "@/components/platform/organization";
import { requireSession } from "@/lib/session";
export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await requireSession();
  const { id } = await params;
  return <OrganizationPage session={session} id={id} view="settings" />;
}
