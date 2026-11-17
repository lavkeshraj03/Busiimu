import { Organizations } from "@/components/platform/organizations";
import { requireSession } from "@/lib/session";
export default async function Page() {
  const session = await requireSession();
  return <Organizations session={session} create={false} />;
}
