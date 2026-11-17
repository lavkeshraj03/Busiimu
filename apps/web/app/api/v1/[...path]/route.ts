import { forward } from "@/lib/proxy";
export const dynamic = "force-dynamic";
async function handler(
  request: Request,
  context: { params: Promise<{ path: string[] }> },
) {
  return forward(
    request,
    (await context.params).path,
    process.env.PLATFORM_API_ORIGIN || "http://127.0.0.1:8000",
  );
}
export {
  handler as GET,
  handler as POST,
  handler as PUT,
  handler as PATCH,
  handler as DELETE,
  handler as HEAD,
};
