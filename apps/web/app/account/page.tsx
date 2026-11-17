import { Account } from "@/components/platform/account";
import { requireSession } from "@/lib/session";
export default async function Page() {
  return <Account session={await requireSession(false)} />;
}
