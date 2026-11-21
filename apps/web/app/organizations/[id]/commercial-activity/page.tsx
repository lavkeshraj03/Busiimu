import { CommercialActivity } from "@/components/platform/commercial-activity";
import { requireSession } from "@/lib/session";

export default async function Page({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const session = await requireSession();
  const { id } = await params;
  const end = new Date();
  const start = new Date(end);
  start.setUTCDate(start.getUTCDate() - 6);
  return (
    <CommercialActivity
      key={id}
      id={id}
      email={session.email}
      initialRange={{
        from: start.toISOString().slice(0, 10),
        to: end.toISOString().slice(0, 10),
      }}
    />
  );
}
